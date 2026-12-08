"""Utilidades comunes de la busqueda de shorts (ver shorts/PLAN.md). SOLO LECTURA."""
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

D = Path(__file__).resolve().parents[1]
for p in ("shortgap", ""):
    sys.path.insert(0, str(D / p))

EPIS = [("E1 2018", "2018-01-01", "2018-12-31"), ("E2 19-20", "2019-01-01", "2020-12-31"),
        ("E3 21-22", "2021-01-01", "2022-12-31"), ("E4 23-26", "2023-01-01", "2026-12-31")]
_REG = None


def reg():
    global _REG
    if _REG is None:
        import backtest as SG
        _REG = SG.regimes()
    return _REG


def arr(xs):
    d = [x[0] for x in xs]
    o, h, l, c, v = (np.array([x[k] for x in xs], dtype=float) for k in range(1, 6))
    return d, o, h, l, c, v


def sma(c, n):
    s = np.full(len(c), np.nan)
    if len(c) >= n:
        cs = np.cumsum(np.insert(c, 0, 0.0))
        s[n - 1:] = (cs[n:] - cs[:-n]) / n
    return s


def rsi(c, n=2):
    d = np.diff(c, prepend=c[0])
    up, dn = np.maximum(d, 0), np.maximum(-d, 0)
    au, ad = np.zeros(len(c)), np.zeros(len(c))
    for i in range(1, len(c)):
        au[i] = (au[i - 1] * (n - 1) + up[i]) / n
        ad[i] = (ad[i - 1] * (n - 1) + dn[i]) / n
    return 100 - 100 / (1 + au / np.maximum(ad, 1e-12))


def epi(d):
    for nom, a, b in EPIS:
        if a <= d[:10] <= b:
            return nom
    return None


def tstat_cluster(tr):
    """t-stat agrupando por fecha de senal (promedio por dia)."""
    by = defaultdict(list)
    for t in tr:
        by[t[0][:10]].append(t[2])
    x = np.array([np.mean(v) for v in by.values()])
    if len(x) < 3 or x.std(ddof=1) == 0:
        return 0.0, len(x)
    return x.mean() / (x.std(ddof=1) / np.sqrt(len(x))), len(x)


def resumen(tr, nombre, out=None, minimo=5):
    """tr: lista de (fecha_senal, sym, ret_neto, dias[, exceso]). Devuelve dict con el veredicto.
    Imprime: todos los dias y solo NERVIOSO, por episodio (n, % medio, win%)."""
    R = reg()
    lineas = []
    veredicto = {}
    for filtro, f in (("TODOS", lambda d: True), ("NERVIOSO", lambda d: R.get(d[:10]) == "NERVIOSO"),
                      ("no NERV", lambda d: R.get(d[:10]) in ("CALMO", "NORMAL"))):
        sub = [t for t in tr if f(t[0])]
        partes, pos, val = [], 0, 0
        for nom, a, b in EPIS:
            x = [t[2] for t in sub if a <= t[0][:10] <= b]
            if x:
                partes.append(f"{nom}: {len(x):4d} {np.mean(x) * 100:+6.2f}% w{np.mean([v > 0 for v in x]) * 100:3.0f}")
                if len(x) >= minimo:
                    val += 1
                    pos += np.mean(x) > 0
            else:
                partes.append(f"{nom}:    -")
        x = [t[2] for t in sub]
        ts, nd = tstat_cluster(sub)
        tot = f"TOT {len(x):5d} {np.mean(x) * 100 if x else 0:+6.2f}% t{ts:+5.1f}"
        ex = [t[4] for t in sub if len(t) > 4 and t[4] is not None]
        if ex:
            tot += f" exQQQ {np.mean(ex) * 100:+5.2f}%"
        lineas.append(f"  {filtro:8s} {tot} | " + " | ".join(partes))
        if filtro == "NERVIOSO":
            veredicto = {"n": len(x), "media": np.mean(x) if x else 0, "t": ts, "epi_pos": pos, "epi_val": val,
                         "ex": np.mean(ex) if ex else None}
    ok = veredicto["epi_pos"] >= 3 and veredicto["t"] >= 2.0
    if veredicto.get("ex") is not None and veredicto["ex"] <= 0:
        ok = False
    veredicto["ok"] = ok
    cab = f"{nombre}  {'<<< PASA' if ok else ''}"
    txt = cab + "\n" + "\n".join(lineas)
    print(txt, flush=True)
    if out is not None:
        out.append(txt)
    return veredicto
