"""Ejecutor PAPER de Qullamaggie SELECTIVA en la cuenta Reddit PA34IWQOLVVB (pedido de Lean 07/12/2026).

Reglas = qull/bt_breakout.py + qull/sombra.py, variante "selectiva" (NO cambiar sin backtest):
  Setups: qull/watchlist.csv (la arma qull/sombra.py despues de cada cierre); solo filas "selectiva"
          (rango 3d <= 1.0 ADR + momentum market al cierre previo).
  Entrada (desde 9:35 ET, todo el dia): buy STOP en max(nivel 10d, maximo de los primeros 5 min) + 0,01.
          Stop = minimo del dia hasta el fill. Si fill - minimo > 1 ADR no se entra (se cancela antes, o si ya lleno
          se vende enseguida). Riesgo $250 por trade (acciones = 250 / (trigger - minimo del dia)).
  Gestion: stop GTC en el minimo del dia (cubre tambien los gaps: sale en la apertura).
          Dia 3 (3 sesiones despues de la entrada): si el precio > fill, vende 1/3 al cierre (MOC) y sube el stop a BE.
          Desde el dia 3: primer cierre debajo de la SMA20 -> vende el resto al cierre (MOC).
          La decision de cierre se toma a las 15:45 ET con el ultimo precio (aproxima al cierre real).
Uso: python -u qull/ejecutor_reddit.py [--enviar]   (sin --enviar no manda nada; correr en background ~08:20 CT,
     termina solo ~15:05 CT). Prueba fuera de horario: --prueba AAAA-MM-DD [--incluir-base] (sin ordenes ni esperas).
Seguridad: keys APCA_REDDIT_* (reddit/common.py), URL paper y account_number == PA34IWQOLVVB. Solo crea/cancela
  ordenes con client_order_id "qull-" que guarda en su estado. No opera un ticker si ya hay posicion de otro origen
  (Ross, IBIT, manual de Lean). Nunca toca Jarvis ni la cuenta real.
Estado: qull/estado_paper_reddit.json. Journal: qull/journal_paper_reddit.csv.
"""
import argparse
import csv
import json
import math
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reddit"))
import common as RC  # noqa: E402

PREF, RIESGO = "qull-", 250.0
ET, CT = ZoneInfo("America/New_York"), ZoneInfo("America/Chicago")
WL = HERE / "watchlist.csv"
EST = HERE / "estado_paper_reddit.json"
JOUR = HERE / "journal_paper_reddit.csv"
LOCK = HERE / "ejecutor_reddit.lock"
COLS = ["Fecha entrada", "Ticker", "Nivel", "ORH 5m", "Trigger", "Hora fill ET", "Fill", "Stop inicial", "Acciones",
        "Riesgo $", "ADR $", "Parcial", "Fecha salida", "Precio salida", "Motivo", "Dias", "R", "$"]


def log(msg):
    print(f"[{datetime.now(CT):%m-%d %H:%M:%S} CT] {msg}", flush=True)


def ahora():
    return datetime.now(ET)


class Api:
    def __init__(self, enviar):
        self.enviar = enviar
        self.base = RC.load_env()
        if "paper-api" not in self.base:
            sys.exit("ERROR: no es paper")
        self.acct = RC.verify_account(self.base)

    def __call__(self, method, path, **kw):
        r = requests.request(method, f"{self.base}{path}", headers=RC.headers(), timeout=15, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code} {r.text[:200]}")
        return r.json() if r.text else {}

    def data(self, path, params):
        r = requests.get(f"{RC.DATA_URL}{path}", headers=RC.headers(), params=params, timeout=15)
        r.raise_for_status()
        return r.json()

    def orden(self, body, desc):
        log(f"{'ENVIO' if self.enviar else '[dry] enviaria'}: {desc}  id={body['client_order_id']}")
        if not self.enviar:
            return {"id": "dry-" + body["client_order_id"], "status": "dry"}
        return self("POST", "/v2/orders", json=body)

    def cancelar(self, oid, desc):
        log(f"{'Cancelo' if self.enviar else '[dry] cancelaria'} {desc}")
        if self.enviar and oid and not oid.startswith("dry-"):
            try:
                self("DELETE", f"/v2/orders/{oid}")
            except RuntimeError as e:
                log(f"  aviso al cancelar: {e}")
            time.sleep(1.5)

    def velas_1m(self, sym, dia, hasta=None, feed="iex"):
        """velas 1m desde 9:30 ET del dia. En vivo SIP solo sirve con >15 min de demora; IEX es inmediato pero fino."""
        t0 = datetime.combine(dia, datetime.min.time(), ET).replace(hour=9, minute=30)
        p = {"timeframe": "1Min", "start": t0.isoformat(), "feed": feed, "limit": 1000}
        if hasta:
            p["end"] = hasta.isoformat()
        return self.data(f"/v2/stocks/{sym}/bars", p).get("bars") or []

    def ultimo(self, sym):
        j = self.data(f"/v2/stocks/{sym}/trades/latest", {"feed": "iex"})
        return (j.get("trade") or {}).get("p")

    def cierres(self, sym, antes_de):
        p = {"timeframe": "1Day", "start": (antes_de - timedelta(days=60)).isoformat(), "end": f"{(antes_de - timedelta(days=1)).isoformat()}T23:59:00Z",
             "adjustment": "all", "feed": "sip", "limit": 1000}
        return [b["c"] for b in self.data(f"/v2/stocks/{sym}/bars", p).get("bars") or [] if b["t"][:10] < antes_de.isoformat()]


def t_et(s):
    s = s.rstrip("Z")
    if "." in s:
        a, f = s.split(".")
        s = a + "." + f[:6].ljust(6, "0")
    return datetime.fromisoformat(s + "+00:00").astimezone(ET)


def cargar():
    return json.loads(EST.read_text()) if EST.exists() else {"abiertas": {}}


def guardar(st, enviar):
    if enviar:
        # 09/12/2026: escritura atomica (el cuelgue de la PC del 08/12 dejo el estado en bytes nulos y el bot se caia)
        tmp = EST.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            f.write(json.dumps(st, indent=1))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, EST)


def anotar(fila, enviar):
    if not enviar:
        log(f"[dry] journal: {fila}")
        return
    nuevo = not JOUR.exists()
    with JOUR.open("a", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        if nuevo:
            w.writeheader()
        w.writerow({k: fila.get(k, "") for k in COLS})


def cerrar(api, st, sym, px, motivo, hoy, sesiones):
    p = st["abiertas"].pop(sym)
    R = p["fill"] - p["stop0"]
    pnl = p.get("parcial_usd", 0.0) + (px - p["fill"]) * p["qty"]
    r = pnl / (R * p["qty0"])
    anotar({"Fecha entrada": p["fecha"], "Ticker": sym, "Nivel": p["nivel"], "ORH 5m": p["orh"], "Trigger": p["trig"],
            "Hora fill ET": p["hora"], "Fill": p["fill"], "Stop inicial": p["stop0"], "Acciones": p["qty0"],
            "Riesgo $": f"{R * p['qty0']:.0f}", "ADR $": p["adr"], "Parcial": p.get("parcial_txt", ""),
            "Fecha salida": hoy.isoformat(), "Precio salida": f"{px:.2f}", "Motivo": motivo, "Dias": sesiones,
            "R": f"{r:+.2f}", "$": f"{pnl:+.2f}"}, api.enviar)
    log(f"SALIO {sym}: {motivo} a {px:.2f} | fill {p['fill']:.2f} | {r:+.2f}R ${pnl:+,.0f}")


def sesiones_desde(api, desde, hoy):
    cal = api("GET", "/v2/calendar", params={"start": desde, "end": hoy.isoformat()})
    return sum(1 for c in cal if desde < c["date"] <= hoy.isoformat())


def revisar_stops(api, st, hoy):
    for sym, p in list(st["abiertas"].items()):
        if not p.get("stop_id") or p["stop_id"].startswith("dry-"):
            continue
        o = api("GET", f"/v2/orders/{p['stop_id']}")
        if o["status"] == "filled":
            cerrar(api, st, sym, float(o["filled_avg_price"]), "Stop" if not p.get("be") else "Stop BE",
                   hoy, sesiones_desde(api, p["fecha"], hoy))
        elif o["status"] in ("canceled", "expired", "rejected") and not p.get("saliendo"):
            log(f"AVISO {sym}: el stop {o['client_order_id']} esta {o['status']} y la posicion no tiene stop. Revisar.")


def poner_stop(api, sym, qty, precio, hoy, tag):
    o = api.orden({"symbol": sym, "qty": str(qty), "side": "sell", "type": "stop", "stop_price": f"{precio:.2f}",
                   "time_in_force": "gtc", "client_order_id": f"{PREF}{tag}-{sym}-{hoy:%Y%m%d}-{int(time.time()) % 100000}"},
                  f"stop GTC sell {qty} {sym} @ {precio:.2f}")
    return o["id"]


def rango5(api, sym, hoy, feed):
    """velas 1m de 9:30 a 9:35 ET (feed iex en vivo a las 9:35; sip a partir de las 9:50 o en pruebas)."""
    t935 = datetime.combine(hoy, datetime.min.time(), ET).replace(hour=9, minute=35)
    try:
        return [x for x in api.velas_1m(sym, hoy, t935, feed) if t_et(x["t"]) < t935]
    except requests.RequestException as e:
        log(f"  {sym}: error velas {feed}: {e}")
        return []


def colocar(api, f, b, fuente, hoy, pend, bp):
    sym, nivel, adr = f["Ticker"], float(f["Nivel (max 10d)"]), float(f["ADR $"])
    orh, lod = max(x["h"] for x in b), min(x["l"] for x in b)
    trig = round(max(nivel, orh) + 0.01, 2)
    if trig - lod > adr:
        log(f"  {sym}: trigger {trig:.2f} - minimo {lod:.2f} > ADR {adr:.2f}: no entra")
        return bp
    qty = math.floor(RIESGO / (trig - lod))
    if qty < 1 or qty * trig > bp * 0.9:
        log(f"  {sym}: sin poder de compra o tamano 0 (qty {qty}, ${qty * trig:,.0f}, BP ${bp:,.0f})")
        return bp
    o = api.orden({"symbol": sym, "qty": str(qty), "side": "buy", "type": "stop", "stop_price": f"{trig:.2f}",
                   "time_in_force": "day", "client_order_id": f"{PREF}in-{sym}-{hoy:%Y%m%d}"},
                  f"buy STOP {qty} {sym} @ {trig:.2f} (nivel {nivel:.2f}, ORH {orh:.2f}, minimo {lod:.2f}, "
                  f"ADR {adr:.2f}, datos {fuente.upper()})")
    pend[sym] = {"id": o["id"], "trig": trig, "nivel": nivel, "orh": orh, "lod": lod, "adr": adr, "qty": qty,
                 "fuente": fuente}
    return bp - qty * trig


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--enviar", action="store_true")
    ap.add_argument("--prueba", help="AAAA-MM-DD: simula la entrada de ese dia con velas IEX, sin ordenes ni esperas")
    ap.add_argument("--incluir-base", action="store_true", help="(solo --prueba) usar tambien filas base")
    a = ap.parse_args()
    if a.prueba:
        a.enviar = False
    api = Api(a.enviar)
    log(f"EJECUTOR Qull selectiva: cuenta {api.acct['account_number']} (paper Reddit) equity "
        f"${float(api.acct['equity']):,.2f} modo {'ENVIAR' if a.enviar else 'solo mostrar'}")
    if a.enviar:
        if LOCK.exists() and (time.time() - LOCK.stat().st_mtime) < 8 * 3600:
            sys.exit(f"Ya hay otra instancia (lock {LOCK.name}, pid {LOCK.read_text()}). Fin.")
        LOCK.write_text(str(os.getpid()))
    try:
        correr(api, a)
    finally:
        if a.enviar:
            LOCK.unlink(missing_ok=True)


def correr(api, a):
    hoy = date.fromisoformat(a.prueba) if a.prueba else ahora().date()
    cal = api("GET", "/v2/calendar", params={"start": (hoy - timedelta(days=10)).isoformat(), "end": hoy.isoformat()})
    if not cal or cal[-1]["date"] != hoy.isoformat():
        log("Hoy no hay mercado. Fin.")
        return
    previo = cal[-2]["date"]
    st = cargar()
    if not a.prueba:
        revisar_stops(api, st, hoy)
        guardar(st, a.enviar)

    # ---- candidatos del dia ----
    filas = list(csv.DictReader(WL.open(encoding="utf-8"))) if WL.exists() else []
    if filas and filas[0].get("Datos al") != previo and not a.prueba:
        log(f"AVISO: watchlist con datos al {filas[0].get('Datos al')} y el dia previo es {previo}: no entro hoy "
            f"(correr qull/sombra.py despues del cierre).")
        filas = []
    sel = [f for f in filas if f["Variante si rompe"] == "selectiva" or (a.prueba and a.incluir_base)]
    pos = {p["symbol"]: float(p["qty"]) for p in api("GET", "/v2/positions")}
    sel = [f for f in sel if f["Ticker"] not in st["abiertas"] and f["Ticker"] not in pos]
    log(f"Watchlist {len(filas)} setups, selectiva hoy: {len(sel)} -> {[f['Ticker'] for f in sel]}"
        f" | abiertas del bot: {list(st['abiertas'])}")

    t935 = datetime.combine(hoy, datetime.min.time(), ET).replace(hour=9, minute=35, second=5)
    if not a.prueba and sel and ahora() < t935:
        log("Espero a las 9:35 ET para el rango de 5 minutos...")
        while ahora() < t935:
            time.sleep(10)

    pend, tarde = {}, []
    bp = float(api("GET", "/v2/account").get("regt_buying_power", 0))
    if a.prueba or ahora().time() < datetime.strptime("15:30", "%H:%M").time():
        for f in sel:
            sym = f["Ticker"]
            feed = "sip" if a.prueba else "iex"
            b = rango5(api, sym, hoy, feed)
            if not b:
                log(f"  {sym}: sin velas IEX de los primeros 5 min; reintento a las 9:50 ET con SIP")
                tarde.append(f)
                continue
            bp = colocar(api, f, b, feed, hoy, pend, bp)
            if a.prueba and sym in pend:
                trig, lod = pend[sym]["trig"], pend[sym]["lod"]
                todo = api.velas_1m(sym, hoy)
                lo, hit = lod, None
                for x in todo:
                    if t_et(x["t"]).time() < datetime.strptime("09:35", "%H:%M").time():
                        continue
                    lo = min(lo, x["l"])
                    if x["h"] >= trig:
                        hit = (t_et(x["t"]).strftime("%H:%M"), max(trig, x["o"]), lo)
                        break
                log(f"    [prueba] {'rompio ' + hit[0] + f' fill ~{hit[1]:.2f} stop {hit[2]:.2f}' if hit else 'no rompio'}")
    if a.prueba:
        log("Fin de la prueba (sin ordenes).")
        return

    # ---- bucle del dia ----
    gestion_hecha, ultimo_lod, sip_hecho = False, time.time(), False
    t950 = datetime.combine(hoy, datetime.min.time(), ET).replace(hour=9, minute=50, second=5)
    fin = datetime.combine(hoy, datetime.min.time(), ET).replace(hour=16, minute=3)
    while ahora() < fin:
        t = ahora()
        # 9:50 ET: el SIP de 9:30-9:35 ya tiene 15 min -> rango exacto para las que no tenian IEX y corrige las pendientes
        if not sip_hecho and t >= t950:
            sip_hecho = True
            for f in tarde:
                b = rango5(api, f["Ticker"], hoy, "sip")
                if b:
                    bp = colocar(api, f, b, "sip", hoy, pend, bp)
                else:
                    log(f"  {f['Ticker']}: sin velas SIP de 9:30-9:35, no entro")
            for sym, p in list(pend.items()):
                if p["fuente"] != "iex" or p["id"].startswith("dry-"):
                    continue
                b = rango5(api, sym, hoy, "sip")
                if not b:
                    continue
                orh, lo = max(x["h"] for x in b), min(min(x["l"] for x in b), p["lod"])
                trig = round(max(p["nivel"], orh) + 0.01, 2)
                if trig - lo > p["adr"]:
                    api.cancelar(p["id"], f"entrada {sym}: con SIP el riesgo pasa 1 ADR")
                    pend.pop(sym)
                    continue
                if trig != p["trig"] or lo < p["lod"]:
                    q = math.floor(RIESGO / (trig - lo))
                    try:
                        if api("GET", f"/v2/orders/{p['id']}")["status"] in ("new", "accepted"):
                            o = api("PATCH", f"/v2/orders/{p['id']}", json={"qty": str(q), "stop_price": f"{trig:.2f}",
                                    "client_order_id": f"{PREF}in-{sym}-{hoy:%Y%m%d}-{int(time.time()) % 100000}"})
                            log(f"  {sym}: corrijo con SIP trigger {p['trig']:.2f}->{trig:.2f} minimo {lo:.2f} acciones {q}")
                            p["id"] = o["id"]
                            p.update({"trig": trig, "orh": orh, "lod": lo, "qty": q, "fuente": "sip"})
                    except RuntimeError as e:
                        log(f"  {sym}: no pude corregir con SIP: {e}")
        # entradas pendientes
        for sym, p in list(pend.items()):
            if p["id"].startswith("dry-"):
                continue
            o = api("GET", f"/v2/orders/{p['id']}")
            if o["status"] == "filled":
                pend.pop(sym)
                fill, q = float(o["filled_avg_price"]), int(float(o["filled_qty"]))
                tf = t_et(o["filled_at"])
                b = api.velas_1m(sym, hoy, tf + timedelta(minutes=1))
                lod = min([x["l"] for x in b] + [p["lod"]])
                base = {"fecha": hoy.isoformat(), "hora": tf.strftime("%H:%M:%S"), "fill": fill, "stop0": round(lod, 2),
                        "stop": round(lod, 2), "qty": q, "qty0": q, "nivel": p["nivel"], "orh": p["orh"],
                        "trig": p["trig"], "adr": p["adr"]}
                st["abiertas"][sym] = base
                log(f"ENTRO {sym}: {q} a {fill:.2f} ({base['hora']} ET) stop {lod:.2f} riesgo ${(fill - lod) * q:,.0f}")
                if fill - lod > p["adr"] or fill <= lod:
                    o2 = api.orden({"symbol": sym, "qty": str(q), "side": "sell", "type": "market", "time_in_force": "day",
                                    "client_order_id": f"{PREF}out-{sym}-{hoy:%Y%m%d}"}, f"sell {q} {sym} market (riesgo > 1 ADR)")
                    time.sleep(3)
                    o2 = api("GET", f"/v2/orders/{o2['id']}")
                    cerrar(api, st, sym, float(o2.get("filled_avg_price") or fill), "Riesgo > 1 ADR al entrar", hoy, 0)
                else:
                    base["stop_id"] = poner_stop(api, sym, q, lod, hoy, "stop")
                guardar(st, api.enviar)
            elif o["status"] in ("canceled", "expired", "rejected"):
                log(f"Entrada {sym} {o['status']}")
                pend.pop(sym)
        # minimo del dia de las pendientes (cada ~60 s): ajusta tamano o cancela si el riesgo pasa 1 ADR
        if pend and time.time() - ultimo_lod > 60:
            ultimo_lod = time.time()
            for sym, p in list(pend.items()):
                try:
                    lo = min(x["l"] for x in api.velas_1m(sym, hoy))
                except (ValueError, requests.RequestException):
                    continue
                if lo < p["lod"]:
                    p["lod"] = lo
                    if p["trig"] - lo > p["adr"]:
                        api.cancelar(p["id"], f"entrada {sym}: minimo {lo:.2f}, riesgo > 1 ADR")
                        pend.pop(sym)
                        continue
                    q = math.floor(RIESGO / (p["trig"] - lo))
                    if q != p["qty"] and q >= 1 and api.enviar:
                        try:
                            o = api("PATCH", f"/v2/orders/{p['id']}", json={"qty": str(q),
                                    "client_order_id": f"{PREF}in-{sym}-{hoy:%Y%m%d}-{int(time.time()) % 100000}"})
                            log(f"  {sym}: nuevo minimo {lo:.2f} -> acciones {p['qty']} -> {q}")
                            p["id"] = o["id"]
                            p["qty"] = q
                        except RuntimeError as e:
                            log(f"  {sym}: no pude ajustar tamano: {e}")
        revisar_stops(api, st, hoy)
        # gestion al cierre (15:45 ET)
        if not gestion_hecha and t.time() >= datetime.strptime("15:45", "%H:%M").time():
            gestion_hecha = True
            for sym, p in list(pend.items()):
                api.cancelar(p["id"], f"entrada {sym} sin fill al cierre")
            pend.clear()
            gestionar(api, st, hoy)
            guardar(st, api.enviar)
        # salidas MOC
        if gestion_hecha and t.time() >= datetime.strptime("16:00:30", "%H:%M:%S").time():
            for sym, p in list(st["abiertas"].items()):
                for k in ("moc_id", "parcial_id"):
                    if p.get(k) and not p[k].startswith("dry-"):
                        o = api("GET", f"/v2/orders/{p[k]}")
                        if o["status"] != "filled":
                            continue
                        px, q = float(o["filled_avg_price"]), int(float(o["filled_qty"]))
                        if k == "parcial_id":
                            p["parcial_usd"] = p.get("parcial_usd", 0.0) + (px - p["fill"]) * q
                            p["parcial_txt"] = f"{hoy} {q} a {px:.2f}"
                            p.pop("parcial_id")
                            log(f"PARCIAL {sym}: vendi {q} a {px:.2f}; quedan {p['qty']} con stop BE {p['stop']:.2f}")
                        else:
                            cerrar(api, st, sym, px, "Cierre < SMA20", hoy, sesiones_desde(api, p["fecha"], hoy))
                            break
            guardar(st, api.enviar)
            if all(not (p.get("moc_id") or p.get("parcial_id")) for p in st["abiertas"].values()):
                break
        guardar(st, api.enviar)
        time.sleep(20 if pend or not gestion_hecha else 15)
    resumen = {s: f"{p['qty']} desde {p['fecha']} fill {p['fill']:.2f} stop {p['stop']:.2f}" for s, p in st["abiertas"].items()}
    log(f"Fin del dia. Abiertas del bot: {resumen or 'ninguna'}")


def gestionar(api, st, hoy):
    for sym, p in list(st["abiertas"].items()):
        if p["fecha"] == hoy.isoformat():
            continue
        dias = sesiones_desde(api, p["fecha"], hoy)
        px = api.ultimo(sym)
        cs = api.cierres(sym, hoy)
        if px is None or len(cs) < 19:
            log(f"AVISO {sym}: sin precio o historia para la SMA20; no gestiono hoy")
            continue
        sma20 = (sum(cs[-19:]) + px) / 20
        salir = dias >= 3 and px < sma20
        parcial = dias == 3 and not p.get("parcial_txt") and px > p["fill"] and not salir
        log(f"Gestion {sym}: dia {dias}, precio {px:.2f}, SMA20 {sma20:.2f}, fill {p['fill']:.2f}, stop {p['stop']:.2f}"
            f" -> {'VENDE TODO al cierre' if salir else ('vende 1/3 al cierre + stop BE' if parcial else 'sigue')}")
        if salir:
            api.cancelar(p.get("stop_id"), f"stop {sym}")
            p["saliendo"] = True
            o = api.orden({"symbol": sym, "qty": str(p["qty"]), "side": "sell", "type": "market", "time_in_force": "cls",
                           "client_order_id": f"{PREF}moc-{sym}-{hoy:%Y%m%d}"}, f"sell {p['qty']} {sym} MOC (cierre < SMA20)")
            p["moc_id"] = o["id"]
        elif parcial:
            q1 = max(1, round(p["qty"] / 3))
            api.cancelar(p.get("stop_id"), f"stop {sym} (para vender 1/3)")
            o = api.orden({"symbol": sym, "qty": str(q1), "side": "sell", "type": "market", "time_in_force": "cls",
                           "client_order_id": f"{PREF}par-{sym}-{hoy:%Y%m%d}"}, f"sell {q1} {sym} MOC (1/3 dia 3)")
            p["parcial_id"] = o["id"]
            p["qty"] -= q1
            p["stop"] = max(p["stop"], p["fill"])
            p["be"] = True
            p["stop_id"] = poner_stop(api, sym, p["qty"], p["stop"], hoy, "be")


if __name__ == "__main__":
    main()
