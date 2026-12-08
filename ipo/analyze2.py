"""IPOs, parte 2 (solo analisis): lado corto y compra de la caida. Mismo daily.csv que analyze.py.
A) Short en la apertura del dia 2: target T% abajo, stop S% arriba, max 10 dias (mismo dia: cuenta stop).
B) Compra cuando vuelve al precio del IPO (dias 2-30, despues de haber cerrado el dia 1 arriba del IPO).
C) Donde esta el precio a los 5/20/60 dias, contra el precio del IPO y el cierre del dia 1.
Uso: python -u analyze2.py
"""
import statistics as st

from analyze import load

TARGETS = [5, 10, 15, 20, 30]
STOPS = [10, 15, 20, 30]


def run(E, f, label):
    print(f"\n== {label}: {len(E)} trades | % ganadores / promedio % por trade")
    print("stop\\target" + "".join(f"{T:>13}%" for T in TARGETS))
    for S in STOPS:
        cells = []
        for T in TARGETS:
            r = [f(t, T, S) for t in E]
            cells.append(f"{sum(x > 0 for x in r) / len(r) * 100:>5.0f}% {st.mean(r):>+6.1f}%")
        print(f"{S:>5}%     " + "".join(f"{c:>14}" for c in cells))


def short_out(t, T, S):
    b, e = t["b"], t["e"]
    tgt, stp = e * (1 - T / 100), e * (1 + S / 100)
    for j in range(1, min(11, len(b))):
        if b[j]["h"] >= stp:
            return -S
        if b[j]["l"] <= tgt:
            return T
    return (e / b[min(10, len(b) - 1)]["c"] - 1) * 100


def long_out(t, T, S):
    b, e, k = t["b"], t["e"], t["k"]
    tgt, stp = e * (1 + T / 100), e * (1 - S / 100)
    for j in range(k, min(k + 10, len(b))):
        if b[j]["l"] <= stp:
            return -S
        if b[j]["h"] >= tgt:
            return T
    return (b[min(k + 9, len(b) - 1)]["c"] / e - 1) * 100


def main():
    data = load()
    for lab, lo, hi in (("2024-25", "2024", "2026"), ("2026", "2026", "2027")):
        D = {s: x for s, x in data.items() if lo <= x["d0"] < hi}
        sh = [{"e": x["b"][1]["o"], "b": x["b"], "px": x["px"]} for x in D.values()]
        run(sh, short_out, f"A) SHORT apertura dia 2 | IPOs {lab}")
        run([t for t in sh if t["px"] >= 8], short_out, f"A) SHORT apertura dia 2, solo IPO >= $8 | {lab}")
        dip = []
        for x in D.values():
            b = x["b"]
            if b[0]["c"] <= x["px"]:
                continue
            for k in range(1, min(30, len(b))):
                if b[k]["l"] <= x["px"]:
                    dip.append({"e": min(x["px"], b[k]["o"]), "b": b, "k": k, "px": x["px"]})
                    break
        run(dip, long_out, f"B) COMPRA al volver al precio IPO | {lab}")
        print(f"\n== C) IPOs {lab}: precio a N dias (mediana) | % de IPOs debajo del precio IPO")
        for n in (5, 20, 60):
            X = [x for x in D.values() if len(x["b"]) > n]
            vs_ipo = [x["b"][n]["c"] / x["px"] - 1 for x in X]
            vs_d1 = [x["b"][n]["c"] / x["b"][0]["c"] - 1 for x in X]
            print(f"  dia {n:>2}: n={len(X):>3} | vs precio IPO mediana {st.median(vs_ipo) * 100:+5.0f}% "
                  f"({sum(v < 0 for v in vs_ipo) / len(X) * 100:.0f}% debajo) | vs cierre dia 1 mediana "
                  f"{st.median(vs_d1) * 100:+5.0f}% ({sum(v < 0 for v in vs_d1) / len(X) * 100:.0f}% debajo)")


if __name__ == "__main__":
    main()
