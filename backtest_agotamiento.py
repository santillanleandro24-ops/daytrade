"""IDEA (Lean 23/11): "agotamiento de venta" -> se ve en el volumen cuando dejan de vender y empiezan a comprar? (caso NVDA 23/11)
Solo analisis, no opera.

Patron (velas 1m IEX, lo mismo que Jarvis ve en vivo; sin mirar el futuro):
  1. Caida: desde el maximo del dia (HOD) el precio cae >= DROP%; en la caida (HOD -> minimo) el volumen de velas
     rojas es >= 1.5x el de velas verdes (dominan los vendedores).
  2. Giro: despues del minimo, en las ultimas N velas el volumen verde es >= K x el rojo, la ultima vela es verde,
     cierra sobre el maximo de la vela anterior y el volumen de esas N velas no es chico (>= 70% del promedio por
     vela de la caida). El minimo tiene que tener >= 2 velas de antiguedad.
  Entrada: apertura de la vela siguiente, hasta las 10:30 CT. Stop: minimo de la caida - 0.01 (riesgo 0.3%-5%).
  Salidas (variantes): 1R, 2R, VWAP (si se entra debajo del VWAP), mitad de la caida; max 60 min; 14:45 CT.
  CONTROL "sin volumen": mismas entradas de precio (caida + vela verde que supera la anterior) sin mirar volumen.
  Si el control da igual que el patron con volumen, el volumen no agrega nada.
Universo: los candidatos ya bajados por backtest_price_band.py (top 12 gappers por dia, $5-$100 y $100-$200,
  2024-2026). Costo 0.1% ida y vuelta. Tamano: riesgo $500, nocional <= $25,000.
Uso: python -u backtest_agotamiento.py
"""
import glob
import pickle
import statistics as st
from datetime import time
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
CACHE = r"C:\Users\lean2\AppData\Local\Temp\claude\78a14d866baa20d9\9c70fb55-bc09-4b83-ae5a-17cda56c9a1c\scratchpad\band_1m"
COST, RISK_USD, CAP = 0.10, 500.0, 25_000.0
LAST_ENTRY, FLAT = time(10, 30), time(14, 45)


def day_bars():
    for f in sorted(glob.glob(CACHE + r"\*.pkl")):
        d = f.split("\\")[-1][:10]
        B = pickle.load(open(f, "rb"))
        for s, bs in B.items():
            if s != "SPY" and len(bs) > 60:
                yield d, s, bs


def signal(bs, pre, drop, n, k, use_vol):
    """Primera senal del dia: (indice vela de giro, indice del minimo, HOD) o None. pre = sumas acumuladas."""
    red_c, green_c = pre
    hod, ih, il = bs[0]["h"], 0, 0
    for i in range(1, len(bs) - 1):
        if bs[i]["t"].astimezone(CT).time() > LAST_ENTRY:
            return None
        if bs[i]["h"] > hod:
            hod, ih, il = bs[i]["h"], i, i
            continue
        if bs[i]["l"] < bs[il]["l"]:
            il = i
        low = bs[il]["l"]
        if (hod - low) / hod * 100 < drop or i - il < 2:
            continue
        last, prev = bs[i], bs[i - 1]
        if not (last["c"] > last["o"] and last["c"] > prev["h"]):
            continue
        if use_vol:
            red = red_c[il + 1] - red_c[ih]
            green = green_c[il + 1] - green_c[ih]
            if red < 1.5 * max(green, 1):
                continue
            a = max(il + 1, i - n + 1)
            g = green_c[i + 1] - green_c[a]
            r = red_c[i + 1] - red_c[a]
            fall_avg = (red + green) / (il - ih + 1)
            if g < k * max(r, 1) or (g + r) / (i + 1 - a) < 0.7 * fall_avg:
                continue
        return i, il, hod
    return None


def trade(bs, i, il, hod, tgt_mode):
    e0 = bs[i + 1]["o"]
    stop = bs[il]["l"] - 0.01
    risk = (e0 - stop) / e0 * 100
    if not 0.3 <= risk <= 5:
        return None
    pv = sum(b["v"] for b in bs[:i + 1])
    vw = sum(b["vw"] * b["v"] for b in bs[:i + 1]) / pv if pv else None
    if tgt_mode == "1R":
        tgt = e0 + (e0 - stop)
    elif tgt_mode == "2R":
        tgt = e0 + 2 * (e0 - stop)
    elif tgt_mode == "VWAP":
        if not vw or vw <= e0:
            return None
        tgt = vw
    else:                                           # "mitad": recupera la mitad de la caida
        tgt = bs[il]["l"] + (hod - bs[il]["l"]) / 2
        if tgt <= e0:
            return None
    t0 = bs[i + 1]["t"]
    xp, why = None, None
    for b in bs[i + 1:]:
        if b["l"] <= stop:
            xp, why = min(stop, b["o"]), "stop"
            break
        if b["h"] >= tgt:
            xp, why = max(tgt, b["o"]) if b is not bs[i + 1] else tgt, "target"
            break
        if (b["t"] - t0).total_seconds() >= 3600 or b["t"].astimezone(CT).time() >= FLAT:
            xp, why = b["c"], "tiempo"
            break
    if xp is None:
        xp, why = bs[-1]["c"], "tiempo"
    ret = (xp - e0) / e0 * 100 - COST
    pos = min(RISK_USD / (risk / 100), CAP)
    return {"R": ret / risk, "usd": pos * ret / 100, "why": why, "risk": risk, "tgt_r": (tgt - e0) / (e0 - stop)}


def line(name, T):
    cells = []
    ok = True
    for y in ("2024", "2025", "2026"):
        sub = [t for t in T if t["d"][:4] == y]
        if len(sub) < 8:
            ok = False
        if not sub:
            cells.append(f"{'n=0':<30}")
            continue
        m = st.mean(t["R"] for t in sub)
        ok &= m > 0
        cells.append(f"n={len(sub):>4} {sum(t['R'] > 0 for t in sub) / len(sub) * 100:>3.0f}% {m:+.2f}R ${st.mean(t['usd'] for t in sub):+4.0f}")
    print(f"  {'PASA ' if ok else '     '}{name:<40} | " + " | ".join(cells))


def main():
    CONFIGS = [(drop, tgt, use_vol, n, k) for drop in (3, 5) for tgt in ("1R", "2R", "VWAP", "mitad")
               for use_vol, n, k in [(False, 0, 0), (True, 3, 1.5), (True, 5, 1.5), (True, 5, 2.0), (True, 10, 1.5)]]
    T = {c: [] for c in CONFIGS}
    nd = 0
    for d, s, bs in day_bars():
        bs = [b for b in bs if b["t"].astimezone(CT).time() <= time(11, 35)]
        if len(bs) < 30:
            continue
        nd += 1
        red_c, green_c = [0], [0]
        for b in bs:
            red_c.append(red_c[-1] + (b["v"] if b["c"] < b["o"] else 0))
            green_c.append(green_c[-1] + (b["v"] if b["c"] >= b["o"] else 0))
        sigs = {}
        for c in CONFIGS:
            drop, tgt, use_vol, n, k = c
            key = (drop, use_vol, n, k)
            if key not in sigs:
                sigs[key] = signal(bs, (red_c, green_c), drop, n, k, use_vol)
            if sigs[key]:
                t = trade(bs, *sigs[key], tgt)
                if t:
                    T[c].append({**t, "d": d, "sym": s})
    print(f"{nd:,} accion-dias (gappers 2024-2026)\n")
    print("Celdas por ano: n, % ganadores, R promedio, $ promedio (riesgo $500, costo 0.1%). PASA = positivo los 3 anos, n>=8\n")
    for drop in (3, 5):
        for tgt in ("1R", "2R", "VWAP", "mitad"):
            print(f"Caida >= {drop}% | target {tgt}")
            for use_vol, n, k in [(False, 0, 0), (True, 3, 1.5), (True, 5, 1.5), (True, 5, 2.0), (True, 10, 1.5)]:
                line("CONTROL sin volumen" if not use_vol else f"volumen: ult {n} velas verde >= {k}x rojo",
                     T[(drop, tgt, use_vol, n, k)])
            print()
    pickle.dump(T, open(CACHE[:-len("band_1m")] + "agotamiento_trades.pkl", "wb"))


if __name__ == "__main__":
    main()
