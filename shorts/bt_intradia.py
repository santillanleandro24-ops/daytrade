"""S9-S13 de shorts/PLAN.md: shorts intradia en QQQ/SPY/IWM con velas 5m RTH 2018-2026. SOLO LECTURA.
Resultado en % del precio de entrada (ganancia del short), costo 0.02% ida y vuelta.
Uso: python -u shorts/bt_intradia.py -> reportes/shorts_intradia.txt"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comun as K  # noqa: E402
import datos as DT  # noqa: E402

COSTO = 0.0002
SYMS = ("QQQ", "SPY", "IWM")


def dias(sym):
    X = DT.intradia(sym)
    ds = sorted(X)
    out = []
    for k in range(1, len(ds)):
        b, p = X[ds[k]], X[ds[k - 1]]
        if len(b) < 70 or not p or p[-1][0] < 950:
            continue  # dias cortos (medio dia) o datos incompletos
        out.append((ds[k], p[-1][4], b))
    return out


def en(b, minuto):
    return next((x for x in b if x[0] == minuto), None)


def salir(b, k0, stop, target=None):
    """recorre velas desde k0+1; stop primero (pesimista). Devuelve precio de salida."""
    for x in b[k0 + 1:]:
        m, o, h, l, c, v = x
        if h >= stop:
            return max(stop, o)
        if target is not None and l <= target:
            return min(target, o)
        if m >= 955:
            return c
    return b[-1][4]


def s9(sym, variante):
    tr = []
    for d, pc, b in dias(sym):
        x10, x1525, x1555 = en(b, 595), en(b, 925), en(b, 955)
        if not (x10 and x1525 and x1555):
            continue
        r = (x10[4] if variante == "gao" else x1525[4]) / pc - 1
        if r < 0:
            e = x1525[4]
            tr.append((d, sym, (e - x1555[4]) / e - COSTO, 0))
    return tr


def s10(sym, thr):
    tr = []
    for d, pc, b in dias(sym):
        f = b[0]
        if f[0] != 570 or f[1] / pc - 1 < thr or not f[4] < f[1]:
            continue
        e = f[4]
        px = salir(b, 0, f[2] + 0.01)
        tr.append((d, sym, (e - px) / e - COSTO, 0))
    return tr


def s11(sym):
    tr = []
    for d, pc, b in dias(sym):
        pv = vol = 0.0
        vw = []
        for x in b:
            pv += (x[2] + x[3] + x[4]) / 3 * x[5]
            vol += x[5]
            vw.append(pv / vol if vol else x[4])
        for k in range(6, len(b)):
            m = b[k][0]
            if m < 600 or m >= 900:
                continue
            if all(b[j][4] < vw[j] for j in range(k - 6, k)) and b[k][2] >= vw[k] and b[k][4] < vw[k]:
                e = b[k][4]
                st = b[k][2] * 1.0005
                px = salir(b, k, st, e - 2 * (st - e))
                tr.append((d, sym, (e - px) / e - COSTO, 0))
                break
    return tr


def s12(sym, thr):
    tr = []
    for d, pc, b in dias(sym):
        if b[0][0] != 570:
            continue
        k = next((i for i, x in enumerate(b) if x[0] == 595), None)
        if k is None:
            continue
        e = b[k][4]
        if e / b[0][1] - 1 > -thr:
            continue
        st = max(x[2] for x in b[:k + 1]) + 0.01
        px = salir(b, k, st)
        tr.append((d, sym, (e - px) / e - COSTO, 0))
    return tr


def s13(sym):
    noche, dia = [], []
    for d, pc, b in dias(sym):
        o, c = b[0][1], b[-1][4]
        noche.append((d, sym, (pc - o) / pc - COSTO, 0))
        dia.append((d, sym, (o - c) / o - COSTO, 0))
    return noche, dia


def main():
    out = []
    pr = lambda s: (print(s, flush=True), out.append(s))  # noqa: E731
    pr("=== S9 momentum intradia: short 15:30 -> 15:55 si el dia viene negativo ===")
    for var, nom in (("gao", "cierre previo->10:00 < 0"), ("balt", "cierre previo->15:30 < 0")):
        K.resumen(sum((s9(s, var) for s in SYMS), []), f"S9 {nom}", out)
    pr("\n=== S10 fade de gap arriba del indice (1a vela roja, stop maximo 1a vela, sale 15:55) ===")
    for thr in (0.003, 0.005, 0.008):
        K.resumen(sum((s10(s, thr) for s in SYMS), []), f"S10 gap >= +{thr * 100:.1f}%", out)
    pr("\n=== S11 rechazo de VWAP (target 2R / 15:55) ===")
    K.resumen(sum((s11(s) for s in SYMS), []), "S11 rechazo VWAP", out)
    pr("\n=== S12 arranque bajista 9:30->10:00 (stop maximo 9:30-10:00, sale 15:55) ===")
    for thr in (0.004, 0.007):
        K.resumen(sum((s12(s, thr) for s in SYMS), []), f"S12 caida >= {thr * 100:.1f}% a las 10:00", out)
    pr("\n=== S13 descomposicion (referencia) ===")
    n, d = [], []
    for s in SYMS:
        a, b = s13(s)
        n += a
        d += b
    K.resumen(n, "S13 short de NOCHE (cierre -> apertura)", out)
    K.resumen(d, "S13 short de DIA (apertura -> cierre)", out)
    (K.D / "reportes" / "shorts_intradia.txt").write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    main()
