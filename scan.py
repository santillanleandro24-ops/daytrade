"""Scanner TradingView (top 15 por RVOL) + spread de Alpaca (feed IEX). Solo lectura."""
import requests

from alpaca_common import DATA_URL, headers, load_env

TV_URL = "https://scanner.tradingview.com/america/scan"
MAX_SPREAD_PCT = 0.3
TOP_N = 15
RVOL_MARK = 2.0

PAYLOAD = {
    "markets": ["america"],
    "symbols": {"query": {"types": []}, "tickers": []},
    "filter": [
        {"left": "close", "operation": "in_range", "right": [5, 200]},
        {"left": "market_cap_basic", "operation": "greater", "right": 2_000_000_000},
        {"left": "average_volume_10d_calc", "operation": "greater", "right": 1_000_000},
        {"left": "Value.Traded", "operation": "greater", "right": 20_000_000},
    ],
    "columns": ["name", "close", "change", "gap", "relative_volume_10d_calc"],
    "sort": {"sortBy": "relative_volume_10d_calc", "sortOrder": "desc"},
    "range": [0, TOP_N],
}


def scan_tradingview():
    r = requests.post(TV_URL, json=PAYLOAD, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    cols = PAYLOAD["columns"]
    return [dict(zip(cols, row["d"])) for row in r.json().get("data", [])]


def alpaca_quotes(symbols):
    r = requests.get(
        f"{DATA_URL}/v2/stocks/quotes/latest",
        params={"symbols": ",".join(symbols), "feed": "iex"},
        headers=headers(),
        timeout=10,
    )
    r.raise_for_status()
    return r.json().get("quotes", {})


def spread_pct(q):
    bid, ask = (q or {}).get("bp") or 0, (q or {}).get("ap") or 0
    if bid <= 0 or ask <= 0 or ask < bid:
        return None
    return (ask - bid) / ((ask + bid) / 2) * 100


def fmt(v, spec):
    return format(v, spec) if isinstance(v, (int, float)) else "n/a"


CT_TZ = "America/Chicago"
PM_COLS = ["name", "premarket_close", "premarket_change", "premarket_gap", "premarket_volume",
           "average_volume_10d_calc", "close"]


def es_premarket():
    """Antes de las 08:30 CT de un dia habil los campos regulares de TradingView son de la sesion anterior."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo(CT_TZ))
    return now.weekday() < 5 and (now.hour, now.minute) < (8, 30)


def scan_premarket(top=TOP_N):
    """Premarket: precio/cambio/volumen de la sesion premarket. Trae los 60 con mas volumen PM y
    ordena por volumen PM relativo al volumen diario promedio (no es el RVOL de TradingView)."""
    payload = {
        "markets": ["america"],
        "symbols": {"query": {"types": []}, "tickers": []},
        "filter": [
            {"left": "type", "operation": "equal", "right": "stock"},
            {"left": "premarket_close", "operation": "in_range", "right": [5, 200]},
            {"left": "market_cap_basic", "operation": "greater", "right": 2_000_000_000},
            {"left": "average_volume_10d_calc", "operation": "greater", "right": 1_000_000},
            {"left": "premarket_volume", "operation": "greater", "right": 100_000},
        ],
        "columns": PM_COLS,
        "sort": {"sortBy": "premarket_volume", "sortOrder": "desc"},
        "range": [0, 60],
    }
    r = requests.post(TV_URL, json=payload, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    rows = [dict(zip(PM_COLS, row["d"])) for row in r.json().get("data", [])]
    for x in rows:
        avg = x.get("average_volume_10d_calc")
        x["pm_ratio"] = x["premarket_volume"] / avg * 100 if avg else None
    rows.sort(key=lambda x: x["pm_ratio"] or 0, reverse=True)
    return rows[:top]


def main_premarket():
    rows = scan_premarket()
    if not rows:
        print("TradingView no devolvio resultados de premarket.")
        return
    print("MODO PREMARKET (antes de 08:30 CT): precio, cambio y volumen de la sesion premarket.\n"
          "PMvol% = volumen premarket / volumen diario promedio 10d (no es RVOL).\n")
    print(f"{'Ticker':<8}{'PM precio':>10}{'PM %':>8}{'PM gap%':>9}{'PM vol':>11}{'PMvol%':>8}{'Cierre ayer':>12}")
    print("-" * 66)
    for r in rows:
        print(f"{r['name']:<8}{fmt(r['premarket_close'], '10.2f')}{fmt(r['premarket_change'], '+8.2f')}"
              f"{fmt(r['premarket_gap'], '+9.2f')}{fmt(r['premarket_volume'], '11,.0f')}"
              f"{fmt(r['pm_ratio'], '7.1f')}%{fmt(r['close'], '12.2f')}")
    print("\nSin spread: en premarket el feed IEX da spreads absurdos. Revisarlo despues de la apertura."
          "\nVolver a correr scan.py despues de las 08:30 CT (modo normal, RVOL del dia).")


def main():
    load_env()
    import sys
    if "--regular" not in sys.argv and ("--pm" in sys.argv or es_premarket()):
        main_premarket()
        return
    rows = scan_tradingview()
    if not rows:
        print("TradingView no devolvio resultados.")
        return
    quotes = alpaca_quotes([r["name"] for r in rows])

    print(f"{'Ticker':<8}{'Precio':>9}{'%Cambio':>9}{'Gap%':>8}{'RVOL':>7}{'RVOL>2':>8}"
          f"{'Bid':>9}{'Ask':>9}{'Spread%':>9}  Flag")
    print("-" * 90)
    for r in rows:
        q = quotes.get(r["name"])
        sp = spread_pct(q)
        rvol = r["relative_volume_10d_calc"]
        rvol_flag = "*" if isinstance(rvol, (int, float)) and rvol > RVOL_MARK else ""
        flag = "SPREAD>0.3%" if sp is not None and sp > MAX_SPREAD_PCT else ("sin quote" if sp is None else "")
        print(
            f"{r['name']:<8}{fmt(r['close'], '9.2f')}{fmt(r['change'], '+9.2f')}{fmt(r['gap'], '+8.2f')}"
            f"{fmt(rvol, '7.2f')}{rvol_flag:>8}{fmt((q or {}).get('bp'), '9.2f')}"
            f"{fmt((q or {}).get('ap'), '9.2f')}{fmt(sp, '9.3f')}  {flag}"
        )
    print("\nNota: el spread sale del feed IEX (un solo exchange, poca liquidez) y es orientativo;"
          " el NBBO real suele ser mas angosto.")


if __name__ == "__main__":
    main()
