"""Bot Ross: 1 vs 2 posiciones a la vez (04/12/2026, pedido de Lean). SOLO LECTURA.
Parte de los trades brutos de ross_v2.py --brutos (todos los trades simulados, antes del filtro de 1 posicion).
Todas las variantes: solo la 1ra entrada del dia en cada accion (sin re-entradas, como el bot del 04/12) y
corte tras 3 perdidas seguidas. Variantes fijadas antes de mirar:
  P1  1 posicion a la vez (como hoy)
  P2  hasta 2 posiciones a la vez
  P2d hasta 2 posiciones a la vez, pero nunca dos de la misma accion (igual a P2 al no haber re-entradas;
      se informa igual para confirmarlo)
Ademas: ganadores de P1 que P2 deja afuera (no-filtrar-ganadores) y peor dia de cada variante.
Uso: python -u pilares/posiciones_eval.py
"""
import pickle
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
PERS = ("2024a", "2024b", "2025", "2026a", "2026b")


def elegir(trades, max_pos, distinta):
    out, perd, abiertas, vistos = [], 0, [], set()
    for x in sorted(trades, key=lambda z: z["_t_in"]):
        if (x["Fecha"], x["Ticker"]) in vistos:
            continue   # sin re-entradas: una sola entrada TOMADA por accion y dia (como el bot desde el 04/12)
        abiertas = [y for y in abiertas if y["_t_out"] > x["_t_in"]]
        if perd >= 3 or len(abiertas) >= max_pos:
            continue
        if distinta and any(y["Ticker"] == x["Ticker"] for y in abiertas):
            continue
        out.append(x)
        vistos.add((x["Fecha"], x["Ticker"]))
        abiertas.append(x)
        perd = perd + 1 if x["R"] < 0 else 0
    return out


def main():
    var = {"P1 1 posicion": (1, False), "P2 2 posiciones": (2, False), "P2d 2 pos, distinta accion": (2, True)}
    res = defaultdict(dict)
    for p in PERS:
        f = HERE / f"brutos_v2_{p}.pkl"
        if not f.exists():
            print("falta", f.name)
            continue
        byday = defaultdict(list)
        for x in pickle.loads(f.read_bytes()):
            x["R"], x["$"] = float(x["R"]), float(x["$"])
            byday[x["Fecha"]].append(x)
        for v, (mp, dist) in var.items():
            res[p][v] = [t for d in sorted(byday) for t in elegir(byday[d], mp, dist)]
    pers = [p for p in PERS if p in res]
    print("Trades, R promedio, $ total (riesgo $500/R), sin re-entradas, corte 3 perdidas\n")
    print(f"{'Variante':28} | " + " | ".join(f"{p:>26}" for p in pers) + f" | {'TOTAL':>26}")
    for v in var:
        cel = []
        for p in pers + ["TOTAL"]:
            xs = [t for q in pers for t in res[q][v]] if p == "TOTAL" else res[p][v]
            cel.append(f"{len(xs):4} {sum(t['R'] for t in xs) / len(xs):+.3f}R ${sum(t['$'] for t in xs):>+8,.0f}"
                       if xs else "-")
        print(f"{v:28} | " + " | ".join(f"{c:>26}" for c in cel))
    print("\nTrades extra que suma P2 (los que P1 no toma por tener otra posicion abierta):")
    for p in pers + ["TOTAL"]:
        qs = pers if p == "TOTAL" else [p]
        k1 = {(t["Fecha"], t["Ticker"]) for q in qs for t in res[q]["P1 1 posicion"]}
        k2 = {(t["Fecha"], t["Ticker"]) for q in qs for t in res[q]["P2 2 posiciones"]}
        extra = [t for q in qs for t in res[q]["P2 2 posiciones"] if (t["Fecha"], t["Ticker"]) not in k1]
        perdidos = [t for q in qs for t in res[q]["P1 1 posicion"] if (t["Fecha"], t["Ticker"]) not in k2]
        g = [t for t in perdidos if t["R"] > 0]
        if extra:
            print(f"  {p:6} extra {len(extra):4} tr {sum(t['R'] for t in extra) / len(extra):+.3f}R "
                  f"${sum(t['$'] for t in extra):+,.0f} | ganadores de P1 que P2 pierde: {len(g)} "
                  f"(${sum(t['$'] for t in g):+,.0f})")
    print("\nPeor dia ($) y mayor caida acumulada por variante (todos los periodos):")
    for v in var:
        dia = defaultdict(float)
        for q in pers:
            for t in res[q][v]:
                dia[t["Fecha"]] += t["$"]
        eq = pk = dd = 0.0
        for d in sorted(dia):
            eq += dia[d]
            pk = max(pk, eq)
            dd = min(dd, eq - pk)
        peor = min(dia.items(), key=lambda z: z[1]) if dia else ("-", 0)
        print(f"  {v:28} peor dia {peor[0]} ${peor[1]:+,.0f} | caida max ${dd:+,.0f}")


if __name__ == "__main__":
    main()
