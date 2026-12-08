"""Vigia de HOD para trades MANUALES de Lean (solo lectura de datos, nunca manda ordenes).

Avisa cuando una accion fuerte esta por romper o rompe el maximo del dia (HOD) con tendencia alcista:
  - precio >= $5, sube >= 3% vs el cierre anterior, volumen IEX >= 30k, no ETF/apalancado
  - arriba de VWAP y VWAP subiendo (VWAP ahora > VWAP hace 15 min)
  - base: el HOD previo tiene >= 5 min (no es una vela explosiva de segundos)
  - precio a <= 0.3% debajo del HOD ("CERCA HOD") o arriba ("ROMPE HOD", hasta +0.5%, mas es perseguir)
  - minimos crecientes: el minimo de los ultimos 10 min > minimo de los 10 anteriores

Uso en vivo:   python -u vigia_hod.py [--excluir A,B] [--hasta 1645]   (hasta = HHMM UTC)
               Sale con el primer aviso (para que Claude lo reporte y lo relance excluyendo ese ticker).
Repeticion:    python vigia_hod.py --replay 2026-11-25 --tickers HPQ,ANF --desde 08:35 --hasta-ct 10:00
"""
import argparse
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import alpaca_common as A  # noqa: E402

CT = ZoneInfo("America/Chicago")
D = "https://data.alpaca.markets"
BAD = ("ETF", "2X", "3X", "INVERSE", "BULL", "BEAR", "LEVERAGED", "SHARES", "TRUST", "DAILY", "FUND",
       "WARRANT", "RIGHT", "UNIT")
MIN_CH, MIN_PX, MIN_VOL, BASE_MIN, CERCA, PERSEGUIR = 3.0, 5.0, 30000, 5, 0.3, 0.5


def hdr():
    return {"APCA-API-KEY-ID": os.environ["APCA_API_KEY_ID"], "APCA-API-SECRET-KEY": os.environ["APCA_API_SECRET_KEY"]}


def barras_1m(syms, desde_utc, hasta_utc=None):
    """{sym: [barras 1m IEX]} desde la apertura."""
    out, token = {}, None
    while True:
        p = {"symbols": ",".join(syms), "timeframe": "1Min", "start": desde_utc.isoformat(), "feed": "iex",
             "limit": 10000}
        if hasta_utc:
            p["end"] = hasta_utc.isoformat()
        if token:
            p["page_token"] = token
        j = requests.get(D + "/v2/stocks/bars", params=p, headers=hdr(), timeout=20).json()
        for s, b in (j.get("bars") or {}).items():
            out.setdefault(s, []).extend(b)
        token = j.get("next_page_token")
        if not token:
            return out


def cierre_anterior(syms, fecha):
    """{sym: cierre del dia habil anterior a fecha}."""
    p = {"symbols": ",".join(syms), "timeframe": "1Day", "start": (fecha - timedelta(days=10)).isoformat(),
         "end": (fecha - timedelta(days=1)).isoformat(), "feed": "iex", "adjustment": "raw"}
    j = requests.get(D + "/v2/stocks/bars", params=p, headers=hdr(), timeout=20).json()
    return {s: b[-1]["c"] for s, b in (j.get("bars") or {}).items() if b}


def evaluar(bars, prev_c, precio=None):
    """Devuelve (tipo, detalle) si cumple, o None. bars = velas 1m de hoy hasta ahora."""
    if len(bars) < 20 or not prev_c:
        return None
    px = precio if precio is not None else bars[-1]["c"]
    vol = sum(b["v"] for b in bars)
    if px < MIN_PX or vol < MIN_VOL:
        return None
    ch = (px / prev_c - 1) * 100
    if ch < MIN_CH:
        return None
    pv = cum = 0.0
    vw = []
    for b in bars:
        pv += b["vw"] * b["v"] if b.get("vw") else b["c"] * b["v"]
        cum += b["v"]
        vw.append(pv / cum if cum else b["c"])
    if px <= vw[-1] or vw[-1] <= vw[-16]:
        return None
    # HOD previo = maximo de todo menos los ultimos 2 min; base = minutos desde que se marco
    previas = bars[:-2]
    hod = max(b["h"] for b in previas)
    i_hod = max(i for i, b in enumerate(previas) if b["h"] == hod)
    base = len(bars) - 1 - i_hod
    if base < BASE_MIN:
        return None
    lows = [b["l"] for b in bars]
    if min(lows[-10:]) <= min(lows[-20:-10]):
        return None
    dist = (px / hod - 1) * 100
    if dist > PERSEGUIR or dist < -CERCA:
        return None
    tipo = "ROMPE HOD" if dist >= 0 else "CERCA HOD"
    v10, v10a = sum(b["v"] for b in bars[-10:]), sum(b["v"] for b in bars[-20:-10])
    return tipo, (f"{px:.2f} {ch:+.1f}% | HOD {hod:.2f} ({dist:+.2f}%, base {base} min) | VWAP {vw[-1]:.2f} "
                  f"subiendo | vol 10m {'subiendo' if v10 > v10a else 'bajando'} | vol IEX {vol:,}")


def candidatos(excl):
    mv = requests.get(D + "/v1beta1/screener/stocks/movers", params={"top": 50}, headers=hdr(), timeout=10).json()
    ac = requests.get(D + "/v1beta1/screener/stocks/most-actives", params={"by": "volume", "top": 100},
                      headers=hdr(), timeout=10).json()
    syms = {x["symbol"] for x in mv.get("gainers", [])} | {x["symbol"] for x in ac.get("most_actives", [])}
    return sorted(s for s in syms if s not in excl and s.isalpha())


_NAMES = {}


def nombre(s):
    if s not in _NAMES:
        try:
            _NAMES[s] = requests.get("https://paper-api.alpaca.markets/v2/assets/" + s, headers=hdr(),
                                     timeout=10).json().get("name", "")
        except requests.RequestException:
            _NAMES[s] = ""
    return _NAMES[s]


def apertura_utc(fecha):
    return datetime(fecha.year, fecha.month, fecha.day, 8, 30, tzinfo=CT).astimezone(timezone.utc)


def vivo(excl, hasta):
    hoy = datetime.now(CT).date()
    prev = {}
    print(f"{datetime.now(CT):%H:%M:%S} CT vigia HOD en marcha (hasta {hasta} UTC, excluidos: {','.join(excl) or '-'})",
          flush=True)
    while datetime.now(timezone.utc).strftime("%H%M") < hasta:
        try:
            syms = candidatos(excl)
            falta = [s for s in syms if s not in prev]
            if falta:
                prev.update(cierre_anterior(falta, hoy))
            snap = requests.get(D + "/v2/stocks/snapshots", params={"symbols": ",".join(syms), "feed": "iex"},
                                headers=hdr(), timeout=15).json()
            pre = [s for s in syms if prev.get(s) and (snap.get(s) or {}).get("latestTrade")
                   and snap[s]["latestTrade"]["p"] >= MIN_PX
                   and (snap[s]["latestTrade"]["p"] / prev[s] - 1) * 100 >= MIN_CH]
            hits = []
            if pre:
                bars = barras_1m(pre, apertura_utc(hoy))
                for s in pre:
                    r = evaluar(bars.get(s, []), prev[s], snap[s]["latestTrade"]["p"])
                    if r and not any(k in nombre(s).upper() for k in BAD):
                        hits.append(f"{r[0]}: {s} {r[1]} | {nombre(s)[:35]}")
            if hits:
                print(f"{datetime.now(CT):%H:%M:%S} CT AVISO", flush=True)
                print("\n".join(hits), flush=True)
                return 0
        except Exception as e:  # noqa: BLE001
            print("error", e, flush=True)
        time.sleep(30)
    print("fin del horario, sin avisos", flush=True)
    return 1


def replay(fecha, tickers, desde, hasta):
    f = datetime.fromisoformat(fecha).date()
    prev = cierre_anterior(tickers, f)
    a = apertura_utc(f)
    hh, mm = map(int, hasta.split(":"))
    fin = datetime(f.year, f.month, f.day, hh, mm, tzinfo=CT).astimezone(timezone.utc)
    bars = barras_1m(tickers, a, fin)
    dh, dm = map(int, desde.split(":"))
    ini = datetime(f.year, f.month, f.day, dh, dm, tzinfo=CT).astimezone(timezone.utc)
    for s in tickers:
        b, avisado = bars.get(s, []), None
        for i in range(1, len(b) + 1):
            t = datetime.fromisoformat(b[i - 1]["t"].replace("Z", "+00:00"))
            if t < ini:
                continue
            r = evaluar(b[:i], prev.get(s))
            if r and r[0] != avisado:
                print(f"{s} {t.astimezone(CT):%H:%M} CT {r[0]}: {r[1]}")
                avisado = r[0]
            elif not r:
                avisado = None
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--excluir", default="")
    ap.add_argument("--hasta", default="1645", help="HHMM UTC en que deja de vigilar")
    ap.add_argument("--replay")
    ap.add_argument("--tickers", default="")
    ap.add_argument("--desde", default="08:35")
    ap.add_argument("--hasta-ct", default="11:30")
    a = ap.parse_args()
    A.load_env()
    if a.replay:
        sys.exit(replay(a.replay, [t.strip().upper() for t in a.tickers.split(",") if t.strip()], a.desde,
                        a.hasta_ct))
    sys.exit(vivo({t.strip().upper() for t in a.excluir.split(",") if t.strip()}, a.hasta))
