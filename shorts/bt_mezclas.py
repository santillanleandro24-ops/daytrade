"""Mezclas M1-M5 de shorts/PLAN.md (familia 'vender el rebote sobrecomprado en baja'). SOLO LECTURA.
Uso: python -u shorts/bt_mezclas.py -> reportes/shorts_mezclas.txt"""
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bt_etfs as BE  # noqa: E402
import comun as K  # noqa: E402
import datos as DT  # noqa: E402

OTROS = ["XLK", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLB", "XLU", "SMH", "XBI", "KRE", "XHB", "XRT"]


def ind(o, h, l, c):
    s5, s200 = K.sma(c, 5), K.sma(c, 200)
    r2 = K.rsi(c, 2)
    ibs = (c - l) / np.maximum(h - l, 1e-9)
    up = np.r_[False, c[1:] > c[:-1]]
    up3 = np.r_[[False] * 3, (c[3:] > c[2:-1]) & (c[2:-1] > c[1:-2]) & (c[1:-2] > c[:-3])]
    return s5, s200, r2, ibs, up, up3


def S1(o, h, l, c):
    s5, s200, r2, ibs, up, up3 = ind(o, h, l, c)
    return (c < s200) & (r2 > 90), lambda i, j: c[j] < s5[j], 20


def S3b(o, h, l, c):
    s5, s200, r2, ibs, up, up3 = ind(o, h, l, c)
    return (c < s200) & (ibs > 0.85) & up, lambda i, j: ibs[j] < 0.2, 5


def S4(o, h, l, c):
    s5, s200, r2, ibs, up, up3 = ind(o, h, l, c)
    return (c < s200) & up3, lambda i, j: c[j] < s5[j], 20


def M1(o, h, l, c):
    s5, s200, r2, ibs, up, up3 = ind(o, h, l, c)
    votos = (r2 > 90).astype(int) + ((ibs > 0.85) & up).astype(int) + up3.astype(int)
    return (c < s200) & (votos >= 2), lambda i, j: c[j] < s5[j] or ibs[j] < 0.2, 10


def M3(o, h, l, c):
    s5, s200, r2, ibs, up, up3 = ind(o, h, l, c)
    return (c < s200) & (ibs > 0.85) & up, lambda i, j: ibs[j] < 0.2 or c[j] > h[i] * 1.03, 5


def main():
    E = DT.etfs()
    out = []
    pr = lambda s: (print(s, flush=True), out.append(s))  # noqa: E731
    pr("=== M1 consenso 2 de 3 (indices) ===")
    BE.s_etf(E, "M1 consenso", M1, out)
    pr("\n=== M2 S3b solo con QQQ < SMA200 ===")
    qd, *_, qc, _ = K.arr(E["QQQ"])
    qs = K.sma(qc, 200)
    qbaj = {d: c_ < s_ for d, c_, s_ in zip(qd, qc, qs)}

    def M2(o, h, l, c, d=None):
        sig, sale, tope = S3b(o, h, l, c)
        return sig, sale, tope
    tr = []
    for s in BE.IDX:
        d, o, h, l, c, v = K.arr(E[s])
        sig, sale, tope = S3b(o, h, l, c)
        sig = sig & np.array([qbaj.get(x, False) for x in d])
        tr += BE.corrida(d, o, h, l, c, sig, sale, tope, s)
    K.resumen(tr, "M2 S3b + QQQ < SMA200", out)
    pr("\n=== M3 S3b con stop catastrofico (cierre > max senal x1.03) ===")
    BE.s_etf(E, "M3 S3b + stop 3%", M3, out)
    pr("\n=== M4 TRANSFERENCIA a 14 ETFs no usados (reglas sin cambios) ===")
    for nom, f in (("S1 RSI2>90", S1), ("S3b IBS", S3b), ("S4 3 subas", S4), ("M1 consenso", M1)):
        BE.s_etf(E, f"M4 {nom} en sectores/industrias", f, out, syms=OTROS)
    pr("\n=== M5 cartera S1+S3b+S4 en indices, solo NERVIOSO, $10k por senal, 1 posicion por ETF ===")
    R = K.reg()
    pos = []
    for s in BE.IDX:
        d, o, h, l, c, v = K.arr(E[s])
        sigs = []
        for f in (S1, S3b, S4):
            sig, sale, tope = f(o, h, l, c)
            for t in BE.corrida(d, o, h, l, c, sig, sale, tope, s):
                if R.get(t[0]) == "NERVIOSO":
                    sigs.append((t[0], t[3], t[2]))
        sigs.sort()
        libre = ""
        ix = {x: k for k, x in enumerate(d)}
        for f0, n, r in sigs:
            if f0 <= libre:
                continue
            fin = d[min(ix[f0] + n, len(d) - 1)]
            pos.append((f0, fin, s, r))
            libre = fin
    pos.sort(key=lambda x: x[1])
    por = defaultdict(list)
    for f0, fin, s, r in pos:
        por[fin[:4]].append(r * 10000)
    eq = np.cumsum([r * 10000 for *_, r in pos])
    dd = (eq - np.maximum.accumulate(eq)).min() if len(eq) else 0
    pr(f"  {len(pos)} trades, total ${eq[-1]:+,.0f}, peor caida acumulada ${dd:,.0f}, peor trade "
       f"${min(r for *_, r in pos) * 10000:+,.0f}")
    for y in sorted(por):
        pr(f"   {y}: {len(por[y]):3d} trades ${sum(por[y]):+8,.0f}  win {np.mean([x > 0 for x in por[y]]) * 100:3.0f}%")
    (K.D / "reportes" / "shorts_mezclas.txt").write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    main()
