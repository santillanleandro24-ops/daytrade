"""v5 por tramo de 'Sube %' en la senal (04/12/2026, pregunta de Lean: entrar mas grande si sube > 120%?). SOLO LECTURA.
Mismos trades que v5_eval.py; agrupa por cuanto subia la accion al momento de la senal y simula tamano 1.5x/2x
en el tramo >= 120% (el riesgo en $ escala igual que el R)."""
import sys
from collections import defaultdict
sys.argv = sys.argv[:1]
import v5_umbral as U
filas = []
_orig = U.main
def captura():
    import csv, pickle
    from datetime import datetime
    m1 = {}
    for fn in [f for f in U.DEF if (U.HERE / f).exists()]:
        per = fn.split("_")[1]; seen = set()
        for r in sorted(csv.DictReader((U.HERE / fn).open(encoding="utf-8")), key=lambda r: (r["Fecha"], r["Hora ET"])):
            k = (r["Fecha"], r["Ticker"])
            if k in seen: continue
            seen.add(k)
            if r["Fecha"] not in m1:
                m1.clear(); p = U.V1.M1 / f"{r['Fecha']}.pkl"
                m1[r["Fecha"]] = pickle.loads(p.read_bytes()) if p.exists() else {}
            x = dict(r); x["_t"] = datetime.fromisoformat(f"{r['Fecha']}T{r['Hora ET']}").replace(tzinfo=U.V3.ET)
            try: f = U.V3.feats_1m(x, m1[r["Fecha"]].get(r["Ticker"], []), 1)
            except (ZeroDivisionError, ValueError, KeyError): f = {}
            sube, caida = float(r["Sube %"]), f.get("Caida 60m %") or 0
            if caida >= 30 or sube >= 100:
                filas.append((per, sube, float(r["R"]), float(r["$"])))
captura()
pers = sorted({f[0] for f in filas})
tramos = [("<100 (solo sacudida)", 0, 100), ("100-120", 100, 120), ("120-150", 120, 150), ("150-200", 150, 200), (">=200", 200, 1e9), (">=120 (todo)", 120, 1e9)]
print(f"{'Tramo Sube':22} | " + " | ".join(f"{p:>22}" for p in pers) + f" | {'TOTAL':>30}")
for nom, lo, hi in tramos:
    cel = []
    for p in pers + ["TOTAL"]:
        xs = [f for f in filas if (p == "TOTAL" or f[0] == p) and lo <= f[1] < hi]
        if not xs: cel.append("-"); continue
        g = sum(f[2] > 0 for f in xs)
        s = f"{len(xs):3} {sum(f[2] for f in xs)/len(xs):+.2f}R {100*g/len(xs):.0f}%gan"
        if p == "TOTAL": s += f" ${sum(f[3] for f in xs):+,.0f}"
        cel.append(s)
    print(f"{nom:22} | " + " | ".join(f"{c:>22}" for c in cel[:-1]) + f" | {cel[-1]:>30}")
print("\nTamano extra en >=120% (resto igual, $500/R):")
for mult in (1.0, 1.5, 2.0):
    tot = {p: sum(f[3] * (mult if f[1] >= 120 else 1) for f in filas if f[0] == p) for p in pers}
    print(f"  x{mult}: " + "  ".join(f"{p} ${v:+,.0f}" for p, v in tot.items()) + f"  TOTAL ${sum(tot.values()):+,.0f}")
