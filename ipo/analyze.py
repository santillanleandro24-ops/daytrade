"""Busca patrones en IPOs (solo analisis, NO opera). Velas diarias SIP de daily.csv.

Setup base ("ruptura del maximo del dia 1"): entre el dia 2 y el 10, el primer dia que el precio supera
el maximo del dia del IPO (H1), compra en max(H1 + 0.01, apertura). Desde ahi mide, con un stop de S% y un
target de T%, que pasa primero (maximo 10 dias de tenencia; si en el mismo dia tocan los dos, cuenta stop).
Se descubre en IPOs 2024-2025 y se verifica en 2026 por separado.
Uso: python -u analyze.py
"""
import csv
import statistics as st
from collections import defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGETS = [3, 5, 7, 10, 15, 20, 30]
STOPS = [5, 8, 10, 15, 20]
HOLD = 10


def load():
    ipos = {r["sym"]: (r["date"], float(r["price"])) for r in csv.DictReader((HERE / "ipos.csv").open())}
    bars = defaultdict(list)
    for r in csv.DictReader((HERE / "daily.csv").open()):
        bars[r["sym"]].append({"d": r["d"], **{k: float(r[k]) for k in "ohlcv"}})
    out = {}
    for s, (d0, px) in ipos.items():
        b = sorted((x for x in bars.get(s, []) if x["d"] >= d0), key=lambda x: x["d"])
        if len(b) < 12 or (date.fromisoformat(b[0]["d"]) - date.fromisoformat(d0)).days > 5:
            continue                       # sin datos o ticker reutilizado / fecha que no cuadra
        out[s] = {"d0": d0, "px": px, "b": b}
    return out


def entries(data):
    E = []
    for s, x in data.items():
        b, d1 = x["b"], x["b"][0]
        for k in range(1, min(10, len(b))):
            if b[k]["h"] > d1["h"]:
                e = max(d1["h"] + 0.01, b[k]["o"])
                E.append({"sym": s, "d0": x["d0"], "k": k, "e": e, "b": b, "px": x["px"],
                          "pop": (d1["c"] / x["px"] - 1) * 100,            # cierre dia 1 vs precio IPO
                          "cl1": (d1["c"] - d1["l"]) / (d1["h"] - d1["l"]) if d1["h"] > d1["l"] else 0.5,
                          "dv1": d1["c"] * d1["v"] / 1e6})                 # $ volumen dia 1 (M)
                break
    return E


def outcome(t, T, S):
    e, b, k = t["e"], t["b"], t["k"]
    tgt, stp = e * (1 + T / 100), e * (1 - S / 100)
    for j in range(k, min(k + HOLD, len(b))):
        if b[j]["l"] <= stp:
            return -S
        if b[j]["h"] >= tgt:
            return T
    j = min(k + HOLD, len(b)) - 1
    return (b[j]["c"] / e - 1) * 100            # sale al cierre del dia 10


def grid(E, label):
    print(f"\n== {label}: {len(E)} trades | celda = % ganadores / promedio % por trade")
    print("stop\\target " + "".join(f"{T:>13}%" for T in TARGETS))
    for S in STOPS:
        cells = []
        for T in TARGETS:
            r = [outcome(t, T, S) for t in E]
            cells.append(f"{sum(x > 0 for x in r) / len(r) * 100:>5.0f}% {st.mean(r):>+6.1f}%")
        print(f"{S:>5}%      " + "".join(f"{c:>14}" for c in cells))


def main():
    data = load()
    E = entries(data)
    A = [t for t in E if t["d0"] < "2026"]
    V = [t for t in E if t["d0"] >= "2026"]
    print(f"IPOs con datos validos: {len(data)} | rompen el maximo del dia 1 en dias 2-10: {len(E)} "
          f"(2024-25: {len(A)}, 2026: {len(V)})")
    grid(A, "TODOS 2024-25")
    grid(V, "TODOS 2026 (verificacion)")
    # Segmentos para buscar el patron (en 2024-25), con un stop/target de referencia 10%/10%
    def seg(name, f):
        for lab, T in (("2024-25", A), ("2026", V)):
            sub = [t for t in T if f(t)]
            if sub:
                r = [outcome(t, 10, 10) for t in sub]
                print(f"  {name:<34} {lab:<8} n={len(sub):>3}  gan {sum(x > 0 for x in r) / len(r) * 100:>3.0f}%  "
                      f"prom {st.mean(r):+5.1f}%")
    print("\n== Segmentos (target 10% / stop 10%)")
    seg("precio IPO < $8 (micro)", lambda t: t["px"] < 8)
    seg("precio IPO >= $8", lambda t: t["px"] >= 8)
    seg("dia 1 cerro bajo el precio IPO", lambda t: t["pop"] < 0)
    seg("dia 1 cerro 0-25% sobre IPO", lambda t: 0 <= t["pop"] < 25)
    seg("dia 1 cerro 25-75% sobre IPO", lambda t: 25 <= t["pop"] < 75)
    seg("dia 1 cerro >75% sobre IPO", lambda t: t["pop"] >= 75)
    seg("dia 1 cerro en tercio alto", lambda t: t["cl1"] >= 0.67)
    seg("dia 1 cerro en tercio bajo", lambda t: t["cl1"] < 0.33)
    seg("rompe en dia 2", lambda t: t["k"] == 1)
    seg("rompe en dias 3-10", lambda t: t["k"] >= 2)
    seg("$vol dia 1 > $100M", lambda t: t["dv1"] > 100)
    seg("$vol dia 1 < $20M", lambda t: t["dv1"] < 20)
    with (HERE / "entries.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["sym", "d0", "px", "dia_ruptura", "entrada", "pop_dia1", "cierre_rango_dia1", "dvol1_M",
                    "r_10_10"])
        for t in E:
            w.writerow([t["sym"], t["d0"], t["px"], t["k"] + 1, round(t["e"], 2), round(t["pop"], 1),
                        round(t["cl1"], 2), round(t["dv1"], 1), round(outcome(t, 10, 10), 1)])


if __name__ == "__main__":
    main()
