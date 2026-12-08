"""Estudio: hay algo temprano que avise que QQQ se da vuelta en el dia? (solo lectura, 26/11)

Baja velas 1m SIP de QQQ desde 2024 (cache en data/qqq_1m.csv) y para cada dia mide, en un punto de
control (08:45, 09:00, 09:30 CT), cosas que ya se saben a esa hora, y despues mira que paso el resto del dia:
  - "resto" = cierre / precio en el punto de control - 1 (lo que le queda al dia)
  - "vuelta" = abrio con gap arriba (>0.3%) y cerro debajo de la apertura
Uso: python -u estudio_qqq_vuelta.py
"""
import csv
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import requests

from alpaca_common import DATA_URL, HERE, headers, load_env

CT = ZoneInfo("America/Chicago")
CACHE = HERE / "data" / "qqq_1m.csv"


def bajar():
    CACHE.parent.mkdir(exist_ok=True)
    if CACHE.exists():
        with CACHE.open() as fh:
            rows = list(csv.DictReader(fh))
        desde = rows[-1]["t"]
    else:
        rows, desde = [], "2024-01-01T00:00:00Z"
    fin = (datetime.now(CT) - timedelta(minutes=16)).isoformat()
    tok, nuevos = None, []
    while True:
        p = {"timeframe": "1Min", "start": desde, "end": fin, "feed": "sip", "limit": 10000, "adjustment": "all"}
        if tok:
            p["page_token"] = tok
        r = requests.get(f"{DATA_URL}/v2/stocks/QQQ/bars", headers=headers(), params=p, timeout=30)
        r.raise_for_status()
        j = r.json()
        nuevos += [{"t": b["t"], "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b["v"], "vw": b.get("vw", b["c"])}
                   for b in j.get("bars") or [] if b["t"] > desde]
        tok = j.get("next_page_token")
        if not tok:
            break
    rows += nuevos
    with CACHE.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["t", "o", "h", "l", "c", "v", "vw"])
        w.writeheader(); w.writerows(rows)
    return rows


def por_dia(rows):
    d = defaultdict(list)
    for r in rows:
        t = datetime.fromisoformat(r["t"].replace("Z", "+00:00")).astimezone(CT)
        m = t.hour * 60 + t.minute
        if 8 * 60 + 30 <= m < 15 * 60:
            d[t.date().isoformat()].append((m - 510, float(r["o"]), float(r["h"]), float(r["l"]), float(r["c"]),
                                            float(r["v"]), float(r["vw"])))
    return {k: v for k, v in d.items() if len(v) > 300 and v[0][0] == 0 and v[-1][0] >= 385}


def features(dias):
    fechas = sorted(dias)
    cierres = {f: dias[f][-1][4] for f in fechas}
    out = []
    for i, f in enumerate(fechas[25:], 25):
        b = dias[f]
        pc = cierres[fechas[i - 1]]
        o, c = b[0][1], b[-1][4]
        ma20 = np.mean([cierres[x] for x in fechas[i - 20:i]])
        r5 = pc / cierres[fechas[i - 6]] - 1
        pv = v = 0.0
        vw = []
        for x in b:
            pv += x[6] * x[5]; v += x[5]; vw.append(pv / v)
        for chk in (15, 30, 60):
            k = max(j for j, x in enumerate(b) if x[0] < chk)
            px = b[k][4]
            or_h = max(x[2] for x in b[:k + 1]); or_l = min(x[3] for x in b[:k + 1])
            debajo = sum(1 for j in range(k + 1) if b[j][4] < vw[j]) / (k + 1)
            out.append({
                "fecha": f, "chk": chk, "gap": (o / pc - 1) * 100, "ret_chk": (px / o - 1) * 100,
                "vs_vwap": (px / vw[k] - 1) * 100, "pend_vwap": (vw[k] / vw[max(0, k - 10)] - 1) * 100,
                "frac_debajo": debajo, "pos_rango": (px - or_l) / (or_h - or_l) if or_h > or_l else 0.5,
                "lleno_gap": (min(x[3] for x in b[:k + 1]) <= pc) if o > pc else (max(x[2] for x in b[:k + 1]) >= pc),
                "ayer": (pc / cierres[fechas[i - 2]] - 1) * 100, "r5": r5 * 100, "bajo_ma20": pc < ma20,
                "resto": (c / px - 1) * 100, "dia": (c / o - 1) * 100,
            })
    return out


def tabla(nombre, filas, fn):
    g = defaultdict(list)
    for x in filas:
        k = fn(x)
        if k is not None:
            g[k].append(x)
    print(f"  {nombre}")
    for k in sorted(g, key=str):
        v = g[k]
        resto = [x["resto"] for x in v]
        print(f"     {str(k):<30} n={len(v):>3}  resto del dia cae {np.mean([r < 0 for r in resto]) * 100:3.0f}%  "
              f"prom {np.mean(resto):+.2f}%  | 2026: n={sum(1 for x in v if x['fecha'] >= '2026'):>3} "
              f"cae {np.mean([x['resto'] < 0 for x in v if x['fecha'] >= '2026'] or [np.nan]) * 100:3.0f}%")


def main():
    load_env()
    dias = por_dia(bajar())
    F = features(dias)
    print(f"Dias: {len(dias)} ({min(dias)} a {max(dias)})")
    for chk, hora in ((15, "08:45"), (30, "09:00"), (60, "09:30")):
        fil = [x for x in F if x["chk"] == chk]
        print(f"\n===== Punto de control {hora} CT (n={len(fil)}) =====")
        base = np.mean([x["resto"] < 0 for x in fil]) * 100
        print(f"  Base: el resto del dia cae {base:.0f}% de las veces")
        tabla("QQQ vs su VWAP", fil, lambda x: "debajo" if x["vs_vwap"] < 0 else "arriba")
        tabla("Pendiente VWAP (10 min)", fil, lambda x: "bajando" if x["pend_vwap"] < -0.03 else ("subiendo" if x["pend_vwap"] > 0.03 else "plano"))
        tabla("Gap", fil, lambda x: "gap abajo <-0.3" if x["gap"] < -0.3 else ("gap arriba >0.3" if x["gap"] > 0.3 else "sin gap"))
        tabla("Gap arriba y ya debajo de la apertura", [x for x in fil if x["gap"] > 0.3], lambda x: "debajo apertura" if x["ret_chk"] < 0 else "arriba apertura")
        tabla("Gap arriba y debajo VWAP", [x for x in fil if x["gap"] > 0.3], lambda x: "debajo VWAP" if x["vs_vwap"] < 0 else "arriba VWAP")
        tabla("Tiempo debajo del VWAP", fil, lambda x: ">=70%" if x["frac_debajo"] >= 0.7 else ("<=30%" if x["frac_debajo"] <= 0.3 else "mixto"))
        tabla("Posicion en el rango inicial", fil, lambda x: "tercio bajo" if x["pos_rango"] < 0.33 else ("tercio alto" if x["pos_rango"] > 0.67 else "medio"))
        tabla("Tendencia: cierre ayer vs media 20d", fil, lambda x: "debajo media 20" if x["bajo_ma20"] else "arriba media 20")
        tabla("Ultimos 5 dias", fil, lambda x: "cayo >2%" if x["r5"] < -2 else ("subio >2%" if x["r5"] > 2 else "+-2%"))
        tabla("Combo: debajo media20 + debajo VWAP + VWAP bajando", fil,
              lambda x: "las 3" if x["bajo_ma20"] and x["vs_vwap"] < 0 and x["pend_vwap"] < -0.03 else ("ninguna" if not x["bajo_ma20"] and x["vs_vwap"] > 0 and x["pend_vwap"] > 0.03 else "mixto"))
    with open(HERE / "reportes" / "estudio_qqq_vuelta.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(F[0].keys()))
        w.writeheader(); w.writerows(F)


if __name__ == "__main__":
    main()
