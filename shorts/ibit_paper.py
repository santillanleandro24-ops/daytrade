"""Short IBIT en PAPER, cuenta Reddit PA34IWQOLVVB (pedido de Lean 07/12/2026).

Regla fija (de shorts/bt_ibit.py, variante elegida 07/12 y NO se cambia sin backtest):
  Senal al cierre: IBIT cierra debajo de su SMA20 y RSI2 (Wilder) > 75  -> short en la apertura siguiente.
  Stop: entrada + 2 x ATR14 del dia de la senal (orden stop GTC de recompra).
  Salida: el primer cierre con RSI2 < 50, o 10 sesiones despues del dia de entrada -> recompra en la apertura siguiente.
  Tamano: $10.000 nocional (acciones = 10.000 / cierre de la senal).

Uso (correr cada manana de mercado, idealmente 07:00-08:25 CT, junto al arranque de Jarvis):
  python -u shorts/ibit_paper.py            -> solo muestra lo que haria (no manda ordenes)
  python -u shorts/ibit_paper.py --enviar   -> manda las ordenes (en background: si opera espera los fills ~08:33 CT)

Seguridad:
  - Solo keys APCA_REDDIT_* (reddit/common.py), URL paper y account_number == PA34IWQOLVVB.
  - Solo crea/cancela ordenes con client_order_id que empieza con "ibit-" y solo del simbolo IBIT.
  - Si hay una posicion IBIT que no figura en el estado del bot (manual de Lean u otro bot), no hace nada.
  - Nunca toca Jarvis, la cuenta real, ni ordenes "ross-".
Estado: shorts/estado_ibit.json. Journal: shorts/journal_ibit.csv (con la sombra = resultado del modelo del backtest).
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

SYM, PREF, NOC = "IBIT", "ibit-", 10_000
RSI_IN, RSI_OUT, MAX_SES, STOP_ATR = 75, 50, 10, 2.0
CT, ET = ZoneInfo("America/Chicago"), ZoneInfo("America/New_York")
ESTADO = HERE / "estado_ibit.json"
JOURNAL = HERE / "journal_ibit.csv"
COLS = ["Fecha senal", "Cierre senal", "RSI2 senal", "SMA20 senal", "ATR14", "Fecha entrada", "Acciones",
        "Fill entrada", "Apertura entrada", "Stop", "Fecha senal salida", "Fecha salida", "Fill salida",
        "Motivo salida", "Sesiones", "%", "$", "Sombra %", "Sombra $", "Diff $"]


def log(msg):
    print(f"[{datetime.now(CT):%H:%M:%S} CT] {msg}", flush=True)


class Api:
    def __init__(self):
        self.base = RC.load_env()
        if "paper-api" not in self.base:
            sys.exit("ERROR: no es paper")
        self.acct = RC.verify_account(self.base)

    def __call__(self, method, path, **kw):
        r = requests.request(method, f"{self.base}{path}", headers=RC.headers(), timeout=15, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code} {r.text[:200]}")
        return r.json() if r.text else {}

    def bars(self, desde):
        out, tok = [], None
        while True:
            p = {"timeframe": "1Day", "start": f"{desde}T00:00:00Z", "limit": 1000, "adjustment": "all", "feed": "sip"}
            if tok:
                p["page_token"] = tok
            r = requests.get(f"{RC.DATA_URL}/v2/stocks/{SYM}/bars", headers=RC.headers(), params=p, timeout=15)
            r.raise_for_status()
            j = r.json()
            out += j.get("bars") or []
            tok = j.get("next_page_token")
            if not tok:
                return out


def indicadores(bars):
    c = [b["c"] for b in bars]
    au = ad = 0.0
    rsi = [50.0]
    for k in range(1, len(c)):
        d = c[k] - c[k - 1]
        au = (au * 1 + max(d, 0)) / 2
        ad = (ad * 1 + max(-d, 0)) / 2
        rsi.append(100 - 100 / (1 + au / (ad if ad else 1e-9)))
    tr = [bars[0]["h"] - bars[0]["l"]] + [max(b["h"] - b["l"], abs(b["h"] - p["c"]), abs(b["l"] - p["c"]))
                                          for p, b in zip(bars, bars[1:])]
    sma20 = sum(c[-20:]) / 20
    atr14 = sum(tr[-14:]) / 14
    return rsi, sma20, atr14


def cargar():
    return json.loads(ESTADO.read_text()) if ESTADO.exists() else None


def guardar(st):
    if st is None:
        ESTADO.unlink(missing_ok=True)
    else:
        # 09/12/2026: escritura atomica (un cuelgue a mitad de escritura no deja el estado roto; paso con Qull el 08/12)
        tmp = ESTADO.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            f.write(json.dumps(st, indent=1))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ESTADO)


def anotar(fila):
    nuevo = not JOURNAL.exists()
    with JOURNAL.open("a", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        if nuevo:
            w.writeheader()
        w.writerow({k: fila.get(k, "") for k in COLS})


def esperar_fill(api, oid, hasta):
    while datetime.now(CT) < hasta:
        o = api("GET", f"/v2/orders/{oid}")
        if o["status"] == "filled":
            return o
        if o["status"] in ("canceled", "rejected", "expired"):
            log(f"orden {o['client_order_id']} {o['status']}")
            return o
        time.sleep(5)
    return api("GET", f"/v2/orders/{oid}")


def mandar(api, enviar, side, qty, cid, ahora):
    """Antes de 08:28 CT: market OPG (subasta de apertura, igual que el backtest). Despues: market DAY."""
    tif = "opg" if ahora.time() < datetime.strptime("08:28", "%H:%M").time() else "day"
    body = {"symbol": SYM, "qty": str(qty), "side": side, "type": "market", "time_in_force": tif, "client_order_id": cid}
    log(f"{'ENVIO' if enviar else '[dry] enviaria'}: {side} {qty} {SYM} market {tif.upper()} id={cid}")
    if not enviar:
        return None
    return api("POST", "/v2/orders", json=body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--enviar", action="store_true", help="mandar ordenes (sin esto solo muestra)")
    a = ap.parse_args()
    api = Api()
    ahora = datetime.now(CT)
    hoy_et = datetime.now(ET).date()
    log(f"Cuenta {api.acct['account_number']} (paper Reddit) equity ${float(api.acct['equity']):,.2f}"
        f"  modo {'ENVIAR' if a.enviar else 'solo mostrar'}")
    clock = api("GET", "/v2/clock")
    cal = api("GET", "/v2/calendar", params={"start": hoy_et.isoformat(), "end": hoy_et.isoformat()})
    dia_mercado = bool(cal) and cal[0]["date"] == hoy_et.isoformat()

    bars = api.bars((hoy_et - timedelta(days=120)).isoformat())
    cerro_hoy = datetime.now(ET).time() >= datetime.strptime("16:15", "%H:%M").time()
    bars = [b for b in bars if b["t"][:10] < hoy_et.isoformat() or (b["t"][:10] == hoy_et.isoformat() and cerro_hoy)]
    rsi, sma20, atr14 = indicadores(bars)
    ult = bars[-1]
    f_ult, c_ult, r_ult = ult["t"][:10], ult["c"], rsi[-1]
    log(f"IBIT ultimo cierre {f_ult}: {c_ult:.2f}  SMA20 {sma20:.2f}  RSI2 {r_ult:.0f}  ATR14 {atr14:.2f}")

    st = cargar()
    try:
        pos = api("GET", f"/v2/positions/{SYM}")
        qty_pos = float(pos.get("qty", 0))
    except RuntimeError:
        qty_pos = 0.0
    ordenes = [o for o in api("GET", "/v2/orders", params={"status": "open", "symbols": SYM})
               if o["client_order_id"].startswith(PREF)]

    if qty_pos and (st is None or st.get("fase") != "abierta"):
        log(f"AVISO: hay posicion {SYM} {qty_pos:+.0f} que no es del bot ibit- (manual u otro). No hago nada.")
        return

    # ---- posicion abierta: stop ejecutado? / salida por RSI2 o tiempo ----
    if st and st.get("fase") == "abierta":
        if qty_pos == 0:
            so = api("GET", f"/v2/orders/{st['stop_id']}") if st.get("stop_id") else None
            if so and so["status"] == "filled":
                cerrar_journal(api, st, float(so["filled_avg_price"]), so["filled_at"][:10], "Stop", bars)
            else:
                log("AVISO: el estado dice abierta pero no hay posicion ni stop lleno. Revisar a mano; no hago nada.")
            return
        ses = sum(1 for b in bars if b["t"][:10] >= st["fecha_entrada"])
        motivo = "RSI2<50" if r_ult < RSI_OUT else ("Tiempo 10 sesiones" if ses > MAX_SES else None)
        log(f"Posicion abierta: {qty_pos:+.0f} {SYM} desde {st['fecha_entrada']} fill {st['fill']:.2f} stop "
            f"{st['stop']:.2f} | sesiones {ses} | {'SALIR: ' + motivo if motivo else 'sigue'}")
        if not motivo or not dia_mercado:
            return
        if ahora.time() >= datetime.strptime("15:00", "%H:%M").time():
            log("Despues del cierre: la salida se manda manana a la manana.")
            return
        for o in ordenes:
            if o["id"] == st.get("stop_id"):
                log(f"{'Cancelo' if a.enviar else '[dry] cancelaria'} stop {o['client_order_id']}")
                if a.enviar:
                    api("DELETE", f"/v2/orders/{o['id']}")
        if a.enviar:
            time.sleep(2)
        o = mandar(api, a.enviar, "buy", int(abs(qty_pos)), f"{PREF}out-{hoy_et:%Y%m%d}", ahora)
        if not o:
            return
        st["fecha_senal_salida"], st["motivo"] = f_ult, motivo
        guardar(st)
        o = esperar_fill(api, o["id"], max(ahora.replace(hour=8, minute=36, second=0), ahora + timedelta(minutes=3)))
        if o["status"] == "filled":
            cerrar_journal(api, st, float(o["filled_avg_price"]), hoy_et.isoformat(), motivo, bars)
        else:
            log(f"AVISO: recompra sin fill ({o['status']}). Revisar.")
        return

    # ---- sin posicion: senal nueva? ----
    if ordenes:
        log(f"Hay ordenes ibit- abiertas: {[o['client_order_id'] for o in ordenes]}. No hago nada.")
        return
    senal = c_ult < sma20 and r_ult > RSI_IN
    log(f"Senal de short: {'SI' if senal else 'no'} (cierre<SMA20 {c_ult < sma20}, RSI2>{RSI_IN} {r_ult > RSI_IN})")
    if not senal or not dia_mercado:
        if senal:
            log("Hoy no hay mercado.")
        return
    if f_ult >= hoy_et.isoformat():
        log("Senal con el cierre de hoy: se manda manana antes de la apertura.")
        return
    if ahora.time() > datetime.strptime("08:45", "%H:%M").time():
        log("Ya paso la apertura (>08:45 CT): senal perdida, no persigo.")
        return
    activo = api("GET", f"/v2/assets/{SYM}")
    log(f"IBIT shortable={activo.get('shortable')} easy_to_borrow={activo.get('easy_to_borrow')}")
    if not activo.get("shortable"):
        log("No se puede shortear hoy. Nada.")
        return
    qty = math.floor(NOC / c_ult)
    o = mandar(api, a.enviar, "sell", qty, f"{PREF}in-{hoy_et:%Y%m%d}", ahora)
    if not o:
        log(f"[dry] despues del fill: stop GTC buy en fill + {STOP_ATR} x {atr14:.2f}")
        return
    st = {"fase": "entrando", "fecha_senal": f_ult, "cierre_senal": c_ult, "rsi_senal": round(r_ult, 1),
          "sma20_senal": round(sma20, 2), "atr": round(atr14, 4), "entrada_id": o["id"]}
    guardar(st)
    o = esperar_fill(api, o["id"], max(ahora.replace(hour=8, minute=36, second=0), ahora + timedelta(minutes=3)))
    if o["status"] != "filled":
        log(f"AVISO: entrada sin fill ({o['status']}, lleno {o.get('filled_qty')}). Revisar; estado queda 'entrando'.")
        return
    fill, q = float(o["filled_avg_price"]), int(float(o["filled_qty"]))
    stop = round(fill + STOP_ATR * atr14, 2)
    so = api("POST", "/v2/orders", json={"symbol": SYM, "qty": str(q), "side": "buy", "type": "stop", "stop_price": str(stop),
                                         "time_in_force": "gtc", "client_order_id": f"{PREF}stop-{hoy_et:%Y%m%d}"})
    st.update({"fase": "abierta", "fecha_entrada": hoy_et.isoformat(), "fill": fill, "qty": q, "stop": stop,
               "stop_id": so["id"]})
    guardar(st)
    log(f"SHORT {q} {SYM} a {fill:.2f} | stop GTC {stop:.2f} (riesgo ${(stop - fill) * q:,.0f})")


def cerrar_journal(api, st, ex, f_sal, motivo, bars):
    """Escribe la fila y borra el estado. Sombra = modelo del backtest (aperturas reales del dia, mismo stop)."""
    q, fill = st["qty"], st["fill"]
    ap_ent = next((b["o"] for b in bars if b["t"][:10] == st["fecha_entrada"]), None)
    if ap_ent is None:  # entrada hoy y salida hoy por stop: pido la barra de hoy
        ap_ent = fill
    s_stop = ap_ent + STOP_ATR * st["atr"]
    sombra_ex = None
    for b in bars:
        if b["t"][:10] < st["fecha_entrada"]:
            continue
        if b["t"][:10] > st["fecha_entrada"] and b["o"] >= s_stop:
            sombra_ex = b["o"]; break
        if b["h"] >= s_stop:
            sombra_ex = s_stop; break
    if sombra_ex is None:
        sombra_ex = ex if motivo == "Stop" else next((b["o"] for b in bars if b["t"][:10] == f_sal), ex)
    pct = (fill - ex) / fill
    s_pct = (ap_ent - sombra_ex) / ap_ent
    usd, s_usd = (fill - ex) * q, s_pct * NOC
    ses = sum(1 for b in bars if st["fecha_entrada"] <= b["t"][:10] <= f_sal)
    anotar({"Fecha senal": st["fecha_senal"], "Cierre senal": st["cierre_senal"], "RSI2 senal": st["rsi_senal"],
            "SMA20 senal": st["sma20_senal"], "ATR14": st["atr"], "Fecha entrada": st["fecha_entrada"], "Acciones": q,
            "Fill entrada": fill, "Apertura entrada": ap_ent, "Stop": st["stop"],
            "Fecha senal salida": st.get("fecha_senal_salida", ""), "Fecha salida": f_sal, "Fill salida": ex,
            "Motivo salida": motivo, "Sesiones": ses, "%": f"{pct:+.2%}", "$": f"{usd:+.2f}",
            "Sombra %": f"{s_pct:+.2%}", "Sombra $": f"{s_usd:+.2f}", "Diff $": f"{usd - s_usd:+.2f}"})
    log(f"CERRADO {SYM}: recompra {ex:.2f} ({motivo}) | entrada {fill:.2f} | {pct:+.2%} ${usd:+,.0f} | "
        f"sombra {s_pct:+.2%} ${s_usd:+,.0f}")
    guardar(None)


if __name__ == "__main__":
    main()
