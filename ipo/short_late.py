"""Short del IPO cuando ya se puede shortear en Alpaca (solo analisis, NO opera). Velas diarias de daily.csv.

S1 "8 semanas": en el dia habil 40 (~8 semanas), si el cierre esta DEBAJO del cierre del dia 1 (IPO debil),
   short en la apertura del dia 41. Stop S% arriba (stop primero; si abre arriba del stop, sale en la apertura).
   Recompra a los 10 o 20 dias. Variante sin condicion (todos).
S2 "lockup": los empleados/fondos pueden vender ~180 dias (a veces 90) despues del IPO. Short en la apertura del
   primer dia >= lockup - 14 dias corridos; recompra al cierre del primer dia >= lockup + 7. Stop S%.
Costos: 0.3% ida y vuelta + prestamo 10% anual (ya es "easy to borrow").
Descubrir: IPOs 2024. Verificar: IPOs 2025 (y 2026 solo para S1 / lockup 90).
Uso: python -u short_late.py
"""
import statistics as st
from datetime import date, timedelta

from analyze import load

COST, BORROW_DAY = 0.3, 10 / 252


def run_short(b, i, S, j_end):
    e = b[i]["o"]
    stp = e * (1 + S / 100)
    for j in range(i, min(j_end + 1, len(b))):
        if j > i and b[j]["o"] >= stp:
            return (e - b[j]["o"]) / e * 100 - COST - BORROW_DAY * (j - i + 1)
        if b[j]["h"] >= stp:
            return -S - COST - BORROW_DAY * (j - i + 1)
    j = min(j_end, len(b) - 1)
    return (e - b[j]["c"]) / e * 100 - COST - BORROW_DAY * (j - i + 1)


def fmt(r):
    return f"n={len(r):>3} {sum(v > 0 for v in r) / len(r) * 100:>3.0f}% {st.mean(r):>+6.1f}%" if r else "n=  0"


def first_on_or_after(b, d):
    for k, x in enumerate(b):
        if x["d"] >= d:
            return k
    return None


def main():
    data = load()
    groups = (("IPOs 2024", "2024", "2025"), ("IPOs 2025", "2025", "2026"), ("IPOs 2026", "2026", "2027"))
    print("S1 '8 semanas' | celda: n, % ganadores, promedio % por trade (con costos)")
    print(f"  {'grupo':<10} {'condicion':<26} {'stop 15%, 10 dias':>22} {'stop 25%, 10 dias':>22} {'stop 25%, 20 dias':>22}")
    for lab, lo, hi in groups:
        D = [x for x in data.values() if lo <= x["d0"] < hi and len(x["b"]) > 61]
        for cname, cond in (("todos", lambda x: True),
                            ("debajo del cierre dia 1", lambda x: x["b"][39]["c"] < x["b"][0]["c"]),
                            ("debajo del precio IPO", lambda x: x["b"][39]["c"] < x["px"])):
            T = [x for x in D if cond(x)]
            cells = [fmt([run_short(x["b"], 40, S, 40 + h - 1) for x in T]) for S, h in ((15, 10), (25, 10), (25, 20))]
            print(f"  {lab:<10} {cname:<26} " + "".join(f"{c:>22}" for c in cells))
    print("\nS2 'lockup' (short 14 dias antes, recompra 7 dias despues)")
    print(f"  {'grupo':<10} {'lockup':<8} {'stop 15%':>22} {'stop 25%':>22} {'sin stop':>22}")
    for lab, lo, hi in groups:
        for days in (90, 180):
            res = {S: [] for S in (15, 25, 999)}
            for x in (v for v in data.values() if lo <= v["d0"] < hi):
                lk = date.fromisoformat(x["d0"]) + timedelta(days=days)
                i = first_on_or_after(x["b"], (lk - timedelta(days=14)).isoformat())
                j = first_on_or_after(x["b"], (lk + timedelta(days=7)).isoformat())
                if i is None or j is None or i < 20:
                    continue
                for S in res:
                    res[S].append(run_short(x["b"], i, S, j))
            print(f"  {lab:<10} {days:>4} d   " + "".join(f"{fmt(res[S]):>22}" for S in (15, 25, 999)))


if __name__ == "__main__":
    main()
