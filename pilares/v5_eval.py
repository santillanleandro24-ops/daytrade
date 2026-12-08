"""Bot Ross v5 (03/12/2026, pedido de Lean). SOLO LECTURA.
Regla (fijada el 03/12 despues de mirar 2025-26; 2024 queda como prueba fuera de muestra):
  sobre los trades v2 (fijo10, bailout 2 min, salida v2):
  - solo la PRIMERA entrada del dia en cada accion, y
  - la accion cayo >= 30% desde un maximo en los 60 min previos (sacudida y vuelve a subir)  O  sube >= 100% en el dia.
Usa las velas 1m del cache de ross_v2 (data/pilares/m1) para "Caida 60m %" (ross_v3_filtros.feats_1m).
Uso: python -u pilares/v5_eval.py [jv2_2024a_fijo10.csv ...]   (sin argumentos: 2024 si existe + 2025-26)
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

CAIDA_MIN, SUBE_MIN = 30.0, 100.0
DEF = ["jv2_2024a_fijo10.csv", "jv2_2024b_fijo10.csv", "jv2_2025_fijo10.csv", "jv2_2026a_fijo10.csv",
       "jv2_2026b_fijo10.csv"]


def cumple(sube, caida):
    return (caida or 0) >= CAIDA_MIN or (sube or 0) >= SUBE_MIN


def main():
    files = sys.argv[1:] or [f for f in DEF if (HERE / f).exists()]
    res = defaultdict(lambda: {"v2": [], "1ra": [], "v5": []})
    m1 = {}
    for fn in files:
        per = fn.split("_")[1]
        rows = sorted(csv.DictReader((HERE / fn).open(encoding="utf-8")), key=lambda r: (r["Fecha"], r["Hora ET"]))
        seen = set()
        for r in rows:
            R, usd = float(r["R"]), float(r["$"])
            res[per]["v2"].append((R, usd))
            k = (r["Fecha"], r["Ticker"])
            if k in seen:
                continue
            seen.add(k)
            res[per]["1ra"].append((R, usd))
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
            if cumple(float(r["Sube %"]), f.get("Caida 60m %")):
                res[per]["v5"].append((R, usd))
    print(f"{'Periodo':8} | {'v2 (todo)':>30} | {'solo 1ra entrada':>30} | {'v5':>30}")
    for per in sorted(res):
        cel = []
        for k in ("v2", "1ra", "v5"):
            xs = res[per][k]
            cel.append(f"{len(xs):4} tr {sum(x[0] for x in xs) / len(xs):+.3f}R ${sum(x[1] for x in xs):>+8,.0f}"
                       if xs else "-")
        print(f"{per:8} | " + " | ".join(f"{c:>30}" for c in cel))


if __name__ == "__main__":
    main()
