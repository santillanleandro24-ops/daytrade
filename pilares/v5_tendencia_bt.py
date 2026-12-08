"""v5 vs tendencia de QQQ (08/12/2026, pregunta de Lean). SOLO LECTURA, no envia ordenes.
Toma los trades v5 del backtest (misma regla que v5_eval.py: 1ra entrada del dia + Caida 60m >= 30% o Sube >= 100%)
y los separa segun el cierre de QQQ del dia ANTERIOR vs su promedio de 200 dias (lo que usa P4 desde el 08/12).
Uso: python -u pilares/v5_tendencia_bt.py
"""
import csv
import pickle
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import ross_v3_filtros as V3  # noqa: E402
import shadow as V1  # noqa: E402
import v5_eval as V5  # noqa: E402
from alpaca_common import DATA_URL, headers, load_env  # noqa: E402


def qqq_tendencia():
    """{fecha: True si el cierre previo de QQQ > su promedio de 200 dias}."""
    p = {"timeframe": "1Day", "start": "2022-06-01T00:00:00Z", "end": "2026-12-08T00:00:00Z", "feed": "sip",
         "limit": 10000, "adjustment": "all"}
    r = requests.get(f"{DATA_URL}/v2/stocks/QQQ/bars", headers=headers(), params=p, timeout=30)
    r.raise_for_status()
    b = r.json()["bars"]
    out = {}
    for i in range(200, len(b) + 1):
        cs = [x["c"] for x in b[i - 200:i]]
        d = b[i]["t"][:10] if i < len(b) else "2026-12-08"
        out[d] = cs[-1] > sum(cs) / 200
    return out


def main():
    load_env()
    tend = qqq_tendencia()
    res = defaultdict(list)  # (periodo, "arriba"/"debajo") -> [(R, $, ganador)]
    m1 = {}
    for fn in V5.DEF:
        if not (HERE / fn).exists():
            continue
        per = fn.split("_")[1]
        rows = sorted(csv.DictReader((HERE / fn).open(encoding="utf-8")), key=lambda r: (r["Fecha"], r["Hora ET"]))
        seen = set()
        for r in rows:
            k = (r["Fecha"], r["Ticker"])
            if k in seen:
                continue
            seen.add(k)
            if r["Fecha"] not in m1:
                m1.clear()
                p = V1.M1 / f"{r['Fecha']}.pkl"
                m1[r["Fecha"]] = pickle.loads(p.read_bytes()) if p.exists() else {}
            x = dict(r)
            x["_t"] = datetime.fromisoformat(f"{r['Fecha']}T{r['Hora ET']}").replace(tzinfo=V3.ET)
            try:
                f = V3.feats_1m(x, m1[r["Fecha"]].get(r["Ticker"], []), 1)
            except (ZeroDivisionError, ValueError, KeyError):
                f = {}
            if not V5.cumple(float(r["Sube %"]), f.get("Caida 60m %")):
                continue
            if r["Fecha"] not in tend:
                print("sin dato QQQ", r["Fecha"])
                continue
            lado = "arriba" if tend[r["Fecha"]] else "debajo"
            R, usd = float(r["R"]), float(r["$"])
            res[(per, lado)].append((R, usd, r["Fecha"], r["Ticker"]))
            res[("TODO", lado)].append((R, usd, r["Fecha"], r["Ticker"]))

    def cel(xs):
        if not xs:
            return f"{'-':>34}"
        g = sum(1 for x in xs if x[0] > 0)
        return (f"{len(xs):4} tr {sum(x[0] for x in xs) / len(xs):+.3f}R {sum(x[0] for x in xs):+7.2f}R "
                f"${sum(x[1] for x in xs):>+8,.0f} {100 * g / len(xs):3.0f}%g")

    print(f"{'Periodo':8} | {'QQQ ARRIBA del prom 200d':^44} | {'QQQ DEBAJO del prom 200d':^44}")
    for per in ["2024a", "2024b", "2025", "2026a", "2026b", "TODO"]:
        print(f"{per:8} | {cel(res[(per, 'arriba')]):>44} | {cel(res[(per, 'debajo')]):>44}")
    print("\nGanadores >= +1R con QQQ debajo (los que se perderian con un filtro de tendencia):")
    big = sorted((x for x in res[("TODO", "debajo")] if x[0] >= 1), key=lambda x: -x[0])
    for R, usd, d, t in big:
        print(f"  {d} {t:6} {R:+.2f}R ${usd:+,.0f}")
    dias = sorted(tend)
    deb = sum(1 for d in dias if d >= "2024-01-01" and not tend[d])
    print(f"\nDias 2024-01 -> 2026-12 con QQQ debajo del promedio: {deb} de "
          f"{sum(1 for d in dias if d >= '2024-01-01')}")


if __name__ == "__main__":
    main()
