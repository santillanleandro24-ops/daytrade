"""Descarga velas de 5 min (SIP, horario regular) para el backtest "short gap y caida". Solo lectura de datos.
Guarda data/SYMBOL_5m.csv (t en ET, o, h, l, c, v). Si el archivo ya existe, lo saltea.
Uso: python -u fetch.py
"""
import csv
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from alpaca_common import DATA_URL, headers, load_env  # noqa: E402

ET = ZoneInfo("America/New_York")
DATA = Path(__file__).resolve().parent / "data"
START = "2024-11-01"
SYMBOLS = ["QQQ", "SPY", "AAPL", "MSFT", "NVDA", "AMD", "TSLA", "META", "AMZN", "GOOGL", "NFLX", "AVGO",
           "PLTR", "COIN", "MU", "INTC", "SMCI", "UBER", "SHOP", "BA", "JPM", "XOM", "MSTR", "SOFI",
           "PYPL", "BAC", "HOOD", "RBLX", "DKNG", "SNOW"]


def fetch(sym):
    end = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    rows, tok, t0 = [], None, time.time()
    while True:
        p = {"timeframe": "5Min", "start": START, "end": end, "feed": "sip", "adjustment": "all", "limit": 10000}
        if tok:
            p["page_token"] = tok
        r = requests.get(f"{DATA_URL}/v2/stocks/{sym}/bars", headers=headers(), params=p, timeout=20)
        r.raise_for_status()
        j = r.json()
        for b in j.get("bars") or []:
            t = datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(ET)
            hm = t.strftime("%H:%M")
            if "09:30" <= hm < "16:00":
                rows.append((t.strftime("%Y-%m-%d"), hm, b["o"], b["h"], b["l"], b["c"], b["v"]))
        tok = j.get("next_page_token")
        if not tok:
            break
    with (DATA / f"{sym}_5m.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["d", "t", "o", "h", "l", "c", "v"])
        w.writerows(rows)
    return len(rows), time.time() - t0


def main():
    load_env()
    DATA.mkdir(exist_ok=True)
    for i, s in enumerate(SYMBOLS, 1):
        if (DATA / f"{s}_5m.csv").exists():
            print(f"[{i}/{len(SYMBOLS)}] {s}: ya estaba", flush=True)
            continue
        n, dt = fetch(s)
        print(f"[{i}/{len(SYMBOLS)}] {s}: {n:,} velas, {dt:.0f}s", flush=True)


if __name__ == "__main__":
    main()
