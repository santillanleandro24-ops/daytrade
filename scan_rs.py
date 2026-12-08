"""Escaneo de fuerza relativa (dinamico): acciones grandes que estan verdes en el dia,
ordenadas por cuanto le ganan a QQQ. Solo lectura. Complementa scan.py (no cambia reglas):
usarlo sobre todo cuando QQQ esta debajo del VWAP, para encontrar las que aguantan.

Uso:  python -u scan_rs.py [--top 20] [--min-cap 10]   (min-cap en miles de millones)
"""
import argparse

import requests

from alpaca_common import load_env
from scan import TV_URL, alpaca_quotes, es_premarket, fmt, spread_pct

HDR = {"User-Agent": "Mozilla/5.0"}
COLS = ["name", "close", "change", "gap", "relative_volume_10d_calc", "sector",
        "market_cap_basic", "Value.Traded"]


def tv(payload):
    r = requests.post(TV_URL, json=payload, timeout=10, headers=HDR)
    r.raise_for_status()
    cols = payload["columns"]
    return [dict(zip(cols, row["d"])) for row in r.json().get("data", [])]


def qqq_change():
    rows = tv({"symbols": {"tickers": ["NASDAQ:QQQ"]}, "columns": ["name", "close", "change"]})
    return rows[0]["change"] if rows else None


def scan(top, min_cap):
    payload = {
        "markets": ["america"],
        "symbols": {"query": {"types": []}, "tickers": []},
        "filter": [
            {"left": "type", "operation": "equal", "right": "stock"},
            {"left": "close", "operation": "in_range", "right": [3, 200]},
            {"left": "market_cap_basic", "operation": "greater", "right": min_cap * 1e9},
            {"left": "change", "operation": "greater", "right": 0},
            {"left": "average_volume_10d_calc", "operation": "greater", "right": 1_000_000},
            {"left": "Value.Traded", "operation": "greater", "right": 20_000_000},
        ],
        "columns": COLS,
        "sort": {"sortBy": "change", "sortOrder": "desc"},
        "range": [0, top],
    }
    return tv(payload)


PM_COLS = ["name", "premarket_close", "premarket_change", "premarket_gap", "premarket_volume",
           "sector", "close"]


def qqq_pm_change():
    rows = tv({"symbols": {"tickers": ["NASDAQ:QQQ"]}, "columns": ["name", "premarket_change"]})
    return rows[0]["premarket_change"] if rows else None


def main_premarket(top, min_cap):
    q = qqq_pm_change()
    rows = tv({
        "markets": ["america"],
        "symbols": {"query": {"types": []}, "tickers": []},
        "filter": [
            {"left": "type", "operation": "equal", "right": "stock"},
            {"left": "premarket_close", "operation": "in_range", "right": [3, 200]},
            {"left": "market_cap_basic", "operation": "greater", "right": min_cap * 1e9},
            {"left": "premarket_change", "operation": "greater", "right": 0},
            {"left": "average_volume_10d_calc", "operation": "greater", "right": 1_000_000},
            {"left": "premarket_volume", "operation": "greater", "right": 50_000},
        ],
        "columns": PM_COLS,
        "sort": {"sortBy": "premarket_change", "sortOrder": "desc"},
        "range": [0, top],
    })
    if not rows:
        print("TradingView no devolvio resultados de premarket.")
        return
    print(f"MODO PREMARKET (antes de 08:30 CT)   QQQ premarket: {fmt(q, '+.2f')}%\n"
          f"Acciones > ${min_cap:.0f}B, verdes en premarket (vol PM > 50k), orden: % premarket\n")
    print(f"{'Ticker':<8}{'PM precio':>10}{'PM %':>8}{'vsQQQ':>8}{'PM gap%':>9}{'PM vol':>11}  Sector")
    print("-" * 80)
    for r in rows:
        rs = (r["premarket_change"] - q if isinstance(q, (int, float))
              and isinstance(r["premarket_change"], (int, float)) else None)
        print(f"{r['name']:<8}{fmt(r['premarket_close'], '10.2f')}{fmt(r['premarket_change'], '+8.2f')}"
              f"{fmt(rs, '+8.2f')}{fmt(r['premarket_gap'], '+9.2f')}{fmt(r['premarket_volume'], '11,.0f')}"
              f"  {r.get('sector') or ''}")
    print("\nSin spread (IEX en premarket no sirve). Volver a correr despues de las 08:30 CT (modo normal).")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--min-cap", type=float, default=10)
    ap.add_argument("--pm", action="store_true", help="forzar modo premarket")
    ap.add_argument("--regular", action="store_true", help="forzar modo sesion regular")
    a = ap.parse_args()
    load_env()
    if not a.regular and (a.pm or es_premarket()):
        main_premarket(a.top, a.min_cap)
        return

    q = qqq_change()
    rows = scan(a.top, a.min_cap)
    if not rows:
        print("TradingView no devolvio resultados.")
        return
    try:
        quotes = alpaca_quotes([r["name"] for r in rows])
    except Exception as e:  # el spread es opcional
        print(f"(sin quotes de Alpaca: {e})")
        quotes = {}

    print(f"QQQ hoy: {fmt(q, '+.2f')}%   |   acciones > ${a.min_cap:.0f}B, precio $3-200 (>$100 solo paper), verdes, "
          f"orden: %cambio\n")
    print(f"{'Ticker':<8}{'Precio':>9}{'%Cambio':>9}{'vsQQQ':>8}{'Gap%':>8}{'RVOL':>7}"
          f"{'$Vol M':>8}{'Spread%':>9}  Sector")
    print("-" * 96)
    for r in rows:
        sp = spread_pct(quotes.get(r["name"]))
        rs = r["change"] - q if isinstance(q, (int, float)) and isinstance(r["change"], (int, float)) else None
        dv = r["Value.Traded"] / 1e6 if isinstance(r["Value.Traded"], (int, float)) else None
        flag = " SPREAD>0.3%" if sp is not None and sp > 0.3 else ""
        print(f"{r['name']:<8}{fmt(r['close'], '9.2f')}{fmt(r['change'], '+9.2f')}{fmt(rs, '+8.2f')}"
              f"{fmt(r['gap'], '+8.2f')}{fmt(r['relative_volume_10d_calc'], '7.2f')}{fmt(dv, '8.0f')}"
              f"{fmt(sp, '9.3f')}  {r.get('sector') or ''}{flag}")
    print("\nSolo candidatos: pasar los interesantes por analyze.py (VWAP, HOD, base) antes de operar."
          "\nAntes de las 08:30 CT los datos de TradingView pueden estar atrasados.")


if __name__ == "__main__":
    main()
