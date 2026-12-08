"""Que tienen en comun los perdedores del short "gap y caida" (solo analisis).
Usa TODOS los regimenes para tener mas muestra (707 trades), mide variables al momento de la entrada y compara
por quintiles. Para no enganarnos con casualidades: se descubre en 2024-2025 y se verifica en 2026 por separado.
Uso: python -u perdedores.py
"""
import statistics as st
import sys
from datetime import date

sys.argv = [sys.argv[0], "--todos-regimenes"]
import backtest as B  # noqa: E402


def mins(t):
    return int(t[:2]) * 60 + int(t[3:]) - 570


def features(sg, bars, qbars, prev_c, prev2_c, qprev_c):
    i, lost = sg["i"], sg["lost"]
    rb = bars[i]
    atr = st.mean(x["h"] - x["l"] for x in bars[max(0, i - 11):i + 1])
    low_between = min(b["l"] for b in bars[lost:i + 1])
    avgv = st.mean(b["v"] for b in bars[:i]) if i else rb["v"]
    qb = next((b for b in qbars if b["t"] == rb["t"]), qbars[-1])
    q_ret = (qb["c"] / qbars[0]["o"] - 1) * 100
    s_ret = (rb["c"] / bars[0]["o"] - 1) * 100
    return {
        "Gap %": sg["gap"],
        "Minutos desde apertura": mins(sg["t"]),
        "Profundidad bajo VWAP (ATR)": (rb["vw"] - low_between) / atr,
        "Stop en ATR": sg["risk"] / atr,
        "Volumen retest / promedio": rb["v"] / avgv if avgv else 1,
        "Gap ya cubierto (%)": (bars[0]["o"] - rb["c"]) / (bars[0]["o"] - prev_c) * 100,
        "QQQ desde apertura %": q_ret,
        "QQQ vs su VWAP (%)": (qb["c"] / qb["vw"] - 1) * 100,
        "Fuerza rel. vs QQQ %": s_ret - q_ret,
        "Accion ayer %": (prev_c / prev2_c - 1) * 100,
        "Dia (0=lun)": date.fromisoformat(sg["d"]).weekday(),
    }


def main():
    reg = B.regimes()
    syms = sorted(p.name[:-7] for p in B.DATA.glob("*_5m.csv"))
    data = {s: B.load(s) for s in syms}
    qqq = data["QQQ"]
    qd = list(qqq)
    T = []
    for n in range(2, len(qd)):
        d, pd, ppd = qd[n], qd[n - 1], qd[n - 2]
        if d not in reg:
            continue
        qb = B.with_vwap(qqq[d])
        if not B.qqq_ok(qb, qqq[pd][-1]["c"]):
            continue
        sigs = []
        for s in syms:
            if s == "SPY" or any(x not in data[s] for x in (d, pd, ppd)):
                continue
            bars = B.with_vwap(data[s][d])
            sg = B.signal(s, d, bars, data[s][pd][-1]["c"])
            if sg:
                sg["r"], sg["salida"], _ = B.simulate(sg, bars)
                sg["reg"] = reg[d]
                sg["f"] = features(sg, bars, qb, data[s][pd][-1]["c"], data[s][ppd][-1]["c"], qqq[pd][-1]["c"])
                sigs.append(sg)
        T += sorted(sigs, key=lambda x: x["t"])[:4]
    import csv
    with (B.HERE / "trades_features.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["d", "t", "sym", "reg", "r", "salida", "risk", "e"] + list(T[0]["f"]))
        for t in T:
            w.writerow([t["d"], t["t"], t["sym"], t["reg"], t["r"], t["salida"], t["risk"], t["e"]] + list(t["f"].values()))
    A = [t for t in T if t["d"] < "2026"]
    V = [t for t in T if t["d"] >= "2026"]
    stop = [t for t in T if t["salida"] == "stop"]
    print(f"Trades: {len(T)} (descubrir 2024-25: {len(A)} | verificar 2026: {len(V)}) | perdedores a stop: {len(stop)}")
    print(f"Promedio general: {st.mean(t['r'] for t in A):+.2f}R (24-25) | {st.mean(t['r'] for t in V):+.2f}R (2026)\n")

    def g(TT):
        return f"{len(TT):>4} {sum(t['r'] > 0 for t in TT) / len(TT) * 100:>4.0f}% {st.mean(t['r'] for t in TT):>+6.2f}R" if TT else "   -"
    for name in T[0]["f"]:
        cuts = sorted(t["f"][name] for t in A)
        qs = [cuts[int(len(cuts) * p)] for p in (0.2, 0.4, 0.6, 0.8)]

        def bucket(x):
            return sum(x > q for q in qs)
        print(f"== {name}   (quintil: rango | 2024-25: n gan% R | 2026: n gan% R)")
        for b in range(5):
            lo = "min" if b == 0 else f"{qs[b - 1]:.2f}"
            hi = "max" if b == 4 else f"{qs[b]:.2f}"
            print(f"  Q{b + 1} {lo:>7} a {hi:<7} | {g([t for t in A if bucket(t['f'][name]) == b])} | "
                  f"{g([t for t in V if bucket(t['f'][name]) == b])}")
    print("== Regimen")
    for rg in B.R.NAMES:
        print(f"  {rg:<9} | {g([t for t in A if t['reg'] == rg])} | {g([t for t in V if t['reg'] == rg])}")


if __name__ == "__main__":
    main()
