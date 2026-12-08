"""Prueba de re-entradas del bot Ross (03/12/2026, pedido de Lean). SOLO LECTURA.
Pregunta: cuando volver a entrar en una accion que ya operamos ese dia? (QXL/JEM/OMH: re-entrar gano mucho;
EZGO/BIAF/CNSY: re-entrar perdio mucho). Toda re-entrada v2 ya es en un nuevo maximo del dia.
Variantes FIJADAS ANTES de mirar el resultado (se mide sobre trades v2 fijo10; 1ra entrada siempre se toma):
  R0 todas           : v2 tal cual (todas las re-entradas)
  R1 ninguna         : solo la 1ra entrada
  R2 volumen crece   : re-entra solo si el volumen de los 5 min previos >= el de la 1ra entrada (la ola sigue)
  R3 aceleracion     : re-entra solo si Acel 5m (vol 5 min / promedio 5 min de los 30 previos) >= 2
  R4 sacudida        : re-entra solo si cayo >= 30% en los 60 min previos (la misma idea de la v5)
  R5 ultimo gano     : re-entra solo si el trade anterior en esa accion termino en ganancia
  R6 sigue corriendo : re-entra solo si el precio esta >= 10% arriba de la 1ra entrada y a < 60 min de ella
Datos: jv3_features.csv (2025-26) y, si existen, journals 2024 (features calculadas aca con el cache 1m).
Uso: python -u pilares/reentradas_eval.py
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


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def cargar():
    rows = []
    for r in csv.DictReader((HERE / "jv3_features.csv").open(encoding="utf-8")):
        r["P"] = r["Fecha"][:4]
        rows.append(r)
    m1 = {}
    for fn in ("jv2_2024a_fijo10.csv", "jv2_2024b_fijo10.csv"):
        p = HERE / fn
        if not p.exists():
            continue
        for r in sorted(csv.DictReader(p.open(encoding="utf-8")), key=lambda z: (z["Fecha"], z["Hora ET"])):
            if r["Fecha"] not in m1:
                m1.clear()
                q = V1.M1 / f"{r['Fecha']}.pkl"
                m1[r["Fecha"]] = pickle.loads(q.read_bytes()) if q.exists() else {}
            x = dict(r)
            x["_t"] = datetime.fromisoformat(f"{r['Fecha']}T{r['Hora ET']}").replace(tzinfo=V3.ET)
            try:
                x.update(V3.feats_1m(x, m1[r["Fecha"]].get(r["Ticker"], []), 1))
            except (ZeroDivisionError, ValueError, KeyError):
                pass
            x["P"] = "2024"
            rows.append(x)
    return rows


def main():
    rows = cargar()
    by = defaultdict(list)
    for r in rows:
        by[(r["Fecha"], r["Ticker"])].append(r)
    for xs in by.values():
        xs.sort(key=lambda r: r["Hora ET"])
        for i, r in enumerate(xs):
            r["_first"] = xs[0]
            r["_prev"] = xs[i - 1] if i else None

    def t(r):
        return datetime.strptime(r["Hora ET"], "%H:%M:%S")

    V = {
        "R0 todas": lambda r: True,
        "R1 ninguna": lambda r: False,
        "R2 volumen crece": lambda r: (f(r.get("Vol 5m")) or 0) >= (f(r["_first"].get("Vol 5m")) or 1e18),
        "R3 aceleracion >=2": lambda r: (f(r.get("Acel 5m")) or 0) >= 2,
        "R4 sacudida >=30%": lambda r: (f(r.get("Caida 60m %")) or 0) >= 30,
        "R5 ultimo gano": lambda r: f(r["_prev"]["R"]) > 0,
        "R6 sigue corriendo": lambda r: (f(r["Entrada"]) >= 1.10 * f(r["_first"]["Entrada"])
                                         and (t(r) - t(r["_first"])).total_seconds() < 3600),
    }
    pers = sorted({r["P"] for r in rows})
    print("Total (1ra entrada + re-entradas que pasan la regla); entre parentesis solo las re-entradas tomadas\n")
    print(f"{'Variante':20} | " + " | ".join(f"{p:>44}" for p in pers))
    for nombre, regla in V.items():
        cel = []
        for p in pers:
            xs = [r for r in rows if r["P"] == p and (r["_prev"] is None or regla(r))]
            re = [r for r in xs if r["_prev"] is not None]
            R = [f(r["R"]) for r in xs]
            usd = sum(f(r["$"]) for r in xs)
            rr = (f"{len(re)} re {sum(f(r['R']) for r in re) / len(re):+.2f}R" if re else "0 re")
            cel.append(f"{len(xs):4} tr {sum(R) / len(R):+.3f}R ${usd:>+8,.0f} ({rr})")
        print(f"{nombre:20} | " + " | ".join(f"{c:>44}" for c in cel))


if __name__ == "__main__":
    main()
