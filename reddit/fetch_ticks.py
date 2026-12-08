"""Baja trades SIP de QQQ (historico, gratis con >15 min de demora) y los resume por dia, sin guardar cada tick:
  data/QQQ_YYYY-MM-DD_30s.csv : velas de 30 s RTH con volumen comprador/vendedor (regla del tick)
  data/QQQ_YYYY-MM-DD_vp.csv  : perfil de volumen RTH en escalones de $0.05
Uso: python -u fetch_ticks.py 2026-08-18 2026-11-17     (salta los dias ya bajados)
"""
import csv
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from common import DATA, DATA_URL, headers, load_env

ET = ZoneInfo("America/New_York")
BIN = 0.05
# condiciones que no son prints regulares del mercado (fuera de secuencia, odd/average price, etc.)
SKIP = set("BCGHLMNOPQRTUVWZ4567") | {"9"}


def days(a, b):
    d = a
    while d <= b:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def fetch_day(d):
    o = datetime(d.year, d.month, d.day, 9, 30, tzinfo=ET)
    c = datetime(d.year, d.month, d.day, 16, 0, tzinfo=ET)
    bars = {}
    vp = defaultdict(int)
    last_p, last_dir, tok, n, pages = None, 0, None, 0, 0
    while True:
        p = {"start": o.isoformat(), "end": c.isoformat(), "feed": "sip", "limit": 10000}
        if tok:
            p["page_token"] = tok
        for att in range(5):
            r = requests.get(f"{DATA_URL}/v2/stocks/QQQ/trades", headers=headers(), params=p, timeout=30)
            if r.status_code == 429:
                time.sleep(3 * (att + 1)); continue
            r.raise_for_status(); break
        j = r.json(); pages += 1
        for t in j.get("trades") or []:
            if set(t.get("c") or []) & SKIP:
                continue
            px, sz = t["p"], t["s"]
            ts = datetime.fromisoformat(t["t"].replace("Z", "+00:00")).astimezone(ET)
            k = ts.replace(second=(ts.second // 30) * 30, microsecond=0)
            if last_p is not None:
                if px > last_p: last_dir = 1
                elif px < last_p: last_dir = -1
            last_p = px
            b = bars.get(k)
            if b is None:
                b = bars[k] = {"o": px, "h": px, "l": px, "c": px, "v": 0, "buy": 0, "sell": 0}
            b["h"] = max(b["h"], px); b["l"] = min(b["l"], px); b["c"] = px; b["v"] += sz
            if last_dir > 0: b["buy"] += sz
            elif last_dir < 0: b["sell"] += sz
            vp[round(round(px / BIN) * BIN, 2)] += sz
            n += 1
        tok = j.get("next_page_token")
        if not tok:
            break
    if not bars:
        return 0, pages
    with (DATA / f"QQQ_{d}_30s.csv").open("w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["t", "o", "h", "l", "c", "v", "buy", "sell"])
        for k in sorted(bars):
            b = bars[k]; w.writerow([k.strftime("%H:%M:%S"), b["o"], b["h"], b["l"], b["c"], b["v"], b["buy"], b["sell"]])
    with (DATA / f"QQQ_{d}_vp.csv").open("w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["price", "vol"])
        for px in sorted(vp):
            w.writerow([px, vp[px]])
    return n, pages


def main():
    load_env()
    a, b = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    for d in days(a, b):
        if (DATA / f"QQQ_{d}_30s.csv").exists():
            continue
        t0 = time.time()
        n, pages = fetch_day(d)
        print(f"{d}: {n:,} trades, {pages} paginas, {time.time() - t0:.0f}s" + ("  (feriado/sin datos)" if n == 0 else ""), flush=True)


if __name__ == "__main__":
    main()
