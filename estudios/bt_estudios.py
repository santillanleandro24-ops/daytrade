"""Anomalias documentadas en estudios, pedido de Lean 02/12/2026 ("proba las reglas de estudios"). SOLO LECTURA.
Reglas fijadas ANTES de mirar resultados (sin optimizar). Datos diarios SIP ajustados (Alpaca, desde 2016).
 1. Fin de mes (Ariel 1987; McConnell & Xu 2008): SPY desde el cierre del anteultimo dia habil del mes hasta el
    cierre del 3er dia habil del mes siguiente (4 dias). Resto del tiempo en cash.
 2. Retorno nocturno (Cliff, Cooper & Gulen 2008): SPY/QQQ compra al cierre, vende a la apertura. Costo 0.01%/lado.
 3a. Momentum de sectores (Moskowitz & Grinblatt 1999): cada fin de mes, top 3 de los 9 SPDR sectoriales originales por
    retorno 12 meses saltando el ultimo (12-1); se mantiene un mes. Costo 0.05% por rebalanceo.
 3b. Dual momentum GEM (Antonacci 2014): si SPY 12m > BIL 12m -> el mejor de SPY/EFA a 12m; si no -> AGG. Mensual.
 4. Deriva post-gap ("PEAD" aproximado; Chan, Jegadeesh & Lakonishok 1996): accion liquida (precio >= $5, $vol 20d
    >= $10M) con gap de apertura >= +5% y volumen >= 3x el promedio 20d -> compra al cierre de ese dia, vende 20 dias
    habiles despues. Exceso vs QQQ. Espejo para gap <= -5% (deberia seguir bajando). 2023-06 a 2026-11, incluye deslistadas.
 5. Reversion semanal (Lehmann 1990; Jegadeesh 1990): cada viernes, las 20 acciones liquidas (precio >= $5, $vol 20d
    >= $20M) que mas cayeron en 5 dias; se mantienen 1 semana. Exceso vs promedio del universo liquido. Costo 0.1%.
Uso: python -u estudios/bt_estudios.py
"""
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import requests

D = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(D)); sys.path.insert(0, str(D / "qull")); sys.path.insert(0, str(D / "aziz"))
import alpaca_common as A  # noqa: E402

A.load_env()
H = A.headers()
_cache = {}


def bars(sym):
    if sym in _cache:
        return _cache[sym]
    out, tok = [], None
    while True:
        p = {"timeframe": "1Day", "start": "2015-01-01", "end": "2026-12-01", "feed": "sip", "adjustment": "all",
             "limit": 10000}
        if tok:
            p["page_token"] = tok
        j = requests.get(f"{A.DATA_URL}/v2/stocks/{sym}/bars", params=p, headers=H, timeout=30).json()
        out += j.get("bars") or []
        tok = j.get("next_page_token")
        if not tok:
            break
    r = {x["t"][:10]: (x["o"], x["c"]) for x in out}
    _cache[sym] = r
    return r


def stats(dret, nombre, ref=None):
    """dret: {fecha: retorno diario}. Imprime total, CAGR, maxDD, Sharpe, anios positivos y tiempo invertido."""
    ds = sorted(dret)
    r = np.array([dret[d] for d in ds])
    eq = np.cumprod(1 + r)
    years = len(r) / 252
    dd = (eq / np.maximum.accumulate(eq) - 1).min()
    sh = r.mean() / r.std() * np.sqrt(252) if r.std() else 0
    por = defaultdict(list)
    for d, x in zip(ds, r):
        por[d[:4]].append(x)
    anual = {y: np.prod(1 + np.array(v)) - 1 for y, v in por.items()}
    inv = np.mean(r != 0)
    print(f"{nombre:34s} total {eq[-1] - 1:+7.0%}  CAGR {eq[-1] ** (1 / years) - 1:+6.1%}  maxDD {dd:6.1%}  "
          f"Sharpe {sh:4.2f}  invertido {inv:4.0%}  anios+ {sum(v > 0 for v in anual.values())}/{len(anual)}")
    print(" " * 36 + "  ".join(f"{y[2:]}:{v:+.0%}" for y, v in sorted(anual.items())))


def diario(sym):
    b = bars(sym)
    ds = sorted(b)
    return ds, {ds[i]: b[ds[i]][1] / b[ds[i - 1]][1] - 1 for i in range(1, len(ds))}


def fin_de_mes():
    ds, ret = diario("SPY")
    ds = [d for d in ds if d >= "2016-01-01"]
    mes = defaultdict(list)
    for d in ds:
        mes[d[:7]].append(d)
    dentro = set()
    meses = sorted(mes)
    for k, m in enumerate(meses):
        xs = mes[m]
        dentro |= set(xs[-1:])  # el ultimo dia: retorno del anteultimo cierre al ultimo cierre
        if k + 1 < len(meses):
            dentro |= set(mes[meses[k + 1]][:3])
    s = {d: (ret[d] if d in dentro else 0.0) for d in ds if d in ret}
    stats({d: ret[d] for d in ds if d in ret}, "SPY comprar y mantener")
    stats(s, "1. Fin de mes (4 dias/mes)")
    a = [ret[d] for d in ds if d in dentro and d in ret]
    b = [ret[d] for d in ds if d not in dentro and d in ret]
    print(f"   retorno medio por dia: fin de mes {np.mean(a) * 100:+.3f}% (n={len(a)}) vs resto {np.mean(b) * 100:+.3f}% (n={len(b)})")


def nocturno():
    for sym in ("SPY", "QQQ"):
        b = bars(sym)
        ds = [d for d in sorted(b) if d >= "2016-01-01"]
        on = {ds[i]: b[ds[i]][0] / b[ds[i - 1]][1] - 1 - 0.0002 for i in range(1, len(ds))}
        intra = {d: b[d][1] / b[d][0] - 1 for d in ds}
        stats(on, f"2. {sym} solo de noche (cierre->apertura)")
        stats(intra, f"   {sym} solo de dia (apertura->cierre)")


def mensual(syms):
    ds = sorted(set.intersection(*[set(bars(s)) for s in syms]))
    fin = [ds[i] for i in range(len(ds) - 1) if ds[i][:7] != ds[i + 1][:7]]
    return ds, fin


def sectores():
    S = ["XLK", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLB", "XLU"]
    ds, fin = mensual(S + ["SPY"])
    c = {s: bars(s) for s in S + ["SPY"]}
    out, hold = {}, None
    k = {d: i for i, d in enumerate(ds)}
    for i in range(1, len(ds)):
        d, p = ds[i], ds[i - 1]
        if hold and d >= "2016-01-01":
            out[d] = np.mean([c[s][d][1] / c[s][p][1] - 1 for s in hold])
        if p in fin and k[p] >= 252:
            j12, j1 = ds[k[p] - 252], ds[k[p] - 21]
            rk = sorted(S, key=lambda s: c[s][j1][1] / c[s][j12][1], reverse=True)[:3]
            if hold != rk and d in out:
                out[d] -= 0.0005
            hold = rk
    stats(out, "3a. Momentum sectores top 3 (12-1)")
    ew = {ds[i]: np.mean([c[s][ds[i]][1] / c[s][ds[i - 1]][1] - 1 for s in S]) for i in range(1, len(ds)) if ds[i] >= "2016-01-01"}
    stats(ew, "    los 9 sectores iguales (referencia)")


def gem():
    S = ["SPY", "EFA", "AGG", "BIL"]
    ds, fin = mensual(S)
    c = {s: bars(s) for s in S}
    k = {d: i for i, d in enumerate(ds)}
    out, hold = {}, None
    for i in range(1, len(ds)):
        d, p = ds[i], ds[i - 1]
        if hold and d >= "2016-01-01":
            out[d] = c[hold][d][1] / c[hold][p][1] - 1
        if p in fin and k[p] >= 252:
            r12 = {s: c[s][p][1] / c[s][ds[k[p] - 252]][1] - 1 for s in S}
            new = (max(("SPY", "EFA"), key=lambda s: r12[s])) if r12["SPY"] > r12["BIL"] else "AGG"
            if new != hold and d in out:
                out[d] -= 0.0005
            hold = new
    stats(out, "3b. Dual momentum GEM (SPY/EFA/AGG)")


def eventos_universo():
    import datos as Q
    dd = Q.full()
    qqq = bars("QQQ")
    res = {"gap arriba": [], "gap abajo": []}
    for s, xs in dd.items():
        if len(xs) < 60:
            continue
        d = [x[0] for x in xs]
        o, c, v = (np.array([x[k] for x in xs], dtype=float) for k in (1, 4, 5))
        for i in range(21, len(xs) - 20):
            avgv = v[i - 20:i].mean()
            if c[i - 1] < 5 or (c[i - 20:i] * v[i - 20:i]).mean() < 1e7 or v[i] < 3 * avgv:
                continue
            g = o[i] / c[i - 1] - 1
            if abs(g) < 0.05:
                continue
            d0, d1 = d[i], d[i + 20]
            if d0 not in qqq or d1 not in qqq:
                continue
            r = c[i + 20] / c[i] - 1
            m = qqq[d1][1] / qqq[d0][1] - 1
            res["gap arriba" if g > 0 else "gap abajo"].append((d0, r - m - 0.001))
    P = [("2023 H2", "2023-07", "2023-12-31"), ("2024", "2024", "2024-12-31"), ("2025", "2025", "2025-12-31"),
         ("2026", "2026", "2026-12-31")]
    for k, xs in res.items():
        f = []
        for nom, a, b in P:
            z = [r for d, r in xs if a <= d <= b]
            if z:
                f.append(f"{nom}: {len(z)} ev {np.mean(z) * 100:+.2f}% (mediana {np.median(z) * 100:+.2f}%)")
        print(f"4. Deriva 20d tras {k:10s} exceso vs QQQ | " + " | ".join(f))


def reversion_semanal():
    import datos as Q
    dd = Q.full()
    fechas = sorted({x[0] for xs in dd.values() for x in xs})
    viernes = [fechas[i] for i in range(len(fechas) - 1)
               if np.datetime64(fechas[i + 1]) - np.datetime64(fechas[i]) > np.timedelta64(1, "D")]
    idx = {}
    for s, xs in dd.items():
        idx[s] = {x[0]: k for k, x in enumerate(xs)}
    sem = []
    for a, b in zip(viernes, viernes[1:]):
        rows = []
        for s, xs in dd.items():
            k = idx[s].get(a)
            k2 = idx[s].get(b)
            if k is None or k2 is None or k < 20:
                continue
            c = xs[k][4]
            if c < 5 or np.mean([x[4] * x[5] for x in xs[k - 19:k + 1]]) < 2e7:
                continue
            rows.append((c / xs[k - 5][4] - 1, xs[k2][4] / c - 1))
        if len(rows) < 100:
            continue
        rows.sort()
        perd = np.mean([r for _, r in rows[:20]]) - 0.001
        sem.append((b, perd - np.mean([r for _, r in rows])))
    P = [("2023 H2", "2023-07", "2023-12-31"), ("2024", "2024", "2024-12-31"), ("2025", "2025", "2025-12-31"),
         ("2026", "2026", "2026-12-31")]
    f = []
    for nom, a, b in P:
        z = [r for d, r in sem if a <= d <= b]
        if z:
            f.append(f"{nom}: {len(z)} sem {np.mean(z) * 100:+.2f}%/sem (sem+ {np.mean([x > 0 for x in z]) * 100:.0f}%)")
    print("5. Reversion semanal (20 peores) exceso vs universo | " + " | ".join(f))


if __name__ == "__main__":
    print("=== ETFs 2016-2026 ===")
    fin_de_mes()
    nocturno()
    sectores()
    gem()
    print("\n=== Universo de acciones 2023-06 a 2026-11 (incluye deslistadas) ===")
    eventos_universo()
    reversion_semanal()
