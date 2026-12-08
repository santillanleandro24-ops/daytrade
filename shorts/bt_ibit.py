"""Shorts en IBIT (ETF de Bitcoin), solo simulacion con barras diarias. Pedido de Lean 07/12/2026.

Datos: IBIT y QQQ diarios SIP (Alpaca, ajustados), 2024-01-11 -> 2026-12-04.
Senal con el cierre del dia t; entrada en la apertura de t+1 (salvo las intradia, que entran y salen el mismo dia).
Costos: 0,05% por lado + prestamo 1% anual por dia calendario. $10.000 por trade.
Regimen: HMM de QQQ (shortgap/backtest.regimes, info hasta el cierre previo).
Solo lectura: no manda ordenes.
"""
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import requests

D = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(D))
sys.path.insert(0, str(D / "shortgap"))
from dotenv import dotenv_values  # noqa: E402

e = dotenv_values(D / ".env")
H = {"APCA-API-KEY-ID": e["APCA_API_KEY_ID"], "APCA-API-SECRET-KEY": e["APCA_API_SECRET_KEY"]}
CACHE = D / "data" / "shorts" / "ibit_qqq_diario.pkl"
COSTO, PRESTAMO, NOC = 0.0005, 0.01 / 365, 10_000


def bars(sym):
    out, tok = [], None
    while True:
        p = {"timeframe": "1Day", "start": "2024-01-01T00:00:00Z", "end": "2026-12-05T00:00:00Z",
             "limit": 10000, "adjustment": "all", "feed": "sip"}
        if tok:
            p["page_token"] = tok
        j = requests.get(f"https://data.alpaca.markets/v2/stocks/{sym}/bars", headers=H, params=p, timeout=20).json()
        out += j.get("bars") or []
        tok = j.get("next_page_token")
        if not tok:
            return out


def datos():
    if CACHE.exists():
        return pickle.load(open(CACHE, "rb"))
    i, q = bars("IBIT"), bars("QQQ")
    qd = {b["t"][:10]: b for b in q}
    rows = [(b["t"][:10], b["o"], b["h"], b["l"], b["c"], qd[b["t"][:10]]["o"], qd[b["t"][:10]]["c"])
            for b in i if b["t"][:10] in qd]
    import backtest as SG
    reg = SG.regimes()
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    pickle.dump((rows, reg), open(CACHE, "wb"))
    return rows, reg


rows, REG = datos()
F = [r[0] for r in rows]
O, Hh, L, C, QO, QC = (np.array([r[k] for r in rows]) for k in range(1, 7))
N = len(rows)


def sma(x, n):
    out = np.full(len(x), np.nan)
    cs = np.cumsum(np.insert(x, 0, 0))
    out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def rsi(x, n=2):
    d = np.diff(x, prepend=x[0])
    up, dn = np.clip(d, 0, None), np.clip(-d, 0, None)
    au, ad = np.zeros(len(x)), np.zeros(len(x))
    for k in range(1, len(x)):
        au[k] = (au[k - 1] * (n - 1) + up[k]) / n
        ad[k] = (ad[k - 1] * (n - 1) + dn[k]) / n
    return 100 - 100 / (1 + au / np.where(ad == 0, 1e-9, ad))


def atr(n=14):
    tr = np.maximum(Hh - L, np.maximum(abs(Hh - np.roll(C, 1)), abs(L - np.roll(C, 1))))
    tr[0] = Hh[0] - L[0]
    return sma(tr, n)


S10, S20, S50, S200 = sma(C, 10), sma(C, 20), sma(C, 50), sma(C, 200)
R2, ATR = rsi(C), atr()
QR = QC / np.roll(QC, 1) - 1
QR[0] = 0
IR = C / np.roll(C, 1) - 1
IR[0] = 0
LOW20 = np.array([C[max(0, k - 20):k].min() if k >= 20 else np.nan for k in range(N)])


def dias(a, b):
    from datetime import date
    return (date.fromisoformat(F[b]) - date.fromisoformat(F[a])).days


def trade(ent_i, ent_p, sal_i, sal_p, motivo=""):
    ret = (ent_p - sal_p) / ent_p - 2 * COSTO - PRESTAMO * dias(ent_i, sal_i)
    return {"f": F[ent_i], "fs": F[sal_i], "ret": ret, "usd": ret * NOC, "reg": REG.get(F[ent_i], "?"), "m": motivo}


def con_salida(i, salir, max_d, stop_atr=None):
    """Short en la apertura de i; sale en la apertura siguiente al dia en que salir(k) es True, o tras max_d dias.
    stop_atr: stop a stop_atr*ATR del precio de entrada (se ejecuta al stop, o en la apertura si abre por encima)."""
    ent = O[i]
    stop = ent + stop_atr * ATR[i - 1] if stop_atr else None
    for k in range(i, min(N, i + max_d + 1)):
        if stop and k > i and O[k] >= stop:
            return trade(i, ent, k, O[k], "stop gap"), k
        if stop and Hh[k] >= stop:
            return trade(i, ent, k, stop, "stop"), k
        if (salir(k) or k == i + max_d) and k + 1 < N:
            return trade(i, ent, k + 1, O[k + 1], "salida"), k + 1
    return None, N


def recorrer(senal, salir, max_d, stop_atr=None):
    out, libre = [], 0
    for t in range(1, N - 1):
        if t + 1 < libre or not senal(t):
            continue
        tr, fin = con_salida(t + 1, salir, max_d, stop_atr)
        if tr:
            out.append(tr)
            libre = fin + 1
    return out


def intradia(senal_dia):
    """Short en la apertura y cierre del mismo dia, cuando senal_dia(k) (usa la apertura de k y el cierre de k-1)."""
    return [trade(k, O[k], k, C[k], "intradia") for k in range(1, N) if senal_dia(k)]


V = {}
V["0 Short y mantener todo el periodo"] = [trade(1, O[1], N - 1, C[N - 1])]
V["A1 QQQ -2% -> short 1 dia"] = recorrer(lambda t: QR[t] <= -0.02, lambda k: True, 1)
V["A3 QQQ -2% -> short 3 dias"] = recorrer(lambda t: QR[t] <= -0.02, lambda k: False, 3)
V["A5 QQQ -2% -> short 5 dias"] = recorrer(lambda t: QR[t] <= -0.02, lambda k: False, 5)
V["B1 Gap baja IBIT >=2% -> short apertura-cierre"] = intradia(lambda k: O[k] / C[k - 1] - 1 <= -0.02)
V["B2 Gap baja IBIT >=2% y QQQ gap baja -> short apert-cierre"] = intradia(
    lambda k: O[k] / C[k - 1] - 1 <= -0.02 and QO[k] < QC[k - 1])
V["B3 Gap suba IBIT >=2% -> fade apert-cierre"] = intradia(lambda k: O[k] / C[k - 1] - 1 >= 0.02)
V["C1 Quiebre minimo 20d bajo SMA50 -> hasta cierre>SMA10"] = recorrer(
    lambda t: C[t] < LOW20[t] and C[t] < S50[t], lambda k: C[k] > S10[k], 20)
V["C2 C1 + stop 2 ATR"] = recorrer(lambda t: C[t] < LOW20[t] and C[t] < S50[t], lambda k: C[k] > S10[k], 20, 2)
V["D1 RSI2>90 bajo SMA50 -> hasta RSI2<50"] = recorrer(lambda t: R2[t] > 90 and C[t] < S50[t], lambda k: R2[k] < 50, 10)
V["D2 RSI2>90 bajo SMA200 -> hasta RSI2<50"] = recorrer(lambda t: R2[t] > 90 and C[t] < S200[t], lambda k: R2[k] < 50, 10)
V["D3 D1 + stop 2 ATR"] = recorrer(lambda t: R2[t] > 90 and C[t] < S50[t], lambda k: R2[k] < 50, 10, 2)
V["E1 Tendencia: short bajo SMA50, cubre sobre SMA50"] = recorrer(lambda t: C[t] < S50[t], lambda k: C[k] > S50[k], 400)
V["E2 Tendencia: short bajo SMA20 y SMA20<SMA50"] = recorrer(
    lambda t: C[t] < S20[t] and S20[t] < S50[t], lambda k: C[k] > S20[k], 400)
for nombre in list(V):
    if nombre[0] in "ACDE":
        base = [x for x in V[nombre] if x["reg"] == "NERVIOSO"]
        V[nombre[:2] + "-N solo NERVIOSO"] = base

PER = [("24S1", "2024-01", "2024-07"), ("24S2", "2024-07", "2025-01"), ("25S1", "2025-01", "2025-07"),
       ("25S2", "2025-07", "2026-01"), ("26S1", "2026-01", "2026-07"), ("26S2", "2026-07", "2027-01")]


def dd(xs):
    eq = np.cumsum([x["usd"] for x in xs])
    return float((np.maximum.accumulate(np.insert(eq, 0, 0))[1:] - eq).max()) if len(eq) else 0


print(f"IBIT {F[0]} -> {F[-1]}  ({N} dias)  IBIT {C[0]:.2f} -> {C[-1]:.2f} ({C[-1] / C[0] - 1:+.0%})")
print(f"Costos 0,05%/lado + prestamo 1% anual. $10.000 por trade.\n")
print(f"{'Variante':58s} {'n':>4s} {'gan%':>5s} {'prom':>6s} {'$ total':>9s} {'maxDD':>8s}  " +
      " ".join(f"{p[0]:>7s}" for p in PER) + "  per+")
for nombre, xs in V.items():
    if not xs:
        print(f"{nombre:58s}    0")
        continue
    r = np.array([x["ret"] for x in xs])
    pp = []
    for _, a, b in PER:
        s = sum(x["usd"] for x in xs if a <= x["f"][:7] < b)
        pp.append(s)
    pos = sum(1 for s, (_, a, b) in zip(pp, PER) if any(a <= x["f"][:7] < b for x in xs) and s > 0)
    con = sum(1 for _, a, b in PER if any(a <= x["f"][:7] < b for x in xs))
    print(f"{nombre:58s} {len(xs):4d} {np.mean(r > 0):5.0%} {r.mean():+6.2%} {sum(x['usd'] for x in xs):+9,.0f} "
          f"{dd(xs):8,.0f}  " + " ".join(f"{s:+7,.0f}" for s in pp) + f"  {pos}/{con}")

print("\nPor regimen (todas las variantes A-E sin filtro): $ total / n / prom")
for nombre, xs in V.items():
    if nombre[0] not in "ABCDE" or "-N" in nombre:
        continue
    g = defaultdict(list)
    for x in xs:
        g[x["reg"]].append(x["ret"])
    print(f"  {nombre:56s} " + "  ".join(f"{k}: {sum(v) * NOC:+,.0f}/{len(v)}/{np.mean(v):+.2%}"
                                          for k, v in sorted(g.items())))

print("\nPeores 3 trades por variante (C2, D3):")
for nombre in ("C2 C1 + stop 2 ATR", "D3 D1 + stop 2 ATR"):
    for x in sorted(V[nombre], key=lambda x: x["ret"])[:3]:
        print(f"  {nombre[:2]} {x['f']} -> {x['fs']} {x['ret']:+.1%} ${x['usd']:+,.0f} {x['m']}")

if "--grid" in sys.argv:
    print("\nRobustez D (rebote sobrecomprado en baja): umbral RSI2 x media x salida")
    S100 = sma(C, 100)
    MED = {"SMA20": S20, "SMA50": S50, "SMA100": S100, "SMA200": S200}
    res = []
    for u in (75, 80, 85, 90, 95):
        for mn, m in MED.items():
            for sal in (50, 30):
                xs = recorrer(lambda t, u=u, m=m: R2[t] > u and C[t] < m[t], lambda k, s=sal: R2[k] < s, 10, 2)
                if not xs:
                    continue
                r = np.array([x["ret"] for x in xs])
                pp = [sum(x["usd"] for x in xs if a <= x["f"][:7] < b) for _, a, b in PER]
                res.append(r.mean())
                print(f"  RSI2>{u} bajo {mn:6s} sale<{sal}: n {len(xs):3d} gan {np.mean(r > 0):4.0%} prom {r.mean():+6.2%} "
                      f"${sum(x['usd'] for x in xs):+7,.0f}  " + " ".join(f"{s:+6,.0f}" for s in pp))
    res = np.array(res)
    print(f"  combinaciones {len(res)}: positivas {np.sum(res > 0)}  mediana prom {np.median(res):+.2%}")
