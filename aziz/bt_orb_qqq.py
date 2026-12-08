"""Andrew Aziz (Bear Bull Traders) - ORB 5 min en QQQ, reglas del paper Zarattini & Aziz 2023
"Can Day Trading Really Be Profitable?" (SSRN 4416622; backtest original 2016-2023). Pedido de Lean 02/12/2026.
Reglas: si la 1ra vela de 5 min (9:30-9:35 ET) cierra arriba de su apertura -> long a la apertura de la 2da
vela (9:35); si cierra abajo -> short; doji -> no opera. Stop = minimo (long) / maximo (short) de la 1ra vela.
Target = 10R. Si no toca ninguno, sale al cierre (15:59). Riesgo 1% del capital, apalancamiento max 4x.
Aca: fuera de muestra 2025-2026, QQQ y SPY (cache de riley/datos.py). Costo: paper $0.0005/accion; realista
+$0.01 de slippage por lado. Capital fijo $25k (riesgo $250). SOLO LECTURA.
"""
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).resolve().parents[1]
CAP, RIESGO = 25000.0, 250.0
PERIODOS = [("2025", "2025-01-01", "2025-12-31"), ("2026 ene-jun", "2026-01-01", "2026-06-30"),
            ("2026 jul-nov", "2026-07-01", "2026-12-31")]


def cargar(sym):
    b = pickle.loads((D / "data" / "riley" / f"{sym}_1m.pkl").read_bytes())
    df = pd.DataFrame(b, columns=["t", "o", "h", "l", "c", "v"])
    df["t"] = pd.to_datetime(df["t"], utc=True).dt.tz_convert("America/New_York")
    df = df.set_index("t")
    df["d"] = df.index.date
    df["m"] = df.index.hour * 60 + df.index.minute
    return df[(df.m >= 570) & (df.m < 960)]


def trades(df, tgtR=10.0, slip=0.0):
    out = []
    for d, g in df.groupby("d"):
        if len(g) < 300:  # dias de medio dia: igual operan, pero se saltea si faltan velas
            pass
        o5 = g[g.m < 575]
        r = g[g.m >= 575]
        if len(o5) < 3 or not len(r):
            continue
        op, cl, hi, lo = o5.o.iloc[0], o5.c.iloc[-1], o5.h.max(), o5.l.min()
        if cl == op:
            continue
        lado = 1 if cl > op else -1
        e = r.o.iloc[0] + slip * lado
        s = lo if lado == 1 else hi
        R = (e - s) * lado
        if R <= 0:
            continue
        tg = e + tgtR * R * lado
        sh = int(min(RIESGO / R, 4 * CAP / e))
        px, why = r.c.iloc[-1], "cierre"
        for h, l in zip(r.h.values, r.l.values):
            if (l <= s) if lado == 1 else (h >= s):
                px, why = s, "stop"
                break
            if (h >= tg) if lado == 1 else (l <= tg):
                px, why = tg, "target"
                break
        px -= slip * lado
        pnl_sh = (px - e) * lado - 0.001  # comision paper ida y vuelta
        out.append(dict(d=str(d), lado=lado, R=R, r=pnl_sh / R, usd=pnl_sh * sh, why=why))
    return pd.DataFrame(out)


def linea(t):
    f = []
    for nom, a, b in PERIODOS:
        x = t[(t.d >= a) & (t.d <= b)]
        f.append(f"{nom}: {len(x)} tr win {(x.r > 0).mean() * 100:.0f}% {x.r.mean():+.3f}R ${x.usd.sum():+,.0f}")
    return " | ".join(f)


if __name__ == "__main__":
    for sym in sys.argv[1:] or ["QQQ", "SPY"]:
        df = cargar(sym)
        print(f"\n=== {sym} ORB 5m (Zarattini & Aziz) ===")
        for tgt in (10.0, 3.0, 2.0):
            for slip, nom in ((0.0, "costo paper"), (0.01, "+1c slippage/lado")):
                t = trades(df, tgt, slip)
                print(f"target {tgt:>4}R {nom:18s} {linea(t)}")
        t = trades(df, 10.0, 0.01)
        print("salidas:", t.why.value_counts().to_dict(), "| long", f"{t[t.lado == 1].r.mean():+.3f}R",
              "short", f"{t[t.lado == -1].r.mean():+.3f}R")
        t["mes"] = t.d.str[:7]
        print("por mes (R total):", " ".join(f"{m[2:]}:{v:+.1f}" for m, v in t.groupby("mes").r.sum().items()))
