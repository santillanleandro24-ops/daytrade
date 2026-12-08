"""S1-S8 de shorts/PLAN.md: shorts en ETFs diarios (2018-2026, regimen HMM). SOLO LECTURA.
Uso: python -u shorts/bt_etfs.py  -> reportes/shorts_etfs.txt"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comun as K  # noqa: E402
import datos as DT  # noqa: E402

COSTO = 0.0004
IDX = ("SPY", "QQQ", "IWM", "DIA")
SECT = ["XLK", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLB", "XLU"]


def corrida(d, o, h, l, c, sig, sale, tope, sym):
    """short al cierre de i si sig[i]; sale al cierre de j si sale(i, j) o j - i == tope. Uno a la vez."""
    tr, libre = [], -1
    for i in range(len(c) - 1):
        if i <= libre or not sig[i] or d[i] < "2018-01-04":
            continue
        j = i + 1
        while j < len(c) - 1 and not sale(i, j) and j - i < tope:
            j += 1
        r = (c[i] - c[j]) / c[i] - COSTO - 0.005 * (j - i) / 252
        tr.append((d[i], sym, r, j - i))
        libre = j
    return tr


def s_etf(E, nombre, armar, out, syms=IDX):
    tr = []
    for s in syms:
        d, o, h, l, c, v = K.arr(E[s])
        sig, sale, tope = armar(o, h, l, c)
        tr += corrida(d, o, h, l, c, sig, sale, tope, s)
    v = K.resumen(tr, nombre, out)
    for s in syms:
        x = [t for t in tr if t[1] == s and K.reg().get(t[0]) == "NERVIOSO"]
        if x:
            out.append(f"     {s} NERV n={len(x)} {np.mean([t[2] for t in x]) * 100:+.2f}%")
    return v


def main():
    E = DT.etfs()
    out = []
    pr = lambda s: (print(s, flush=True), out.append(s))  # noqa: E731

    pr("=== B0 referencia: short al cierre, cubre al cierre siguiente, TODOS los dias (beta pura) ===")
    for tope in (1, 5):
        s_etf(E, f"B0 short {tope} dia(s) cada dia", lambda o, h, l, c, t=tope: (np.ones(len(c), bool), lambda i, j: False, t), out)

    pr("\n=== S1 RSI2 short (cierre < SMA200) ===")
    for thr in (90, 95):
        def a(o, h, l, c, thr=thr):
            r, s5, s200 = K.rsi(c, 2), K.sma(c, 5), K.sma(c, 200)
            return (c < s200) & (r > thr), lambda i, j: c[j] < s5[j], 20
        s_etf(E, f"S1 RSI2 > {thr}, cubre cierre < SMA5", a, out)
    def a(o, h, l, c):  # sin filtro SMA200
        r, s5 = K.rsi(c, 2), K.sma(c, 5)
        return r > 95, lambda i, j: c[j] < s5[j], 20
    s_etf(E, "S1b RSI2 > 95 SIN filtro SMA200", a, out)

    pr("\n=== S2 Double 7s short ===")
    def a(o, h, l, c):
        s200 = K.sma(c, 200)
        mx = np.array([c[max(0, i - 6):i + 1].max() for i in range(len(c))])
        mn = np.array([c[max(0, i - 6):i + 1].min() for i in range(len(c))])
        return (c < s200) & (c >= mx), lambda i, j: c[j] <= mn[j], 20
    s_etf(E, "S2 Double 7s", a, out)

    pr("\n=== S3 IBS short ===")
    for var in ("a", "b"):
        def a(o, h, l, c, var=var):
            s200 = K.sma(c, 200)
            ibs = (c - l) / np.maximum(h - l, 1e-9)
            up = np.r_[False, c[1:] > c[:-1]]
            sig = (c < s200) & (ibs > 0.85) & up
            if var == "a":
                return sig, lambda i, j: True, 1
            return sig, lambda i, j: ibs[j] < 0.2, 5
        s_etf(E, f"S3{var} IBS > 0.85 {'1 dia' if var == 'a' else 'IBS<0.2 o 5 dias'}", a, out)

    pr("\n=== S4 3 dias arriba ===")
    def a(o, h, l, c):
        s200, s5 = K.sma(c, 200), K.sma(c, 5)
        up3 = np.r_[[False] * 3, (c[3:] > c[2:-1]) & (c[2:-1] > c[1:-2]) & (c[1:-2] > c[:-3])]
        return (c < s200) & up3, lambda i, j: c[j] < s5[j], 20
    s_etf(E, "S4 3 subas seguidas bajo SMA200", a, out)

    pr("\n=== S5 Rebote muerto a SMA20 ===")
    def a(o, h, l, c):
        s20, s50 = K.sma(c, 20), K.sma(c, 50)
        s50b = np.r_[[np.nan] * 10, s50[:-10]]
        prev3 = np.r_[[False] * 3, (c[2:-1] < s20[2:-1]) & (c[1:-2] < s20[1:-2]) & (c[:-3] < s20[:-3])]
        sig = (c < s50) & (s50 < s50b) & (h >= s20) & (c < s20) & prev3
        return sig, lambda i, j: c[j] > h[i], 10
    s_etf(E, "S5 rebote a SMA20 fallido", a, out)

    pr("\n=== S6 Donchian 20/10 ===")
    def a(o, h, l, c):
        lo20 = np.r_[[np.nan] * 20, [l[i - 20:i].min() for i in range(20, len(c))]]
        hi10 = np.r_[[np.nan] * 10, [h[i - 10:i].max() for i in range(10, len(c))]]
        return c < lo20, lambda i, j: c[j] > hi10[j], 60
    s_etf(E, "S6 Donchian cierre < min 20d, cubre > max 10d", a, out)

    pr("\n=== S7 Momentum temporal (viernes) ===")
    def a(o, h, l, c, d=None):
        return None
    tr = []
    for s in IDX:
        d, o, h, l, c, v = K.arr(E[s])
        s200 = K.sma(c, 200)
        vie = [i for i in range(len(d) - 1) if np.datetime64(d[i + 1]) - np.datetime64(d[i]) > np.timedelta64(1, "D")]
        for a_, b_ in zip(vie, vie[1:]):
            if a_ < 130 or d[a_] < "2018-01-04":
                continue
            if c[a_] / c[a_ - 126] - 1 < 0 and c[a_] < s200[a_]:
                tr.append((d[a_], s, (c[a_] - c[b_]) / c[a_] - COSTO / 4, b_ - a_))
    K.resumen(tr, "S7 TSMOM short semanal (6m<0 y < SMA200)", out)

    pr("\n=== S8 Sectores debiles con SPY < SMA200 ===")
    for filtro in ("SPY<SMA200", "siempre"):
        tr = []
        dS = {s: K.arr(E[s]) for s in SECT + ["SPY"]}
        d0 = dS["SPY"][0]
        ix = {s: {x: k for k, x in enumerate(dS[s][0])} for s in dS}
        cs = dS["SPY"][4]
        s200 = K.sma(cs, 200)
        vie = [i for i in range(len(d0) - 1) if np.datetime64(d0[i + 1]) - np.datetime64(d0[i]) > np.timedelta64(1, "D")]
        for a_, b_ in zip(vie, vie[1:]):
            if a_ < 70 or d0[a_] < "2018-01-04":
                continue
            if filtro == "SPY<SMA200" and not cs[a_] < s200[a_]:
                continue
            fa, fb, f63 = d0[a_], d0[b_], d0[a_ - 63]
            rk = sorted(SECT, key=lambda s: dS[s][4][ix[s][fa]] / dS[s][4][ix[s][f63]])[:2]
            for s in rk:
                ca, cb = dS[s][4][ix[s][fa]], dS[s][4][ix[s][fb]]
                ex = (ca - cb) / ca - (cs[a_] - cs[b_]) / cs[a_]
                tr.append((fa, s, (ca - cb) / ca - COSTO, b_ - a_, ex))
        K.resumen(tr, f"S8 2 sectores mas debiles 63d, 1 semana ({filtro}); exQQQ = exceso vs SPY", out)

    (K.D / "reportes" / "shorts_etfs.txt").write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    main()
