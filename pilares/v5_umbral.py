"""v5 con otro umbral de 'Sube %' (04/12/2026, pedido de Lean: 90% en vez de 100%). SOLO LECTURA.
Misma regla que v5_eval.py (1ra entrada del dia + (Caida 60m >= 30% O Sube >= umbral)), barriendo el umbral.
Uso: python -u pilares/v5_umbral.py
"""
import csv
import pickle
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import ross_v3_filtros as V3  # noqa: E402
import shadow as V1  # noqa: E402
from v5_eval import DEF, CAIDA_MIN  # noqa: E402

UMBRALES = (70, 80, 90, 100, 120)


def main():
    filas = []   # (periodo, sube, caida, R, $)
    m1 = {}
    for fn in [f for f in DEF if (HERE / f).exists()]:
        per = fn.split("_")[1]
        seen = set()
        for r in sorted(csv.DictReader((HERE / fn).open(encoding="utf-8")), key=lambda r: (r["Fecha"], r["Hora ET"])):
            k = (r["Fecha"], r["Ticker"])
            if k in seen:
                continue
            seen.add(k)
            if r["Fecha"] not in m1:
                m1.clear()
                p = V1.M1 / f"{r['Fecha']}.pkl"
                m1[r["Fecha"]] = pickle.loads(p.read_bytes()) if p.exists() else {}
            x = dict(r)
            x["_t"] = datetime.fromisoformat(f"{r['Fecha']}T{r['Hora ET']}").replace(tzinfo=V3.ET)
            try:
                f = V3.feats_1m(x, m1[r["Fecha"]].get(r["Ticker"], []), 1)
            except (ZeroDivisionError, ValueError, KeyError):
                f = {}
            filas.append((per, float(r["Sube %"]), f.get("Caida 60m %") or 0, float(r["R"]), float(r["$"])))
    pers = sorted({f[0] for f in filas})
    print("Total por periodo: trades, R promedio, $ (riesgo $500/R)\n")
    print(f"{'Umbral':10} | " + " | ".join(f"{p:>27}" for p in pers) + f" | {'TOTAL':>27}")
    for u in UMBRALES:
        cel = []
        for p in pers + ["TOTAL"]:
            xs = [f for f in filas if (p == "TOTAL" or f[0] == p) and (f[2] >= CAIDA_MIN or f[1] >= u)]
            cel.append(f"{len(xs):4} {sum(f[3] for f in xs) / len(xs):+.3f}R ${sum(f[4] for f in xs):>+8,.0f}" if xs else "-")
        print(f"Sube>={u:<4} | " + " | ".join(f"{c:>27}" for c in cel))
    print("\nSolo los trades que agrega bajar de 100% a 90% (Sube 90-100%, sin sacudida):")
    for p in pers + ["TOTAL"]:
        xs = [f for f in filas if (p == "TOTAL" or f[0] == p) and f[2] < CAIDA_MIN and 90 <= f[1] < 100]
        if xs:
            g = sum(f[3] > 0 for f in xs)
            print(f"  {p:6} {len(xs):3} tr  ganan {g}/{len(xs)}  {sum(f[3] for f in xs) / len(xs):+.3f}R  ${sum(f[4] for f in xs):+,.0f}")


if __name__ == "__main__":
    main()
