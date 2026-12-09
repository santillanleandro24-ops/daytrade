"""Compara precio minimo $2 (brutos_v2_<per>.pkl) vs $1 (brutos_px1_<per>.pkl). SOLO LECTURA. 09/12/2026.
Reglas del paper: 1ra entrada por accion/dia, 1 posicion, corte 3 perdidas, $500/R (elegir de posiciones_eval).
Informa: total por periodo, trades con entrada < $2 (los nuevos), y ganadores de $2 que $1 pierde
(por ocupar la posicion o por el corte de 3 perdidas) -> regla no-filtrar-ganadores.
Uso: python -u pilares/px_min_eval.py
"""
import pickle
from collections import defaultdict
from pathlib import Path

from posiciones_eval import PERS, elegir

HERE = Path(__file__).resolve().parent


def cargar(f):
    byday = defaultdict(list)
    for x in pickle.loads(f.read_bytes()):
        x["R"], x["$"], x["Entrada"] = float(x["R"]), float(x["$"]), float(x["Entrada"])
        byday[x["Fecha"]].append(x)
    return [t for d in sorted(byday) for t in elegir(byday[d], 1, False)]


def fmt(xs):
    if not xs:
        return f"{0:4} tr {'-':>8}  ${0:>+9,.0f}"
    return f"{len(xs):4} tr {sum(t['R'] for t in xs) / len(xs):+.3f}R ${sum(t['$'] for t in xs):>+9,.0f}"


def main():
    tot = defaultdict(list)
    print(f"{'Periodo':7} | {'$2 (hoy)':26} | {'$1':26} | {'$1: entradas < $2':26} | {'$1: entradas >= $2':26}")
    for p in PERS:
        f2, f1 = HERE / f"brutos_v2_{p}.pkl", HERE / f"brutos_px1_{p}.pkl"
        if not (f2.exists() and f1.exists()):
            print(p, "falta", f1.name if f2.exists() else f2.name)
            continue
        a, b = cargar(f2), cargar(f1)
        lo = [t for t in b if t["Entrada"] < 2]
        hi = [t for t in b if t["Entrada"] >= 2]
        for k, v in (("a", a), ("b", b), ("lo", lo), ("hi", hi)):
            tot[k] += v
        print(f"{p:7} | {fmt(a)} | {fmt(b)} | {fmt(lo)} | {fmt(hi)}")
    print(f"{'TOTAL':7} | {fmt(tot['a'])} | {fmt(tot['b'])} | {fmt(tot['lo'])} | {fmt(tot['hi'])}")
    kb = {(t["Fecha"], t["Ticker"]) for t in tot["b"]}
    perd = [t for t in tot["a"] if (t["Fecha"], t["Ticker"]) not in kb]
    g = [t for t in perd if t["R"] > 0]
    print(f"\nTrades de $2 que $1 deja afuera: {fmt(perd)}; de esos ganadores: {len(g)} (${sum(t['$'] for t in g):+,.0f}),"
          f" >= +1R: {sum(1 for t in g if t['R'] >= 1)}")
    print("Ganadores >= +1R perdidos:", ", ".join(f"{t['Fecha']} {t['Ticker']} {t['R']:+.2f}R" for t in g if t["R"] >= 1)[:900])
    # por tramo de precio de entrada de los nuevos
    print("\nEntradas < $2 por tramo:")
    for lo_, hi_ in ((1.0, 1.25), (1.25, 1.5), (1.5, 1.75), (1.75, 2.0)):
        xs = [t for t in tot["lo"] if lo_ <= t["Entrada"] < hi_]
        print(f"  ${lo_:.2f}-{hi_:.2f}: {fmt(xs)}  ganadores {sum(1 for t in xs if t['R'] > 0)}")
    print("\nPor periodo, solo entradas < $2 (debe ser > 0 en todos para pasar la vara):")
    for p in PERS:
        f1 = HERE / f"brutos_px1_{p}.pkl"
        if f1.exists():
            print(f"  {p}: {fmt([t for t in cargar(f1) if t['Entrada'] < 2])}")


if __name__ == "__main__":
    main()
