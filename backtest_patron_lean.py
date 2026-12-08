"""Backtest del patron de los trades manuales de Lean (27/11, pedido de Lean). Solo analisis.

Sus 4 trades (NVDA 23/11, ANF 24/11, HPQ 25/11, XP 27/11) tienen en comun:
  la accion MAS FUERTE del dia en ese momento, entrada en los primeros 45 min, arriba del VWAP,
  salida rapida (2-12 min) con ganancia chica (+0.3% a +2%), ~$40k nocional.
Lo nuevo vs backtest_scalp_manual.py / backtest_momentum_scalp.py (24/11, ambos negativos):
  filtro "solo la #1 por % del dia" + minimos crecientes, una entrada por dia.

Universo: cache band_1m de backtest_price_band.py (top 12 gappers por dia 2024-2026, $5-$200, vol prom > 1M,
  maximo del dia >= +2%; ojo: ese ultimo filtro mira el dia completo = leve sesgo a favor).
Senal (cada vela 1m cerrada entre 08:35 y 09:15 CT): la accion #1 por % vs cierre previo, con
  dia >= MIN_DIA%, precio > VWAP, VWAP subiendo (vs 10 min antes), minimo de las ultimas 5 velas > minimo de las 5 anteriores.
Entrada: apertura de la vela siguiente. Una sola entrada por dia (la primera senal).
Salida: target +T%, stop -S% (o sin stop), o tiempo 15 min (cierre de vela). Stop primero si caen en la misma vela.
Costo 0.10% ida y vuelta. Control: misma regla pero con cualquier accion del top 12 (no solo la #1).
Uso: python -u backtest_patron_lean.py
"""
import glob
import pickle
from collections import defaultdict
from datetime import time
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
SCR = r"C:\Users\lean2\AppData\Local\Temp\claude\78a14d866baa20d9\9c70fb55-bc09-4b83-ae5a-17cda56c9a1c\scratchpad"
NOTIONAL, COST = 40_000, 0.10
MAX_MIN = 15


def prev_closes():
    pc = {}
    for f in glob.glob(SCR + r"\band_daily_band_syms*.pkl"):
        for s, bs in pickle.load(open(f, "rb")).items():
            bs = sorted(bs, key=lambda b: b["d"])
            for a, b in zip(bs, bs[1:]):
                pc[(s, b["d"])] = a["c"]
    return pc


def dias():
    por_dia = defaultdict(dict)
    for f in sorted(glob.glob(SCR + r"\band_1m\*.pkl")):
        d = f.split("\\")[-1][:10]
        for s, bs in pickle.load(open(f, "rb")).items():
            if s != "SPY" and len(bs) > 60:
                por_dia[d][s] = bs
    return por_dia


def preparar(bs):
    """agrega vwap acumulado y hora CT a cada vela."""
    pv = v = 0.0
    for b in bs:
        pv += b["vw"] * b["v"]; v += b["v"]
        b["vwap"] = pv / v if v else b["c"]
        b["ct"] = b["t"].astimezone(CT)
    return bs


def ok_patron(bs, i, pc, min_dia):
    b = bs[i]
    if i < 10 or (b["c"] / pc - 1) * 100 < min_dia:
        return False
    if b["c"] <= b["vwap"] or b["vwap"] <= bs[i - 10]["vwap"]:
        return False
    return min(x["l"] for x in bs[i - 4:i + 1]) > min(x["l"] for x in bs[i - 9:i - 4])


def salir(bs, i, T, S):
    e = bs[i + 1]["o"]
    tgt, stp = e * (1 + T / 100), (e * (1 - S / 100) if S else None)
    t0 = bs[i + 1]["ct"]
    for b in bs[i + 1:]:
        if stp and b["l"] <= stp:
            return (min(stp, b["o"]) / e - 1) * 100
        if b["h"] >= tgt:
            return T
        if (b["ct"] - t0).total_seconds() / 60 >= MAX_MIN - 1:
            return (b["c"] / e - 1) * 100
    return (bs[-1]["c"] / e - 1) * 100


def correr(D, pc, min_dia, T, S, solo_top1=True):
    res = []
    for d, B in D.items():
        B = {s: bs for s, bs in B.items() if (s, d) in pc}
        if not B:
            continue
        idx = {s: {b["ct"].time(): k for k, b in enumerate(bs)} for s, bs in B.items()}
        hecho = False
        for m in range(35, 76):  # 08:35 .. 09:15 CT
            t = time(8 + m // 60, m % 60)
            vivos = [(s, idx[s][t]) for s in B if t in idx[s] and idx[s][t] + 1 < len(B[s])]
            if not vivos:
                continue
            vivos.sort(key=lambda x: B[x[0]][x[1]]["c"] / pc[(x[0], d)], reverse=True)
            cands = vivos[:1] if solo_top1 else vivos
            for s, i in cands:
                if ok_patron(B[s], i, pc[(s, d)], min_dia):
                    r = salir(B[s], i, T, S) - COST
                    res.append((d, s, r))
                    hecho = True
                    break
            if hecho:
                break
    return res


def resumen(res):
    if not res:
        return "sin trades"
    usd = [r / 100 * NOTIONAL for _, _, r in res]
    por_ano = defaultdict(list)
    for (d, _, _), u in zip(res, usd):
        por_ano[d[:4]].append(u)
    anos = "  ".join(f"{a}: n={len(v):>3} ${sum(v) / len(v):+5.0f}/tr" for a, v in sorted(por_ano.items()))
    return (f"n={len(res):>3} gana {sum(u > 0 for u in usd) / len(usd) * 100:3.0f}%  ${sum(usd) / len(usd):+5.0f}/trade"
            f"  total ${sum(usd):+8,.0f}  | {anos}")


def main():
    pc, D = prev_closes(), dias()
    for s in D.values():
        for bs in s.values():
            preparar(bs)
    print(f"{len(D)} dias ({min(D)} a {max(D)}), ${NOTIONAL:,} por trade, costo {COST}% ida y vuelta, salida maxima {MAX_MIN} min\n")
    for min_dia in (5, 10):
        print(f"===== #1 del dia, >= +{min_dia}% =====")
        for T in (0.5, 1.0, 1.5):
            for S in (0.5, 1.0, 1.5, None):
                print(f"  target +{T}%  stop {('-' + str(S) + '%') if S else 'sin stop':<8} {resumen(correr(D, pc, min_dia, T, S))}")
        print(f"  CONTROL (cualquiera del top 12) target +1% stop -1%:     "
              f"{resumen(correr(D, pc, min_dia, 1.0, 1.0, solo_top1=False))}\n")


if __name__ == "__main__":
    main()
