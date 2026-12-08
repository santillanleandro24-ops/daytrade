"""Patrones de ganadores vs perdedores: Jarvis (journal.csv) + manuales de Lean (shortgap/manuales.csv). Solo lectura.

Por trade, en el momento de la entrada (velas 1m SIP, sesion regular para VWAP/HOD):
  min desde apertura, % del dia, distancia al VWAP (% y en ATR 5m), pendiente VWAP 15m,
  posicion vs HOD previo (ruptura o debajo), minutos de base desde el HOD, retroceso del rango del dia,
  sobre/debajo del max premarket, volumen de la vela de entrada vs 10 previas,
  QQQ vs VWAP y su pendiente, QQQ ultimos 15 min, cuantas entradas del mismo dia en +-5 min (racimo).
Uso: python analisis_patrones.py [--desde 2026-10-22]   -> reportes/analisis_patrones.csv + resumen
"""
import argparse
import csv
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import requests

from alpaca_common import DATA_URL, HERE, headers, load_env

CT = ZoneInfo("America/Chicago")
_cache = {}


def f(x):
    try:
        return float(str(x).split()[0].replace("$", "").replace(",", ""))
    except (TypeError, ValueError, IndexError):
        return None


def bars_1m(sym, fecha):
    if (sym, fecha) in _cache:
        return _cache[(sym, fecha)]
    d = datetime.fromisoformat(fecha).replace(tzinfo=CT)
    end = min(d + timedelta(hours=15), datetime.now(CT) - timedelta(minutes=16))
    out, tok = [], None
    while True:
        p = {"timeframe": "1Min", "start": (d + timedelta(hours=3)).isoformat(), "end": end.isoformat(),
             "feed": "sip", "limit": 10000, "adjustment": "raw"}
        if tok:
            p["page_token"] = tok
        r = requests.get(f"{DATA_URL}/v2/stocks/{sym}/bars", headers=headers(), params=p, timeout=20)
        r.raise_for_status()
        j = r.json()
        out += j.get("bars") or []
        tok = j.get("next_page_token")
        if not tok:
            break
    for b in out:
        b["dt"] = datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(CT)
    _cache[(sym, fecha)] = out
    return out


def prev_close(sym, fecha):
    d = datetime.fromisoformat(fecha)
    p = {"timeframe": "1Day", "start": (d - timedelta(days=10)).date().isoformat(),
         "end": (d - timedelta(days=1)).date().isoformat(), "feed": "sip", "adjustment": "raw"}
    r = requests.get(f"{DATA_URL}/v2/stocks/{sym}/bars", headers=headers(), params=p, timeout=15)
    r.raise_for_status()
    b = r.json().get("bars") or []
    return b[-1]["c"] if b else None


def feats(sym, fecha, t, fill):
    allb = bars_1m(sym, fecha)
    op = t.replace(hour=8, minute=30, second=0, microsecond=0)
    pm = [b for b in allb if b["dt"] < op]
    rth = [b for b in allb if op <= b["dt"] and b["dt"] + timedelta(minutes=1) <= t]
    if len(rth) < 2:
        return None
    pv = v = 0.0
    vw = []
    for b in rth:
        pv += (b.get("vw") or b["c"]) * b["v"]
        v += b["v"]
        vw.append(pv / v if v else b["c"])
    # ATR 5m con las velas RTH hasta la entrada
    c5 = [rth[i:i + 5] for i in range(0, len(rth), 5)]
    tr, prevc = [], None
    for g in c5:
        h, l = max(x["h"] for x in g), min(x["l"] for x in g)
        tr.append(h - l if prevc is None else max(h - l, abs(h - prevc), abs(l - prevc)))
        prevc = g[-1]["c"]
    atr = float(np.mean(tr[-14:]))
    hod = max(b["h"] for b in rth)
    lod = min(b["l"] for b in rth)
    k_hod = max(range(len(rth)), key=lambda i: rth[i]["h"])
    pc = prev_close(sym, fecha)
    pmh = max((b["h"] for b in pm), default=None)
    vol_rel = rth[-1]["v"] / np.mean([b["v"] for b in rth[-11:-1]]) if len(rth) > 3 else None
    return {
        "Min desde apertura": int((t - op).total_seconds() // 60),
        "Accion dia %": round((fill / pc - 1) * 100, 2) if pc else None,
        "Dist VWAP %": round((fill / vw[-1] - 1) * 100, 2),
        "Dist VWAP ATR": round((fill - vw[-1]) / atr, 2) if atr else None,
        "VWAP pend 15m %": round((vw[-1] / vw[max(0, len(vw) - 16)] - 1) * 100, 3),
        "vs HOD %": round((fill / hod - 1) * 100, 2),
        "Ruptura HOD": "Si" if fill >= hod - 0.0005 * hod else "No",
        "Base min": len(rth) - 1 - k_hod,
        "Retroceso rango %": round((hod - fill) / (hod - lod) * 100, 0) if hod > lod else 0,
        "Sobre PM high": "" if pmh is None else ("Si" if fill > pmh else "No"),
        "Vol vela x": round(vol_rel, 2) if vol_rel else None,
        "ATR %": round(atr / fill * 100, 2),
    }


def mkt(fecha, t):
    q = bars_1m("QQQ", fecha)
    op = t.replace(hour=8, minute=30, second=0, microsecond=0)
    rth = [b for b in q if op <= b["dt"]]
    upto = [b for b in rth if b["dt"] + timedelta(minutes=1) <= t]
    if len(upto) < 2:
        return {}
    pv = v = 0.0
    vw = []
    for b in upto:
        pv += (b.get("vw") or b["c"]) * b["v"]
        v += b["v"]
        vw.append(pv / v)
    after = [b for b in rth if t <= b["dt"] <= t + timedelta(minutes=15)]
    return {
        "QQQ vs VWAP": "arriba" if upto[-1]["c"] > vw[-1] else "debajo",
        "QQQ pend VWAP 15m %": round((vw[-1] / vw[max(0, len(vw) - 16)] - 1) * 100, 3),
        "QQQ ult 15m %": round((upto[-1]["c"] / upto[max(0, len(upto) - 16)]["c"] - 1) * 100, 2),
        "QQQ prox 15m %": round((after[-1]["c"] / upto[-1]["c"] - 1) * 100, 2) if after else None,
    }


def hora(s, fecha):
    s = s.split("/")[0].strip().split()[0]
    hh, mm, ss = (list(map(int, s.split(":"))) + [0])[:3]
    return datetime.fromisoformat(fecha).replace(hour=hh, minute=mm, second=ss, tzinfo=CT)


def cargar(desde):
    trades = []
    with open(HERE / "journal.csv", encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            fill = f(r.get("Fill entrada"))
            if not fill or r["Fecha"] < desde:
                continue
            R = f(r.get("Resultado R"))
            px = f(r.get("Precio salida"))
            usd = (px - fill) * f(r["Acciones"]) if px else None
            if R is None and usd is not None:
                R = round((px - fill) / (fill - f(r["Stop"])), 2) if fill != f(r["Stop"]) else 0
            trades.append({"Origen": "Jarvis", "Fecha": r["Fecha"], "Ticker": r["Ticker"], "Setup": r["Setup"],
                           "t": hora(r["Hora orden"], r["Fecha"]), "fill": fill, "R": R, "$": usd})
    with open(HERE / "shortgap" / "manuales.csv", encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["Fecha"] < desde or r.get("Lado", "LONG") != "LONG":
                continue
            usd = f(r["Resultado $"])
            if "contrafactual" in r.get("Nota", "").lower() and "STOP" in r.get("Nota", ""):
                usd = -397.0  # CRWV 01/12: venta sin querer; el plan toco el stop
            trades.append({"Origen": "Manual", "Fecha": r["Fecha"], "Ticker": r["Ticker"], "Setup": "manual",
                           "t": hora(r["Hora entrada CT"], r["Fecha"]), "fill": f(r["Precio entrada"]), "R": None, "$": usd})
    return trades


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="2026-10-22")
    a = ap.parse_args()
    load_env()
    trades = cargar(a.desde)
    # racimo: entradas del mismo dia (Jarvis + manual) a <= 5 min
    for x in trades:
        x["Racimo"] = sum(1 for y in trades if y["Fecha"] == x["Fecha"] and abs((y["t"] - x["t"]).total_seconds()) <= 300)
    out = []
    for x in trades:
        try:
            fe = feats(x["Ticker"], x["Fecha"], x["t"], x["fill"])
            mk = mkt(x["Fecha"], x["t"])
        except requests.RequestException as e:
            print("error", x["Ticker"], x["Fecha"], e)
            continue
        if not fe:
            continue
        g = x["$"] if x["Origen"] == "Manual" else x["R"]
        res = "Gana" if (g or 0) > (30 if x["Origen"] == "Manual" else 0.1) else ("Pierde" if (g or 0) < (-30 if x["Origen"] == "Manual" else -0.1) else "BE")
        out.append({"Origen": x["Origen"], "Fecha": x["Fecha"], "Hora": x["t"].strftime("%H:%M"), "Ticker": x["Ticker"],
                    "Setup": x["Setup"], "R": x["R"], "$": round(x["$"], 2) if x["$"] is not None else None,
                    "Resultado": res, "Racimo": x["Racimo"], **fe, **mk})
    keys = list(out[0].keys())
    for o in out:
        for k in keys:
            o.setdefault(k, "")
    with open(HERE / "reportes" / "analisis_patrones.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(out)

    def resumen(nombre, fn, filas):
        g = defaultdict(lambda: [0, 0, 0])
        for o in filas:
            if o["Resultado"] == "BE":
                continue
            k = fn(o)
            g[k][0] += 1
            g[k][1] += o["Resultado"] == "Gana"
        print(f"  {nombre}: " + " | ".join(f"{k}: {v[1]}/{v[0]} ganan ({v[1] / v[0] * 100:.0f}%)" for k, v in sorted(g.items(), key=lambda z: str(z[0]))))

    def cut(x, bordes, et):
        if x is None or x == "":
            return "?"
        for b, e in zip(bordes, et):
            if x < b:
                return e
        return et[-1]

    for nombre, filas in (("TODOS", out), ("JARVIS", [o for o in out if o["Origen"] == "Jarvis"]),
                          ("MANUALES", [o for o in out if o["Origen"] == "Manual"]),
                          ("HOY", [o for o in out if o["Fecha"] == max(x["Fecha"] for x in out)])):
        n = len([o for o in filas if o["Resultado"] != "BE"])
        print(f"\n===== {nombre} ({n} sin BE) =====")
        resumen("Hora", lambda o: cut(o["Min desde apertura"], [30, 60], ["08:30-09:00", "09:00-09:30", "09:30+"]), filas)
        resumen("Racimo (entradas a <=5 min)", lambda o: "solo" if o["Racimo"] == 1 else "2+", filas)
        resumen("Ruptura HOD al entrar", lambda o: o["Ruptura HOD"], filas)
        resumen("Base desde HOD", lambda o: cut(o["Base min"], [5, 15], ["<5", "5-14", "15+"]), filas)
        resumen("Dist VWAP ATR", lambda o: cut(o["Dist VWAP ATR"], [0.5, 1], ["<0.5", "0.5-1", ">=1"]), filas)
        resumen("Retroceso rango", lambda o: cut(o["Retroceso rango %"], [20, 50], ["<20%", "20-49%", ">=50%"]), filas)
        resumen("Sobre PM high", lambda o: o["Sobre PM high"] or "?", filas)
        resumen("VWAP accion pend 15m", lambda o: cut(o["VWAP pend 15m %"], [0.05, 0.2], ["plano/baja", "sube poco", "sube fuerte"]), filas)
        resumen("Vol vela entrada", lambda o: cut(o["Vol vela x"], [1, 2], ["<1x", "1-2x", ">=2x"]), filas)
        resumen("QQQ vs VWAP", lambda o: o.get("QQQ vs VWAP") or "?", filas)
        resumen("QQQ ult 15m", lambda o: cut(o.get("QQQ ult 15m %"), [-0.1, 0.1], ["cae", "plano", "sube"]), filas)
        resumen("QQQ prox 15m (despues)", lambda o: cut(o.get("QQQ prox 15m %"), [-0.1, 0.1], ["cae", "plano", "sube"]), filas)


if __name__ == "__main__":
    main()
