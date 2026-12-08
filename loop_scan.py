"""Escaner en loop (solo lectura): busca senales de los 3 setups y termina al encontrar una.

Uso: python loop_scan.py [--until HH:MM] [--interval 120] [--exclude ADT,PRCH]

Universo: movers + most-actives de Alpaca, filtrados con TradingView (precio $5-$200; > $100 solo paper,
market cap > $2B, volumen promedio 10d > 1M, cambio > +2%). Se refresca cada 10 min.

Senales (sobre la ultima vela 1m cerrada, siempre sobre VWAP, no extendido y SPY sin minimo nuevo):
  ORB   cierre 1m sobre el maximo de los primeros 5 min (recien roto), vol > 1.5x prom 5; solo hasta 09:15 CT.
  HOD   cierre 1m sobre el HOD previo, con el HOD previo hecho hace >= 5 min, vol > 1.5x prom 5.
  VWAP  pullback que toco VWAP (<= 0.15 ATR) en las ultimas 5 velas, tras haber estado >= 1 ATR arriba
        en los 45 min previos; volumen promedio 1m >= 1,000 (IEX);
        vela verde que cierra sobre el maximo anterior con mas volumen.
Al encontrar una senal imprime "SENAL ..." y termina (exit 0). El spread se informa; > 0.3% en IEX
queda marcado (IEX es cota superior del spread real).
"""
import argparse
import sys
import time as t
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import requests

from alpaca_common import DATA_URL, headers, load_env
from analyze import atr, completed, get_bars, green_streak, vwap
from scan import TV_URL

ET, CT = ZoneInfo("America/New_York"), ZoneInfo("America/Chicago")
VOL_MULT = 1.5
MIN_AVG_VOL_1M = 400  # IEX; filtra acciones finas donde cualquier oscilacion parece tendencia (HTHT 30/10)
ORB_UNTIL = time(9, 15)
UNIVERSE_REFRESH_S = 600


PRICE_MIN, PRICE_MAX = 5.0, 200.0   # --min-price / --max-price. $100-$200 desde 23/11 (Lean): SOLO PAPER
PAPER_ONLY_ABOVE = 100.0             # senales de acciones > $100: marcarlas solo paper (real sigue $5-$100)
MIN_CAP = 2e9                       # --min-cap en miles de millones (default de las reglas: $2B)


def universe(exclude):
    h = headers()
    movers = requests.get(f"{DATA_URL}/v1beta1/screener/stocks/movers", headers=h, params={"top": 50}, timeout=10).json()
    actives = requests.get(f"{DATA_URL}/v1beta1/screener/stocks/most-actives", headers=h,
                           params={"by": "trades", "top": 50}, timeout=10).json()
    # Gappers de premarket (dato de hoy aun con la demora de TradingView), ya filtrados por fundamentals.
    gap = requests.post(TV_URL, timeout=15, headers={"User-Agent": "Mozilla/5.0"}, json={
        "markets": ["america"], "columns": ["name"], "range": [0, 60],
        "sort": {"sortBy": "premarket_volume", "sortOrder": "desc"},
        "filter": [{"left": "premarket_change", "operation": "greater", "right": 3},
                   {"left": "market_cap_basic", "operation": "greater", "right": MIN_CAP},
                   {"left": "average_volume_10d_calc", "operation": "greater", "right": 1e6}]}).json().get("data", [])
    syms = list(dict.fromkeys([g["symbol"] for g in movers.get("gainers", [])] +
                              [a["symbol"] for a in actives.get("most_actives", [])] +
                              [r["d"][0] for r in gap]))
    # TradingView solo para market cap y volumen promedio: su precio/% cambio llega demorado y en los
    # primeros minutos muestra la sesion anterior. Precio y cambio del dia salen de snapshots de Alpaca.
    cols = ["name", "market_cap_basic", "average_volume_10d_calc"]
    rows = requests.post(TV_URL, timeout=15, headers={"User-Agent": "Mozilla/5.0"}, json={
        "markets": ["america"], "columns": cols, "range": [0, 300],
        "filter": [{"left": "name", "operation": "in_range", "right": syms}]}).json().get("data", [])
    fund = [x["name"] for x in (dict(zip(cols, r["d"])) for r in rows)
            if x["name"] not in exclude and (x["market_cap_basic"] or 0) > MIN_CAP
            and (x["average_volume_10d_calc"] or 0) > 1e6]
    if not fund:
        return []
    snaps = requests.get(f"{DATA_URL}/v2/stocks/snapshots", headers=h,
                         params={"symbols": ",".join(fund), "feed": "iex"}, timeout=10).json()
    out = []
    for s, sn in snaps.items():
        price = ((sn or {}).get("latestTrade") or {}).get("p")
        prev = ((sn or {}).get("prevDailyBar") or {}).get("c")
        if price and prev and PRICE_MIN <= price <= PRICE_MAX and (price / prev - 1) * 100 > 2:
            out.append(s)
    return sorted(set(out))


def spreads(syms):
    q = requests.get(f"{DATA_URL}/v2/stocks/quotes/latest", headers=headers(),
                     params={"symbols": ",".join(syms), "feed": "iex"}, timeout=10).json().get("quotes", {})
    out = {}
    for s, v in q.items():
        if v.get("bp") and v.get("ap") and v["ap"] >= v["bp"]:
            out[s] = (v["ap"] - v["bp"]) / ((v["ap"] + v["bp"]) / 2) * 100
    return out


def check(sym, b1, b5, open_, now):
    """Devuelve (setup, detalle) o None."""
    c1 = [b for b in completed(b1, 1, now) if b["t"] >= open_]
    c5 = completed(b5, 5, now)
    if len(c1) < 8 or len(c5) < 2:
        return None
    last, prev = c1[-1], c1[-2]
    vw, a = vwap([b for b in b1 if b["t"] >= open_]), atr(c5)
    if not vw or not a or last["c"] <= vw:
        return None
    dist = (last["c"] - vw) / a
    streak = green_streak(c5)
    extended = dist > 1 or streak >= 3  # el brief: extendido no entra en ruptura, solo en pullback
    avg = sum(b["v"] for b in c1[-6:-1]) / 5
    if avg < MIN_AVG_VOL_1M:
        return None
    vol_ok = last["v"] > VOL_MULT * avg
    base = f"c={last['c']:.2f} vwap={vw:.2f} atr={a:.2f} dist={dist:+.2f} vol={last['v']} avg5={avg:.0f}"

    orb = [b for b in c1 if b["t"] < open_ + timedelta(minutes=5)]
    if orb and now.astimezone(CT).time() <= ORB_UNTIL:
        orb_h = max(b["h"] for b in orb)
        if not extended and last["c"] > orb_h >= prev["c"] and vol_ok:
            return "ORB", f"ruptura ORB {orb_h:.2f}; {base}"

    prior = c1[:-1]
    hod_prev = max(b["h"] for b in prior)
    hod_bar = max(range(len(prior)), key=lambda i: prior[i]["h"])
    consolid = len(prior) - 1 - hod_bar  # velas desde el HOD previo
    if not extended and last["c"] > hod_prev and consolid >= 5 and vol_ok:
        return "HOD", f"ruptura HOD {hod_prev:.2f} tras {consolid} min; {base}"
    # Pre-ruptura: consolidando >= 5 min cerca del HOD sin estar extendido -> dejar la stop-limit puesta
    # antes de la ruptura (al romper suele quedar extendido; caso GMAB 28/10).
    if not extended and consolid >= 5 and last["c"] >= hod_prev - 0.5 * a:
        return "PRE-HOD", f"consolidando {consolid} min bajo HOD {hod_prev:.2f} (stop-limit arriba); {base}"

    window = c1[-6:-1]
    touched = min(b["l"] for b in window) <= vw + max(0.15 * a, 0.004 * vw)  # ATR chico: tolerancia 0.4% (ADT 28/10)
    # Tendencia previa: >= 1 ATR sobre VWAP en los 45 min antes del pullback (no el pico de la apertura):
    # filtra rangos alrededor de VWAP (RKT/HTHT 30/10). BHC/CMG/CVNA 29/10 siguen pasando.
    recent = c1[-50:-5]
    was_up = bool(recent) and max(b["h"] for b in recent) >= vw + a
    # Volumen del pullback en caida, en 1m (CVNA 29/10) o en 5m (ADT 28/10: una vela de absorcion de 1m
    # en el soporte rompe la medicion de 1m). Cualquiera de las dos alcanza.
    vol_down_1m = window[-1]["v"] <= max(b["v"] for b in window[:3])
    vol_down_5m = len(c5) >= 5 and max(b["v"] for b in c5[-2:]) <= max(b["v"] for b in c5[-5:-2])
    vol_down = vol_down_1m or vol_down_5m
    if touched and was_up and vol_down and last["c"] > last["o"] and last["c"] > prev["h"] and last["v"] >= avg:  # sin "vol > vela previa": tras una vela de absorcion es normal menos (ADT 28/10)
        low = min(b["l"] for b in c1[-6:])
        return "VWAP", f"pullback VWAP, low {low:.2f}; {base}"
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--until", default="11:25", help="hora CT de fin (default 11:25)")
    ap.add_argument("--interval", type=int, default=120)
    ap.add_argument("--exclude", default="", help="tickers a ignorar, separados por coma")
    ap.add_argument("--min-price", type=float, default=5.0)
    ap.add_argument("--max-price", type=float, default=200.0)
    ap.add_argument("--min-cap", type=float, default=2.0, help="market cap minimo en miles de millones (default 2)")
    a = ap.parse_args()
    global PRICE_MIN, PRICE_MAX, MIN_CAP
    PRICE_MIN, PRICE_MAX = a.min_price, a.max_price
    MIN_CAP = a.min_cap * 1e9
    until = time.fromisoformat(a.until)
    exclude = {s.strip().upper() for s in a.exclude.split(",") if s.strip()}
    load_env()

    syms_box = {"syms": [], "refreshed": 0.0}
    while datetime.now(CT).time() < until:
        now = datetime.now(ET)
        open_ = datetime.combine(now.date(), time(9, 30), ET)
        if now < open_ + timedelta(minutes=1):
            t.sleep(min(30, max(1, (open_ + timedelta(minutes=1) - now).total_seconds())))
            continue  # antes de la apertura no hay barras (y la API rechaza end < start)
        try:
            cycle(syms_box, exclude, now, open_)
        except requests.RequestException as e:
            print(f"{now.astimezone(CT):%H:%M:%S} CT error de API, sigo: {e}", flush=True)
        t.sleep(a.interval)
    print(f"FIN {a.until} CT sin senal", flush=True)


def cycle(box, exclude, now, open_):
    """Un ciclo del escaner. box = {"syms": [...], "refreshed": float}. Termina el proceso si hay senal."""
    if t.monotonic() - box["refreshed"] > UNIVERSE_REFRESH_S:
        box["syms"], box["refreshed"] = universe(exclude), t.monotonic()
        print(f"{now.astimezone(CT):%H:%M} CT universo: {', '.join(box['syms']) or '(vacio)'}", flush=True)
    syms = box["syms"]
    if syms:
        b1 = get_bars(syms + ["SPY"], "1Min", open_, now)
        b5 = get_bars(syms, "5Min", open_, now)
        spy = completed(b1["SPY"], 1, now)
        spy_new_low = len(spy) > 1 and spy[-1]["l"] <= min(b["l"] for b in spy[:-1])
        hits = [] if spy_new_low else [(s, *r) for s in syms if (r := check(s, b1[s], b5[s], open_, now))]
        if hits:
            sp = spreads([h[0] for h in hits])
            spy_vw = vwap([b for b in b1["SPY"] if b["t"] >= open_])
            spy_ctx = f"SPY {spy[-1]['c']:.2f} vs VWAP {spy_vw:.2f} ({'arriba' if spy[-1]['c'] >= spy_vw else 'DEBAJO'})"
            for s, setup, det in hits:
                flag = "" if sp.get(s, 99) <= 0.3 else f"  [spread IEX {sp.get(s, float('nan')):.2f}%: verificar]"
                px = b1[s][-1]["c"] if b1.get(s) else 0
                po = "  [> $100: paper; real solo puntaje 80+]" if px > PAPER_ONLY_ABOVE else ""
                print(f"SENAL {s} {setup}: {det}  spread IEX {sp.get(s, float('nan')):.2f}%{flag}{po}  | {spy_ctx}", flush=True)
            sys.exit(0)
        print(f"{now.astimezone(CT):%H:%M:%S} CT sin senal ({len(syms)} tickers{', SPY minimo nuevo' if spy_new_low else ''})",
              flush=True)


if __name__ == "__main__":
    main()
