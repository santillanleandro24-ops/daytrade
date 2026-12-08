"""SHORT swing a gaps grandes (hallazgo 02/12/2026 en bt_estudios.py: gaps >= +10% con volumen 3x en acciones chicas/
medianas caen -2% a -22% vs el universo en 20 dias, en todos los periodos 2023-2026). SOLO LECTURA.
Regla (fijada aca, sin optimizar): accion con cierre previo >= $5, $vol 20d entre $10M y $200M, gap de apertura >= +10%
y volumen del dia >= 3x el promedio 20d. Short al CIERRE del dia del gap. Salida al cierre del dia 20 (variante 10 y 5).
Stop: cierre > maximo del dia del gap x (1 + X) con X = 10% / 25% / sin stop (sale al cierre que lo supera).
Resultado en % del precio de entrada (ganancia del short), costo 0.2% ida y vuelta + prestamo 20% anual (supuesto).
Por periodo, por regimen HMM y por "facil de pedir prestado" HOY en Alpaca (proxy imperfecto: solo dato actual).
"""
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import requests

D = Path(__file__).resolve().parents[1]
for p in ("qull", "aziz", "shortgap", ""):
    sys.path.insert(0, str(D / p))
import datos as Q  # noqa: E402
import alpaca_common as A  # noqa: E402

A.load_env()
PER = [("2023 H2", "2023-07", "2023-12-31"), ("2024", "2024", "2024-12-31"), ("2025", "2025", "2025-12-31"),
       ("2026", "2026", "2026-12-31")]


def eventos(dd):
    out = []
    for s, xs in dd.items():
        if len(xs) < 60:
            continue
        d = [x[0] for x in xs]
        o, h, l, c, v = (np.array([x[k] for x in xs], dtype=float) for k in range(1, 6))
        for i in range(21, len(xs) - 1):
            dv = (c[i - 20:i] * v[i - 20:i]).mean()
            if c[i - 1] < 5 or not (1e7 <= dv < 2e8) or v[i] < 3 * v[i - 20:i].mean():
                continue
            g = o[i] / c[i - 1] - 1
            if g < 0.10:
                continue
            out.append((d[i], s, i, g))
    return out


def sim(xs, i, dias, stop_x):
    c, h = np.array([x[4] for x in xs]), np.array([x[2] for x in xs])
    e = c[i]
    lim = h[i] * (1 + stop_x) if stop_x is not None else None
    mae = 0.0
    for j in range(i + 1, min(i + dias, len(xs) - 1) + 1):
        mae = max(mae, h[j] / e - 1)
        if lim is not None and c[j] > lim:
            return (e - c[j]) / e, j - i, mae, "stop"
    j = min(i + dias, len(xs) - 1)
    return (e - c[j]) / e, j - i, mae, "tiempo"


def easy_to_borrow():
    import os
    base = os.environ[A.BASE_URL_VAR].rstrip("/")
    a = requests.get(base + "/v2/assets", params={"asset_class": "us_equity", "status": "all"}, headers=A.headers(),
                     timeout=60).json()
    return {x["symbol"]: bool(x.get("easy_to_borrow")) for x in a}


if __name__ == "__main__":
    dd = Q.full()
    ev = eventos(dd)
    import backtest as SG
    reg = SG.regimes()
    etb = easy_to_borrow()
    print(f"{len(ev)} eventos (gap >= +10%, vol 3x, $vol $10M-$200M, precio >= $5)")
    for dias in (20, 10, 5):
        for sx, nom in ((0.10, "stop cierre > max gap +10%"), (0.25, "stop cierre > max gap +25%"), (None, "sin stop")):
            res = []
            for d, s, i, g in ev:
                r, n, mae, why = sim(dd[s], i, dias, sx)
                r -= 0.002 + 0.20 * n / 252
                res.append((d, s, r, mae, why, g))
            f = []
            for p, a, b in PER:
                x = [t[2] for t in res if a <= t[0] <= b]
                if x:
                    f.append(f"{p}: {len(x):4d} {np.mean(x) * 100:+.1f}% gana {np.mean([y > 0 for y in x]) * 100:.0f}%")
            print(f"\n{dias:2d} dias, {nom:28s} | " + " | ".join(f))
            if dias == 20 and sx == 0.25:
                R = np.array([t[2] for t in res])
                print(f"   peor trade {R.min() * 100:+.0f}%, percentil 5 {np.percentile(R, 5) * 100:+.0f}%, "
                      f"stops {np.mean([t[4] == 'stop' for t in res]) * 100:.0f}%, MAE mediana "
                      f"{np.median([t[3] for t in res]) * 100:+.0f}% (cuanto sube en contra)")
                for rg in ("CALMO", "NORMAL", "NERVIOSO"):
                    x = [t for t in res if reg.get(t[0]) == rg]
                    x1 = [t[2] for t in x if t[0] < "2025"]
                    x2 = [t[2] for t in x if t[0] >= "2025"]
                    print(f"   regimen {rg:8s}: {len(x):4d} {np.mean([t[2] for t in x]) * 100:+.1f}% | antes 2025 "
                          f"{np.mean(x1) * 100 if x1 else 0:+.1f}% ({len(x1)}) | 2025-26 {np.mean(x2) * 100 if x2 else 0:+.1f}% ({len(x2)})")
                for flag, nm in ((True, "facil de pedir prestado (hoy)"), (False, "NO facil / deslistada")):
                    x = [t[2] for t in res if etb.get(t[1], False) == flag]
                    print(f"   {nm:30s}: {len(x):4d} {np.mean(x) * 100:+.1f}% gana {np.mean([y > 0 for y in x]) * 100:.0f}%")
                for lo, hi in ((0.10, 0.20), (0.20, 0.50), (0.50, 99)):
                    x = [t[2] for t in res if lo <= t[5] < hi]
                    print(f"   gap {lo * 100:.0f}%-{hi * 100 if hi < 99 else 999:.0f}%: {len(x):4d} {np.mean(x) * 100:+.1f}% gana {np.mean([y > 0 for y in x]) * 100:.0f}%")
