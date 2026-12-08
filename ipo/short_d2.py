"""Short del IPO desde el DIA 2 (se podria hacer en IBKR si hay acciones para prestar). Solo analisis, NO opera.

Condicion: el dia 1 subio X% desde su apertura (medido por el MAXIMO o por el CIERRE del dia 1).
A) Short en la apertura del dia 2. Stop S% arriba (dia 2 vela 5m por vela 5m; dias 3+ con velas diarias, stop
   primero; si un dia abre arriba del stop, sale en la apertura). Recompra al cierre del dia 2, 3 o 5.
B) Short el dia 2 cuando una vela 5m cierra debajo del VWAP del dia 2 (antes de las 12:00 ET); entrada = cierre de
   esa vela. Stop = maximo del dia 2 hasta ese momento + 1% (si eso queda a mas de 25%, se salta). Recompra al
   cierre del dia 2 (intradia, como Reddit).
Costos: 0.5% ida y vuelta + prestamo de acciones 100% anual (~0.4% por dia de tenencia).
Se descubre en IPOs 2024-25 y se verifica en 2026.
Uso: python -u short_d2.py
"""
import statistics as st

from analyze import load
from short_d1 import bars5

COST, BORROW_DAY = 0.5, 100 / 252


def setups(data, B, X, by):
    out = []
    for s, x in data.items():
        b = x["b"]
        d1, d2 = b[0]["d"], b[1]["d"]
        i1 = sorted(B[s][d1], key=lambda z: z["t"])
        i2 = sorted(B[s][d2], key=lambda z: z["t"])
        if len(i1) < 6 or len(i2) < 6:
            continue
        o1 = i1[0]["o"]
        ref = b[0]["h"] if by == "max" else b[0]["c"]
        if ref >= o1 * (1 + X / 100):
            out.append({"sym": s, "d0": x["d0"], "px": x["px"], "b": b, "i2": i2})
    return out


def sim_a(t, S, hold):
    e = t["i2"][0]["o"]
    stp = e * (1 + S / 100)
    for z in t["i2"]:
        if z["h"] >= stp:
            return -S - COST - BORROW_DAY
    if hold == 2:
        return (e - t["i2"][-1]["c"]) / e * 100 - COST - BORROW_DAY
    b = t["b"]
    for j in range(2, min(hold, len(b))):
        if b[j]["o"] >= stp:
            return (e - b[j]["o"]) / e * 100 - COST - BORROW_DAY * j
        if b[j]["h"] >= stp:
            return -S - COST - BORROW_DAY * j
    j = min(hold, len(b)) - 1
    return (e - b[j]["c"]) / e * 100 - COST - BORROW_DAY * hold


def sim_b(t):
    i2 = t["i2"]
    pv = vol = 0.0
    hi = 0.0
    for k, z in enumerate(i2):
        tp = (z["h"] + z["l"] + z["c"]) / 3
        pv += tp * z["v"]; vol += z["v"]
        vw = pv / vol if vol else z["c"]
        hi = max(hi, z["h"])
        if z["t"] >= "12:00":
            return None
        if k >= 1 and z["c"] < vw:
            e, stp = z["c"], hi * 1.01
            if (stp / e - 1) > 0.25:
                return None
            for w in i2[k + 1:]:
                if w["h"] >= stp:
                    return (e - stp) / e * 100 - COST - BORROW_DAY
            return (e - i2[-1]["c"]) / e * 100 - COST - BORROW_DAY
    return None


def fmt(r):
    return f"{sum(v > 0 for v in r) / len(r) * 100:>3.0f}% {st.mean(r):>+6.1f}%" if r else "   -"


def main():
    data = load()
    B = bars5()
    data = {s: x for s, x in data.items() if s in B and len(x["b"]) >= 6}
    for by in ("max", "cierre"):
        print(f"\n################ Condicion: el {'MAXIMO' if by == 'max' else 'CIERRE'} del dia 1 >= apertura dia 1 + X%")
        for lab, lo, hi in (("2024-25", "2024", "2026"), ("2026", "2026", "2027")):
            D = {s: x for s, x in data.items() if lo <= x["d0"] < hi}
            print(f"\n== IPOs {lab} | celda: % ganadores / promedio % por trade (ya con costos)")
            print(f"  {'X':>4} {'n':>4} | A short apertura d2, stop 15/25/40%, recompra cierre d2 | idem cierre d3 (stop 25%) | "
                  f"idem cierre d5 (stop 25%) | B pierde VWAP d2 (intradia)")
            for X in (0, 10, 20, 30, 50, 75):
                T = setups(D, B, X, by)
                if len(T) < 4:
                    continue
                a2 = "  ".join(fmt([sim_a(t, S, 2) for t in T]) for S in (15, 25, 40))
                a3 = fmt([sim_a(t, 25, 3) for t in T])
                a5 = fmt([sim_a(t, 25, 5) for t in T])
                rb = [v for v in (sim_b(t) for t in T) if v is not None]
                print(f"  {X:>3}% {len(T):>4} | {a2} | {a3} | {a5} | n={len(rb):>3} {fmt(rb)}")


if __name__ == "__main__":
    main()
