"""Descarga velas diarias SIP de los IPOs de ipos.csv (solo lectura de datos). Guarda daily.csv.
Uso: python -u fetch.py
"""
import csv
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from alpaca_common import DATA_URL, headers, load_env  # noqa: E402


def main():
    load_env()
    ipos = list(csv.DictReader((HERE / "ipos.csv").open()))
    syms = [r["sym"] for r in ipos]
    end = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    rows = []
    for i in range(0, len(syms), 100):
        chunk, tok = syms[i:i + 100], None
        while True:
            p = {"symbols": ",".join(chunk), "timeframe": "1Day", "start": "2024-01-01", "end": end,
                 "feed": "sip", "adjustment": "all", "limit": 10000}
            if tok:
                p["page_token"] = tok
            r = requests.get(f"{DATA_URL}/v2/stocks/bars", headers=headers(), params=p, timeout=30)
            r.raise_for_status()
            j = r.json()
            for s, bars in (j.get("bars") or {}).items():
                for b in bars:
                    rows.append((s, b["t"][:10], b["o"], b["h"], b["l"], b["c"], b["v"]))
            tok = j.get("next_page_token")
            if not tok:
                break
        print(f"{min(i + 100, len(syms))}/{len(syms)} simbolos, {len(rows):,} velas", flush=True)
    with (HERE / "daily.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["sym", "d", "o", "h", "l", "c", "v"])
        w.writerows(rows)


if __name__ == "__main__":
    main()
