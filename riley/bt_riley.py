"""Backtest mecanico de la estrategia de Riley Coleman (YouTube @RileyColeman), pedido de Lean 02/12/2026.
Riley opera futuros NQ/ES en 1m; aca se usa QQQ (proxy NQ) y SPY (proxy ES), velas 1m SIP. SOLO LECTURA.

Reglas (de sus videos "7 steps"/"Once You Master This Strategy", "My Strategy To Make $5,000/Week",
"The NEW 1 Minute Scalping Strategy"):
 1. Big picture: niveles clave = maximo/minimo del dia anterior (RTH), maximo/minimo overnight/premarket,
    swings mayores del grafico 60m (ultimos 10 dias) y swings 15m de hoy ya confirmados.
 2. Esperar que el precio llegue a un nivel con un movimiento SOBREEXTENDIDO (pierna >= K x ATR 5m en <= 45 min).
 3. Gatillo 1m: "failed breakout / liquidity sweep": una vela perfora el nivel y en <= 3 velas una cierra de
    vuelta del lado de adentro. Entrada a la apertura de la vela siguiente.
 4. Stop: mas alla del extremo del barrido (+1 centavo).
 5. Target: "devolver el movimiento" (origen de la pierna) o 2R/3R fijos; variante con parcial (mitad en 1R,
    stop a BE, resto al origen).
 6. Sesion 9:30-11:30 ET (opera las primeras ~2 horas); max 2 trades/dia, de a uno; salida por tiempo 120 min.
Filtros opcionales (variantes): volumen del barrido >= 2x promedio ("velas rosas"), R:R al origen >= 2,
tendencia diaria (SMA20) a favor, ventana solo primera hora.
Costo: $0.02/accion ida y vuelta. Riesgo $500 por trade para el $.
Uso: python -u riley/bt_riley.py [QQQ SPY]
"""
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).resolve().parents[1]
CACHE = D / "data" / "riley"
RIESGO, COSTO = 500.0, 0.02
PERIODOS = [("2025", "2025-01-01", "2025-12-31"), ("2026 ene-jun", "2026-01-01", "2026-06-30"),
            ("2026 jul-nov", "2026-07-01", "2026-12-31")]


def cargar(sym):
    b = pickle.loads((CACHE / f"{sym}_1m.pkl").read_bytes())
    df = pd.DataFrame(b, columns=["t", "o", "h", "l", "c", "v"])
    df["t"] = pd.to_datetime(df["t"], utc=True).dt.tz_convert("America/New_York")
    df = df.set_index("t")
    df["d"] = df.index.date
    df["m"] = df.index.hour * 60 + df.index.minute
    return df


def pivotes(h, l, n):
    """indices de swing highs / lows con n velas a cada lado"""
    hi, lo = [], []
    for i in range(n, len(h) - n):
        if h[i] == max(h[i - n:i + n + 1]):
            hi.append(i)
        if l[i] == min(l[i - n:i + n + 1]):
            lo.append(i)
    return hi, lo


def senales(df, K):
    rth = df[(df.m >= 570) & (df.m < 960)]
    dias = sorted(rth.d.unique())
    dd = rth.groupby("d").agg(h=("h", "max"), l=("l", "min"), c=("c", "last"))
    dd["sma"] = dd.c.rolling(20).mean()
    # swings 60m RTH (n=3)
    h60 = rth.groupby("d", group_keys=False).apply(
        lambda x: x[["h", "l"]].resample("60min", offset="30min").agg({"h": "max", "l": "min"}).dropna())
    ph, pl = pivotes(h60.h.values, h60.l.values, 3)
    piv60 = defaultdict(list)  # fecha del pivote -> niveles
    for i in ph:
        piv60[h60.index[i].date()].append(h60.h.values[i])
    for i in pl:
        piv60[h60.index[i].date()].append(h60.l.values[i])
    # ATR 5m sobre todas las velas (incluye premarket)
    m5 = df[["h", "l", "c"]].resample("5min").agg({"h": "max", "l": "min", "c": "last"}).dropna()
    tr = np.maximum(m5.h - m5.l, np.maximum(abs(m5.h - m5.c.shift()), abs(m5.l - m5.c.shift())))
    atr5 = tr.rolling(14).mean().shift(1)  # solo velas 5m cerradas
    out = []
    byd = {d: g for d, g in df.groupby("d")}
    for k, d in enumerate(dias):
        if k < 21:
            continue
        prev = dias[k - 1]
        g = byd[d]
        pre = df[(df.index > pd.Timestamp(str(prev), tz="America/New_York") + pd.Timedelta(hours=16))
                 & (df.index < g.index[0].normalize() + pd.Timedelta(hours=9, minutes=30))]
        niv = [dd.h[prev], dd.l[prev]]
        if len(pre):
            niv += [pre.h.max(), pre.l.min()]
        for dprev in dias[max(0, k - 10):k]:
            niv += piv60.get(dprev, [])
        trend = 1 if dd.c[prev] > dd.sma[prev] else -1
        x = g[(g.m >= 570) & (g.m < 960)]
        if len(x) < 100:
            continue
        T, O, H, L, C, V, M = x.index, x.o.values, x.h.values, x.l.values, x.c.values, x.v.values, x.m.values
        a5 = atr5.reindex(T, method="ffill").values
        # swings 15m de hoy (n=2), se suman cuando se confirman
        x15 = x[["h", "l"]].resample("15min", offset="30min").agg({"h": "max", "l": "min"}).dropna()
        qh, ql = pivotes(x15.h.values, x15.l.values, 2)
        intra = [(x15.index[i] + pd.Timedelta(minutes=15 * 3), x15.h.values[i]) for i in qh] + \
                [(x15.index[i] + pd.Timedelta(minutes=15 * 3), x15.l.values[i]) for i in ql]
        usados = set()
        for i in range(20, len(x) - 1):
            if M[i] > 690:  # entradas hasta 11:30
                break
            atr = a5[i]
            if not atr > 0:
                continue
            lv = niv + [p for tt, p in intra if tt <= T[i]]
            vavg = V[i - 20:i].mean()
            for lado in (1, -1):
                for j in range(max(0, i - 3), i + 1):  # vela del barrido
                    for N in lv:
                        key = (lado, round(N, 2))
                        if key in usados:
                            continue
                        if lado == 1:
                            if not (L[j] < N <= C[i] and C[i - 1] <= N if i > j else L[j] < N < C[i]):
                                continue
                            sw = L[j:i + 1].min()
                            if C[j - 1] < N or N - sw > 0.6 * atr:  # venia de arriba; barrido corto
                                continue
                            w0 = max(0, j - 45)
                            orig = H[w0:j + 1].max()
                            if orig - sw < K * atr:
                                continue
                            e, s = O[i + 1], sw - 0.01
                        else:
                            if not (H[j] > N >= C[i] and C[i - 1] >= N if i > j else H[j] > N > C[i]):
                                continue
                            sw = H[j:i + 1].max()
                            if C[j - 1] > N or sw - N > 0.6 * atr:
                                continue
                            w0 = max(0, j - 45)
                            orig = L[w0:j + 1].min()
                            if sw - orig < K * atr:
                                continue
                            e, s = O[i + 1], sw + 0.01
                        R = (e - s) * lado
                        if R <= 0.02 or R > 2 * atr:
                            continue
                        usados.add(key)
                        vb = V[j:i + 1].max() / vavg if vavg > 0 else 0
                        out.append(dict(d=d, i=i + 1, lado=lado, e=e, s=s, R=R, orig=orig,
                                        rr=(orig - e) * lado / R, vol=vb, trend=trend * lado, m=M[i + 1],
                                        T=T, O=O, H=H, L=L, C=C, M=M))
                        break
    return out


def salida(sg, modo):
    """resultado en R (con costo) y minuto de salida"""
    lado, e, s, R = sg["lado"], sg["e"], sg["s"], sg["R"]
    H, L, C, M, i0 = sg["H"], sg["L"], sg["C"], sg["M"], sg["i"]
    tg = {"2R": e + 2 * R * lado, "3R": e + 3 * R * lado}.get(modo, sg["orig"])
    stop, mitad, res = s, False, 0.0
    for k in range(i0, len(H)):
        hi, lo = (H[k], L[k]) if lado == 1 else (-L[k], -H[k])
        st, t1, tgt = stop * lado, (e + R * lado) * lado, tg * lado
        if lo <= st:
            pnl = (stop - e) * lado / R
            r = 0.5 * res + 0.5 * pnl if mitad else pnl
            return r - COSTO / R, M[k]
        if modo == "parcial" and not mitad and hi >= t1:
            mitad, res, stop = True, 1.0, e
            if tgt <= t1:
                return 1.0 - COSTO / R, M[k]
        if hi >= tgt:
            pnl = (tg - e) * lado / R
            r = 0.5 * res + 0.5 * pnl if mitad else pnl
            return r - COSTO / R, M[k]
        if M[k] - M[i0] >= 120 or M[k] >= 955:
            pnl = (C[k] - e) * lado / R
            r = 0.5 * res + 0.5 * pnl if mitad else pnl
            return r - COSTO / R, M[k]
    pnl = (C[-1] - e) * lado / R
    return (0.5 * res + 0.5 * pnl if mitad else pnl) - COSTO / R, M[-1]


def correr(sgs, modo, filtro):
    sgs = [x for x in sgs if filtro(x)]
    por_dia = defaultdict(list)
    for x in sgs:
        por_dia[x["d"]].append(x)
    tr = []
    for d, xs in por_dia.items():
        libre, n = 0, 0
        for x in sorted(xs, key=lambda z: z["i"]):
            if n >= 2 or x["m"] < libre:
                continue
            r, fin = salida(x, modo)
            tr.append((d, r, x))
            libre, n = fin, n + 1
    return tr


def resumen(tr):
    fila = []
    for nom, a, b in PERIODOS:
        rs = [r for d, r, _ in tr if a <= str(d) <= b]
        if rs:
            fila.append(f"{nom}: {len(rs):3d} tr  win {np.mean([r > 0 for r in rs]) * 100:3.0f}%  "
                        f"{np.mean(rs):+.2f}R  ${sum(rs) * RIESGO:+8,.0f}")
        else:
            fila.append(f"{nom}: sin trades")
    return " | ".join(fila)


FILTROS = {
    "base": lambda x: True,
    "vol2x": lambda x: x["vol"] >= 2,
    "rr>=2": lambda x: x["rr"] >= 2,
    "tendencia": lambda x: x["trend"] == 1,
    "1ra hora": lambda x: x["m"] <= 630,
    "vol2x+rr>=2": lambda x: x["vol"] >= 2 and x["rr"] >= 2,
    "vol2x+rr>=2+tend": lambda x: x["vol"] >= 2 and x["rr"] >= 2 and x["trend"] == 1,
}

if __name__ == "__main__":
    for sym in sys.argv[1:] or ["QQQ", "SPY"]:
        df = cargar(sym)
        for K in (1.5, 2.5, 3.5):
            sgs = senales(df, K)
            print(f"\n=== {sym}  sobreextension K={K} x ATR5m: {len(sgs)} senales candidatas ===", flush=True)
            for fn, f in FILTROS.items():
                for modo in ("2R", "3R", "origen", "parcial"):
                    tr = correr(sgs, modo, f)
                    print(f"{fn:17s} {modo:8s} {resumen(tr)}", flush=True)
