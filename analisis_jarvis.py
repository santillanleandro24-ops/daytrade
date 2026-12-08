"""Analisis ganadores vs perdedores de Jarvis (journal.csv). Solo lectura. Para la revision de los 60 trades.

Por trade calcula (velas 1m SIP):
  - mercado: QQQ gap, QQQ % desde la apertura hasta la entrada, QQQ arriba/debajo de su VWAP al entrar,
    pendiente del VWAP de QQQ (15 min), QQQ apertura->cierre del dia, regimen HMM del dia (regimen.py)
  - accion: gap, % del dia al entrar, distancia al VWAP (%), pendiente del VWAP (15 min), riesgo % del precio,
    minutos desde la apertura, volumen relativo de la vela de entrada, orden del trade en el dia
  - MFE: maximo a favor (en R) entre la entrada y la salida
Uso: python analisis_jarvis.py   (escribe reportes/analisis_jarvis.csv)
"""
import csv
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import requests

import regimen as RG
from alpaca_common import DATA_URL, HERE, headers, load_env

CT = ZoneInfo("America/Chicago")


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def bars_1m(sym, fecha):
    d = datetime.fromisoformat(fecha).replace(tzinfo=CT)
    # SIP del plan gratis: nada de los ultimos 15 min (403 si end es mas reciente) -> topar end en ahora - 16 min
    end = min(d + timedelta(hours=15), datetime.now(CT) - timedelta(minutes=16))
    p = {"timeframe": "1Min", "start": (d + timedelta(hours=8, minutes=30)).isoformat(),
         "end": end.isoformat(), "feed": "sip", "limit": 10000, "adjustment": "raw"}
    r = requests.get(f"{DATA_URL}/v2/stocks/{sym}/bars", headers=headers(), params=p, timeout=15)
    r.raise_for_status()
    out = r.json().get("bars") or []
    for b in out:
        b["dt"] = datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(CT)
    return out


def prev_close(sym, fecha):
    d = datetime.fromisoformat(fecha)
    p = {"timeframe": "1Day", "start": (d - timedelta(days=10)).date().isoformat(),
         "end": (d - timedelta(days=1)).date().isoformat(), "feed": "sip", "adjustment": "raw"}
    r = requests.get(f"{DATA_URL}/v2/stocks/{sym}/bars", headers=headers(), params=p, timeout=15)
    r.raise_for_status()
    b = r.json().get("bars") or []
    return b[-1]["c"] if b else None


def vwap_series(bars):
    pv = v = 0.0
    out = []
    for b in bars:
        pv += (b.get("vw") or b["c"]) * b["v"]
        v += b["v"]
        out.append(pv / v if v else b["c"])
    return out


def idx_at(bars, t):
    """ultima vela que cierra antes de t (vela que empieza <= t - 1 min)."""
    i = -1
    for k, b in enumerate(bars):
        if b["dt"] + timedelta(minutes=1) <= t:
            i = k
    return i


def regimenes():
    """{fecha: regimen pronosticado para ese dia con el cierre anterior} (igual que regimen.py a las 08:00)."""
    bars = RG.qqq_daily()
    c = np.array([b["c"] for b in bars]); h = np.array([b["h"] for b in bars]); l = np.array([b["l"] for b in bars])
    ret = np.diff(np.log(c)) * 100
    X = np.column_stack([ret, np.log(np.log(h[1:] / l[1:]) * 100)])
    rng = np.random.default_rng(7)
    mu, var, A, pi, _ = max((RG.fit(X, rng) for _ in range(5)), key=lambda r: r[4])
    o = np.argsort(mu[:, 1]); mu, var = mu[o], var[o]; A = A[np.ix_(o, o)]; pi = pi[o]
    lb = RG.logpdf(X, mu, var)
    alpha, _ = RG.forward(np.exp(lb - lb.max(1, keepdims=True)), pi, A)
    out = {}
    for t in range(1, len(X)):
        out[bars[t + 1]["t"][:10]] = RG.NAMES[int((alpha[t - 1] @ A).argmax())]
    return out


def main():
    load_env()
    with open(HERE / "journal.csv", encoding="utf-8-sig", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if f(r.get("Fill entrada"))]
    reg = regimenes()
    cache, orden_dia = {}, defaultdict(int)
    out = []
    for r in rows:
        fecha, sym = r["Fecha"], r["Ticker"]
        fill, stop, R = f(r["Fill entrada"]), f(r["Stop"]), f(r["Resultado R"])
        hh, mm, ss = map(int, r["Hora orden"].split()[0].split(":"))
        t = datetime.fromisoformat(fecha).replace(hour=hh, minute=mm, second=ss, tzinfo=CT)
        he = r["Hora salida"].split()[0] if r.get("Hora salida") else "14:45:00"
        eh, em, es = map(int, he.split(":"))
        tx = datetime.fromisoformat(fecha).replace(hour=eh, minute=em, second=es, tzinfo=CT)
        orden_dia[fecha] += 1
        for s in (sym, "QQQ"):
            if (s, fecha) not in cache:
                cache[(s, fecha)] = (bars_1m(s, fecha), prev_close(s, fecha))
        sb, spc = cache[(sym, fecha)]
        qb, qpc = cache[("QQQ", fecha)]
        si, qi = idx_at(sb, t), idx_at(qb, t)
        svw, qvw = vwap_series(sb), vwap_series(qb)
        riesgo = fill - stop
        mfe = max((b["h"] for b in sb if t <= b["dt"] + timedelta(minutes=1) and b["dt"] <= tx), default=fill)
        vol_rel = (sb[si]["v"] / np.mean([b["v"] for b in sb[max(0, si - 10):si]])) if si > 1 else None
        out.append({
            "Fecha": fecha, "Ticker": sym, "Setup": r["Setup"], "R": R,
            "$": round((f(r["Precio salida"]) - fill) * f(r["Acciones"]), 2),
            "Gano": "Si" if R > 0 else ("No" if R < 0 else "BE"),
            "Motivo salida": r["Motivo salida"], "Salida segun plan": r.get("Salida seg�n plan") or r.get("Salida según plan"),
            "Puntaje": r.get("Puntaje", ""), "Extendido": r.get("Extendido", ""),
            "Regimen": reg.get(fecha, "?"), "Trade del dia": orden_dia[fecha],
            "Min desde apertura": int((t - t.replace(hour=8, minute=30, second=0)).total_seconds() // 60),
            "QQQ gap %": round((qb[0]["o"] / qpc - 1) * 100, 2),
            "QQQ apertura->entrada %": round((qb[qi]["c"] / qb[0]["o"] - 1) * 100, 2),
            "QQQ vs VWAP": "arriba" if qb[qi]["c"] > qvw[qi] else "debajo",
            "QQQ VWAP pend 15m %": round((qvw[qi] / qvw[max(0, qi - 15)] - 1) * 100, 3),
            "QQQ dia %": round((qb[-1]["c"] / qb[0]["o"] - 1) * 100, 2),
            "Gap %": round((sb[0]["o"] / spc - 1) * 100, 2),
            "Accion dia al entrar %": round((fill / spc - 1) * 100, 2),
            "Dist VWAP %": round((fill / svw[si] - 1) * 100, 2),
            "VWAP pend 15m %": round((svw[si] / svw[max(0, si - 15)] - 1) * 100, 3),
            "Riesgo %": round(riesgo / fill * 100, 2),
            "Vol vela entrada x": round(vol_rel, 2) if vol_rel else "",
            "MFE R": round((mfe - fill) / riesgo, 2),
        })
    keys = list(out[0].keys())
    with open(HERE / "reportes" / "analisis_jarvis.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader(); w.writerows(out)

    def grupo(nombre, fn):
        g = defaultdict(list)
        for o in out:
            g[fn(o)].append(o)
        print(f"\n== {nombre} ==")
        for k in sorted(g, key=str):
            v = g[k]
            Rs = [o["R"] for o in v]
            print(f"  {str(k):<22} n={len(v):>2}  gan {sum(1 for x in Rs if x > 0):>2}/{len(v):<2} "
                  f"({sum(1 for x in Rs if x > 0) / len(v) * 100:3.0f}%)  R tot {sum(Rs):+6.2f}  R prom {np.mean(Rs):+.2f}  "
                  f"$ {sum(o['$'] for o in v):+8,.0f}")

    def cut(x, bordes, etiquetas):
        for b, e in zip(bordes, etiquetas):
            if x < b:
                return e
        return etiquetas[-1]

    grupo("Setup", lambda o: o["Setup"])
    grupo("Regimen HMM", lambda o: o["Regimen"])
    grupo("QQQ vs VWAP al entrar", lambda o: o["QQQ vs VWAP"])
    grupo("QQQ VWAP pendiente 15m", lambda o: cut(o["QQQ VWAP pend 15m %"], [-0.03, 0.03], ["bajando", "plano", "subiendo"]))
    grupo("QQQ gap", lambda o: cut(o["QQQ gap %"], [-0.3, 0.3], ["gap abajo", "sin gap", "gap arriba"]))
    grupo("QQQ dia (apertura->cierre)", lambda o: cut(o["QQQ dia %"], [-0.3, 0.3], ["cae", "plano", "sube"]))
    grupo("Hora", lambda o: cut(o["Min desde apertura"], [30, 60, 90], ["08:30-09:00", "09:00-09:30", "09:30-10:00", "10:00+"]))
    grupo("Trade del dia", lambda o: min(o["Trade del dia"], 3))
    grupo("Gap de la accion", lambda o: cut(o["Gap %"], [1, 4], ["<1%", "1-4%", ">=4%"]))
    grupo("Accion % al entrar", lambda o: cut(o["Accion dia al entrar %"], [2, 5], ["<2%", "2-5%", ">=5%"]))
    grupo("VWAP accion pendiente 15m", lambda o: cut(o["VWAP pend 15m %"], [0.05, 0.2], ["plano/bajando", "sube poco", "sube fuerte"]))
    grupo("Dist VWAP al entrar", lambda o: cut(o["Dist VWAP %"], [0.3, 1], ["<0.3%", "0.3-1%", ">=1%"]))
    grupo("Riesgo % del precio", lambda o: cut(o["Riesgo %"], [0.8, 1.5], ["<0.8%", "0.8-1.5%", ">=1.5%"]))
    grupo("Vol vela entrada", lambda o: "?" if o["Vol vela entrada x"] == "" else cut(o["Vol vela entrada x"], [1, 2], ["<1x", "1-2x", ">=2x"]))
    grupo("Salida segun plan", lambda o: o["Salida segun plan"])
    grupo("Puntaje", lambda o: "sin puntaje" if not o["Puntaje"] else cut(f(o["Puntaje"]), [55, 65], ["<55", "55-64", "65+"]))
    grupo("Mes", lambda o: "22/10-13/11" if o["Fecha"] <= "2026-11-13" else "16/11-25/11")
    perd = [o for o in out if o["R"] < 0]
    print(f"\nPerdedores que llegaron a +0.5R antes de perder: {sum(1 for o in perd if o['MFE R'] >= 0.5)}/{len(perd)}; "
          f"a +1R: {sum(1 for o in perd if o['MFE R'] >= 1)}/{len(perd)}")
    print("Perdedores que nunca pasaron +0.2R:", sum(1 for o in perd if o["MFE R"] < 0.2), "/", len(perd))
    gan = [o for o in out if o["R"] > 0]
    print(f"Ganadores: R real prom {np.mean([o['R'] for o in gan]):.2f} vs MFE prom {np.mean([o['MFE R'] for o in gan]):.2f}")


if __name__ == "__main__":
    main()
