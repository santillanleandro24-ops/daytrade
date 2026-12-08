"""Cruza los trades de los backtests de traders de YouTube (Ross, Riley, Aziz, ICT, Qullamaggie) y de Jarvis con el
regimen del dia. Pedido de Lean 02/12/2026: "fijate si funcionan cuando el mercado esta nervioso o tranquilo".
Regimen (todo con datos hasta el cierre PREVIO): HMM CALMO/NORMAL/NERVIOSO de regimen.py (QQQ) y tendencia
QQQ > SMA50. Nota: los parametros del HMM se ajustan con toda la historia 2018-hoy (el filtrado dia a dia es causal).
Para no engaNarnos: cada celda se separa por anio (2025 / 2026) y se exige el mismo signo en los dos.
SOLO LECTURA. Uso: python -u regimen_traders.py
"""
import csv
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

D = Path(__file__).resolve().parent
for sub in ("shortgap", "qull", "ict", "aziz", "riley", ""):
    sys.path.append(str(D / sub))
import alpaca_common as A  # noqa: E402

CACHE = D / "data" / "regimen_trades.pkl"


def regimenes():
    import backtest as SG  # shortgap/backtest.py: regimes() = HMM con info hasta el cierre previo
    return SG.regimes()


def tendencia():
    import regimen as R
    bars = R.qqq_daily()
    c = np.array([b["c"] for b in bars])
    s50 = np.convolve(c, np.ones(50) / 50, "valid")
    out = {}
    for j in range(50, len(bars)):
        out[bars[j]["t"][:10]] = "alcista" if c[j - 1] > s50[j - 50] else "bajista"  # cierre previo vs SMA50 previa
    return out


def trades():
    if CACHE.exists():
        return pickle.loads(CACHE.read_bytes())
    T = defaultdict(list)  # estrategia -> [(fecha, R)]
    # Ross v2 (mejor variante fijo10)
    for f in ("jv2_2025_fijo10.csv", "jv2_2026a_fijo10.csv", "jv2_2026b_fijo10.csv"):
        for r in csv.DictReader(open(D / "pilares" / f, encoding="utf-8-sig")):
            T["Ross v2 (fijo10)"].append((r["Fecha"], float(r["R"])))
    # Riley base K=2.5, 2R
    import bt_riley as RL
    for s in ("QQQ", "SPY"):
        sg = RL.senales(RL.cargar(s), 2.5)
        T[f"Riley {s}"] += [(str(d), r) for d, r, _ in RL.correr(sg, "2R", lambda x: True)]
    # Aziz ORB QQQ/SPY 10R con 1c
    import bt_orb_qqq as AQ
    for s in ("QQQ", "SPY"):
        t = AQ.trades(AQ.cargar(s), 10.0, 0.01)
        T[f"Aziz ORB {s}"] += list(zip(t.d, t.r))
    # Aziz stocks in play: muestra con ticks
    for r in csv.DictReader(open(D / "reportes" / "aziz_ticks.csv")):
        T["Aziz SIP (ticks)"].append((r["fecha"], float(r["R_ticks"])))
    # ICT Silver Bullet base, AM y PM
    import bt_silver_bullet as IC
    for s in ("QQQ", "SPY"):
        df = IC.cargar(s)
        for nom, w0, w1 in (("AM", 600, 660), ("PM", 840, 900)):
            T[f"ICT {s} {nom}"] += IC.correr(IC.senales(df, w0, w1), lambda x: True)
    # Qullamaggie base (sin filtro de mercado, SMA10) y selectiva
    import bt_breakout as QB
    S, idx, fechas, top = QB.preparar()
    QB.TIGHT = 1.5
    c = QB.candidatos(S, idx, fechas, top)
    ent = QB.entradas(S, c)
    T["Qull base"] = [(t[0], t[2]) for t in QB.correr(S, idx, c, ent, None, trail="s20")]
    QB.TIGHT = 1.0
    c = QB.candidatos(S, idx, fechas, top)
    ent = QB.entradas(S, c)
    T["Qull selectiva (sin filtro mercado)"] = [(t[0], t[2]) for t in QB.correr(S, idx, c, ent, None, trail="s20")]
    # Jarvis real (paper)
    for r in csv.DictReader(open(D / "journal.csv", encoding="utf-8-sig")):
        try:
            T["Jarvis (real paper)"].append((r["Fecha"], float(r.get("Resultado R") or r.get("R") or "")))
        except ValueError:
            pass
    T = dict(T)
    CACHE.write_bytes(pickle.dumps(T))
    return T


def celda(xs):
    if not xs:
        return "      -      "
    return f"{np.mean(xs):+.2f}R n{len(xs):<5d}"


if __name__ == "__main__":
    A.load_env()
    T = trades()
    reg, ten = regimenes(), tendencia()
    for nombre, dim, cats in (("REGIMEN HMM", reg, ("CALMO", "NORMAL", "NERVIOSO")),
                              ("TENDENCIA QQQ vs SMA50", ten, ("alcista", "bajista"))):
        print(f"\n=========== {nombre} (R por trade; cada celda: 2025 | 2026) ===========")
        print(f"{'estrategia':36s}" + "".join(f"{c:^36s}" for c in cats) + "  consistente")
        for est, xs in T.items():
            fila, cons = f"{est:36s}", []
            for c in cats:
                a = [r for d, r in xs if dim.get(d) == c and d < "2026"]
                b = [r for d, r in xs if dim.get(d) == c and d >= "2026"]
                fila += f"{celda(a)} | {celda(b)}   "
                if len(a) >= 20 and len(b) >= 20 and np.mean(a) > 0 and np.mean(b) > 0:
                    cons.append(c)
            print(fila + ("  + en " + ",".join(cons) if cons else ""))
    # dias por regimen en el periodo
    dias = [d for d in reg if "2025-01-01" <= d <= "2026-11-30"]
    print("\nDias por regimen 2025-2026:", {c: sum(reg[d] == c for d in dias) for c in ("CALMO", "NORMAL", "NERVIOSO")})
