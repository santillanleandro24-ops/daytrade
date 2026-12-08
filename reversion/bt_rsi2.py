"""Reversion a la media en indices (Larry Connors RSI2), pedido de Lean 02/12/2026 (buscar algo que funcione en
distintos periodos / mercado nervioso). Reglas fijas ANTES de mirar resultados (sin optimizar):
 LONG : cierre > SMA200 y RSI(2) < 10 -> compra al cierre; vende al primer cierre > SMA5.
 SHORT: cierre < SMA200 y RSI(2) > 90 -> vende en corto al cierre; cubre al primer cierre < SMA5.
Sin stop (como Connors). Resultado en % por trade y $ con $10k por trade. Costo 0.02% ida y vuelta.
Periodos: cada anio 2016-2026. Regimen HMM (regimen.py, al cierre previo) para separar NERVIOSO.
Datos: diarias SIP ajustadas (dividendos+splits) de Alpaca. SOLO LECTURA. Uso: python -u reversion/bt_rsi2.py
"""
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import requests

D = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(D)); sys.path.insert(0, str(D / "shortgap"))
import alpaca_common as A  # noqa: E402

A.load_env()
H = A.headers()


def diarias(sym):
    out, tok = [], None
    while True:
        p = {"timeframe": "1Day", "start": "2015-01-01", "end": "2026-12-01", "feed": "sip", "adjustment": "all", "limit": 10000}
        if tok:
            p["page_token"] = tok
        j = requests.get(f"{A.DATA_URL}/v2/stocks/{sym}/bars", params=p, headers=H, timeout=30).json()
        out += j.get("bars") or []
        tok = j.get("next_page_token")
        if not tok:
            return [x["t"][:10] for x in out], np.array([x["c"] for x in out])


def rsi2(c):
    d = np.diff(c, prepend=c[0])
    up, dn = np.maximum(d, 0), np.maximum(-d, 0)
    au, ad = np.zeros(len(c)), np.zeros(len(c))
    for i in range(1, len(c)):  # Wilder n=2
        au[i] = (au[i - 1] * 1 + up[i]) / 2
        ad[i] = (ad[i - 1] * 1 + dn[i]) / 2
    return 100 - 100 / (1 + au / np.maximum(ad, 1e-12))


def sma(c, n):
    return np.array([c[max(0, i - n + 1):i + 1].mean() if i >= n - 1 else np.nan for i in range(len(c))])


def trades(d, c):
    r, s5, s200 = rsi2(c), sma(c, 5), sma(c, 200)
    out = []
    i = 200
    while i < len(c) - 1:
        lado = 1 if (c[i] > s200[i] and r[i] < 10) else (-1 if (c[i] < s200[i] and r[i] > 90) else 0)
        if not lado:
            i += 1
            continue
        for j in range(i + 1, len(c)):
            if (lado == 1 and c[j] > s5[j]) or (lado == -1 and c[j] < s5[j]):
                break
        out.append((d[i], lado, (c[j] / c[i] - 1) * lado - 0.0002, j - i))
        i = j + 1
    return out


if __name__ == "__main__":
    import backtest as SG
    reg = SG.regimes()
    for sym in ("SPY", "QQQ", "IWM", "DIA"):
        d, c = diarias(sym)
        tr = trades(d, c)
        print(f"\n=== {sym} RSI2 ({d[0]} a {d[-1]}) — % por trade, $ con $10k ===")
        for lado, nom in ((1, "LONG"), (-1, "SHORT")):
            x = [t for t in tr if t[1] == lado]
            por = defaultdict(list)
            for t in x:
                por[t[0][:4]].append(t[2])
            pos = sum(np.mean(v) > 0 for v in por.values())
            print(f"{nom:5s} {len(x):3d} tr  win {np.mean([t[2] > 0 for t in x]) * 100:.0f}%  {np.mean([t[2] for t in x]) * 100:+.2f}%/tr  "
                  f"${sum(t[2] for t in x) * 10000:+,.0f}  dias prom {np.mean([t[3] for t in x]):.1f}  anios positivos {pos}/{len(por)}")
            print("      por anio:", " ".join(f"{y[2:]}:{np.mean(v) * 100:+.2f}%({len(v)})" for y, v in sorted(por.items())))
            for rg in ("CALMO", "NORMAL", "NERVIOSO"):
                z = [t[2] for t in x if reg.get(t[0]) == rg]
                z25 = [t[2] for t in x if reg.get(t[0]) == rg and t[0] >= "2021"]
                if z:
                    print(f"      senal en dia {rg:8s}: {len(z):3d} tr {np.mean(z) * 100:+.2f}%/tr  win {np.mean([v > 0 for v in z]) * 100:.0f}%"
                          f"  | desde 2021: {len(z25)} tr {np.mean(z25) * 100 if z25 else 0:+.2f}%")
