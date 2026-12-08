"""Niveles y probabilidades para un trade manual de Lean (27/11). Solo lectura, no envia ordenes.

Para una compra (ticker, entrada, acciones, stop) muestra, para cada objetivo en $ (default 250 y 400):
  precio objetivo, % de suba necesario, distancia en ATR(5m), probabilidad de tocar el objetivo ANTES que el stop
  (recorrido al azar: dist_stop / (dist_stop + dist_objetivo), medido desde el precio actual) y $ esperado.
Marca resistencias del dia que quedan antes del objetivo (HOD, maximo premarket) y si el precio esta sobre el VWAP.
La probabilidad es una base: se ajusta mirando la estructura (minimos crecientes, VWAP, volumen, QQQ).

Uso: python -u prob_manual.py XP 17.19 2500 --stop 17.03 [--objetivos 250,400,600] [--perdida 400]
     (--perdida N calcula el stop como entrada - N/acciones si no se pasa --stop)
"""
import argparse
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import requests

from alpaca_common import DATA_URL, headers, load_env

ET = ZoneInfo("America/New_York")


def barras(sym, tf, desde):
    p = {"timeframe": tf, "start": desde.isoformat(), "feed": "iex", "limit": 10000}
    r = requests.get(f"{DATA_URL}/v2/stocks/{sym}/bars", headers=headers(), params=p, timeout=15)
    r.raise_for_status()
    return r.json().get("bars") or []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker")
    ap.add_argument("entrada", type=float)
    ap.add_argument("acciones", type=int)
    ap.add_argument("--stop", type=float)
    ap.add_argument("--perdida", type=float, help="perdida maxima en $ (define el stop)")
    ap.add_argument("--objetivos", default="250,400")
    ap.add_argument("--precio", type=float, help="calcular desde este precio en vez del ultimo (ej. la entrada)")
    a = ap.parse_args()
    load_env()
    sym, e, q = a.ticker.upper(), a.entrada, a.acciones
    stop = a.stop if a.stop is not None else (round(e - a.perdida / q, 2) if a.perdida else None)
    if stop is None or stop >= e:
        raise SystemExit("Falta --stop o --perdida (y el stop tiene que estar debajo de la entrada)")

    hoy = datetime.now(ET).date()
    b1 = barras(sym, "1Min", datetime.combine(hoy, time(4, 0), ET))
    rth = [b for b in b1 if b["t"] >= datetime.combine(hoy, time(9, 30), ET).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")]
    pre = [b for b in b1 if b not in rth]
    if not rth:
        raise SystemExit("Sin velas de la sesion todavia")
    px = a.precio if a.precio is not None else rth[-1]["c"]
    pv = v = 0.0
    for b in rth:
        pv += b["vw"] * b["v"]; v += b["v"]
    vwap = pv / v
    b5 = barras(sym, "5Min", datetime.combine(hoy, time(9, 30), ET))
    trs = [max(x["h"], y["c"]) - min(x["l"], y["c"]) for x, y in zip(b5[1:], b5)][-14:]
    atr = sum(trs) / len(trs) if trs else (rth[-1]["h"] - rth[-1]["l"]) or 0.01
    hod = max(b["h"] for b in rth)
    pmh = max((b["h"] for b in pre), default=None)

    perdida = (e - stop) * q
    print(f"{sym}: entrada {e:.2f} x {q} acc | ahora {px:.2f} ({(px - e) * q:+,.0f}) | stop {stop:.2f} = -${perdida:,.0f}"
          f" | VWAP {vwap:.2f} ({'arriba' if px > vwap else 'DEBAJO'}) | ATR 5m {atr:.3f} | HOD {hod:.2f}"
          + (f" | max PM {pmh:.2f}" if pmh else ""))
    d_stop = px - stop
    if d_stop <= 0:
        raise SystemExit(f"El precio ({px:.2f}) ya esta en o debajo del stop {stop:.2f}")
    print(f"{'Objetivo':>9} {'Precio':>8} {'Suba':>7} {'ATR':>5} {'Prob':>5} {'Si +10 pts':>11}  Antes del objetivo")
    for usd in (float(x) for x in a.objetivos.split(",")):
        tgt = round(e + usd / q, 2)
        d_t = tgt - px
        if d_t <= 0:
            print(f"  +${usd:<6,.0f} {tgt:>8.2f}   ya esta arriba del objetivo")
            continue
        p = d_stop / (d_stop + d_t) if d_stop > 0 else 0.0
        p10 = min(p + 0.10, 0.99)
        ev = p10 * usd - (1 - p10) * perdida  # al azar el $ esperado es 0; esto es si la lectura suma 10 puntos
        res = [n for n, lvl in (("HOD", hod), ("max PM", pmh)) if lvl and px < lvl < tgt]
        print(f"  +${usd:<6,.0f} {tgt:>8.2f} {(tgt / e - 1) * 100:>+6.2f}% {d_t / atr:>5.1f} {p * 100:>4.0f}% {ev:>+10,.0f}  "
              + (", ".join(f"{n} {lvl:.2f}" for n, lvl in (("HOD", hod), ("max PM", pmh)) if n in res) or "-"))
    print("Prob = recorrido al azar desde el precio actual = punto de equilibrio (con esa prob el $ esperado es 0).\n"
          "La ventaja esta en que la prob real sea mayor: estructura (minimos crecientes, VWAP, volumen, QQQ), catalizador.\n"
          "'Si +10 pts' = $ esperado por trade si la prob real es 10 puntos mas alta que la base.")


if __name__ == "__main__":
    main()
