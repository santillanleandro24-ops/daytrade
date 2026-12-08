"""Backtest: que habria hecho Jarvis con acciones de una banda de precio distinta (ej. $100-$200). Solo analisis.

Pregunta (Lean 23/11): subir el tope de precio de $100 a $200? (NVDA +33% hoy a ~$164 no aparecio).

Metodo, lo mas parecido posible al bot real:
  - Universo por dia: acciones (lista TradingView de hoy: cap > $2B, vol prom > 700k) con cierre previo dentro de
    la banda, volumen promedio 10d (SIP) > 1M y maximo del dia >= +2% sobre el cierre previo; top N por gap.
    (el bot usa movers/most-actives/gappers; esto es una aproximacion).
  - Cada 2 minutos de 08:32 a 11:25 CT corre loop_scan.check() sobre velas 1m IEX (igual que en vivo), solo si
    el precio esta en la banda y > +2% sobre el cierre previo, y SPY no hizo minimo nuevo.
  - Primera senal por accion y dia. Plan mecanico: VWAP limit al cierre de la vela, stop minimo 6 velas - 0.01;
    ORB stop-limit ORH+0.01, stop minimo ORB - 0.01; HOD/PRE-HOD solo con base >= 15 min, stop-limit HOD+0.01,
    stop minimo desde el HOD - 0.01. Target 2R. Limit = entrada + 0.3%.
  - Gestion y salida: sombra_eval.simulate() (BE +1R, lock 50%, trailing 1.5R, 90 min, 14:45), sin costos.
  - Tamano: capital $25,000 fijo, riesgo 2% ($500), nocional <= capital; ORB/HOD antes de 08:55 mitad.
No replica los filtros manuales (retroceso <= 49%, VWAP plano, spread), ni max 4 trades/dia ni 1 por industria.
Uso: python -u backtest_price_band.py --min 100 --max 200 [--top 12] [--start 2024-01-02]
"""
import argparse
import json
import pickle
import statistics as st
import sys
import time as tm
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

import loop_scan
from alpaca_common import DATA_URL, headers, load_env
from analyze import completed, get_bars
from sombra_eval import simulate

ET, CT = ZoneInfo("America/New_York"), ZoneInfo("America/Chicago")
CACHE = Path(r"C:\Users\lean2\AppData\Local\Temp\claude\78a14d866baa20d9\9c70fb55-bc09-4b83-ae5a-17cda56c9a1c\scratchpad")
CAP, RISK = 25_000.0, 0.02


def daily(syms, start, end, tag):
    f = CACHE / f"band_daily_{tag}_{start}_{end}.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    out = defaultdict(list)
    for i in range(0, len(syms), 100):
        p = {"symbols": ",".join(syms[i:i + 100]), "timeframe": "1Day", "start": start, "end": end, "feed": "sip",
             "adjustment": "split", "limit": 10000}
        while True:
            r = requests.get(f"{DATA_URL}/v2/stocks/bars", headers=headers(), params=p, timeout=30)
            if r.status_code == 429:
                tm.sleep(5)
                continue
            r.raise_for_status()
            j = r.json()
            for s, bs in (j.get("bars") or {}).items():
                out[s].extend({"d": b["t"][:10], "o": b["o"], "h": b["h"], "c": b["c"], "v": b["v"]} for b in bs)
            if not j.get("next_page_token"):
                break
            p["page_token"] = j["next_page_token"]
        print(f"  diarias {min(i + 100, len(syms))}/{len(syms)}", flush=True)
    out = dict(out)
    f.write_bytes(pickle.dumps(out))
    return out


def candidates(D, lo, hi, top, start):
    by_day = defaultdict(list)
    for s, bs in D.items():
        for k in range(10, len(bs)):
            b, pv = bs[k], bs[k - 1]
            if b["d"] < start or not (lo <= pv["c"] <= hi):
                continue
            avgv = sum(x["v"] for x in bs[k - 10:k]) / 10
            if avgv > 1e6 and b["h"] >= pv["c"] * 1.02:
                by_day[b["d"]].append((b["o"] / pv["c"] - 1, s, pv["c"]))
    return {d: sorted(v, reverse=True)[:top] for d, v in sorted(by_day.items())}


def to5(b1):
    out = {}
    for b in b1:
        k = b["t"].replace(minute=b["t"].minute - b["t"].minute % 5, second=0)
        if k not in out:
            out[k] = {"t": k, "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b["v"]}
        else:
            o = out[k]
            o["h"], o["l"], o["c"], o["v"] = max(o["h"], b["h"]), min(o["l"], b["l"]), b["c"], o["v"] + b["v"]
    return list(out.values())


def plan(setup, b1, open_, now):
    c1 = [b for b in completed(b1, 1, now) if b["t"] >= open_]
    last = c1[-1]
    if setup == "VWAP":
        e = last["c"]
        return e, e, min(b["l"] for b in c1[-6:]) - 0.01
    if setup == "ORB":
        orb = [b for b in c1 if b["t"] < open_ + timedelta(minutes=5)]
        e = max(b["h"] for b in orb) + 0.01
        return e, round(e * 1.003, 2), min(b["l"] for b in orb) - 0.01
    prior = c1[:-1] if setup == "HOD" else c1
    hi = max(range(len(prior)), key=lambda i: prior[i]["h"])
    if len(prior) - 1 - hi < 15:              # regla de base de 15 min (order.py)
        return None
    e = prior[hi]["h"] + 0.01
    return e, round(e * 1.003, 2), min(b["l"] for b in prior[hi:]) - 0.01


def run_day(d, cands, lo, hi):
    day = date.fromisoformat(d)
    open_ = datetime.combine(day, time(9, 30), ET)
    f = CACHE / "band_1m" / f"{d}_{lo:.0f}_{hi:.0f}.pkl"
    syms = [s for _, s, _ in cands]
    if f.exists():
        B = pickle.loads(f.read_bytes())
    else:
        B = get_bars(syms + ["SPY"], "1Min", open_, datetime.combine(day, time(16, 0), ET))
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(pickle.dumps(B))
    prev = {s: pc for _, s, pc in cands}
    B5 = {s: to5(B.get(s, [])) for s in syms}
    done, trades = set(), []
    now = open_ + timedelta(minutes=2)
    end = datetime.combine(day, time(11, 25), CT)
    while now <= end:
        spy = completed(B.get("SPY", []), 1, now)
        if not (len(spy) > 1 and spy[-1]["l"] <= min(b["l"] for b in spy[:-1])):
            for s in syms:
                if s in done or not B.get(s):
                    continue
                c1 = completed(B[s], 1, now)
                if not c1 or not (lo <= c1[-1]["c"] <= hi) or c1[-1]["c"] <= prev[s] * 1.02:
                    continue
                r = loop_scan.check(s, B[s], B5[s], open_, now)
                if not r:
                    continue
                setup = "HOD" if r[0] == "PRE-HOD" else r[0]
                p = plan(r[0], B[s], open_, now)
                done.add(s)
                if not p or p[0] - p[2] <= 0:
                    continue
                e, lim, stp = p
                qty = int(min(CAP * RISK / (e - stp), CAP / lim))
                row = {"Fecha": d, "Hora registro": now.astimezone(CT).strftime("%H:%M:%S"), "Entrada plan": e,
                       "Limit": lim, "Stop": stp, "Target": e + 2 * (e - stp), "Acciones": qty, "Capital": CAP}
                res = simulate(row, B[s])
                if "R" not in res:
                    continue
                usd = res["usd"]
                if setup == "VWAP" and res["fill_t"].time() < time(8, 55):
                    usd *= 2                       # la mitad antes de 08:55 es solo para ORB/HOD
                trades.append({"d": d, "sym": s, "setup": r[0], "t": now.astimezone(CT).strftime("%H:%M"),
                               "R": res["R"], "usd": usd, "why": res["motivo"], "risk%": (e - stp) / e * 100})
        now += timedelta(minutes=2)
    return trades


def report(T, label):
    print(f"\n{label}")
    for y in ("2024", "2025", "2026"):
        sub = [t for t in T if t["d"][:4] == y]
        if not sub:
            print(f"  {y}: n=0")
            continue
        w = sum(t["R"] > 0 for t in sub)
        print(f"  {y}: n={len(sub):>3}  ganadores {w / len(sub) * 100:>3.0f}%  R prom {st.mean(t['R'] for t in sub):+.2f}  "
              f"$ prom {st.mean(t['usd'] for t in sub):+5.0f}  $ total {sum(t['usd'] for t in sub):+7.0f}")
    for s in ("ORB", "HOD", "PRE-HOD", "VWAP"):
        sub = [t for t in T if t["setup"] == s]
        if sub:
            print(f"  {s:<7} n={len(sub):>3}  R prom {st.mean(t['R'] for t in sub):+.2f}  $ total {sum(t['usd'] for t in sub):+7.0f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min", type=float, default=100)
    ap.add_argument("--max", type=float, default=200)
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--start", default="2024-01-02")
    ap.add_argument("--syms", default="band_syms.json", help="lista de simbolos en el scratchpad")
    a = ap.parse_args()
    load_env()
    syms = json.loads((CACHE / a.syms).read_text())
    t0 = tm.time()
    D = daily(syms, "2023-12-01", "2026-11-21", Path(a.syms).stem)
    C = candidates(D, a.min * 0.95, a.max * 1.05, a.top, a.start)
    print(f"Banda ${a.min:.0f}-${a.max:.0f}: {len(C)} dias con candidatos, {sum(map(len, C.values()))} accion-dias "
          f"({tm.time() - t0:.0f}s)", flush=True)
    T = []
    for n, (d, c) in enumerate(C.items(), 1):
        for _ in range(3):
            try:
                T += run_day(d, c, a.min, a.max)
                break
            except requests.RequestException as ex:
                print(f"  {d}: {ex}; reintento", flush=True)
                tm.sleep(5)
        if n % 50 == 0:
            print(f"  {n}/{len(C)} dias, {len(T)} trades, {tm.time() - t0:.0f}s", flush=True)
    out = CACHE / f"band_trades_{a.min:.0f}_{a.max:.0f}.json"
    out.write_text(json.dumps(T, default=str))
    report(T, f"RESULTADO banda ${a.min:.0f}-${a.max:.0f} (sin filtros manuales, capital $25k, riesgo $500)")
    print(f"\nTrades: {out}  ({tm.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
