"""Verifica la logica de loop_scan.check() contra los trades del journal.

Uso: python backtest_scanner.py
Para cada trade con setup ORB/VWAP/HOD y "Hora señal", recorre los minutos [-8, +3] alrededor de
la senal con barras 1m/5m historicas (IEX) y dice si el escaner habria dado alguna senal.
Regla del proyecto: un cambio de filtros que deja afuera a un GANADOR no se aplica (exit 1).
"""
import sys
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from alpaca_common import load_env
from analyze import completed, get_bars
from journal import read_rows
import loop_scan

ET, CT = ZoneInfo("America/New_York"), ZoneInfo("America/Chicago")
WINDOW = range(-8, 4)


def scan_trade(sym, day, sig_ct):
    open_ = datetime.combine(day, time(9, 30), ET)
    end = sig_ct + timedelta(minutes=WINDOW.stop + 1)
    B1 = get_bars([sym, "SPY"], "1Min", open_, end)
    B5 = get_bars([sym], "5Min", open_, end)[sym]
    for k in WINDOW:
        now = (sig_ct + timedelta(minutes=k)).astimezone(ET)
        b1 = [b for b in B1[sym] if b["t"] + timedelta(minutes=1) <= now]
        b5 = [b for b in B5 if b["t"] + timedelta(minutes=5) <= now]
        spy = completed(B1["SPY"], 1, now)
        if len(spy) > 1 and spy[-1]["l"] <= min(b["l"] for b in spy[:-1]):
            continue
        r = loop_scan.check(sym, b1, b5, open_, now)
        if r:
            return now.astimezone(CT), r
    return None


def main():
    load_env()
    blocked_winners = 0
    for row in read_rows():
        if row["Setup"] not in ("ORB", "VWAP", "HOD") or not row["Hora señal"] or not row["Resultado R"]:
            continue
        day = datetime.fromisoformat(row["Fecha"]).date()
        sig = datetime.combine(day, time.fromisoformat(row["Hora señal"].split()[0]), CT)
        r_val = float(row["Resultado R"])
        hit = scan_trade(row["Ticker"], day, sig)
        tag = "ganador" if r_val > 0 else "perdedor"
        if hit:
            print(f"OK   {row['Ticker']:<5} {row['Fecha']} {row['Setup']:<4} ({r_val:+.2f}R, {tag}) -> "
                  f"{hit[1][0]} {hit[0]:%H:%M} CT")
        else:
            print(f"NO   {row['Ticker']:<5} {row['Fecha']} {row['Setup']:<4} ({r_val:+.2f}R, {tag}) -> sin senal")
            blocked_winners += r_val > 0
    print(f"\nGanadores bloqueados: {blocked_winners}")
    sys.exit(1 if blocked_winners else 0)


if __name__ == "__main__":
    main()
