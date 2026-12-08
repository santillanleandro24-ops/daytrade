"""Backtest: sumar la tendencia de QQQ al puntaje P4 (08/12/2026, Lean: "hace el backtest de sumarlo a P4").
SOLO LECTURA: no cambia puntaje4.py ni order.py.

Sobre los 60 trades de Jarvis (dashboard.trades + reportes/analisis_patrones.csv) recalcula P4 y prueba variantes
fijadas ANTES de mirar resultados, con el cierre de QQQ del dia ANTERIOR (lo que se sabe al abrir):
  P4         actual (vol vela, base HOD, hora, QQQ vs VWAP)
  T200+-10   P4 +10 si QQQ cerro arriba de su promedio de 200 dias, -10 si abajo
  T200+-5    igual con +-5
  T200-10    solo resta 10 abajo del promedio (arriba no suma)
  T50+-10    con el promedio de 50 dias en vez de 200
Corte de envio en paper: >= 70. Informa lo que se enviaria y lo que quedaria en sombra, por periodo, y los ganadores
de +1R o mas que cada variante pasa a sombra respecto del P4 actual (regla no-filtrar-ganadores).
Uso: python -u p4_tendencia_bt.py
"""
import csv
import sys
from datetime import datetime, timedelta, timezone

import requests

sys.argv = sys.argv[:1]
import dashboard as DB  # noqa: E402
from alpaca_common import DATA_URL, HERE, headers, load_env  # noqa: E402

CORTE = "2026-11-11"


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def main():
    load_env()
    j = requests.get(f"{DATA_URL}/v2/stocks/bars", headers=headers(), timeout=30,
                     params={"symbols": "QQQ", "timeframe": "1Day", "start": "2025-06-01T00:00:00Z",
                             "end": (datetime.now(timezone.utc) - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ"), "feed": "sip", "limit": 10000,
                             "adjustment": "all"}).json()["bars"]["QQQ"]
    c = {x["t"][:10]: x["c"] for x in j}
    ds = sorted(c)

    def sobre(d, n):
        prev = [x for x in ds if x < d]
        return c[prev[-1]] > sum(c[x] for x in prev[-n:]) / n

    pat = {(r["Fecha"], r["Ticker"]): r for r in csv.DictReader((HERE / "reportes" / "analisis_patrones.csv")
                                                                 .open(encoding="utf-8-sig")) if r["Origen"] == "Jarvis"}
    T = DB.trades()
    for t in T:
        p = pat[(t["d"], t["tk"])]
        m = f(p["Min desde apertura"])
        t["p4"] = (50 + (10 if f(p["Vol vela x"]) >= 1 else -10) + (10 if f(p["Base min"]) >= 15 else -10)
                   + (10 if m >= 60 else 0 if m >= 25 else -10) + (5 if p["QQQ vs VWAP"] == "debajo" else 0))
        t["s200"], t["s50"] = sobre(t["d"], 200), sobre(t["d"], 50)
    var = {
        "P4 actual": lambda t: t["p4"],
        "T200 +-10": lambda t: t["p4"] + (10 if t["s200"] else -10),
        "T200 +-5": lambda t: t["p4"] + (5 if t["s200"] else -5),
        "T200 -10": lambda t: t["p4"] + (0 if t["s200"] else -10),
        "T50 +-10": lambda t: t["p4"] + (10 if t["s50"] else -10),
    }

    def st(xs):
        if not xs:
            return f"{'0 tr':>34}"
        return (f"{len(xs):3} tr {sum(t['r'] > 0 for t in xs) / len(xs):4.0%} {sum(t['r'] for t in xs):+6.2f}R "
                f"${sum(t['pnl'] for t in xs):+7,.0f}")

    print(f"QQQ arriba del promedio de 200 dias en {sum(t['s200'] for t in T)} de {len(T)} trades; "
          f"del de 50 dias en {sum(t['s50'] for t in T)}")
    print(f"\n{'Variante':11} | {'ENVIA (>=70) total':>32} | {'hasta 11/11':>32} | {'desde 12/11':>32} | "
          f"{'queda en SOMBRA (<70)':>32}")
    base_env = {id(t) for t in T if var["P4 actual"](t) >= 70}
    for k, fn in var.items():
        env = [t for t in T if fn(t) >= 70]
        som = [t for t in T if fn(t) < 70]
        print(f"{k:11} | {st(env):>32} | {st([t for t in env if t['d'] <= CORTE]):>32} | "
              f"{st([t for t in env if t['d'] > CORTE]):>32} | {st(som):>32}")
    print("\nGanadores de +1R o mas que cada variante pasa a sombra (frente a enviar todo / frente al P4 actual):")
    for k, fn in var.items():
        g = [t for t in T if t["r"] >= 1 and fn(t) < 70]
        extra = [t for t in g if id(t) in base_env]
        print(f"  {k:11} {len(g):2} de {sum(t['r'] >= 1 for t in T)} | nuevos vs P4 actual: {len(extra)} "
              + (", ".join(f"{t['d'][5:]} {t['tk']} {t['r']:+.2f}R" for t in extra) or ""))
    print("\nTrades que hoy enviaria cada variante si el dia fuera hoy (QQQ debajo de ambos promedios): "
          "T200 +-10 / T50 +-10 piden P4 base >= 80, es decir volumen + base + hora >= 09:30 todos a favor.")


if __name__ == "__main__":
    main()
