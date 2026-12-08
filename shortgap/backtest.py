"""Backtest "short gap y caida" (solo analisis, NO opera). Idea del 18/11.

Dia valido: regimen HMM del dia = NERVIOSO (calculado con datos hasta el cierre de AYER, como regimen.py).
Filtro de mercado (por defecto): QQQ abre con gap arriba (>= 0.2%) y una vela de 5 min cierra debajo del VWAP
antes de las 10:00 ET (09:00 CT).
Senal por accion (gap arriba >= --gap %, def 1%):
  1. pierde el VWAP: una vela de 5 min cierra debajo del VWAP antes de las 11:00 ET
  2. retest fallido: una vela posterior llega al VWAP (max >= VWAP - 0.1 ATR) y cierra debajo, en rojo
  3. entrada: venta en corto stop en (minimo de la vela del retest - 0.01), valida 2 velas, antes de 12:30 ET (11:30 CT)
Stop: maximo del retest + 0.02. Target 2R. Con +1R el stop pasa a breakeven (como Jarvis). Cierre 15:45 ET (14:45 CT).
Si en la misma vela tocan stop y target, cuenta stop. Costos 0.01 por accion por lado.
Tamano como Jarvis: capital $25k reinvirtiendo, 2% de riesgo, nocional <= capital. Max 4 trades por dia, 1 por accion.
Uso: python -u backtest.py [--gap 1.0] [--sin-filtro-qqq] [--todos-regimenes] [--sin-be]
"""
import csv
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import regimen as R  # noqa: E402
from alpaca_common import load_env  # noqa: E402

DATA = HERE / "data"
GAP = float(sys.argv[sys.argv.index("--gap") + 1]) if "--gap" in sys.argv else 1.0
FILTRO_QQQ = "--sin-filtro-qqq" not in sys.argv
TODOS = "--todos-regimenes" in sys.argv
BE = "--sin-be" not in sys.argv
COST, CAP0, RISK = 0.01, 25_000.0, 0.02


def regimes():
    """Regimen pronosticado para cada dia con informacion hasta el cierre previo."""
    load_env()
    bars = R.qqq_daily()
    c = np.array([b["c"] for b in bars]); h = np.array([b["h"] for b in bars]); l = np.array([b["l"] for b in bars])
    X = np.column_stack([np.diff(np.log(c)) * 100, np.log(np.log(h[1:] / l[1:]) * 100)])
    rng = np.random.default_rng(7)
    mu, var, A, pi, _ = max((R.fit(X, rng) for _ in range(5)), key=lambda r: r[4])
    o = np.argsort(mu[:, 1]); mu, var, A, pi = mu[o], var[o], A[np.ix_(o, o)], pi[o]
    lb = R.logpdf(X, mu, var)
    alpha, _ = R.forward(np.exp(lb - lb.max(1, keepdims=True)), pi, A)
    out = {}
    for j in range(2, len(bars)):        # alpha[j-2] = estado del dia bars[j-1]
        out[bars[j]["t"][:10]] = R.NAMES[int((alpha[j - 2] @ A).argmax())]
    return out


def load(sym):
    days = defaultdict(list)
    with (DATA / f"{sym}_5m.csv").open() as fh:
        for r in csv.DictReader(fh):
            days[r["d"]].append({"t": r["t"], **{k: float(r[k]) for k in "ohlcv"}})
    return dict(sorted(days.items()))


def with_vwap(bars):
    pv = vol = 0.0
    for b in bars:
        tp = (b["h"] + b["l"] + b["c"]) / 3
        pv += tp * b["v"]; vol += b["v"]
        b["vw"] = pv / vol if vol else b["c"]
    return bars


def qqq_ok(bars, prev_c):
    if not bars or bars[0]["o"] < prev_c * 1.002:
        return False
    return any(b["c"] < b["vw"] and b["t"] < "10:00" for b in bars)


def signal(sym, d, bars, prev_c):
    if not bars or bars[0]["o"] < prev_c * (1 + GAP / 100):
        return None
    lost = None
    for i, b in enumerate(bars):
        if b["t"] >= "11:00":
            break
        if b["c"] < b["vw"]:
            lost = i
            break
    if lost is None:
        return None
    for i in range(lost + 1, len(bars) - 1):
        b = bars[i]
        if b["t"] >= "12:30":
            return None
        atr = st.mean(x["h"] - x["l"] for x in bars[max(0, i - 11):i + 1])
        if not (b["h"] >= b["vw"] - 0.1 * atr and b["c"] < b["vw"] and b["c"] < b["o"]):
            continue
        trig, stop = round(b["l"] - 0.01, 2), round(b["h"] + 0.02, 2)
        for k in (i + 1, i + 2):
            if k >= len(bars) or bars[k]["t"] >= "12:30":
                break
            if bars[k]["l"] <= trig:
                e = min(trig, bars[k]["o"]) - COST          # gap debajo del gatillo: llena en la apertura
                risk = stop - e
                if not (e * 0.001 <= risk <= e * 0.03):
                    return None
                return {"sym": sym, "d": d, "k": k, "i": i, "lost": lost, "t": bars[k]["t"], "e": e, "stop": stop, "risk": risk,
                        "tgt": e - 2 * risk, "gap": (bars[0]["o"] / prev_c - 1) * 100}
        # el retest no disparo: seguir buscando otro retest
    return None


def simulate(s, bars):
    e, stop, risk, tgt = s["e"], s["stop"], s["risk"], s["tgt"]
    for b in bars[s["k"]:]:
        if b["h"] >= stop:
            ex, why = stop, "stop" if stop > e else "breakeven"
        elif b["l"] <= tgt:
            ex, why = tgt, "target"
        elif b["t"] >= "15:45":
            ex, why = b["c"], "cierre"
        else:
            if BE and e - b["l"] >= risk:
                stop = min(stop, e)
            continue
        return round((e - ex - COST) / risk, 2), why, b["t"]
    b = bars[-1]
    return round((e - b["c"] - COST) / risk, 2), "cierre", b["t"]


def main():
    reg = regimes()
    syms = sorted(p.name[:-7] for p in DATA.glob("*_5m.csv"))
    data = {s: load(s) for s in syms}
    qqq = data["QQQ"]
    qdays = list(qqq)
    trades, nerv_days, mkt_days = [], 0, 0
    for n in range(1, len(qdays)):
        d, pd = qdays[n], qdays[n - 1]
        rg = reg.get(d)
        if rg is None or (not TODOS and rg != "NERVIOSO"):
            continue
        nerv_days += 1
        if FILTRO_QQQ and not qqq_ok(with_vwap(qqq[d]), qqq[pd][-1]["c"]):
            continue
        mkt_days += 1
        sigs = []
        for s in syms:
            if s == "SPY" or d not in data[s] or pd not in data[s]:
                continue
            bars = with_vwap(data[s][d])
            sg = signal(s, d, bars, data[s][pd][-1]["c"])
            if sg:
                sg["r"], sg["salida"], sg["t_out"] = simulate(sg, bars)
                sg["regimen"] = rg
                sigs.append(sg)
        trades += sorted(sigs, key=lambda x: x["t"])[:4]      # max 4 por dia, en orden de senal
    cap, peak, mdd = CAP0, CAP0, 0.0
    for t in trades:
        sh = int(min(cap * RISK / t["risk"], cap / t["e"]))
        t["acc"], t["usd"] = sh, round(sh * t["risk"] * t["r"], 2)
        cap += t["usd"]; peak = max(peak, cap); mdd = max(mdd, peak - cap)
    with (HERE / "backtest_trades.csv").open("w", newline="") as fh:
        if trades:
            w = csv.DictWriter(fh, fieldnames=["d", "t", "sym", "regimen", "gap", "e", "stop", "risk", "tgt",
                                               "r", "salida", "t_out", "acc", "usd"], extrasaction="ignore")
            w.writeheader(); w.writerows(trades)
    first, last = qdays[1], qdays[-1]
    print(f"Short gap y caida | {first} a {last} | regimen: {'todos' if TODOS else 'solo NERVIOSO'} | "
          f"filtro QQQ: {'si' if FILTRO_QQQ else 'no'} | gap accion >= {GAP}% | breakeven +1R: {'si' if BE else 'no'}")
    print(f"Dias {'(todos)' if TODOS else 'NERVIOSOS'}: {nerv_days} | con el filtro de mercado: {mkt_days} | "
          f"dias con trade: {len({t['d'] for t in trades})}")
    if not trades:
        print("Sin trades.")
        return

    def row(name, T):
        usd = sum(t["usd"] for t in T)
        print(f"{name:<14}{len(T):>7}{sum(t['r'] > 0 for t in T) / len(T) * 100:>6.0f}%{st.mean(t['r'] for t in T):>+8.2f}"
              f"{sum(t['r'] for t in T):>+9.1f}{usd:>+11,.0f}{usd / len(T):>+9,.0f}")
    print(f"{'Grupo':<14}{'Trades':>7}{'Gan%':>7}{'R prom':>8}{'R total':>9}{'$ total':>11}{'$/trade':>9}")
    row("TODOS", trades)
    if TODOS:
        for rg in R.NAMES:
            T = [t for t in trades if t["regimen"] == rg]
            if T:
                row(rg, T)
    for y in sorted({t["d"][:4] for t in trades}):
        row(f"Ano {y}", [t for t in trades if t["d"][:4] == y])
    print(f"Capital: ${CAP0:,.0f} -> ${cap:,.0f} ({(cap / CAP0 - 1) * 100:+.1f}%) | drawdown max ${mdd:,.0f}")
    by = defaultdict(list)
    for t in trades:
        by[t["salida"]].append(t["r"])
    print("Salidas: " + ", ".join(f"{k} {len(v)} ({st.mean(v):+.2f}R)" for k, v in sorted(by.items())))
    bs = defaultdict(list)
    for t in trades:
        bs[t["sym"]].append(t)
    top = sorted(bs.items(), key=lambda kv: -len(kv[1]))[:8]
    print("Por accion: " + ", ".join(f"{s} {len(T)} ({sum(x['r'] for x in T):+.1f}R)" for s, T in top))


if __name__ == "__main__":
    main()
