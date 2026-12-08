"""Ejecutor PAPER del bot Ross en la cuenta Reddit PA34IWQOLVVB (pedido de Lean 03/12/2026: prueba 04/12; 04/12 Lean pidio seguir las proximas semanas: dias en paper_reddit_dias.txt).

Se activa SOLO si la fecha de hoy esta en pilares/paper_reddit_dias.txt (una fecha AAAA-MM-DD por linea).
Version que ejecuta (eleccion de Lean): v2 SIN re-entradas = cada senal del scanner v2, una sola entrada por accion
por dia. Riesgo $500 por trade (1R), nocional <= $25.000, una posicion a la vez, 3 perdidas seguidas = fin.

Seguridad:
  - Solo keys APCA_REDDIT_* (reddit/common.py) y verifica account_number == PA34IWQOLVVB y URL paper antes de operar.
  - No toca Jarvis ni la cuenta real. Solo crea/cancela ordenes con client_order_id que empieza con "ross-" y solo
    vende las acciones que el mismo compro (nunca cierra posiciones manuales ni del bot de shorts).
  - Si ya hay una posicion de otro origen en ese ticker, no opera ese ticker.
Ordenes: limit DAY con extended_hours (premarket no acepta stop ni bracket): el stop y las salidas se manejan por
software con los trades IEX (misma regla que la v2): stop fijo 10%, breakeven en +1R, vende cuando una vela 10s
cierra debajo del minimo de la anterior despues de +1R, bailout 2 min si no llego a +0.5R, tope 10 min.
Journal: pilares/journal_reddit_ross.csv (trades y senales no tomadas con el motivo).
"""
import csv
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reddit"))
import common as RC  # noqa: E402  (SOLO cuenta Reddit PA34IWQOLVVB)

ET, CT = ZoneInfo("America/New_York"), ZoneInfo("America/Chicago")
DIAS = HERE / "paper_reddit_dias.txt"
JOURNAL = HERE / "journal_reddit_ross.csv"
COLS = ["Fecha", "Ticker", "Hora senal CT", "Detectada CT", "Accion", "Motivo", "Entrada plan", "Stop", "Acciones",
        "Fill", "Hora fill CT", "Salida", "Hora salida CT", "Motivo salida", "R", "$", "Ranking", "Sube %", "RVOL"]
RIESGO, CAP, MAX_PERD = 500.0, 25_000.0, 3
CHASE = 0.02          # limit de compra hasta 2% sobre la entrada de la senal
FILL_SECS = 20        # si no llena en 20 s, cancela
MAX_DEMORA = 30       # senal detectada mas de 30 s despues de la vela gatillo: no se persigue
BAIL_S, BAIL_R, CAP_S = 120, 0.5, 600
FIN_ET = "11:00"      # sin entradas nuevas despues de las 11:00 ET (fin de la ventana de la v2)
PREFIX = "ross-"


def activo_hoy():
    if not DIAS.exists():
        return False
    hoy = datetime.now(ET).date().isoformat()
    return hoy in {x.strip() for x in DIAS.read_text(encoding="utf-8").splitlines()}


def _ct(t=None):
    return (t or datetime.now(timezone.utc)).astimezone(CT).strftime("%H:%M:%S")


def _ext():
    """04/12: extended_hours solo fuera del horario regular (09:30-16:00 ET). Con el mercado abierto, paper no
    lleno limits marketables mandadas con extended_hours (CHPT/EHGO 04/12: precio debajo del limit 20 s, sin fill)."""
    h = datetime.now(ET).strftime("%H:%M")
    return not ("09:30" <= h < "16:00")


class Ejecutor:
    def __init__(self, log):
        self.log = log
        self.base = RC.load_env()
        a = RC.verify_account(self.base)
        if "paper-api" not in self.base:
            raise SystemExit("ERROR: no es paper")
        self.log(f"EJECUTOR paper Reddit activo: cuenta {a['account_number']} equity ${float(a['equity']):,.2f}")
        self.hoy = datetime.now(ET).date().isoformat()
        self.operadas, self.perd, self.pos = set(), 0, None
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

    def posicion_ajena(self, sym):
        try:
            p = self.api("GET", f"/v2/positions/{sym}")
            return float(p.get("qty", 0)) != 0
        except RuntimeError:
            return False

    # ---------- journal ----------
    def anotar(self, **kw):
        nuevo = not JOURNAL.exists()
        with JOURNAL.open("a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, COLS)
            if nuevo:
                w.writeheader()
            w.writerow({c: kw.get(c, "") for c in COLS})

    # ---------- entrada ----------
    def senal(self, x, detectada):
        """x = trade v2 de R2.sim (Ticker, Hora CT, Entrada, Stop, Riesgo/acc, Ranking, Sube %, RVOL)."""
        s = x["Ticker"]
        base = {"Fecha": self.hoy, "Ticker": s, "Hora senal CT": x["Hora CT"], "Detectada CT": _ct(detectada),
                "Entrada plan": x["Entrada"], "Stop": x["Stop"], "Ranking": x["Ranking"], "Sube %": x["Sube %"],
                "RVOL": x["RVOL"]}
        with self.lock:
            motivo = None
            if s in self.operadas:
                motivo = "Re-entrada (regla: una sola entrada por accion)"
            elif self.pos is not None:
                motivo = f"Ya hay posicion abierta ({self.pos['sym']})"
            elif self.perd >= MAX_PERD:
                motivo = "3 perdidas seguidas: fin del dia"
            elif datetime.now(ET).strftime("%H:%M") >= FIN_ET:
                motivo = "Fuera de horario (11:00 ET)"
            elif (detectada - x["_t_in"]).total_seconds() > MAX_DEMORA:
                motivo = f"Senal vieja: detectada {(detectada - x['_t_in']).total_seconds():.0f}s despues (> {MAX_DEMORA}s)"
            elif self.posicion_ajena(s):
                motivo = "Hay una posicion de otro origen en ese ticker"
            elif (self.ultimo(s) or 0) <= float(x["Stop"]):
                motivo = "Precio actual ya en o debajo del stop"
            if motivo:
                self.log(f"EJECUTOR {s}: no opera -> {motivo}")
                self.anotar(**base, Accion="No opero", Motivo=motivo)
                return
            ent, stop = float(x["Entrada"]), float(x["Stop"])
            r = ent - stop
            sh = int(min(RIESGO / r, CAP / ent))
            lim = round(ent * (1 + CHASE), 2 if ent >= 1 else 4)
            cid = f"{PREFIX}{self.hoy}-{s}-{int(time.time())}"
            try:
                o = self.api("POST", "/v2/orders", json={"symbol": s, "qty": str(sh), "side": "buy", "type": "limit",
                                                         "limit_price": str(lim), "time_in_force": "day",
                                                         "extended_hours": _ext(), "client_order_id": cid})
            except RuntimeError as e:
                self.log(f"EJECUTOR {s}: orden rechazada: {e}")
                self.anotar(**base, Accion="No opero", Motivo=f"Orden rechazada: {str(e)[:120]}")
                return
            self.log(f"EJECUTOR {s}: COMPRA limit {lim} x {sh} (senal {x['Hora CT']} CT, entrada {ent}, stop {stop})")
            self.pos = {"sym": s, "oid": o["id"], "cid": cid, "sh": sh, "ent": ent, "stop": stop, "r": r,
                        "t_ord": time.time(), "fill": None, "base": base, "estado": "pendiente"}

    # ---------- gestion (hilo propio, cada 2 s) ----------
    def _loop(self):
        while not self.stop_evt.is_set():
            try:
                with self.lock:
                    if self.pos:
                        self._gestionar()
            except Exception as e:  # noqa: BLE001  nunca cortar el hilo
                self.log(f"EJECUTOR error gestion (sigo): {type(e).__name__} {str(e)[:150]}")
            time.sleep(2)

    def _gestionar(self):
        p = self.pos
        if p["estado"] == "pendiente":
            o = self.api("GET", f"/v2/orders/{p['oid']}")
            q = float(o.get("filled_qty") or 0)
            if o["status"] == "filled" or (q > 0 and time.time() - p["t_ord"] > FILL_SECS):
                if o["status"] != "filled":
                    self.api("DELETE", f"/v2/orders/{p['oid']}")
                p.update(fill=float(o["filled_avg_price"]), sh=int(q), estado="abierta",
                         t_fill=datetime.now(timezone.utc), peak=float(o["filled_avg_price"]), cur=p["stop"],
                         armed=False, bars={})
                self.operadas.add(p["sym"])   # 04/12: cuenta como entrada solo si lleno
                self.log(f"EJECUTOR {p['sym']}: FILL {p['sh']} @ {p['fill']}")
            elif time.time() - p["t_ord"] > FILL_SECS:
                self.api("DELETE", f"/v2/orders/{p['oid']}")
                self.log(f"EJECUTOR {p['sym']}: sin fill en {FILL_SECS}s -> cancelada")
                self.anotar(**p["base"], Accion="No opero", Motivo=f"Sin fill en {FILL_SECS}s (limit +{CHASE:.0%})")
                self.pos = None
            return
        if p["estado"] == "abierta":
            ts = self.trades_desde(p["sym"], p["t_fill"])
            for x in ts:
                k = x["t"][:18] + "0"
                b = p["bars"].setdefault(k, [x["p"], x["p"], x["p"], x["p"]])
                b[1], b[2], b[3] = max(b[1], x["p"]), min(b[2], x["p"]), x["p"]
            ks = sorted(p["bars"])
            last = p["bars"][ks[-1]][3] if ks else (self.ultimo(p["sym"]) or p["fill"])
            hi = max([p["bars"][k][1] for k in ks] or [last])
            p["peak"] = max(p["peak"], hi)
            fill, r = p["fill"], p["fill"] - p["stop"]
            if not p["armed"] and p["peak"] >= fill + r:
                p["armed"], p["cur"] = True, max(p["cur"], fill)
            secs = (datetime.now(timezone.utc) - p["t_fill"]).total_seconds()
            why = None
            lo_last = min([p["bars"][k][2] for k in ks[-1:]] or [last])
            if lo_last <= p["cur"] or last <= p["cur"]:
                why = "Breakeven" if p["armed"] else "Stop"
            elif p["armed"] and len(ks) >= 3 and p["bars"][ks[-2]][3] < p["bars"][ks[-3]][2]:
                why = "Spike: pierde minimo 10s"   # vela 10s cerrada (ks[-2]) cierra bajo el minimo de la anterior
            elif secs >= BAIL_S and not p["armed"] and p["peak"] < fill + BAIL_R * r:
                why = "Bailout 2 min"
            elif secs >= CAP_S:
                why = "Tiempo 10 min"
            if why:
                self._vender(why, last)
            return
        if p["estado"] == "vendiendo":
            o = self.api("GET", f"/v2/orders/{p['soid']}")
            q = float(o.get("filled_qty") or 0)
            avg = float(o.get("filled_avg_price") or 0)
            if o["status"] == "filled":
                self._final((p.get("vend", 0.0) + q * avg) / max(p.get("vq", 0.0) + q, 1))
            elif time.time() - p["t_sell"] > 8:
                self.api("DELETE", f"/v2/orders/{p['soid']}")
                time.sleep(1)
                o = self.api("GET", f"/v2/orders/{p['soid']}")
                q = float(o.get("filled_qty") or 0)
                avg = float(o.get("filled_avg_price") or 0)
                p["vend"] = p.get("vend", 0.0) + q * avg
                p["vq"] = p.get("vq", 0.0) + q
                p["sh_rest"] = p.get("sh_rest", p["sh"]) - int(q)
                if p["sh_rest"] <= 0:
                    self._final(p["vend"] / max(p["vq"], 1))
                    return
                last = self.ultimo(p["sym"]) or p["fill"]
                self._vender(p["why"], last, mas_agresivo=True)

    def _final(self, ex):
        p = self.pos
        R = (ex - p["fill"]) / (p["fill"] - p["stop"])
        usd = round(p["sh"] * (ex - p["fill"]), 2)
        self.perd = self.perd + 1 if R < 0 else 0
        self.log(f"EJECUTOR {p['sym']}: VENTA {p['sh']} @ {ex:.4f} ({p['why']}) {R:+.2f}R ${usd:+,.0f}")
        self.anotar(**p["base"], Accion="Opero", Motivo="Senal v2 (1ra entrada)", Acciones=p["sh"],
                    Fill=p["fill"], **{"Hora fill CT": _ct(p["t_fill"]), "Salida": round(ex, 4),
                                       "Hora salida CT": _ct(), "Motivo salida": p["why"], "R": round(R, 2), "$": usd})
        self.pos = None

    def _vender(self, why, last, mas_agresivo=False):
        p = self.pos
        p.setdefault("sh_rest", p["sh"])
        if p["sh_rest"] <= 0:
            return
        lim = round(last * (0.95 if mas_agresivo else 0.98), 2 if last >= 1 else 4)
        cid = f"{PREFIX}{self.hoy}-{p['sym']}-v{int(time.time())}"
        o = self.api("POST", "/v2/orders", json={"symbol": p["sym"], "qty": str(p["sh_rest"]), "side": "sell",
                                                 "type": "limit", "limit_price": str(lim), "time_in_force": "day",
                                                 "extended_hours": _ext(), "client_order_id": cid})
        p.update(estado="vendiendo", soid=o["id"], why=why, t_sell=time.time())
        self.log(f"EJECUTOR {p['sym']}: vendiendo {p['sh_rest']} limit {lim} ({why})")

    def cerrar(self):
        """Fin de la ventana: cancela compras pendientes propias y vende lo propio que quede."""
        deadline = time.time() + 120
        with self.lock:
            p = self.pos
            if p and p["estado"] == "pendiente":
                self.api("DELETE", f"/v2/orders/{p['oid']}")
                self.pos = None
            elif p and p["estado"] == "abierta":
                self._vender("Fin de ventana", self.ultimo(p["sym"]) or p["fill"], mas_agresivo=True)
        while self.pos and time.time() < deadline:
            time.sleep(2)
        self.stop_evt.set()
        if self.pos:
            self.log(f"EJECUTOR ATENCION: {self.pos['sym']} sigue abierta al cerrar: revisar a mano")
