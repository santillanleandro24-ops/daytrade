"""Qullamaggie (Kristjan Kullamagi) - breakout swing, pedido de Lean 02/12/2026 ("proba con uno de swing").
Fuente: su video "breakout setup explained with examples" (dObKg74ngoA) + su metodo publicado (stop LOD <= ADR).
SOLO LECTURA. Universo de data/aziz (incluye deslistadas), diarias split-ajustadas desde 2023-06.
Reglas mecanizadas:
 1. Liquidez: precio >= $3, volumen $ prom 20d >= $5M, ADR% (prom 20d de alto/bajo-1) >= 3.5%.
 2. Momentum: en algun dia de los ultimos 30 estuvo en el top 2% del universo por suba de 21, 63 o 126 dias.
 3. Consolidacion (al cierre previo, ventana W=10 dias): rango de 3 dias <= 1.5 ADR, minimos crecientes (min de
    los ultimos 5 >= min de los 5 anteriores), cierre > SMA20 y SMA20 subiendo, cierre >= 75% del maximo de 63d.
 4. Ruptura: compra cuando supera max(maximo de los W dias, maximo de los primeros 5 min) desde las 9:35 ET
    (velas 1m). Stop = minimo del dia hasta la vela de entrada. Si el riesgo > 1 ADR, no entra.
 5. Gestion: a los 3 dias vende 1/3 si esta en ganancia y sube el stop a breakeven; el resto sale en el primer
    cierre debajo de la SMA10. Stop intradia con velas diarias (gap: sale a la apertura).
 6. Mercado (variante): "momentum market" = QQQ con SMA10 > SMA20 y las dos subiendo.
Costo 0.1% ida y vuelta. Resultados en R; $ con riesgo $250 por trade (1% de $25k).
Uso: python -u qull/bt_breakout.py
"""
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "aziz"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import datos as Q  # noqa: E402
import datos_sip as DS  # noqa: E402

RIESGO, COSTO, W = 250.0, 0.001, 10
TIGHT = 1.5
PERIODOS = [("2025", "2025-01-01", "2025-12-31"), ("2026 ene-jun", "2026-01-01", "2026-06-30"),
            ("2026 jul-nov", "2026-07-01", "2026-12-31")]


def sma(x, n):
    c = np.cumsum(np.insert(x, 0, 0.0))
    out = np.full(len(x), np.nan)
    out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


def preparar():
    f = Q.C / "prep.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    dd = Q.full()
    S = {}
    for s, xs in dd.items():
        if len(xs) < 140:
            continue
        d = np.array([x[0] for x in xs])
        o, h, l, c, v = (np.array([x[i] for x in xs], dtype=float) for i in range(1, 6))
        adr = sma(h / np.maximum(l, 1e-9) - 1, 20)
        S[s] = dict(d=d, o=o, h=h, l=l, c=c, s10=sma(c, 10), s20=sma(c, 20), adr=adr, dv=sma(c * v, 20),
                    r21=c / np.roll(c, 21) - 1, r63=c / np.roll(c, 63) - 1, r126=c / np.roll(c, 126) - 1)
        for k in ("r21", "r63", "r126"):
            S[s][k][:int(k[1:])] = np.nan
    # percentiles cross-section por fecha (solo liquidas)
    fechas = sorted({x for s in S.values() for x in s["d"]})
    idx = {s: {x: i for i, x in enumerate(v["d"])} for s, v in S.items()}
    top = defaultdict(set)  # fecha -> simbolos en top 2% de algun horizonte
    for fch in fechas:
        rows = []
        for s, v in S.items():
            i = idx[s].get(fch)
            if i is None or v["c"][i] < 3 or not v["dv"][i] >= 5e6:
                continue
            rows.append((s, v["r21"][i], v["r63"][i], v["r126"][i]))
        for k in (1, 2, 3):
            xs = [(r[k], r[0]) for r in rows if r[k] == r[k]]
            if len(xs) < 100:
                continue
            xs.sort(reverse=True)
            top[fch] |= {s for _, s in xs[:max(1, len(xs) // 50)]}
    out = (S, idx, fechas, top)
    f.write_bytes(pickle.dumps(out))
    return out


def qqq_momentum():
    import pandas as pd
    b = pickle.loads((DS.D / "data" / "riley" / "QQQ_1m.pkl").read_bytes())
    df = pd.DataFrame(b, columns=["t", "o", "h", "l", "c", "v"])
    df["t"] = pd.to_datetime(df["t"], utc=True).dt.tz_convert("America/New_York")
    df = df[(df.t.dt.hour * 60 + df.t.dt.minute >= 570) & (df.t.dt.hour < 16)]
    c = df.groupby(df.t.dt.date).c.last()
    s10, s20 = c.rolling(10).mean(), c.rolling(20).mean()
    ok = (s10 > s20) & (s10 > s10.shift(1)) & (s20 > s20.shift(1))
    ok = ok.shift(1).fillna(False)  # estado al cierre PREVIO (sin mirar el dia de la entrada)
    return {str(k): bool(v) for k, v in ok.items()}


def candidatos(S, idx, fechas, top, adr_min=0.035):
    win = defaultdict(set)
    fi = {x: i for i, x in enumerate(fechas)}
    for fch in fechas:
        for s in top.get(fch, ()):
            win[s].add(fi[fch])
    out = defaultdict(list)
    for s, v in S.items():
        if s not in win:
            continue
        tops = sorted(win[s])
        for i in range(130, len(v["d"])):
            fch = v["d"][i]
            if fch < "2025-01-01":
                continue
            p = i - 1  # setup al cierre previo
            fp = fi[v["d"][p]]
            if not any(fp - 30 <= t <= fp for t in tops):
                continue
            c, h, l = v["c"], v["h"], v["l"]
            adr = v["adr"][p]
            if not (c[p] >= 3 and v["dv"][p] >= 5e6 and adr >= adr_min):
                continue
            lvl = h[p - W + 1:p + 1].max()
            if h[i] <= lvl:
                continue
            if (h[p - 2:p + 1].max() - l[p - 2:p + 1].min()) / c[p] > TIGHT * adr:
                continue
            if l[p - 4:p + 1].min() < l[p - 9:p - 4].min():
                continue
            if not (c[p] > v["s20"][p] and v["s20"][p] > v["s20"][p - 5]):
                continue
            if c[p] < 0.75 * h[p - 62:p + 1].max():
                continue
            out[fch].append((s, i, lvl, adr * c[p]))
    return out


def gestionar(v, i, fill, stop, parcial_dia=3, trail="s10"):
    """sigue el trade desde el cierre del dia i (entrada). Devuelve R (sin costo) y fecha de salida."""
    R = fill - stop
    resto, real, st = 1.0, 0.0, stop
    for j in range(i + 1, len(v["d"])):
        o, h, l, c = v["o"][j], v["h"][j], v["l"][j], v["c"][j]
        if o <= st:
            return real + resto * (o - fill) / R, v["d"][j]
        if l <= st:
            return real + resto * (st - fill) / R, v["d"][j]
        if j - i == parcial_dia and resto == 1.0 and c > fill and parcial_dia > 0:
            real += (1 / 3) * (c - fill) / R
            resto = 2 / 3
            st = max(st, fill)
        if j - i >= parcial_dia and c < v[trail][j]:
            return real + resto * (c - fill) / R, v["d"][j]
    return real + resto * (v["c"][-1] - fill) / R, v["d"][-1] + " (abierto)"


def entradas(S, cands):
    """resuelve la entrada intradia con velas 1m; cachea en data/qull/entradas.pkl"""
    f = Q.C / "entradas.pkl"
    have = pickle.loads(f.read_bytes()) if f.exists() else {}
    for n, (fch, xs) in enumerate(sorted(cands.items())):
        if fch in have:
            continue
        m1 = DS.velas_1m(fch, sorted({s for s, *_ in xs}))
        res = {}
        for s, i, lvl, adr_usd in xs:
            b = m1.get(s, [])
            if not b:
                continue
            orh = max(x[2] for x in b if x[0] < 575) if any(x[0] < 575 for x in b) else None
            if orh is None:
                continue
            trig = max(lvl, orh)
            lod = min(x[3] for x in b if x[0] < 575)
            for k, (m, bo, bh, bl, bc) in enumerate(b):
                if m < 575:
                    continue
                lod = min(lod, bl)
                if bh >= trig:
                    fill = max(trig, bo) + 0.01
                    if fill - lod > adr_usd or fill <= lod:
                        break
                    # resto del dia: stop LOD
                    out_px = None
                    for m2, o2, h2, l2, c2 in b[k + 1:]:
                        if l2 <= lod:
                            out_px = min(lod, o2)
                            break
                    res[s] = (fill, lod, out_px, m)
                    break
        have[fch] = res
        if n % 25 == 0:
            print("entradas", fch, len(xs), len(res), flush=True)
            f.write_bytes(pickle.dumps(have))
    f.write_bytes(pickle.dumps(have))
    return have


def correr(S, idx, cands, ent, mm=None, parcial_dia=3, trail="s10"):
    tr = []
    ocupado = {}
    for fch in sorted(cands):
        if mm is not None and not mm.get(fch, False):
            continue
        for s, i, lvl, adr_usd in cands[fch]:
            e = ent.get(fch, {}).get(s)
            if not e or ocupado.get(s, "") >= fch:
                continue
            fill, stop, out_px, _ = e
            v = S[s]
            if out_px is not None:
                r, sal = (out_px - fill) / (fill - stop), fch
            else:
                r, sal = gestionar(v, i, fill, stop, parcial_dia, trail)
            r -= COSTO * fill / (fill - stop)
            tr.append((fch, s, r, sal))
            ocupado[s] = sal[:10]
    return tr


def informe(tr, nom):
    print(f"\n--- {nom} ---")
    for p, a, b in PERIODOS:
        x = np.array([t[2] for t in tr if a <= t[0] <= b])
        if not len(x):
            continue
        print(f"{p:13s} {len(x):4d} tr  win {np.mean(x > 0) * 100:3.0f}%  {x.mean():+.3f}R/trade  "
              f"total {x.sum():+7.1f}R  ${x.sum() * RIESGO:+9,.0f}  mediana {np.median(x):+.2f}R  "
              f"mejor {x.max():+.1f}R  sin el mejor 1% {np.sort(x)[:-max(1, len(x) // 100)].mean():+.3f}R")
    mes = defaultdict(float)
    for t in tr:
        mes[t[0][:7]] += t[2]
    print("por mes R:", " ".join(f"{m[2:]}:{v:+.0f}" for m, v in sorted(mes.items())))


if __name__ == "__main__":
    S, idx, fechas, top = preparar()
    cands = candidatos(S, idx, fechas, top)
    print("dias con candidatos", len(cands), "candidatos", sum(len(v) for v in cands.values()), flush=True)
    ent = entradas(S, cands)
    mm = qqq_momentum()
    informe(correr(S, idx, cands, ent), "BASE: 1/3 a los 3 dias + BE, resto cierre < SMA10, sin filtro de mercado")
    informe(correr(S, idx, cands, ent, mm), "idem + momentum market (QQQ SMA10>SMA20, ambas subiendo)")
    informe(correr(S, idx, cands, ent, mm, parcial_dia=5), "momentum market, parcial a los 5 dias")
    informe(correr(S, idx, cands, ent, mm, trail="s20"), "momentum market, trailing SMA20")
    informe(correr(S, idx, cands, ent, None, trail="s20"), "sin filtro de mercado, trailing SMA20")
