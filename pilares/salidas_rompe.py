"""Salidas "como Ross" para el bot Ross (08/12/2026, pedido de Lean: "armá el backtest pero no toques las versiones
de los bots"). SOLO LECTURA: no envia ordenes ni cambia ross_v2.py / vivo.py / ejecutor_reddit.py.

Parte de TODAS las senales brutas de la v2 (brutos_v2_<periodo>.pkl, stop fijo 10%) y re-simula la salida de cada
una con las velas de 10 s del cache (data/pilares/t10), con la misma mecanica que ross_v2.sim (fill = entrada del
bruto, $0.02 de deslizamiento por salida a mercado). Despues aplica las reglas del bot en paper (sin re-entradas,
1 posicion a la vez, 3 perdidas seguidas = fin del dia) usando la hora de salida NUEVA de cada regla.

Reglas (fijadas ANTES de mirar resultados):
  V2       replica de la salida actual (BE en +1R, spike = vela 10s cierra bajo el minimo de la anterior despues de
           +1R, bailout 2 min si no llego a +0.5R, tope 10 min). Sirve para calibrar contra el R del bruto.
  RS30     "rompe o sale": si a los 30 s el maximo desde la entrada no llego a +2% sobre el fill, sale (scratch).
  RS60     igual a los 60 s.
  RS90     igual a los 90 s.
  NR       "numero redondo": vende TODO con limit en (proximo medio dolar si fill < $10, dolar si >= $10, que este
           al menos +2% arriba del fill) - $0.03, como TWWG 3.47 bajo 3.50. Si no llega, salida V2.
  NR½      mitad en el numero redondo, mitad con salida V2 (parcial como Ross).
  RS60+NR  las dos juntas.
  RS60+NR+RE  igual, y permite re-entrar en la misma accion el mismo dia SOLO si la salida anterior fue un scratch
           (|R| <= 0.15). Usa las senales brutas siguientes de esa accion como candidatas (aproximacion: con otra
           salida la v2 podria haber dado otras senales).
Informa por periodo: trades, R promedio, $, % ganadores; y contra V2: ganadores de +1R o mas que la regla achica a
menos de la mitad (regla no-filtrar-ganadores), cuantos perdedores salva y la diferencia en $.
Uso: python -u pilares/salidas_rompe.py
"""
import math
import pickle
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import ross_v2 as R2  # noqa: E402

PERS = ("2024a", "2024b", "2025", "2026a", "2026b")
SLIP, BAIL_S, BAIL_R, CAP_S, RS_PCT, SCR = 0.02, 120, 0.5, 600, 0.02, 0.15
REGLAS = ["V2", "RS30", "RS60", "RS90", "NR", "NR½", "RS60+NR"]


def velas(sym, d, cache={}):
    key = (sym, d)
    if key not in cache:
        f = R2.T10 / f"{d}_{sym}.pkl"
        if not f.exists():
            cache[key] = []
        else:
            b = pickle.loads(f.read_bytes())["b"]
            cache[key] = [(R2.tparse(k), *b[k][:5]) for k in sorted(b)]
    return cache[key]


def redondo(fill):
    step = 0.5 if fill < 10 else 1.0
    return math.ceil(fill * (1 + RS_PCT) / step - 1e-9) * step - 0.03


def salir(bs, k, fill, stop, rs=None, nr=False):
    """Devuelve (precio, tiempo de salida, motivo). Misma mecanica que ross_v2.sim."""
    r = fill - stop
    t0 = bs[k][0]
    tgt = redondo(fill) if nr else None
    if tgt is not None and tgt >= fill + 2 * r:
        tgt = None
    if bs[k][4] <= stop:
        return bs[k][4] - SLIP, bs[k][0], "Stop"
    cur, armed, bailed, peak, rs_done = stop, False, False, bs[k][2], False
    for m in range(k + 1, len(bs)):
        t, o, h, l, c, _v = bs[m]
        if (t - bs[m - 1][0]).total_seconds() > 300:
            return bs[m - 1][4] - SLIP, bs[m - 1][0], "Fin ventana"
        if l <= cur:
            return min(cur, o) - SLIP, t, ("Breakeven" if armed else "Stop")
        if tgt is not None and h >= tgt:
            return max(tgt, o), t, "Numero redondo"
        peak = max(peak, h)
        if not armed and peak >= fill + r:
            armed, cur = True, max(cur, fill)
        if armed and c < bs[m - 1][3]:
            return c - SLIP, t, "Spike"
        secs = (t - t0).total_seconds()
        if rs and not rs_done and secs >= rs:
            rs_done = True
            if peak < fill * (1 + RS_PCT):
                return c - SLIP, t, f"No rompe {rs}s"
        if not bailed and secs >= BAIL_S:
            bailed = True
            if not armed and peak < fill + BAIL_R * r:
                return c - SLIP, t, "Bailout 2 min"
        if secs >= CAP_S:
            return c - SLIP, t, "Tiempo 10 min"
    return bs[-1][4] - SLIP, bs[-1][0], "Fin datos"


def resimular(x):
    bs = velas(x["Ticker"], x["Fecha"])
    k = next((i for i, b in enumerate(bs) if b[0] >= x["_t_in"]), None)
    if k is None or abs((bs[k][0] - x["_t_in"]).total_seconds()) > 10:
        return None
    fill = x["Entrada"]
    stop = round(fill * 0.9, 4)
    r = fill - stop
    R0 = x["R"]
    sh = abs(x["$"] / (R0 * r)) if abs(R0) >= 0.02 else min(500 / r, 25000 / fill)
    out = {}
    for g, kw in (("V2", {}), ("RS30", {"rs": 30}), ("RS60", {"rs": 60}), ("RS90", {"rs": 90}), ("NR", {"nr": True}),
                  ("RS60+NR", {"rs": 60, "nr": True})):
        px, t, why = salir(bs, k, fill, stop, **kw)
        out[g] = ((px - fill) / r, sh * (px - fill), t, why)
    a, b = out["NR"], out["V2"]
    out["NR½"] = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, max(a[2], b[2]), "Mitad NR / mitad V2")
    return out


def elegir(trades, g, re_scr=False):
    sel, perd, libre, ult = [], 0, None, {}
    for x in sorted(trades, key=lambda z: z["_t_in"]):
        s = x["Ticker"]
        if s in ult and not (re_scr and abs(ult[s]) <= SCR):
            continue
        if libre is not None and x["_t_in"] < libre:
            continue
        if perd >= 3:
            break
        R, usd, t_out, _ = x["sim"][g]
        sel.append((x, R, usd))
        ult[s] = R
        libre = t_out
        perd = perd + 1 if R < 0 else 0
    return sel


def main():
    sin, cal = 0, []
    byday = defaultdict(list)
    for p in PERS:
        for x in pickle.loads((HERE / f"brutos_v2_{p}.pkl").read_bytes()):
            x["R"], x["$"], x["Entrada"] = float(x["R"]), float(x["$"]), float(x["Entrada"])
            sim = resimular(x)
            if sim is None:
                sin += 1
                continue
            x["sim"], x["per"] = sim, p
            cal.append(abs(sim["V2"][0] - x["R"]))
            byday[(p, x["Fecha"])].append(x)
    n = len(cal)
    print(f"Senales brutas re-simuladas: {n} (sin velas 10s: {sin}). Calibracion replica V2 vs bruto: "
          f"{sum(c <= 0.05 for c in cal) / n:.0%} dentro de 0.05R, {sum(c <= 0.25 for c in cal) / n:.0%} dentro de 0.25R")
    res = {}
    for g in REGLAS + ["RS60+NR+RE"]:
        gg = "RS60+NR" if g == "RS60+NR+RE" else g
        res[g] = [(x["per"], x, R, usd) for key in sorted(byday)
                  for (x, R, usd) in elegir(byday[key], gg, re_scr=(g == "RS60+NR+RE"))]
    print(f"\nReglas del bot en paper (sin re-entradas, 1 posicion, 3 perdidas = fin). $500 por R.")
    print(f"{'Regla':11} | " + " | ".join(f"{p:>21}" for p in PERS) + f" | {'TOTAL':>32}")
    for g, xs in res.items():
        cel = []
        for p in PERS + ("TOTAL",):
            ys = xs if p == "TOTAL" else [y for y in xs if y[0] == p]
            if not ys:
                cel.append("-")
                continue
            s = f"{len(ys):4} {sum(y[2] for y in ys) / len(ys):+.3f}R ${sum(y[3] for y in ys):>+8,.0f}"
            cel.append(s + (f" {sum(y[2] > 0 for y in ys) / len(ys):.0%}g" if p == "TOTAL" else ""))
        print(f"{g:11} | " + " | ".join(f"{c:>21}" for c in cel[:-1]) + f" | {cel[-1]:>32}")
    # mismos trades que eligio V2, con cada salida (efecto puro de la salida, sin cambio de seleccion)
    base = [x for (_, x, _, _) in res["V2"]]
    print(f"\nMismos {len(base)} trades que elige V2, solo cambia la salida (contra V2):")
    print(f"{'Regla':11} | {'R prom':>7} | {'$':>9} | ganadores V2 >=+1R achicados a < mitad | perdedores V2 salvados")
    for g in REGLAS[1:]:
        tot_r = sum(x["sim"][g][0] for x in base) / len(base)
        tot_u = sum(x["sim"][g][1] for x in base)
        gan = [x for x in base if x["sim"]["V2"][0] >= 1]
        cort = [x for x in gan if x["sim"][g][0] < x["sim"]["V2"][0] / 2]
        perd = [x for x in base if x["sim"]["V2"][0] < 0]
        salv = [x for x in perd if x["sim"][g][0] > x["sim"]["V2"][0] + 0.1]
        print(f"{g:11} | {tot_r:+.3f}R | ${tot_u:>+8,.0f} | {len(cort):3} de {len(gan)} "
              f"(${sum(x['sim'][g][1] - x['sim']['V2'][1] for x in cort):+,.0f}) | {len(salv):4} de {len(perd)} "
              f"(${sum(x['sim'][g][1] - x['sim']['V2'][1] for x in salv):+,.0f})")
    print("\nPor que salen (mismos trades V2):")
    for g in ("RS60", "NR", "RS60+NR"):
        cnt = defaultdict(lambda: [0, 0.0])
        for x in base:
            w = x["sim"][g][3]
            cnt[w][0] += 1
            cnt[w][1] += x["sim"][g][0]
        print(f"  {g:8} " + " | ".join(f"{w} {c[0]} ({c[1] / c[0]:+.2f}R)" for w, c in
                                     sorted(cnt.items(), key=lambda z: -z[1][0])))


if __name__ == "__main__":
    main()
