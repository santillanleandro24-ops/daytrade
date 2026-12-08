"""Segmentos del patron B (compra al volver al precio del IPO). Solo analisis."""
import statistics as st
from analyze import load
from analyze2 import long_out

data = load()
T = []
for s, x in data.items():
    b = x["b"]
    if b[0]["c"] <= x["px"]:
        continue
    for k in range(1, min(30, len(b))):
        if b[k]["l"] <= x["px"]:
            T.append({"sym": s, "d0": x["d0"], "e": min(x["px"], b[k]["o"]), "b": b, "k": k, "px": x["px"],
                      "pop": (b[0]["c"] / x["px"] - 1) * 100, "dv1": b[0]["c"] * b[0]["v"] / 1e6})
            break

def g(name, f, T_=10, S_=15):
    for lab, lo, hi in (("2024-25", "2024", "2026"), ("2026", "2026", "2027")):
        sub = [t for t in T if f(t) and lo <= t["d0"] < hi]
        if sub:
            r = [long_out(t, T_, S_) for t in sub]
            print(f"  {name:<30} {lab:<8} n={len(sub):>3} gan {sum(x > 0 for x in r) / len(r) * 100:>3.0f}% prom {st.mean(r):+5.1f}%")

print("Target 10% / stop 15%, max 10 dias")
g("todos", lambda t: True)
g("IPO >= $8", lambda t: t["px"] >= 8)
g("IPO < $8", lambda t: t["px"] < 8)
g("vuelve en dias 2-5", lambda t: t["k"] <= 4)
g("vuelve en dias 6-30", lambda t: t["k"] > 4)
g("dia 1 cerro +0-20% sobre IPO", lambda t: t["pop"] < 20)
g("dia 1 cerro +20% o mas", lambda t: t["pop"] >= 20)
g("$vol dia 1 > $50M", lambda t: t["dv1"] > 50)
g("$vol dia 1 <= $50M", lambda t: t["dv1"] <= 50)
g("IPO>=$8 y $vol>50M", lambda t: t["px"] >= 8 and t["dv1"] > 50)
print("\nIPO >= $8 y $vol dia 1 > $50M, otras combinaciones:")
for T_, S_ in ((5, 10), (10, 10), (10, 15), (15, 15), (10, 20), (20, 20)):
    print(f" target {T_}% / stop {S_}%:")
    g("", lambda t: t["px"] >= 8 and t["dv1"] > 50, T_, S_)
print("\nTrades 2026 (IPO>=$8, $vol>50M, 10%/15%):")
for t in sorted(T, key=lambda t: t["d0"]):
    if t["d0"] >= "2026" and t["px"] >= 8 and t["dv1"] > 50:
        print(f"  {t['sym']:<5} IPO {t['d0']} a ${t['px']:.2f} | dia1 {t['pop']:+.0f}% | compra dia {t['k'] + 1} @ {t['e']:.2f} | {long_out(t, 10, 15):+.1f}%")
