"""ORB en los dias 3, 4 y 5 del IPO: es algo propio del dia 2 o sirve para IPOs recientes en general? Solo analisis.
Mismo ORB que orb2.py (rango 30m, stop minimo del rango, 2R, riesgo <= 15%). Velas de intraday.csv + intraday_d35.csv.
Uso: python -u orb35.py
"""
import csv
from collections import defaultdict
from pathlib import Path

from analyze import load
from orb2 import collect, line

HERE = Path(__file__).resolve().parent


def bars_all():
    out = defaultdict(lambda: defaultdict(list))
    for f in ("intraday.csv", "intraday_d35.csv"):
        for r in csv.DictReader((HERE / f).open()):
            out[r["sym"]][r["d"]].append({"t": r["t"], **{k: float(r[k]) for k in "ohlcv"}})
    return out


def main():
    data = load()
    B = bars_all()
    data = {s: x for s, x in data.items() if s in B and len(x["b"]) >= 6}
    above = lambda x: x["b"][0]["c"] > x["px"]
    print("Celdas por ano de IPO: n, % ganadores, R promedio, $ promedio (riesgo $500)\n")
    for day in (1, 2, 3, 4):
        line(f"ORB dia {day + 1}, 30m 2R, todos", collect(data, B, day=day), True)
        line(f"ORB dia {day + 1}, 30m 2R, d1 cerro > IPO", collect(data, B, day=day, cond=above), True)
        line(f"ORB dia {day + 1}, 30m 2R, d1 > IPO, riesgo <= 10%", collect(data, B, day=day, cond=above, max_risk=0.10))
        print()


if __name__ == "__main__":
    main()
