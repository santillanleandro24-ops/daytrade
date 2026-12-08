"""Puntaje P4 de Jarvis (Lean 08/12/2026, opcion C de la revision de 60 trades). Solo lectura.

Cuatro factores medidos en la vela 1m de la entrada (mismas definiciones que analisis_patrones.py):
  volumen de la ultima vela cerrada vs promedio de las 10 anteriores  >= 1x  +10 | < 1x  -10
  minutos de base desde el HOD de la sesion regular                   >= 15  +10 | < 15  -10
  hora (minutos desde las 08:30 CT)                       >= 09:30 +10 | 08:55-09:30 0 | < 08:55 -10
  QQQ debajo de su VWAP                                                        +5 | arriba 0
P4 = 50 + factores (15 a 85). Pesos fijados de antemano (iguales), no optimizados.
En los 60 trades (dentro de la muestra): P4 >= 70 24 trades +7.99R +$1,612 (67% gan); < 70 36 trades -4.12R.
Desde el 12/11: >= 70 -1.88R (13 tr) vs < 70 -7.01R (16 tr). Hay que validarlo con trades nuevos.

Regla (order.py): en PAPER solo se envian senales con P4 >= 70; las de menos van a descartados.csv como
"Sombra P4" con el plan, para medirlas despues.
Datos: velas SIP hasta hace 16 min + velas IEX de los ultimos minutos (plan gratis); para dias pasados solo SIP.
Uso: python puntaje4.py TICKER [--fecha AAAA-MM-DD --hora HH:MM]   |   python puntaje4.py --progreso (opcion D)
"""
import argparse
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from alpaca_common import DATA_URL, headers, load_env

CT = ZoneInfo("America/Chicago")
MIN_P4 = 70


def _bars(sym, start, end, feed):
    out, tok = [], None
    while True:
        p = {"timeframe": "1Min", "start": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "end": end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "feed": feed, "limit": 10000,
             "adjustment": "raw"}
        if tok:
            p["page_token"] = tok
        r = requests.get(f"{DATA_URL}/v2/stocks/{sym}/bars", headers=headers(), params=p, timeout=15)
        r.raise_for_status()
        j = r.json()
        out += j.get("bars") or []
        tok = j.get("next_page_token")
        if not tok:
            break
    for b in out:
        b["dt"] = datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(CT)
    return out


def velas(sym, t):
    """Velas 1m de la sesion regular cerradas antes de t (SIP hasta t-16 min, IEX despues)."""
    op = t.replace(hour=8, minute=30, second=0, microsecond=0)
    corte = min(t, datetime.now(CT) - timedelta(minutes=16)).replace(second=0, microsecond=0)
    sip = _bars(sym, op, corte, "sip") if corte > op else []
    iex = _bars(sym, max(op, corte), t, "iex") if t > corte else []
    b = [x for x in sip if x["dt"] < corte] + [x for x in iex if x["dt"] >= corte]
    return [x for x in b if op <= x["dt"] and x["dt"] + timedelta(minutes=1) <= t]


def calcular(sym, t=None):
    """{'p4': int, 'detalle': str, ...} o levanta excepcion si no hay datos."""
    t = (t or datetime.now(CT)).astimezone(CT)
    rth = velas(sym, t)
    if len(rth) < 4:
        raise ValueError(f"{sym}: pocas velas de la sesion ({len(rth)})")
    k_hod = max(range(len(rth)), key=lambda i: rth[i]["h"])
    base = len(rth) - 1 - k_hod
    prev = [b["v"] for b in rth[-11:-1]]
    volx = rth[-1]["v"] / (sum(prev) / len(prev)) if prev and sum(prev) else 0.0
    mins = int((t - t.replace(hour=8, minute=30, second=0, microsecond=0)).total_seconds() // 60)
    q = velas("QQQ", t)
    pv = v = 0.0
    for b in q:
        pv += (b.get("vw") or b["c"]) * b["v"]
        v += b["v"]
    qqq = "debajo" if q and v and q[-1]["c"] <= pv / v else "arriba"
    f_vol = 10 if volx >= 1 else -10
    f_base = 10 if base >= 15 else -10
    f_hora = 10 if mins >= 60 else (0 if mins >= 25 else -10)
    f_qqq = 5 if qqq == "debajo" else 0
    p4 = 50 + f_vol + f_base + f_hora + f_qqq
    det = (f"P4 {p4} (vol vela {volx:.1f}x {f_vol:+d}, base {base} min {f_base:+d}, "
           f"hora {t:%H:%M} {f_hora:+d}, QQQ {qqq} del VWAP {f_qqq:+d})")
    return {"p4": p4, "detalle": det, "volx": round(volx, 2), "base": base, "min": mins, "qqq": qqq}


def progreso(desde="2026-12-09"):
    """Opcion D: trades paper con P4 >= 70 desde el 09/12 (meta: 20 trades con resultado positivo)."""
    import re
    from journal import read_rows
    xs = []
    for r in read_rows():
        m = re.search(r"P4 (\d+)", r.get("Motivo selección") or "")
        if r["Fecha"] >= desde and m and int(m.group(1)) >= MIN_P4 and r.get("Resultado R"):
            R = float(r["Resultado R"])
            usd = (float(r["Precio salida"]) - float(r["Fill entrada"])) * float(r["Acciones"])
            xs.append((r["Fecha"], r["Ticker"], R, usd))
    R, usd = sum(x[2] for x in xs), sum(x[3] for x in xs)
    print(f"Opcion D: {len(xs)} de 20 trades paper con P4 >= {MIN_P4} desde {desde}: {R:+.2f}R ${usd:+,.0f}"
          + (" -> META CUMPLIDA (decide Lean)" if len(xs) >= 20 and R > 0 else ""))
    for x in xs:
        print(f"  {x[0]} {x[1]:5} {x[2]:+.2f}R ${x[3]:+,.0f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker", nargs="?")
    ap.add_argument("--fecha")
    ap.add_argument("--hora", help="HH:MM CT (hora de la senal); sin esto, ahora")
    ap.add_argument("--progreso", action="store_true", help="avance de la opcion D (20 trades con P4 >= 70)")
    a = ap.parse_args()
    if a.progreso or not a.ticker:
        progreso()
        return
    load_env()
    t = None
    if a.fecha or a.hora:
        d = a.fecha or datetime.now(CT).date().isoformat()
        t = datetime.fromisoformat(f"{d}T{a.hora or '15:00'}").replace(tzinfo=CT)
    r = calcular(a.ticker.upper(), t)
    print(f"{a.ticker.upper()}: {r['detalle']} -> {'ENVIA en paper' if r['p4'] >= MIN_P4 else 'Sombra P4 (no se envia)'}")


if __name__ == "__main__":
    main()
