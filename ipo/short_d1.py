"""Short del IPO cuando el dia 1 sube X% desde su apertura (solo analisis, NO opera). Velas 5m de intraday.csv.

Entrada: primera vela 5m del dia 1 cuyo maximo llega a apertura_dia1 * (1 + X%); vende en max(gatillo, apertura
de esa vela). Solo entradas antes de las 15:30 ET. Stop S% arriba de la entrada, revisado vela por vela (en la
vela de entrada, si el maximo llega al stop, cuenta stop). Si el dia 2 abre arriba del stop, sale en la apertura.
Salidas que se comparan:
  d1   recompra al cierre del dia 1
  d2   recompra al cierre del dia 2 (con stop vivo)
  T%   target T% abajo de la entrada, dia 1 o dia 2, si no sale al cierre del dia 2
Costo: 0.5% ida y vuelta (spreads anchos de IPO).
Se descubre en IPOs 2024-25 y se verifica en 2026.
Uso: python -u short_d1.py
"""
import csv
import statistics as st
from collections import defaultdict
from pathlib import Path

from analyze import load

HERE = Path(__file__).resolve().parent
COST = 0.5
XS = [10, 20, 30, 50, 75, 100]
SS = [10, 20, 30, 50, 999]


def bars5():
    out = defaultdict(lambda: defaultdict(list))
    for r in csv.DictReader((HERE / "intraday.csv").open()):
        out[r["sym"]][r["d"]].append({"t": r["t"], **{k: float(r[k]) for k in "ohlcv"}})
    return out


def trades(data, B, X):
    T = []
    for s, x in data.items():
        d1, d2 = x["b"][0]["d"], x["b"][1]["d"]
        b1, b2 = sorted(B[s][d1], key=lambda b: b["t"]), sorted(B[s][d2], key=lambda b: b["t"])
        if len(b1) < 6 or not b2:
            continue
        o1 = b1[0]["o"]
        trig = o1 * (1 + X / 100)
        for k, b in enumerate(b1):
            if b["t"] >= "15:30":
                break
            if b["h"] >= trig:
                T.append({"sym": s, "d0": x["d0"], "px": x["px"], "o1": o1, "e": max(trig, b["o"]), "t": b["t"],
                          "rest": b1[k:], "b2": b2, "first": b1[0]["t"]})
                break
    return T


def sim(t, S, exit_):
    e = t["e"]
    stop = e * (1 + S / 100)
    tgt = e * (1 - exit_ / 100) if isinstance(exit_, (int, float)) else None
    path = [(1, b) for b in t["rest"]] + [(2, b) for b in t["b2"]]
    for n, (day, b) in enumerate(path):
        if day == 2 and exit_ == "d1":
            break
        if day == 2 and n == len(t["rest"]) and b["o"] >= stop:
            return (e - b["o"]) / e * 100 - COST               # gap arriba del stop el dia 2
        if b["h"] >= stop:
            return -S - COST
        if tgt and b["l"] <= tgt:
            return exit_ - COST
    last = t["rest"][-1]["c"] if exit_ == "d1" else t["b2"][-1]["c"]
    return (e - last) / e * 100 - COST


def table(T, label):
    print(f"\n== {label}")
    exits = ["d1", "d2", 10, 20, 30]
    for X in XS:
        TT = T[X]
        if len(TT) < 5:
            continue
        print(f" Gatillo +{X}% desde la apertura del dia 1: {len(TT)} trades | % gan / prom % por trade")
        print("   stop    " + "".join(f"{('cierre ' + e) if isinstance(e, str) else f'target {e}%':>17}" for e in exits))
        for S in SS:
            cells = []
            for ex in exits:
                r = [sim(t, S, ex) for t in TT]
                cells.append(f"{sum(v > 0 for v in r) / len(r) * 100:>4.0f}% {st.mean(r):>+6.1f}%")
            print(f"   {'sin' if S == 999 else f'{S}%':>5}   " + "".join(f"{c:>17}" for c in cells))


def main():
    data = load()
    B = bars5()
    data = {s: x for s, x in data.items() if s in B}
    for lab, lo, hi in (("IPOs 2024-25 (descubrir)", "2024", "2026"), ("IPOs 2026 (verificar)", "2026", "2027")):
        D = {s: x for s, x in data.items() if lo <= x["d0"] < hi}
        T = {X: trades(D, B, X) for X in XS}
        print(f"\n######## {lab}: {len(D)} IPOs con velas 5m")
        table(T, lab)
        for X in (20, 30, 50):
            for name, f in (("IPO >= $8", lambda t: t["px"] >= 8), ("IPO < $8", lambda t: t["px"] < 8),
                            ("abrio > 50% sobre precio IPO", lambda t: t["o1"] > t["px"] * 1.5),
                            ("abrio <= 50% sobre precio IPO", lambda t: t["o1"] <= t["px"] * 1.5),
                            ("gatillo en la 1ra hora", lambda t: t["t"] < f"{int(t['first'][:2]) + 1:02d}{t['first'][2:]}"),
                            ("gatillo despues de la 1ra hora", lambda t: t["t"] >= f"{int(t['first'][:2]) + 1:02d}{t['first'][2:]}")):
                sub = [t for t in T[X] if f(t)]
                if len(sub) >= 3:
                    r1 = [sim(t, 30, "d1") for t in sub]
                    r2 = [sim(t, 30, "d2") for t in sub]
                    print(f"   +{X}% {name:<32} n={len(sub):>3} | stop 30%: cierre d1 {sum(v > 0 for v in r1) / len(r1) * 100:>3.0f}% "
                          f"{st.mean(r1):+6.1f}% | cierre d2 {sum(v > 0 for v in r2) / len(r2) * 100:>3.0f}% {st.mean(r2):+6.1f}%")


if __name__ == "__main__":
    main()
