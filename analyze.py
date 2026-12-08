"""Analisis intradia de tickers con barras de Alpaca (feed IEX). Solo lectura.

Uso: python analyze.py TICKER [TICKER...]   (SPY y QQQ se agregan siempre)
"""
import sys
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import requests

from alpaca_common import DATA_URL, headers, load_env
from scan import TV_URL

ET = ZoneInfo("America/New_York")
MAIN_EXCHANGES = ("NASDAQ", "NYSE", "AMEX", "ARCA", "BATS")
BENCHMARKS = ["SPY", "QQQ"]
ATR_LEN = 14
GREEN_STREAK_EXT = 3
VOL_TREND_BARS = 5


def session_for_today(base):
    """Ultima sesion de trading <= hoy (ET) segun el calendario de Alpaca."""
    today = datetime.now(ET).date()
    r = requests.get(f"{base}/v2/calendar", headers=headers(), timeout=10,
                     params={"start": (today - timedelta(days=10)).isoformat(), "end": today.isoformat()})
    r.raise_for_status()
    s = r.json()[-1]
    d = date.fromisoformat(s["date"])
    open_ = datetime.combine(d, time.fromisoformat(s["open"]), ET)
    close = datetime.combine(d, time.fromisoformat(s["close"]), ET)
    return d, open_, close


def get_bars(symbols, timeframe, start, end):
    """Barras multi-simbolo con paginacion. Devuelve {sym: [bar, ...]} con 't' como datetime ET."""
    out = {s: [] for s in symbols}
    params = {"symbols": ",".join(symbols), "timeframe": timeframe, "feed": "iex",
              "start": start.isoformat(), "end": end.isoformat(), "limit": 10000, "adjustment": "raw"}
    while True:
        r = requests.get(f"{DATA_URL}/v2/stocks/bars", headers=headers(), params=params, timeout=15)
        r.raise_for_status()
        js = r.json()
        for sym, bars in (js.get("bars") or {}).items():
            for b in bars:
                b["t"] = datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(ET)
            out[sym].extend(bars)
        if not js.get("next_page_token"):
            return out
        params["page_token"] = js["next_page_token"]


def tv_premarket(symbols):
    """Premarket high/low/volumen desde TradingView (IEX casi no tiene premarket). {sym: dict}"""
    cols = ["name", "premarket_high", "premarket_low", "premarket_volume"]
    payload = {"markets": ["america"], "columns": cols, "range": [0, 200],
               "filter": [{"left": "name", "operation": "in_range", "right": symbols}]}
    try:
        r = requests.post(TV_URL, json=payload, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
    except requests.RequestException as e:
        print(f"[aviso] TradingView premarket no disponible: {e}", file=sys.stderr)
        return {}
    out = {}
    for row in r.json().get("data", []):
        d = dict(zip(cols, row["d"]))
        main = row["s"].split(":")[0] in MAIN_EXCHANGES
        # Si el nombre aparece en varios listados (ej. OTC), prioriza el exchange principal.
        if d["name"] not in out or main:
            out[d["name"]] = d
    return out


def completed(bars, minutes, now):
    return [b for b in bars if b["t"] + timedelta(minutes=minutes) <= now]


def atr(bars, n=ATR_LEN):
    """ATR de Wilder. Si hay menos de n+1 barras usa el promedio simple de los TR disponibles."""
    if len(bars) < 2:
        return None
    trs = [max(b["h"] - b["l"], abs(b["h"] - p["c"]), abs(b["l"] - p["c"])) for p, b in zip(bars, bars[1:])]
    if len(trs) < n:
        return sum(trs) / len(trs)
    val = sum(trs[:n]) / n
    for tr in trs[n:]:
        val = (val * (n - 1) + tr) / n
    return val


def vwap(bars):
    vol = sum(b["v"] for b in bars)
    return sum(b["vw"] * b["v"] for b in bars) / vol if vol else None


def green_streak(bars):
    """Velas verdes seguidas (desde la ultima cerrada hacia atras) sin pullback: cada minimo >= el anterior."""
    n = 0
    for i in range(len(bars) - 1, -1, -1):
        b = bars[i]
        if b["c"] <= b["o"]:
            break
        if n and bars[i + 1]["l"] < b["l"]:
            break
        n += 1
    return n


def vol_trend(bars):
    vols = [b["v"] for b in bars[-VOL_TREND_BARS:]]
    if len(vols) < 2:
        return vols, "n/a"
    k = len(vols)
    xm, ym = (k - 1) / 2, sum(vols) / k
    slope = sum((x - xm) * (y - ym) for x, y in enumerate(vols)) / sum((x - xm) ** 2 for x in range(k))
    return vols, "sube" if slope > 0 else "baja"


def hl(bars):
    return (max(b["h"] for b in bars), min(b["l"] for b in bars)) if bars else (None, None)


def f(v, spec=".2f"):
    return format(v, spec) if isinstance(v, (int, float)) else "n/a"


def kvol(v):
    return f"{v / 1000:.0f}k" if v >= 1000 else str(v)


def analyze(sym, b1, b5, b15, pm, open_, now):
    if not b1:
        return f"=== {sym}: sin barras IEX hoy ==="
    rth1 = [b for b in b1 if b["t"] >= open_]
    pm1 = [b for b in b1 if b["t"] < open_]
    orb1 = [b for b in rth1 if b["t"] < open_ + timedelta(minutes=5)]
    c5 = completed(b5, 5, now)

    price = b1[-1]["c"]
    vw = vwap(rth1) if rth1 else vwap(pm1)
    vw_src = "RTH" if rth1 else "PM"
    a = atr(c5)
    dist = (price - vw) / a if vw is not None and a else None
    streak = green_streak(c5)
    hod, lod = hl(rth1)
    orb_h, orb_l = hl(orb1)
    vols, trend = vol_trend(c5)

    # Extendido: solo hacia arriba.
    reasons = []
    if dist is not None and dist > 1:
        reasons.append(f"{dist:.1f} ATR sobre VWAP")
    if streak >= GREEN_STREAK_EXT:
        reasons.append(f"{streak} verdes seguidas")
    ext = "SI (" + ", ".join(reasons) + ")" if reasons else "No"
    # Comparar precio con VWAP directo: en los primeros minutos no hay ATR (dist = None).
    if vw is not None and price < vw:
        below = f"SI ({dist:.2f} ATR)" if dist is not None else f"SI ({price - vw:+.2f})"
    else:
        below = "No"

    # Solo informativo (13/11, en medicion para VWAP; no es regla): cuanto de la subida del dia devolvio el precio
    # y cuanto subio el VWAP en 15 min. Perdedoras VWAP: SMCI/OKLO devolvieron 67-73%; IONQ/CDE VWAP +0.3-1.3%.
    o_rth = rth1[0]["o"] if rth1 else None
    retro = ((hod - price) / (hod - o_rth) * 100
             if o_rth and hod and hod >= o_rth * 1.005 else None)  # solo con subida real (>= 0.5% sobre la apertura)
    vw15 = vwap(rth1[:-15]) if len(rth1) > 15 else (rth1[0]["o"] if rth1 else None)
    slope = (vw / vw15 - 1) * 100 if vw and vw15 else None

    pm_vol = pm.get("premarket_volume")
    pm_txt = (f"{f(pm.get('premarket_high'))} / {f(pm.get('premarket_low'))}"
              f"   vol {kvol(pm_vol) if isinstance(pm_vol, (int, float)) else 'n/a'}  (TradingView)")

    if orb_h is None:
        orb_pos = ""
    elif price > orb_h:
        orb_pos = " -> precio ARRIBA del ORB"
    elif price < orb_l:
        orb_pos = " -> precio DEBAJO del ORB"
    else:
        orb_pos = " -> precio dentro del ORB"

    atr_note = "" if len(c5) > ATR_LEN else f" (solo {max(len(c5) - 1, 0)} TR)"
    rows = [
        ("Precio", f"{f(price)}  (ult. 1m {b1[-1]['t']:%H:%M} ET)"),
        (f"VWAP ({vw_src})", f"{f(vw)}   dist {f(dist, '+.2f')} ATR"),
        ("ATR(14) 5m", f"{f(a, '.3f')}{atr_note}"),
        ("PM high/low", pm_txt),
        ("HOD/LOD", f"{f(hod)} / {f(lod)}"),
        ("ORB 5m", f"{f(orb_h)} / {f(orb_l)}{orb_pos}"),
        ("Verdes 5m", f"{streak} seguidas sin pullback"),
        ("Extendido", ext),
        ("Debajo VWAP", below),
        ("Retroceso", f"{f(retro, '.0f')}% de la subida del dia  (medicion VWAP, ganadoras <=49%)"),
        ("VWAP 15 min", f"{f(slope, '+.2f')}%  (medicion VWAP, ganadoras ~0%)"),
        ("Vol ult 5x5m", f"{' '.join(kvol(v) for v in vols)}  -> {trend}"),
        ("Barras 1/5/15m", f"{len(b1)} / {len(b5)} / {len(b15)}"),
    ]
    w = max(len(k) for k, _ in rows)
    return "\n".join([f"=== {sym} ==="] + [f"  {k:<{w}}  {v}" for k, v in rows])


def main():
    tickers = [t.upper() for t in sys.argv[1:]]
    if not tickers:
        sys.exit("Uso: python analyze.py TICKER [TICKER...]")
    symbols = list(dict.fromkeys(tickers + BENCHMARKS))

    base = load_env()
    day, open_, close = session_for_today(base)
    now = min(datetime.now(ET), close + timedelta(hours=4))
    start = datetime.combine(day, time(4, 0), ET)
    bars = {tf: get_bars(symbols, tf, start, now) for tf in ("1Min", "5Min", "15Min")}
    pm = tv_premarket(symbols)

    print(f"Sesion {day}  (desde 04:00 ET, feed IEX)  ahora {datetime.now(ET):%H:%M} ET\n")
    for s in symbols:
        print(analyze(s, bars["1Min"][s], bars["5Min"][s], bars["15Min"][s], pm.get(s, {}), open_, now))
        print()
    print("Notas: IEX es ~2-3% del volumen consolidado; VWAP y volumenes son aproximados."
          " Solo se usan velas 5m cerradas para ATR, rachas y volumen.")


if __name__ == "__main__":
    main()
