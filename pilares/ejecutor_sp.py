"""Ejecutor PAPER del bot "segunda pierna" (sp-) en la cuenta Reddit PA34IWQOLVVB.
09/12/2026, Lean: "Las dos" (pasar la segunda pierna TODO CAL a paper + base de trades de Ross).

Se activa SOLO si la fecha de hoy esta en pilares/paper_sp_dias.txt. Lo engancha segunda_pierna_bot.py (modo vivo):
cada senal en vivo llama a senal(); el gestor de salidas corre en un hilo propio cada 2 s.

Reglas (las del backtest TODO CAL, segunda_pierna.salir, $500 por R):
  ENTRADA: compra limit hasta +2% sobre la entrada estimada (gatillo + $0.01); se cancela a los 20 s sin fill.
    No entra si: ya hay una posicion sp- abierta (1 a la vez), 3 perdidas seguidas, despues de las 11:00 ET, el precio
    ya esta en/debajo del stop o ya subio mas de +0.5R sobre la entrada, o la cuenta tiene posicion u ordenes abiertas
    en ese ticker (bot Ross, Qull, IBIT, Lean). Acciones = min($500 / riesgo, $25.000 / entrada).
  SALIDA PARTIDA (por software, velas 1m armadas con trades IEX desde el fill):
    mitad A: stop original o +2R.
    mitad B: stop original; cuando el maximo llega a +1R el stop sube a breakeven y despues debajo del minimo de las
      2 velas 1m cerradas previas (- $0.01).
    bailout: a los 10 min, si nunca llego a +0.5R, vende todo. Tope: 60 min o 11:30 ET.
Seguridad: solo keys APCA_REDDIT_* (reddit/common.py), verifica account_number y URL paper. Solo crea/cancela ordenes
  con client_order_id "sp-" y solo vende las acciones que el mismo compro.
Journal: pilares/journal_reddit_sp.csv (trades y senales no tomadas con el motivo).
"""
import csv
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reddit"))
import common as RC  # noqa: E402  (SOLO cuenta Reddit PA34IWQOLVVB)

ET, CT = ZoneInfo("America/New_York"), ZoneInfo("America/Chicago")
DIAS = HERE / "paper_sp_dias.txt"
JOURNAL = HERE / "journal_reddit_sp.csv"
COLS = ["Fecha", "Ticker", "Hora senal CT", "Detectada CT", "Accion", "Motivo", "Entrada plan", "Stop", "Acciones",
        "Fill", "Hora fill CT", "Salida A", "Salida B", "Hora salida CT", "Motivo salida", "R", "$", "Caliente",
        "Pierna", "Retroceso"]
RIESGO, CAP, MAX_PERD = 500.0, 25_000.0, 3
CHASE, FILL_SECS, MAX_SUBIDA_R = 0.02, 20, 0.5
BAIL_MIN, BAIL_R, MAX_MIN, FIN_ET, TOPE_ET = 10, 0.5, 60, "11:00", "11:30"
PREFIX = "sp-"


def activo_hoy():
    if not DIAS.exists():
        return False
    hoy = datetime.now(ET).date().isoformat()
    return hoy in {x.strip() for x in DIAS.read_text(encoding="utf-8").splitlines()}


def _ct(t=None):
    return (t or datetime.now(timezone.utc)).astimezone(CT).strftime("%H:%M:%S")


def _ext():
    h = datetime.now(ET).strftime("%H:%M")
    return not ("09:30" <= h < "16:00")   # extended_hours solo fuera del horario regular (arreglo Ross 04/12)


def _px(x):
    return round(x, 2 if x >= 1 else 4)


class EjecutorSP:
    def __init__(self, log):
        self.log = log
        self.base = RC.load_env()
        a = RC.verify_account(self.base)
        if "paper-api" not in self.base:
            raise SystemExit("ERROR: no es paper")
        self.log(f"EJECUTOR SP paper Reddit activo: cuenta {a['account_number']} equity ${float(a['equity']):,.2f}")
        self.hoy = datetime.now(ET).date().isoformat()
        self.perd, self.pos = 0, None
        self.lock = threading.Lock()
        self.stop_evt = threading.Event()
        self.th = threading.Thread(target=self._loop, daemon=True)
        self.th.start()

    # ---------- API (solo cuenta Reddit) ----------
    def api(self, method, path, **kw):
        r = requests.request(method, f"{self.base}{path}", headers=RC.headers(), timeout=15, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code} {r.text[:200]}")
        return r.json() if r.text else {}

    def data(self, path, params):
        r = requests.get(f"{RC.DATA_URL}{path}", headers=RC.headers(), params=params, timeout=15)
        r.raise_for_status()
        return r.json()

    def ultimo(self, sym):
        j = self.data(f"/v2/stocks/{sym}/trades/latest", {"feed": "iex"})
        return (j.get("trade") or {}).get("p")

    def trades_desde(self, sym, t0):
        out, tok = [], None
        while True:
            p = {"start": t0.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "feed": "iex", "limit": 10000}
            if tok:
                p["page_token"] = tok
            j = self.data(f"/v2/stocks/{sym}/trades", p)
            out += j.get("trades") or []
            tok = j.get("next_page_token")
            if not tok:
                return out

    def ajeno(self, sym):
        """Posicion u ordenes abiertas de cualquier origen en ese ticker (bot Ross, Qull, IBIT, Lean)."""
        try:
            p = self.api("GET", f"/v2/positions/{sym}")
            if float(p.get("qty", 0)) != 0:
                return "Hay una posicion de otro origen en ese ticker"
        except RuntimeError:
            pass
        o = self.api("GET", "/v2/orders", params={"status": "open", "symbols": sym, "limit": 50})
        if o:
            return f"Hay ordenes abiertas de otro origen en ese ticker ({o[0].get('client_order_id', '')[:20]})"
        return None

    # ---------- journal ----------
    def anotar(self, **kw):
        nuevo = not JOURNAL.exists()
        with JOURNAL.open("a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, COLS)
            if nuevo:
                w.writeheader()
            w.writerow({c: kw.get(c, "") for c in COLS})

    # ---------- entrada ----------
    def senal(self, s, m0, fill_est, stop, caliente, pierna, retr, detectada):
        base = {"Fecha": self.hoy, "Ticker": s, "Hora senal CT": m0.astimezone(CT).strftime("%H:%M"),
                "Detectada CT": _ct(detectada), "Entrada plan": round(fill_est, 4), "Stop": round(stop, 4),
                "Caliente": caliente, "Pierna": pierna, "Retroceso": retr}
        with self.lock:
            r = fill_est - stop
            motivo = None
            last = None
            if self.pos is not None:
                motivo = f"Ya hay posicion sp- abierta ({self.pos['sym']})"
            elif self.perd >= MAX_PERD:
                motivo = "3 perdidas seguidas: fin del dia"
            elif datetime.now(ET).strftime("%H:%M") >= FIN_ET:
                motivo = "Fuera de horario (11:00 ET)"
            elif r <= 0:
                motivo = "Riesgo invalido"
            else:
                motivo = self.ajeno(s)
                if not motivo:
                    last = self.ultimo(s) or 0
                    if last <= stop:
                        motivo = f"Precio actual {last} ya en o debajo del stop"
                    elif last > fill_est + MAX_SUBIDA_R * r:
                        motivo = f"Precio actual {last} ya subio mas de +{MAX_SUBIDA_R}R sobre la entrada"
            if motivo:
                self.log(f"EJECUTOR SP {s}: no opera -> {motivo}")
                self.anotar(**base, Accion="No opero", Motivo=motivo)
                return
            sh = int(min(RIESGO / r, CAP / fill_est))
            if sh < 2:
                self.anotar(**base, Accion="No opero", Motivo="Menos de 2 acciones")
                return
            lim = _px(fill_est * (1 + CHASE))
            cid = f"{PREFIX}{self.hoy}-{s}-{int(time.time())}"
            try:
                o = self.api("POST", "/v2/orders", json={"symbol": s, "qty": str(sh), "side": "buy", "type": "limit",
                                                         "limit_price": str(lim), "time_in_force": "day",
                                                         "extended_hours": _ext(), "client_order_id": cid})
            except RuntimeError as e:
                self.log(f"EJECUTOR SP {s}: orden rechazada: {e}")
                self.anotar(**base, Accion="No opero", Motivo=f"Orden rechazada: {str(e)[:120]}")
                return
            self.log(f"EJECUTOR SP {s}: COMPRA limit {lim} x {sh} (entrada est {fill_est:.2f}, stop {stop:.2f}, "
                     f"ahora {last})")
            self.pos = {"sym": s, "oid": o["id"], "sh": sh, "stop": stop, "t_ord": time.time(), "base": base,
                        "estado": "pendiente"}

    # ---------- gestion (hilo propio, cada 2 s) ----------
    def _loop(self):
        while not self.stop_evt.is_set():
            try:
                with self.lock:
                    if self.pos:
                        self._gestionar()
            except Exception as e:  # noqa: BLE001  nunca cortar el hilo
                self.log(f"EJECUTOR SP error gestion (sigo): {type(e).__name__} {str(e)[:150]}")
            time.sleep(2)

    def _gestionar(self):
        p = self.pos
        if p["estado"] == "pendiente":
            o = self.api("GET", f"/v2/orders/{p['oid']}")
            q = int(float(o.get("filled_qty") or 0))
            if o["status"] == "filled" or (q > 0 and time.time() - p["t_ord"] > FILL_SECS):
                if o["status"] != "filled":
                    self.api("DELETE", f"/v2/orders/{p['oid']}")
                    time.sleep(1)
                    o = self.api("GET", f"/v2/orders/{p['oid']}")
                    q = int(float(o.get("filled_qty") or 0))
                fill = float(o["filled_avg_price"])
                ahora = datetime.now(timezone.utc)
                p.update(fill=fill, sh=q, r=fill - p["stop"], estado="abierta", t_fill=ahora,
                         m_in=ahora.replace(second=0, microsecond=0), peak=fill, stB=p["stop"],
                         restA=q // 2, restB=q - q // 2, salidas=[], A_px=None, B_px=None, bars={})
                self.log(f"EJECUTOR SP {p['sym']}: FILL {q} @ {fill} (R {p['r']:.3f}, +2R {fill + 2 * p['r']:.2f})")
                if p["r"] <= 0:
                    self._vender("ambas", q, "Fill debajo del stop", fill)
            elif time.time() - p["t_ord"] > FILL_SECS:
                self.api("DELETE", f"/v2/orders/{p['oid']}")
                self.log(f"EJECUTOR SP {p['sym']}: sin fill en {FILL_SECS}s -> cancelada")
                self.anotar(**p["base"], Accion="No opero", Motivo=f"Sin fill en {FILL_SECS}s (limit +{CHASE:.0%})")
                self.pos = None
            return
        if p["estado"] == "vendiendo":
            self._seguir_venta()
            return
        # ---- abierta: velas 1m con trades IEX desde el minuto del fill
        for x in self.trades_desde(p["sym"], max(p["m_in"], p.get("t_ult", p["m_in"]))):
            k = x["t"][:16]
            px = x["p"]
            b = p["bars"].setdefault(k, [px, px, px, px])
            b[1], b[2], b[3] = max(b[1], px), min(b[2], px), px
        ks = sorted(p["bars"])
        if ks:
            p["t_ult"] = datetime.fromisoformat(ks[-1] + ":00+00:00")
        last = self.ultimo(p["sym"]) or (p["bars"][ks[-1]][3] if ks else p["fill"])
        fill, r = p["fill"], p["r"]
        p["peak"] = max([p["peak"], last] + [p["bars"][k][1] for k in ks])
        # trailing de la mitad B: despues de +1R, BE y debajo del minimo de las 2 velas 1m cerradas previas
        cerradas = [k for k in ks if k < datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")]
        if p["peak"] >= fill + r:
            trail = fill
            if len(cerradas) >= 3:      # (backtest: j - 2 > i, i = vela de entrada)
                trail = min(p["bars"][cerradas[-1]][2], p["bars"][cerradas[-2]][2]) - 0.01
            p["stB"] = max(p["stB"], fill, trail)
        mins = (datetime.now(timezone.utc) - p["t_fill"]).total_seconds() / 60
        hm = datetime.now(ET).strftime("%H:%M")
        if mins >= BAIL_MIN and p["peak"] < fill + BAIL_R * r:
            return self._vender("ambas", p["restA"] + p["restB"], f"Bailout {BAIL_MIN} min", last)
        if mins >= MAX_MIN or hm >= TOPE_ET:
            return self._vender("ambas", p["restA"] + p["restB"], "Tiempo", last)
        if p["restA"] and last <= p["stop"]:
            if p["restB"] and last <= p["stB"]:
                return self._vender("ambas", p["restA"] + p["restB"], "Stop", last)
            return self._vender("A", p["restA"], "A stop", last)
        if p["restA"] and last >= fill + 2 * r:
            return self._vender("A", p["restA"], "A +2R", last)
        if p["restB"] and last <= p["stB"]:
            why = "B stop" if p["stB"] < fill else ("B breakeven" if p["stB"] == fill else "B trailing")
            return self._vender("B", p["restB"], why, last)

    def _vender(self, mitad, qty, why, last, agresivo=False):
        p = self.pos
        if qty <= 0:
            return
        lim = _px(last * (0.95 if agresivo else 0.98))
        cid = f"{PREFIX}{self.hoy}-{p['sym']}-v{int(time.time())}"
        o = self.api("POST", "/v2/orders", json={"symbol": p["sym"], "qty": str(qty), "side": "sell", "type": "limit",
                                                 "limit_price": str(lim), "time_in_force": "day",
                                                 "extended_hours": _ext(), "client_order_id": cid})
        p.update(estado="vendiendo", soid=o["id"], s_mitad=mitad, s_qty=qty, s_why=why, t_sell=time.time())
        self.log(f"EJECUTOR SP {p['sym']}: vendiendo {qty} ({mitad}) limit {lim} ({why})")

    def _seguir_venta(self):
        p = self.pos
        o = self.api("GET", f"/v2/orders/{p['soid']}")
        if o["status"] != "filled" and time.time() - p["t_sell"] <= 8:
            return
        if o["status"] != "filled":
            self.api("DELETE", f"/v2/orders/{p['soid']}")
            time.sleep(1)
            o = self.api("GET", f"/v2/orders/{p['soid']}")
        q = int(float(o.get("filled_qty") or 0))
        avg = float(o.get("filled_avg_price") or 0)
        if q:
            p["salidas"].append((p["s_mitad"], q, avg, p["s_why"]))
            self.log(f"EJECUTOR SP {p['sym']}: VENDIDAS {q} @ {avg:.4f} ({p['s_why']})")
        # descontar de A primero (en "ambas") y despues de B
        rest = q
        if p["s_mitad"] in ("A", "ambas"):
            k = min(rest, p["restA"])
            p["restA"] -= k
            rest -= k
        if p["s_mitad"] in ("B", "ambas"):
            k = min(rest, p["restB"])
            p["restB"] -= k
        falta = p["s_qty"] - q
        p["estado"] = "abierta"
        if p["restA"] + p["restB"] <= 0:
            return self._final()
        if falta > 0:     # no lleno del todo: reintentar mas agresivo
            last = self.ultimo(p["sym"]) or p["fill"]
            self._vender(p["s_mitad"], falta, p["s_why"], last, agresivo=True)

    def _final(self):
        p = self.pos
        sold = sum(q for _, q, _, _ in p["salidas"])
        cash = sum(q * a for _, q, a, _ in p["salidas"])
        ex = cash / max(sold, 1)
        usd = round(cash - sold * p["fill"], 2)
        R = (ex - p["fill"]) / p["r"] if p["r"] > 0 else 0.0

        def prom(m):
            xs = [(q, a) for mm, q, a, _ in p["salidas"] if mm == m or mm == "ambas"]
            return round(sum(q * a for q, a in xs) / sum(q for q, _ in xs), 4) if xs else ""
        self.perd = self.perd + 1 if usd < 0 else 0
        why = " / ".join(dict.fromkeys(w for _, _, _, w in p["salidas"]))
        self.log(f"EJECUTOR SP {p['sym']}: CERRADA {p['sh']} fill {p['fill']} salida prom {ex:.4f} ({why}) "
                 f"{R:+.2f}R ${usd:+,.0f}")
        self.anotar(**p["base"], Accion="Opero", Motivo="Senal segunda pierna", Acciones=p["sh"], Fill=p["fill"],
                    **{"Hora fill CT": _ct(p["t_fill"]), "Salida A": prom("A"), "Salida B": prom("B"),
                       "Hora salida CT": _ct(), "Motivo salida": why, "R": round(R, 2), "$": usd})
        self.pos = None

    def cerrar(self):
        """Fin de la ventana: cancela compras pendientes propias y vende lo propio que quede."""
        deadline = time.time() + 120
        with self.lock:
            p = self.pos
            if p and p["estado"] == "pendiente":
                self.api("DELETE", f"/v2/orders/{p['oid']}")
                self.pos = None
            elif p and p["estado"] == "abierta":
                self._vender("ambas", p["restA"] + p["restB"], "Fin de ventana", self.ultimo(p["sym"]) or p["fill"],
                             agresivo=True)
        while self.pos and time.time() < deadline:
            time.sleep(2)
        self.stop_evt.set()
        if self.pos:
            self.log(f"EJECUTOR SP ATENCION: {self.pos['sym']} sigue abierta al cerrar: revisar a mano")
