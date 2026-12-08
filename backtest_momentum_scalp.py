"""Backtest de la idea de Lean (24/11): scalp de MOMENTUM.
"Un stock que se esta moviendo mucho; si ves que esta subiendo (velas verdes subiendo), entrar con posicion grande,
sacar 1-2% en 2-10 minutos y salir. Objetivo $400-500."

Universo: cache band_1m (top 12 gappers por dia 2024-2026, $5-$200, vol prom > 1M) = acciones "en juego".
Senal (vela 1m cerrada, 08:31-09:30 CT): las ultimas N velas verdes, cada cierre > cierre anterior,
  precio sobre el VWAP, volumen de la ultima vela >= promedio de las 5 anteriores, y la accion sube >= 2% desde la apertura.
Entrada: apertura de la vela siguiente (sin mirar el futuro). Una entrada por accion por dia, varias acciones por dia.
Salida: target +T% (limit), stop -S% (o sin stop), o tiempo M minutos (venta a mercado al cierre de la vela).
Costo: 0.10% ida y vuelta (comision 0 + spread/deslizamiento). Tamano $40,000 -> +1% = $400.
"""
import glob
import pickle
import statistics as st
from datetime import time
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
CACHE = r"C:\Users\lean2\AppData\Local\Temp\claude\78a14d866baa20d9\9c70fb55-bc09-4b83-ae5a-17cda56c9a1c\scratchpad\band_1m"
NOTIONAL = 40_000


def load():
    out = []
    for f in sorted(glob.glob(CACHE + r"\*.pkl")):
        d = f.split("\\")[-1][:10]
        for s, bs in pickle.load(open(f, "rb")).items():
            if s != "SPY" and len(bs) > 60:
                out.append((d, s, bs))
    return out


def signals(bs, n):
    """indice de la primera vela de senal del dia (o None)."""
    pv = vol = 0.0
    o0 = bs[0]["o"]
    for i, b in enumerate(bs[:-1]):
        pv += b["vw"] * b["v"]; vol += b["v"]
        tct = b["t"].astimezone(CT).time()
        if tct > time(9, 30):
            return None
        if tct < time(8, 31) or i < max(n, 5):
            continue
        vw = pv / vol if vol else b["c"]
        last = bs[i - n + 1:i + 1]
        if not all(x["c"] > x["o"] for x in last):
            continue
        if not all(bs[j]["c"] > bs[j - 1]["c"] for j in range(i - n + 1, i + 1)):
            continue
        if b["c"] < vw or (b["c"] / o0 - 1) * 100 < 2:
            continue
        if b["v"] < st.mean(x["v"] for x in bs[i - 5:i]):
            continue
        return i
    return None


def trade(bs, i, tgt_pct, stop_pct, max_min, cost):
    e = bs[i + 1]["o"]
    tgt, stop = e * (1 + tgt_pct / 100), (e * (1 - stop_pct / 100) if stop_pct else None)
    t0 = bs[i + 1]["t"]
    for b in bs[i + 1:]:
        if stop and b["l"] <= stop:
            xp = min(stop, b["o"]); break
        if b["h"] >= tgt:
            xp = max(tgt, b["o"]) if b is not bs[i + 1] else tgt; break
        if (b["t"] - t0).total_seconds() >= (max_min - 1) * 60:
            xp = b["c"]; break
    else:
        xp = bs[-1]["c"]
    return (xp - e) / e * 100 - cost


def line(name, T):
    cells, ok = [], True
    for y in ("2024", "2025", "2026"):
        sub = [r for d, r in T if d[:4] == y]
        if len(sub) < 8:
            ok = False
        if not sub:
            cells.append("n=0".ljust(36)); continue
        m = st.mean(sub) * NOTIONAL / 100
        ok &= m > 0
        cells.append(f"n={len(sub):>4} {sum(r > 0 for r in sub) / len(sub) * 100:>3.0f}% ${m:+5.0f}/tr ${m * len(sub):+9,.0f}")
    print(f"  {'PASA ' if ok else '     '}{name:<30} | " + " | ".join(cells), flush=True)


if __name__ == "__main__":
    data = load()
    print(f"{len(data):,} accion-dias. Celdas por ano: n, % ganadores, $ prom por trade, $ total ($40k, costo 0.1%). "
          "PASA = + los 3 anos, n>=8\n")
    for n in (2, 3):
        sig = [(d, bs, signals(bs, n)) for d, s, bs in data]
        sig = [(d, bs, i) for d, bs, i in sig if i is not None]
        print(f"{n} velas verdes seguidas subiendo ({len(sig)} senales)")
        for tgt in (1.0, 2.0):
            for stop in (0.5, 1.0, None):
                for mm in (5, 10):
                    T = [(d, trade(bs, i, tgt, stop, mm, 0.10)) for d, bs, i in sig]
                    line(f"target {tgt}% stop {stop or 'no'}{'%' if stop else ''} {mm}min", T)
        print()
    # sensibilidad al costo con la mejor celda tipica
    print("Costo 0% (sin spread ni deslizamiento, irreal) para ver si hay algo debajo del costo:")
    sig = [(d, bs, signals(bs, 2)) for d, s, bs in data]
    sig = [(d, bs, i) for d, bs, i in sig if i is not None]
    for tgt, stop, mm in ((1.0, 1.0, 10), (1.0, 0.5, 5), (2.0, 1.0, 10)):
        line(f"COSTO 0: t{tgt}% s{stop}% {mm}min", [(d, trade(bs, i, tgt, stop, mm, 0.0)) for d, bs, i in sig])
