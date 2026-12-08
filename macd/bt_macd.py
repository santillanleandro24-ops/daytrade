"""Trading Rush - "MACD + 200 EMA" (video nmffSjdZbWQ, 1.4M vistas: dice 62% de aciertos, +50% en 100 trades,
"funciona en cualquier temporalidad"). Pedido de Lean 02/12/2026. SOLO LECTURA.
Reglas (del video, sin optimizar):
 LONG : cierre > EMA200, MACD(12,26,9) cruza ARRIBA de la senal y el cruce esta DEBAJO de cero -> entra al cierre.
 SHORT: cierre < EMA200, MACD cruza ABAJO de la senal y el cruce esta ARRIBA de cero.
 Stop: "debajo del pullback" = minimo de las ultimas 10 velas (maximo para short). Target 1.5R (variante del video).
 Variante "personal" del autor: 25% en 1R + stop a BE, resto a 2R.
Donde: QQQ/SPY intradia 5/15/30/60 min (RTH, cierra todo 15:55 ET), ETFs diarios 2016-2026 (SPY QQQ IWM DIA) y
universo de acciones liquidas diario 2024-2026 (precio >= $5, $vol 20d >= $20M). Misma vela que toca stop y target =
stop. Costo: $0.02/accion intradia, 0.05% diario.
Uso: python -u macd/bt_macd.py
"""
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(D)); sys.path.insert(0, str(D / "reversion")); sys.path.insert(0, str(D / "qull"))
sys.path.insert(0, str(D / "aziz"))


def ema(x, n):
    a, out = 2 / (n + 1), np.empty(len(x))
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def senales(c):
    e200 = ema(c, 200)
    m = ema(c, 12) - ema(c, 26)
    s = ema(m, 9)
    up = (m > s) & (np.roll(m, 1) <= np.roll(s, 1)) & (m < 0) & (c > e200)
    dn = (m < s) & (np.roll(m, 1) >= np.roll(s, 1)) & (m > 0) & (c < e200)
    up[:210] = dn[:210] = False
    return up, dn


def simular(o, h, l, c, i, lado, modo, fin=None):
    """entra al cierre de i. fin(j) True -> sale al cierre de j (fin de dia intradia). Devuelve R sin costo y R$/acc"""
    e = c[i]
    s = l[max(0, i - 9):i + 1].min() - 1e-9 if lado == 1 else h[max(0, i - 9):i + 1].max() + 1e-9
    R = (e - s) * lado
    if R <= 0:
        return None
    t1, t2 = e + R * lado, e + (1.5 if modo == "1.5R" else 2.0) * R * lado
    st, real, resto = s, 0.0, 1.0
    for j in range(i + 1, len(c)):
        stop_hit = (l[j] <= st) if lado == 1 else (h[j] >= st)
        if stop_hit:
            px = min(st, o[j]) if lado == 1 else max(st, o[j])
            return real + resto * (px - e) * lado / R, R, j
        if modo == "personal" and resto == 1.0 and ((h[j] >= t1) if lado == 1 else (l[j] <= t1)):
            real, resto, st = 0.25 * 1.0, 0.75, e
        if (h[j] >= t2) if lado == 1 else (l[j] <= t2):
            return real + resto * (t2 - e) * lado / R, R, j
        if fin is not None and fin(j):
            return real + resto * (c[j] - e) * lado / R, R, j
    return real + resto * (c[-1] - e) * lado / R, R, len(c) - 1


def correr(dates, o, h, l, c, modo, costo_fn, fin=None):
    up, dn = senales(c)
    tr, libre = [], -1
    for i in range(len(c) - 1):
        if i <= libre or not (up[i] or dn[i]):
            continue
        if fin is not None and fin(i):
            continue
        lado = 1 if up[i] else -1
        r = simular(o, h, l, c, i, lado, modo, fin)
        if r is None:
            continue
        rr, R, j = r
        tr.append((dates[i], lado, rr - costo_fn(c[i]) / R))
        libre = j  # de a un trade por vez
    return tr


PER = [("2016-2020", "2016", "2020-12-31"), ("2021-2024", "2021", "2024-12-31"), ("2025", "2025", "2025-12-31"),
       ("2026", "2026", "2026-12-31")]


def linea(tr, per=PER):
    f = []
    for nom, a, b in per:
        x = [r for d, lado, r in tr if a <= d[:10] <= b]
        if x:
            f.append(f"{nom}: {len(x):4d} tr win {np.mean([v > 0 for v in x]) * 100:3.0f}% {np.mean(x):+.3f}R")
    return " | ".join(f)


def intradia(sym, mins):
    b = pickle.loads((D / "data" / "riley" / f"{sym}_1m.pkl").read_bytes())
    df = pd.DataFrame(b, columns=["t", "o", "h", "l", "c", "v"])
    df["t"] = pd.to_datetime(df["t"], utc=True).dt.tz_convert("America/New_York")
    df = df.set_index("t")
    m = df.index.hour * 60 + df.index.minute
    df = df[(m >= 570) & (m < 960)]
    x = df.resample(f"{mins}min", offset="30min").agg({"o": "first", "h": "max", "l": "min", "c": "last"}).dropna()
    mm = x.index.hour * 60 + x.index.minute
    last = (mm + mins >= 955)
    return [str(t) for t in x.index], x.o.values, x.h.values, x.l.values, x.c.values, last


if __name__ == "__main__":
    print("=== INTRADIA QQQ/SPY (RTH, cierra 15:55) ===")
    for sym in ("QQQ", "SPY"):
        for mins in (5, 15, 30, 60):
            d, o, h, l, c, last = intradia(sym, mins)
            for modo in ("1.5R", "personal"):
                tr = correr(d, o, h, l, c, modo, lambda p: 0.02, fin=lambda j, last=last: bool(last[j]))
                print(f"{sym} {mins:2d}m {modo:8s} {linea(tr)}", flush=True)
    print("\n=== DIARIO ETFs 2016-2026 ===")
    import bt_rsi2 as RS
    import requests
    for sym in ("SPY", "QQQ", "IWM", "DIA"):
        out, tok = [], None
        while True:
            p = {"timeframe": "1Day", "start": "2015-01-01", "end": "2026-12-01", "feed": "sip", "adjustment": "all",
                 "limit": 10000}
            if tok:
                p["page_token"] = tok
            j = requests.get(f"{RS.A.DATA_URL}/v2/stocks/{sym}/bars", params=p, headers=RS.H, timeout=30).json()
            out += j.get("bars") or []
            tok = j.get("next_page_token")
            if not tok:
                break
        d = [x["t"][:10] for x in out]
        o, h, l, c = (np.array([x[k] for x in out]) for k in "ohlc")
        for modo in ("1.5R", "personal"):
            tr = correr(d, o, h, l, c, modo, lambda p: 0.0005 * p)
            print(f"{sym} 1D {modo:8s} {linea(tr)}", flush=True)
    print("\n=== DIARIO universo acciones liquidas (precio >= $5, $vol 20d >= $20M) ===")
    import datos as Q
    dd = Q.full()
    for modo in ("1.5R", "personal"):
        tot = []
        for s, xs in dd.items():
            if len(xs) < 260:
                continue
            d = [x[0] for x in xs]
            o, h, l, c, v = (np.array([x[k] for x in xs], dtype=float) for k in range(1, 6))
            dv = pd.Series(c * v).rolling(20).mean().values
            tr = correr(d, o, h, l, c, modo, lambda p: 0.0005 * p)
            idx = {x: k for k, x in enumerate(d)}
            tot += [t for t in tr if c[idx[t[0]]] >= 5 and dv[idx[t[0]]] >= 2e7]
        per = [("2025", "2025", "2025-12-31"), ("2026 ene-jun", "2026-01", "2026-06-31"), ("2026 jul-nov", "2026-07", "2026-12-31")]
        print(f"universo {modo:8s} {linea(tot, per)}")
        print(f"   long: {linea([t for t in tot if t[1] == 1], per)}")
        print(f"   short: {linea([t for t in tot if t[1] == -1], per)}", flush=True)
