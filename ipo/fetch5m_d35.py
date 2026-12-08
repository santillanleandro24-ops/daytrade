"""Descarga velas de 5 min (SIP, horario regular) de los dias 3, 4 y 5 de cada IPO valido. Solo lectura de datos.
Guarda intraday_d35.csv (sym, d, t en ET, o, h, l, c, v). Uso: python -u fetch5m.py
"""
import csv
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent))   # al final: ipo/analyze.py tiene prioridad sobre daytrading/analyze.py
from alpaca_common import DATA_URL, headers, load_env  # noqa: E402
from analyze import load  # noqa: E402

ET = ZoneInfo("America/New_York")


def main():
    load_env()
    data = load()
    rows, t0 = [], time.time()
    for n, (s, x) in enumerate(sorted(data.items()), 1):
        if len(x["b"]) < 5:
            continue
        d1, d2 = x["b"][2]["d"], x["b"][4]["d"]
        days = {x["b"][2]["d"], x["b"][3]["d"], x["b"][4]["d"]}
        end = (date.fromisoformat(d2) + timedelta(days=1)).isoformat()
        p = {"timeframe": "5Min", "start": d1, "end": end, "feed": "sip", "adjustment": "all", "limit": 10000}
        for _ in range(3):
            r = requests.get(f"{DATA_URL}/v2/stocks/{s}/bars", headers=headers(), params=p, timeout=20)
            if r.status_code == 429:
                time.sleep(5)
                continue
            r.raise_for_status()
            break
        for b in r.json().get("bars") or []:
            t = datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(ET)
            hm = t.strftime("%H:%M")
            if "09:30" <= hm < "16:00" and t.strftime("%Y-%m-%d") in days:
                rows.append((s, t.strftime("%Y-%m-%d"), hm, b["o"], b["h"], b["l"], b["c"], b["v"]))
        if n % 50 == 0:
            print(f"{n}/{len(data)} IPOs, {len(rows):,} velas, {time.time() - t0:.0f}s", flush=True)
        time.sleep(0.3)
    with (HERE / "intraday_d35.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["sym", "d", "t", "o", "h", "l", "c", "v"])
        w.writerows(rows)
    print(f"Listo: {len(rows):,} velas de {len(data)} IPOs, {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
