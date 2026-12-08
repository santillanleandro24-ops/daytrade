"""ICT (Inner Circle Trader) "Silver Bullet" mecanizado, pedido de Lean 02/12/2026 ("proba con otro trader").
Fuente: video ICT "2023 ICT Mentorship - ICT Silver Bullet Time Based Trading Model" (tRq1hyGGtl4).
QQQ = proxy NQ, SPY = proxy ES, velas 1m SIP (cache data/riley). SOLO LECTURA.
Reglas mecanizadas:
 - Ventana AM 10:00-11:00 ET (y PM 14:00-15:00 ET como variante). Un trade por ventana.
 - Barrida de liquidez previa: en los 30 min anteriores al FVG el precio perforo un swing (minimo de las 20 velas
   previas para long / maximo para short) o el minimo/maximo de la sesion o del premarket.
 - Desplazamiento + cambio de estructura: FVG 1m de 3 velas (long: low[i] > high[i-2]) cuya vela del medio cierra
   por encima del maximo de las 10 velas anteriores (long). El FVG tiene que formarse DENTRO de la ventana.
 - Entrada: limit en el borde proximo del FVG (long: low[i]) si el precio vuelve antes de las 11:00 (o 15:00).
 - Stop: extremo de la pierna (minimo desde la barrida hasta el FVG) - 1 centavo.
 - Target ("draw on liquidity"): el swing alto (pivote 1m, 5 velas c/lado) mas cercano por encima de la entrada,
   desde el premarket, o el maximo del dia anterior; tiene que ofrecer >= 0.15% (= "10 handles" del ES).
 - Salida: target, stop o 15:55 ET. Misma vela de fill que toca el stop = stop; en la vela de fill no se cuenta target.
Variantes: R:R minimo al target (0 / 1 / 2), sesgo diario (cierre previo en la mitad alta del rango del dia ->
solo long, baja -> solo short), ventana AM/PM. Costo $0.02/accion ida y vuelta. Riesgo $500 por trade.
Uso: python -u ict/bt_silver_bullet.py
"""
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).resolve().parents[1]
RIESGO, COSTO, FRAME = 500.0, 0.02, 0.0015
PERIODOS = [("2025", "2025-01-01", "2025-12-31"), ("2026 ene-jun", "2026-01-01", "2026-06-30"),
            ("2026 jul-nov", "2026-07-01", "2026-12-31")]


def cargar(sym):
    b = pickle.loads((D / "data" / "riley" / f"{sym}_1m.pkl").read_bytes())
    df = pd.DataFrame(b, columns=["t", "o", "h", "l", "c", "v"])
    df["t"] = pd.to_datetime(df["t"], utc=True).dt.tz_convert("America/New_York")
    df = df.set_index("t")
    df["d"] = df.index.date
    df["m"] = df.index.hour * 60 + df.index.minute
    return df


def senales(df, w0, w1):
    out = []
    dias = sorted(df.d.unique())
    byd = {d: g for d, g in df.groupby("d")}
    prev = None
    for d in dias:
        g = byd[d]
        rth_prev = prev
        prev = g[(g.m >= 570) & (g.m < 960)]
        if rth_prev is None or len(rth_prev) < 300 or len(prev) < 300:
            continue
        pdh, pdl, pdc = rth_prev.h.max(), rth_prev.l.min(), rth_prev.c.iloc[-1]
        sesgo = 1 if pdc > (pdh + pdl) / 2 else -1
        x = g[(g.m >= 240) & (g.m < 960)]  # premarket + RTH
        T, O, H, L, C, M = x.index, x.o.values, x.h.values, x.l.values, x.c.values, x.m.values
        n = len(x)
        # pivotes 1m (5 velas por lado): se conocen 5 velas despues
        ph = [i for i in range(5, n - 5) if H[i] == H[i - 5:i + 6].max()]
        pl = [i for i in range(5, n - 5) if L[i] == L[i - 5:i + 6].min()]
        for lado in (1, -1):
            for i in range(25, n):
                if not (w0 <= M[i] < w1):
                    continue
                if lado == 1:
                    if not (L[i] > H[i - 2] and C[i - 1] > H[i - 12:i - 1].max()):
                        continue
                    a = max(0, i - 32)
                    j = a + int(np.argmin(L[a:i]))  # minimo de la pierna
                    if not (L[j] < L[max(0, j - 20):j].min() if j > 0 else False):
                        continue  # no barrio liquidez
                    e, s = L[i], L[j] - 0.01
                    cand = [H[k] for k in ph if k + 5 <= i and H[k] > e] + ([pdh] if pdh > e else [])
                else:
                    if not (H[i] < L[i - 2] and C[i - 1] < L[i - 12:i - 1].min()):
                        continue
                    a = max(0, i - 32)
                    j = a + int(np.argmax(H[a:i]))
                    if not (H[j] > H[max(0, j - 20):j].max() if j > 0 else False):
                        continue
                    e, s = H[i], H[j] + 0.01
                    cand = [L[k] for k in pl if k + 5 <= i and L[k] < e] + ([pdl] if pdl < e else [])
                cand = [c for c in cand if abs(c - e) >= FRAME * e]
                if not cand:
                    continue
                tg = min(cand) if lado == 1 else max(cand)
                R = (e - s) * lado
                if R <= 0.02:
                    continue
                out.append(dict(d=str(d), lado=lado, e=e, s=s, tg=tg, R=R, rr=(tg - e) * lado / R,
                                sesgo=sesgo * lado, i=i, w1=w1, H=H, L=L, C=C, O=O, M=M))
                break  # primer setup valido de la ventana por lado
    return out


def simular(sg):
    lado, e, s, tg, R = sg["lado"], sg["e"], sg["s"], sg["tg"], sg["R"]
    H, L, C, O, M = sg["H"], sg["L"], sg["C"], sg["O"], sg["M"]
    fill = None
    for k in range(sg["i"] + 1, len(H)):
        hi, lo = H[k], L[k]
        if fill is None:
            if M[k] >= sg["w1"]:
                return None
            # si antes de volver al FVG toca el target, el setup se invalida
            if (hi >= tg) if lado == 1 else (lo <= tg):
                return None
            if (lo <= e) if lado == 1 else (hi >= e):
                fill = k
                if (lo <= s) if lado == 1 else (hi >= s):
                    return -1 - COSTO / R, M[k]
            continue
        if (lo <= s) if lado == 1 else (hi >= s):
            px = min(s, O[k]) if lado == 1 else max(s, O[k])
            return (px - e) * lado / R - COSTO / R, M[k]
        if (hi >= tg) if lado == 1 else (lo <= tg):
            return (tg - e) * lado / R - COSTO / R, M[k]
        if M[k] >= 955:
            return (C[k] - e) * lado / R - COSTO / R, M[k]
    return (C[-1] - e) * lado / R - COSTO / R, M[-1]


def correr(sgs, filtro):
    tr = []
    por_dia = {}
    for x in sorted(sgs, key=lambda z: (z["d"], z["i"])):
        if not filtro(x):
            continue
        if x["d"] in por_dia:  # un trade por ventana: el primero que llena
            continue
        r = simular(x)
        if r is None:
            continue
        por_dia[x["d"]] = 1
        tr.append((x["d"], r[0]))
    return tr


def linea(tr):
    f = []
    for nom, a, b in PERIODOS:
        rs = [r for d, r in tr if a <= d <= b]
        f.append(f"{nom}: {len(rs):3d} tr win {np.mean([r > 0 for r in rs]) * 100 if rs else 0:3.0f}% "
                 f"{np.mean(rs) if rs else 0:+.2f}R ${sum(rs) * RIESGO:+8,.0f}")
    return " | ".join(f)


FILTROS = {
    "base (rr>=0)": lambda x: True,
    "rr>=1": lambda x: x["rr"] >= 1,
    "rr>=2": lambda x: x["rr"] >= 2,
    "sesgo diario": lambda x: x["sesgo"] == 1,
    "sesgo + rr>=1": lambda x: x["sesgo"] == 1 and x["rr"] >= 1,
    "sesgo + rr>=2": lambda x: x["sesgo"] == 1 and x["rr"] >= 2,
}

if __name__ == "__main__":
    for sym in sys.argv[1:] or ["QQQ", "SPY"]:
        df = cargar(sym)
        for nom, w0, w1 in (("AM 10-11", 600, 660), ("PM 14-15", 840, 900)):
            sgs = senales(df, w0, w1)
            print(f"\n=== {sym} Silver Bullet {nom}: {len(sgs)} setups candidatos ===", flush=True)
            for fn, f in FILTROS.items():
                print(f"{fn:15s} {linea(correr(sgs, f))}", flush=True)
