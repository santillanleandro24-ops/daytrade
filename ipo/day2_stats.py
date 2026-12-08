"""Que pasa el dia 2 de un IPO y short por suba desde la apertura del dia 1 (solo analisis, velas diarias)."""
import statistics as st
from analyze import load

data = load()
for lab, lo, hi in (("2024-25", "2024", "2026"), ("2026", "2026", "2027")):
    X = [x for x in data.values() if lo <= x["d0"] < hi]
    b1 = lambda x: x["b"][0]
    b2 = lambda x: x["b"][1]
    n = len(X)
    print(f"\n=== IPOs {lab}: {n}")
    print(f"  dia 2 CIERRA debajo del cierre dia 1:   {sum(b2(x)['c'] < b1(x)['c'] for x in X) / n * 100:.0f}%")
    print(f"  dia 2 ABRE debajo del cierre dia 1:     {sum(b2(x)['o'] < b1(x)['c'] for x in X) / n * 100:.0f}%")
    print(f"  dia 2 toca (minimo) < cierre dia 1:     {sum(b2(x)['l'] < b1(x)['c'] for x in X) / n * 100:.0f}%")
    print(f"  dia 1 cierra debajo de su apertura:     {sum(b1(x)['c'] < b1(x)['o'] for x in X) / n * 100:.0f}%")
    print(f"  mediana dia 2 vs cierre dia 1:          {st.median(b2(x)['c'] / b1(x)['c'] - 1 for x in X) * 100:+.1f}%")
    print("  Short cuando el dia 1 sube X% desde su apertura (entrada = apertura*(1+X)):")
    print("    X     n  |  cierre d1: gan%  prom  |  cierre d2: gan%  prom  | suba extra despues de entrar (mediana / p90)")
    for X_ in (5, 10, 20, 30, 50, 75, 100):
        T = [x for x in X if b1(x)["h"] >= b1(x)["o"] * (1 + X_ / 100)]
        if len(T) < 3:
            continue
        e = lambda x: b1(x)["o"] * (1 + X_ / 100)
        r1 = [(e(x) - b1(x)["c"]) / e(x) * 100 for x in T]
        r2 = [(e(x) - b2(x)["c"]) / e(x) * 100 for x in T]
        mae = sorted((b1(x)["h"] / e(x) - 1) * 100 for x in T)
        print(f"   {X_:>3}% {len(T):>4}  |   {sum(r > 0 for r in r1) / len(T) * 100:>4.0f}% {st.mean(r1):+6.1f}%  |"
              f"   {sum(r > 0 for r in r2) / len(T) * 100:>4.0f}% {st.mean(r2):+6.1f}%  |  {st.median(mae):5.0f}% / {mae[int(len(mae) * 0.9)]:4.0f}%")
