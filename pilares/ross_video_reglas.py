"""Reglas del video de Ross "2k -> 105k en 46 dias" (04/12/2026, pedido de Lean). SOLO LECTURA.
Parte de los trades brutos de la v2 (ross_v2.py --brutos) y aplica, igual que el bot en paper: sin re-entradas,
1 posicion a la vez, corte tras 3 perdidas seguidas. Riesgo $500/R. Variantes fijadas ANTES de mirar:
  BASE         como el bot hoy
  MITAD        ademas: si el dia devuelve la mitad de la ganancia maxima del dia (pico > 0), fin del dia
  MITAD1R      igual, pero solo cuando el pico del dia llego a +1R ($500)
  S30          solo senales con Sube >= 30% al momento de la senal
  PX5-10       solo entradas entre $5 y $10
  FL10 / FL20  solo acciones en circulacion < 10M / < 20M (SEC, dato presentado antes del dia; sin dato = pasa)
  ROSS_EST     S30 + PX5-10 + FL10 (sus pilares estrictos)
  ROSS_AMPLIO  S30 + PX2-20 + FL20 (sus pilares con las excepciones que acepta)
  ROSS_EST+MITAD
Los filtros se aplican antes de elegir: una senal filtrada deja libre el lugar para otra.
Informa ganadores del BASE que cada variante pierde (regla no-filtrar-ganadores) y los trades nuevos que suma.
Uso: python -u pilares/ross_video_reglas.py
"""
import pickle
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import shadow as V1  # noqa: E402

PERS = ("2024a", "2024b", "2025", "2026a", "2026b")
RIESGO = 500.0


def pasa(x, s30=False, px=None, fl=None):
    if s30 and x["Sube %"] < 30:
        return False
    if px and not (px[0] <= x["Entrada"] <= px[1]):
        return False
    if fl and x["float"] is not None and x["float"] >= fl:
        return False
    return True


def elegir(trades, filtro, mitad=None):
    out, perd, libre, vistos, cum, pico = [], 0, None, set(), 0.0, 0.0
    for x in sorted(trades, key=lambda z: z["_t_in"]):
        if (x["Fecha"], x["Ticker"]) in vistos or not filtro(x):
            continue
        if libre is not None and x["_t_in"] < libre:
            continue
        if perd >= 3:
            break
        if mitad is not None and pico > 0 and pico >= mitad and cum <= pico / 2:
            break
        out.append(x)
        vistos.add((x["Fecha"], x["Ticker"]))
        libre = x["_t_out"]
        perd = perd + 1 if x["R"] < 0 else 0
        cum += x["$"]
        pico = max(pico, cum)
    return out


VAR = {
    "BASE": (lambda x: True, None),
    "MITAD": (lambda x: True, 0.0),
    "MITAD1R": (lambda x: True, RIESGO),
    "S30": (lambda x: pasa(x, s30=True), None),
    "PX5-10": (lambda x: pasa(x, px=(5, 10)), None),
    "FL10": (lambda x: pasa(x, fl=10e6), None),
    "FL20": (lambda x: pasa(x, fl=20e6), None),
    "ROSS_EST": (lambda x: pasa(x, s30=True, px=(5, 10), fl=10e6), None),
    "ROSS_AMPLIO": (lambda x: pasa(x, s30=True, px=(2, 20), fl=20e6), None),
    "ROSS_EST+MITAD": (lambda x: pasa(x, s30=True, px=(5, 10), fl=10e6), 0.0),
}


def main():
    datos = {p: pickle.loads((HERE / f"brutos_v2_{p}.pkl").read_bytes()) for p in PERS}
    syms = sorted({x["Ticker"] for p in PERS for x in datos[p]})
    sec = V1.sec_shares(syms)
    sin = 0
    res = defaultdict(dict)
    for p in PERS:
        byday = defaultdict(list)
        for x in datos[p]:
            x["R"], x["$"], x["Entrada"], x["Sube %"] = float(x["R"]), float(x["$"]), float(x["Entrada"]), float(x["Sube %"])
            x["float"] = V1.shares_at(sec.get(x["Ticker"], []), x["Fecha"])
            sin += x["float"] is None
            byday[x["Fecha"]].append(x)
        for v, (f, m) in VAR.items():
            res[p][v] = [t for d in sorted(byday) for t in elegir(byday[d], f, m)]
    tot = sum(len(datos[p]) for p in PERS)
    print(f"Trades brutos v2: {tot} | sin dato de acciones en circulacion: {sin} ({sin / tot:.0%}, pasan los filtros FL)\n")
    print(f"{'Variante':15} | " + " | ".join(f"{p:>24}" for p in PERS) + f" | {'TOTAL':>30}")
    for v in VAR:
        cel = []
        for p in PERS + ("TOTAL",):
            xs = [t for q in PERS for t in res[q][v]] if p == "TOTAL" else res[p][v]
            if not xs:
                cel.append("-")
                continue
            g = sum(t["R"] > 0 for t in xs)
            base = f"{len(xs):4} {sum(t['R'] for t in xs) / len(xs):+.3f}R ${sum(t['$'] for t in xs):>+8,.0f}"
            cel.append(base + (f" {g / len(xs):.0%}g" if p == "TOTAL" else ""))
        print(f"{v:15} | " + " | ".join(f"{c:>24}" for c in cel[:-1]) + f" | {cel[-1]:>30}")
    print("\nContra BASE (todos los periodos): ganadores del BASE que pierde | trades nuevos que suma")
    kb = {(t["Fecha"], t["Ticker"]) for q in PERS for t in res[q]["BASE"]}
    for v in VAR:
        if v == "BASE":
            continue
        kv = {(t["Fecha"], t["Ticker"]) for q in PERS for t in res[q][v]}
        perd = [t for q in PERS for t in res[q]["BASE"] if (t["Fecha"], t["Ticker"]) not in kv]
        g = [t for t in perd if t["R"] > 0]
        nuevos = [t for q in PERS for t in res[q][v] if (t["Fecha"], t["Ticker"]) not in kb]
        grandes = [t for t in g if t["R"] >= 2]
        print(f"  {v:15} saca {len(perd):4} tr (${sum(t['$'] for t in perd):+,.0f}) | ganadores {len(g):4} "
              f"(${sum(t['$'] for t in g):+,.0f}; de +2R o mas: {len(grandes)}, ${sum(t['$'] for t in grandes):+,.0f})"
              + (f" | nuevos {len(nuevos)} tr {sum(t['R'] for t in nuevos) / len(nuevos):+.2f}R "
                 f"${sum(t['$'] for t in nuevos):+,.0f}" if nuevos else ""))


if __name__ == "__main__":
    main()
