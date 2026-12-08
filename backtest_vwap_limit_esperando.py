"""Backtest idea VWAP: limit 'esperando' en la entrada aunque al clic el precio ya se fue >0.3%.

Senales: las 18 VWAP del journal paper (incluye QBTS e INTC que no llenaron).
Escenarios (clic = hora de envio en paper + D minutos):
  PAPER : sin demora, regla actual (calibracion del simulador vs resultado real del journal)
  ACTUAL: al clic, si ultimo > entrada*1.003 -> no se envia; si no, limit en entrada hasta 11:30
  IDEA  : al clic se envia la limit en la entrada siempre (vence a los X min o 11:30)
Salidas simuladas: stop, target (bracket), lock 50% del pico desde +1R (incluye breakeven),
tiempo 90 min (nunca +1R -> sale cuando cierre >= entrada), flatten 14:45. Barras SIP 1m.
Conservador: si en la misma vela se toca stop y target, gana el stop; la vela del fill puede stopear.
"""
import csv
import sys
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

import requests

D = r"C:\Users\lean2\projects\openclaw\daytrading"
sys.path.insert(0, D)
from alpaca_common import DATA_URL, headers, load_env  # noqa: E402

CT = ZoneInfo("America/Chicago")
load_env()
CHASE = 0.003


def bars(sym, fecha):
    d = datetime.fromisoformat(fecha).replace(tzinfo=CT)
    s, e = d.replace(hour=8, minute=30), min(d.replace(hour=15), datetime.now(CT) - timedelta(minutes=16))
    r = requests.get(f"{DATA_URL}/v2/stocks/bars", headers=headers(), timeout=20,
                     params={"symbols": sym, "timeframe": "1Min", "feed": "sip", "limit": 10000,
                             "start": s.isoformat(), "end": e.isoformat()}).json()
    out = []
    for b in r["bars"].get(sym, []):
        b["t"] = datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(CT)
        out.append(b)
    return out


def exit_sim(bs, i_fill, entry, stop, target):
    """Devuelve (R, motivo). bs[i_fill] es la vela del fill."""
    risk = entry - stop
    st, peak = stop, entry
    t0 = bs[i_fill]["t"]
    reached1 = False
    for j in range(i_fill, len(bs)):
        b = bs[j]
        if b["t"].time() >= time(14, 45):
            return (b["o"] - entry) / risk, "flatten"
        if b["l"] <= st:
            px = min(st, b["o"]) if j > i_fill else st
            return (px - entry) / risk, "stop" if st < entry else ("BE" if st == entry else "lock")
        if j > i_fill and b["h"] >= target:
            return (target - entry) / risk, "target"
        peak = max(peak, b["h"])
        if peak - entry >= risk:
            reached1 = True
            st = max(st, entry + 0.5 * (peak - entry))
        if not reached1 and b["t"] - t0 >= timedelta(minutes=90) and b["c"] >= entry:
            return (b["c"] - entry) / risk, "tiempo90"
    return (bs[-1]["c"] - entry) / risk, "fin"


def run(bs, t_click, entry, stop, target, chase_check, vence_min):
    i = next((k for k, b in enumerate(bs) if b["t"] + timedelta(minutes=1) > t_click), None)
    if i is None:
        return None, "sin datos"
    last = bs[i - 1]["c"] if i > 0 else bs[i]["o"]  # ultimo precio al clic (cierre de la vela previa)
    # dentro de la vela del clic: si el precio actual es el cierre previo, la parte posterior de la vela cuenta
    if chase_check and last > entry * (1 + CHASE):
        return None, "no perseguir"
    fin = min(t_click + timedelta(minutes=vence_min), t_click.replace(hour=11, minute=30))
    for k in range(i, len(bs)):
        if bs[k]["t"] >= fin:
            break
        if bs[k]["l"] <= entry - 0.005:  # exige que el precio pase la limit (fill conservador)
            if bs[k]["l"] <= stop:  # la vela que llena ya rompe el stop
                return -1.0, f"fill+stop {bs[k]['t']:%H:%M}"
            r, why = exit_sim(bs, k, entry, stop, target)
            return r, f"fill {bs[k]['t']:%H:%M} {why}"
    return None, "sin fill"


rows = [r for r in csv.DictReader(open(D + r"\journal.csv", encoding="utf-8-sig")) if r["Setup"] == "VWAP"]
DELAYS = [1, 2, 3]
VENCE = [10, 30, 999]
tot = {}
print(f"{'fecha':10} {'tick':5} {'real':>6} | " + " | ".join(
    ["PAPER"] + [f"ACT d{d}" for d in DELAYS] + [f"IDEA d{d} v30" for d in DELAYS] + ["IDEA d3 v999"]))
detail = []
for r in rows:
    f, sym = r["Fecha"], r["Ticker"]
    entry, stop, target = float(r["Entrada plan"]), float(r["Stop"]), float(r["Target"])
    hh = r["Hora orden"].split()[0]
    t_send = datetime.fromisoformat(f"{f}T{hh}").replace(tzinfo=CT)
    bs = bars(sym, f)
    res = {"PAPER": run(bs, t_send, entry, stop, target, True, 999)}
    for d in DELAYS:
        res[f"ACT d{d}"] = run(bs, t_send + timedelta(minutes=d), entry, stop, target, True, 999)
    for d in DELAYS:
        for v in VENCE:
            res[f"IDEA d{d} v{v}"] = run(bs, t_send + timedelta(minutes=d), entry, stop, target, False, v)
    for k, (rv, why) in res.items():
        tot.setdefault(k, []).append(rv)
    real = r["Resultado R"] or "-"
    cols = ["PAPER"] + [f"ACT d{d}" for d in DELAYS] + [f"IDEA d{d} v30" for d in DELAYS] + ["IDEA d3 v999"]
    print(f"{f:10} {sym:5} {real:>6} | " + " | ".join(
        f"{res[c][0]:+.2f}" if res[c][0] is not None else f"{'--':>5}" for c in cols))
    detail.append((f, sym, {k: v[1] for k, v in res.items()}))

print("\nResumen (R total, trades, ganadores):")
for k, v in tot.items():
    t = [x for x in v if x is not None]
    print(f"  {k:14} total {sum(t):+6.2f}R  trades {len(t):2}  ganadores {sum(x > 0 for x in t):2}  "
          f"prom {sum(t) / len(t) if t else 0:+.2f}")
print("\nDetalle d2:")
for f, sym, dd in detail:
    print(f"  {f} {sym:5} ACT: {dd['ACT d2']:28} IDEA v30: {dd['IDEA d2 v30']:28} IDEA v999: {dd['IDEA d2 v999']}")
