"""Backtest de la estrategia "Reddit" sobre QQQ (aproximacion de la de NQ, solo analisis).

Niveles del dia (calculados con dias ANTERIORES, sin mirar el futuro):
  dia previo: POC, VAH, VAL (area de valor 70%), maximo y minimo | semana (5 dias): POC/VAH/VAL | mes (20 dias): POC/VAH/VAL
Senal de absorcion en velas de 30 s (09:35-15:30 ET):
  SHORT: la vela toca un nivel desde abajo (max >= nivel - tol, apertura < nivel + tol), el delta comprador es
         grande (> K x mediana del |delta| de las ultimas 40 velas) y el precio NO avanza (cierre - apertura <= 0.02).
  LONG:  espejo en soporte con delta vendedor grande.
Entrada en la apertura de la vela siguiente. Stop: extremo de las ultimas 4 velas + 0.02. Target: siguiente nivel a
>= 1R (tope 3R); si no hay, 2R. Con +1R el stop sigue al extremo de las ultimas 4 velas. Cierre forzado 15:45 ET.
Costos: 0.01 por lado. Si en la misma vela tocan stop y target, se toma el stop (conservador).
Control: --sin-absorcion toma todos los toques de nivel (para ver si la absorcion agrega algo).
Uso: python -u backtest.py [--k 2.0] [--sin-absorcion] [--solo-short]
"""
import csv
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

from common import DATA, START_EQUITY

TOL, COST, LOOK, MAXTR = 0.08, 0.01, 40, 6
RISK_PCT, BP = 0.01, 4.0          # 1% de riesgo, poder de compra intradia 4x
K = float(sys.argv[sys.argv.index("--k") + 1]) if "--k" in sys.argv else 2.0
NOABS = "--sin-absorcion" in sys.argv
SOLO_SHORT = "--solo-short" in sys.argv
SOLO_WM = "--solo-wm" in sys.argv          # solo niveles semanales/mensuales


def load_days():
    out = []
    for f in sorted(DATA.glob("QQQ_*_30s.csv")):
        d = f.name[4:14]
        with f.open() as fh:
            bars = [{k: (v if k == "t" else float(v)) for k, v in r.items()} for r in csv.DictReader(fh)]
        vp = {}
        with (DATA / f"QQQ_{d}_vp.csv").open() as fh:
            for r in csv.DictReader(fh):
                vp[float(r["price"])] = float(r["vol"])
        out.append((d, bars, vp))
    return out


def profile(vps):
    agg = defaultdict(float)
    for vp in vps:
        for p, v in vp.items():
            agg[p] += v
    px = sorted(agg)
    tot = sum(agg.values())
    poc = max(px, key=lambda p: agg[p])
    i = j = px.index(poc)
    acc = agg[poc]
    while acc < 0.7 * tot and (i > 0 or j < len(px) - 1):
        up = agg[px[j + 1]] if j < len(px) - 1 else -1
        dn = agg[px[i - 1]] if i > 0 else -1
        if up >= dn:
            j += 1
            acc += up
        else:
            i -= 1
            acc += dn
    return poc, px[j], px[i]


def levels(hist):
    L = []
    _, pb, pvp = hist[-1]
    poc, vah, val = profile([pvp])
    L += [("D_POC", poc), ("D_VAH", vah), ("D_VAL", val),
          ("D_HIGH", max(b["h"] for b in pb)), ("D_LOW", min(b["l"] for b in pb))]
    for name, n in (("W", 5), ("M", 20)):
        if len(hist) >= n:
            poc, vah, val = profile([x[2] for x in hist[-n:]])
            L += [(f"{name}_POC", poc), (f"{name}_VAH", vah), (f"{name}_VAL", val)]
    L.sort(key=lambda x: x[1])
    merged = []
    for nm, p in L:                         # junta niveles a menos de 0.10
        if merged and p - merged[-1][1] < 0.10:
            merged[-1] = (merged[-1][0] + "+" + nm, (merged[-1][1] + p) / 2)
        else:
            merged.append((nm, p))
    return merged


def run_day(d, bars, L):
    trades, pos, cool, used = [], None, 0, {}
    for i in range(LOOK, len(bars) - 1):
        b, t = bars[i], bars[i]["t"]
        if pos:
            side, e, stop, tgt, risk, nm, te = pos
            fav = (e - b["l"]) if side < 0 else (b["h"] - e)
            hit_stop = b["h"] >= stop if side < 0 else b["l"] <= stop
            hit_tgt = b["l"] <= tgt if side < 0 else b["h"] >= tgt
            ex = None
            if hit_stop:
                ex, why = stop, "stop"
            elif hit_tgt:
                ex, why = tgt, "target"
            elif t >= "15:45:00":
                ex, why = b["c"], "cierre"
            if ex is not None:
                r = (((e - ex) if side < 0 else (ex - e)) - 2 * COST) / risk
                trades.append({"d": d, "t": te, "side": "SHORT" if side < 0 else "LONG", "nivel": nm, "e": e,
                               "risk": round(risk, 3), "salida": why, "r": round(r, 2)})
                pos, cool = None, i + 2
                continue
            if fav >= risk:                 # trailing detras de los extremos de 4 velas
                w = bars[i - 3:i + 1]
                ns = max(x["h"] for x in w) + 0.02 if side < 0 else min(x["l"] for x in w) - 0.02
                stop = min(stop, ns) if side < 0 else max(stop, ns)
                pos = (side, e, stop, tgt, risk, nm, te)
            continue
        if i < cool or not ("09:35:00" <= t <= "15:30:00") or len(trades) >= MAXTR:
            continue
        med = st.median(abs(x["buy"] - x["sell"]) for x in bars[i - LOOK:i]) or 1
        delta = b["buy"] - b["sell"]
        for nm, lv in L:
            if used.get(nm, -99) > i - 20:  # mismo nivel: 10 min de espera
                continue
            if SOLO_WM and "W_" not in nm and "M_" not in nm:
                continue
            short = b["h"] >= lv - TOL and b["o"] < lv + TOL and b["c"] <= lv + 0.02
            long_ = b["l"] <= lv + TOL and b["o"] > lv - TOL and b["c"] >= lv - 0.02
            if short:
                ok = NOABS or (delta > K * med and b["c"] - b["o"] <= 0.02)
                side = -1
            elif long_ and not SOLO_SHORT:
                ok = NOABS or (-delta > K * med and b["o"] - b["c"] <= 0.02)
                side = 1
            else:
                continue
            if not ok:
                continue
            w = bars[i - 3:i + 1]
            e = bars[i + 1]["o"] + (COST if side > 0 else -COST)
            stop = max(x["h"] for x in w) + 0.02 if side < 0 else min(x["l"] for x in w) - 0.02
            risk = (stop - e) if side < 0 else (e - stop)
            if not (0.05 <= risk <= 0.60):
                continue
            cands = [p for _, p in L if (e - p >= risk if side < 0 else p - e >= risk)]
            tgt = (max(cands) if side < 0 else min(cands)) if cands else None
            lim = e - 3 * risk if side < 0 else e + 3 * risk
            if tgt is None:
                tgt = e - 2 * risk if side < 0 else e + 2 * risk
            tgt = max(tgt, lim) if side < 0 else min(tgt, lim)
            pos, used[nm] = (side, e, stop, tgt, risk, nm, bars[i + 1]["t"]), i
            break
    return trades


def main():
    days = load_days()
    allt = []
    for k in range(1, len(days)):
        d, bars, _ = days[k]
        allt += run_day(d, bars, levels(days[max(0, k - 20):k]))
    if not allt:
        print("Sin trades.")
        return
    eq, peak, mdd = START_EQUITY, START_EQUITY, 0.0
    for t in allt:
        sh = int(min(eq * RISK_PCT / t["risk"], eq * BP / t["e"]))
        t["acc"] = sh
        t["usd"] = round(sh * t["risk"] * t["r"], 2)
        eq += t["usd"]
        peak = max(peak, eq)
        mdd = max(mdd, peak - eq)
    with (Path(__file__).parent / "backtest_trades.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(allt[0].keys()))
        w.writeheader()
        w.writerows(allt)
    nd = len(days) - 1
    mode = "SIN absorcion (control)" if NOABS else f"absorcion K={K}"
    print(f"Modo: {mode}{' solo short' if SOLO_SHORT else ''}{' solo niveles W/M' if SOLO_WM else ''} | {nd} dias ({days[1][0]} a {days[-1][0]})")
    print(f"{'Grupo':<8}{'Trades':>7}{'Gan%':>6}{'R prom':>8}{'R total':>9}{'$ total':>11}{'$/trade':>9}{'Acc prom':>9}")
    for side in ("SHORT", "LONG", "TODOS"):
        T = [t for t in allt if side == "TODOS" or t["side"] == side]
        if not T:
            continue
        usd = sum(t["usd"] for t in T)
        print(f"{side:<8}{len(T):>7}{sum(t['r'] > 0 for t in T) / len(T) * 100:>5.0f}%"
              f"{st.mean(t['r'] for t in T):>+8.2f}{sum(t['r'] for t in T):>+9.1f}{usd:>+11,.0f}"
              f"{usd / len(T):>+9,.0f}{st.mean(t['acc'] for t in T):>9,.0f}")
    print(f"Capital: ${START_EQUITY:,.0f} -> ${eq:,.0f}  ({(eq / START_EQUITY - 1) * 100:+.1f}%) | "
          f"drawdown max ${mdd:,.0f} | {len(allt) / nd:.1f} trades/dia | riesgo {RISK_PCT:.0%}, tope nocional {BP:.0f}x")
    by = defaultdict(list)
    for t in allt:
        by[t["salida"]].append(t["r"])
    print("Salidas: " + ", ".join(f"{k} {len(v)} ({st.mean(v):+.2f}R)" for k, v in by.items()))
    capped = sum(1 for t in allt if t["acc"] < int(START_EQUITY * RISK_PCT / t["risk"]) - 1)
    print(f"Riesgo prom por accion ${st.mean(t['risk'] for t in allt):.2f}; "
          f"{capped} de {len(allt)} trades limitados por el tope de nocional")


if __name__ == "__main__":
    main()
