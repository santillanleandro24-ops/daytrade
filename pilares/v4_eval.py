"""Bot Ross v4 (03/12/2026, pedido de Lean): v3 SIN el filtro de resistencia diaria (que bloqueo QXL y GIXI el
03/12, las dos ganadoras de Ross). SOLO LECTURA. Usa jv3_features.csv (trades v2 fijo10 2025-26 con features).
Variantes definidas antes de mirar el resultado:
  v4a: solo la 1ra entrada del dia en cada accion (salida v2)
  v4b: v4a + 0 rechazos en el nivel
  v4c: v4a + fin del dia si pasa de verde a rojo
  v4d: v4a + 0 rechazos + verde a rojo + salida por mecha superior (= v3 sin resistencia)
Referencias: v2 (todo) y v3 (con resistencia >= 10% o cielo libre).
Uso: python -u pilares/v4_eval.py
"""
import csv
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


rows = list(csv.DictReader((HERE / "jv3_features.csv").open(encoding="utf-8")))
for r in rows:
    r["_k"] = (r["Fecha"], r["Hora ET"])
rows.sort(key=lambda r: r["_k"])
first = set()
seen = set()
for r in rows:
    key = (r["Fecha"], r["Ticker"])
    if key not in seen:
        seen.add(key)
        first.add(id(r))


def sel(filtro, v2r, col):
    out = []
    byd = defaultdict(list)
    for r in rows:
        if filtro(r):
            byd[r["Fecha"]].append(r)
    for d, xs in byd.items():
        cum, pk = 0.0, 0.0
        for r in xs:
            if v2r and pk > 0 and cum <= 0:
                break
            usd = f(r[f"{col} $"]) if col else f(r["$"])
            R = f(r[f"{col} R"]) if col else f(r["R"])
            out.append((r["Periodo"], R, usd))
            cum += usd
            pk = max(pk, cum)
    return out


rech0 = lambda r: f(r.get("Rechazos")) == 0
res_ok = lambda r: r.get("Resist diaria %") in ("", None) or (f(r["Resist diaria %"]) or 0) >= 10
V = [
    ("v2 (todo)", lambda r: True, False, None),
    ("v3 (con resistencia)", lambda r: id(r) in first and rech0(r) and res_ok(r), True, "mecha"),
    ("v4a 1ra entrada", lambda r: id(r) in first, False, None),
    ("v4b + 0 rechazos", lambda r: id(r) in first and rech0(r), False, None),
    ("v4c + verde a rojo", lambda r: id(r) in first, True, None),
    ("v4d v3 sin resist", lambda r: id(r) in first and rech0(r), True, "mecha"),
]
pers = sorted({r["Periodo"] for r in rows})
print(f"{'Variante':22} | " + " | ".join(f"{p:>30}" for p in pers))
for nombre, filt, v2r, col in V:
    xs = sel(filt, v2r, col)
    cel = []
    for p in pers:
        ys = [x for x in xs if x[0] == p]
        cel.append(f"{len(ys):4} tr {sum(y[1] for y in ys) / len(ys):+.3f}R ${sum(y[2] for y in ys):>+8,.0f}" if ys else "-")
    print(f"{nombre:22} | " + " | ".join(f"{c:>30}" for c in cel))
