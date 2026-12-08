"""Backtest del estilo manual de Lean (NVDA 23/11, ANF 24/11): scalp de rebote en los primeros 30 min.
Solo analisis. Universo: cache band_1m (top 12 gappers por dia 2024-2026, $5-$200).

Patron A (ANF): accion en tendencia (HOD hecho despues de la apertura), retrocede >= PB% desde el HOD
  sin perder el VWAP (minimo >= VWAP - 0.2%), vela verde que cierra sobre el maximo anterior -> compra.
Patron B (NVDA): cae >= PB% desde el HOD y queda DEBAJO del VWAP, vela verde que supera el maximo anterior -> compra.
Entrada: apertura de la vela siguiente, entre 08:35 y 09:00 CT. Una por accion por dia.
Salida: limit en el HOD - 0.1% (lo que hizo Lean: vender en el rebote, antes del maximo), o
  stop (variantes: sin stop / minimo del pullback - 0.01), o tiempo (10 / 20 min).
Costo 0.1% ida y vuelta. Tamano tipo Lean: $40,000 nocional por trade.
"""
import glob
import pickle
import statistics as st
from datetime import time
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
CACHE = r"C:\Users\lean2\AppData\Local\Temp\claude\78a14d866baa20d9\9c70fb55-bc09-4b83-ae5a-17cda56c9a1c\scratchpad\band_1m"
COST, NOTIONAL = 0.10, 40_000


def days():
    for f in sorted(glob.glob(CACHE + r"\*.pkl")):
        d = f.split("\\")[-1][:10]
        for s, bs in pickle.load(open(f, "rb")).items():
            if s != "SPY" and len(bs) > 60:
                yield d, s, bs


def sim(bs, i, tgt, stop, max_min):
    e = bs[i + 1]["o"]
    if tgt <= e * 1.002:
        return None
    t0 = bs[i + 1]["t"]
    for b in bs[i + 1:]:
        if stop and b["l"] <= stop:
            return min(stop, b["o"]), e, "stop"
        if b["h"] >= tgt:
            return tgt, e, "target"
        if (b["t"] - t0).total_seconds() >= max_min * 60:
            return b["c"], e, "tiempo"
    return bs[-1]["c"], e, "tiempo"


def run(pattern, pb, use_stop, max_min):
    out = []
    for d, s, bs in days():
        pv = vol = 0.0
        hod, ih, low_since = 0, 0, 1e9
        for i, b in enumerate(bs[:-1]):
            pv += b["vw"] * b["v"]; vol += b["v"]
            vw = pv / vol if vol else b["c"]
            tct = b["t"].astimezone(CT).time()
            if b["h"] > hod:
                hod, ih, low_since = b["h"], i, b["l"]
                continue
            low_since = min(low_since, b["l"])
            if tct < time(8, 34) or tct > time(9, 0):
                continue
            if ih == 0 and pattern == "A":
                continue                                   # A: el HOD tiene que ser posterior a la primera vela
            drop = (hod - low_since) / hod * 100
            if drop < pb:
                continue
            if pattern == "A" and low_since < vw * 0.998:
                continue
            if pattern == "B" and b["c"] >= vw:
                continue
            if not (b["c"] > b["o"] and b["c"] > bs[i - 1]["h"]):
                continue
            stop = low_since - 0.01 if use_stop else None
            r = sim(bs, i, hod * 0.999, stop, max_min)
            if r:
                xp, e, why = r
                ret = (xp - e) / e * 100 - COST
                out.append({"d": d, "s": s, "ret": ret, "usd": NOTIONAL * ret / 100, "why": why,
                            "mae": min(x["l"] for x in bs[i + 1:i + 1 + max_min]) / e * 100 - 100})
            break
    return out


def line(name, T):
    cells, ok = [], True
    for y in ("2024", "2025", "2026"):
        sub = [t for t in T if t["d"][:4] == y]
        if len(sub) < 8:
            ok = False
        if not sub:
            cells.append("n=0".ljust(34)); continue
        m = st.mean(t["usd"] for t in sub)
        ok &= m > 0
        cells.append(f"n={len(sub):>4} {sum(t['ret'] > 0 for t in sub) / len(sub) * 100:>3.0f}% ${m:+5.0f}/tr ${sum(t['usd'] for t in sub):+8,.0f}")
    print(f"  {'PASA ' if ok else '     '}{name:<34} | " + " | ".join(cells))


if __name__ == "__main__":
    print("Celdas por ano: n, % ganadores, $ promedio por trade, $ total ($40k nocional, costo 0.1%). PASA = + los 3 anos, n>=8\n")
    for pat, lbl in (("A", "A (tipo ANF: pullback sobre VWAP)"), ("B", "B (tipo NVDA: caida debajo del VWAP)")):
        print(lbl)
        for pb in (1.5, 2.5):
            for use_stop in (False, True):
                for mm in (10, 20):
                    line(f"caida>={pb}% {'stop' if use_stop else 'sin stop'} {mm}min", run(pat, pb, use_stop, mm))
        print()
