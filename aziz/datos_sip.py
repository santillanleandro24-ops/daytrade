"""Datos para el backtest "Stocks in Play" ORB (Zarattini, Barbon & Aziz 2024). SOLO LECTURA, cachea en data/aziz.
1) universo: assets us_equity (status all, incluye deslistadas), mismas exclusiones que pilares/shadow.py
2) diarias split-ajustadas 2024-11 -> 2026-11 de todo el universo
3) elegibles por dia: apertura > $5, volumen promedio 14d >= 1M, ATR14 > $0.50 (con datos hasta el dia anterior)
4) vela 5m de apertura (9:30-9:35 ET) de los elegibles de cada dia y de los 20 dias habiles siguientes
5) despues, bt_sip.py elige el top 20 por RVOL y pide 1m de esos (velas_1m()).
"""
import pickle
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

D = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(D))
import alpaca_common as A  # noqa: E402

C = D / "data" / "aziz"
C.mkdir(parents=True, exist_ok=True)
ET = ZoneInfo("America/New_York")
EXCH = {"NASDAQ", "NYSE", "AMEX", "ARCA", "BATS"}
BAD = re.compile(r"\b(warrants?|rights?|units?|etfs?|etns?|fund|trust|notes|preferred|debentures?|proshares|"
                 r"direxion|ishares|spdr|invesco|vanguard|leveraged|2x|3x|bull|bear|ultra)\b", re.I)
A.load_env()
H = A.headers()
BASE = A.os.environ[A.BASE_URL_VAR].rstrip("/") if hasattr(A, "os") else None


def get(url, params):
    for k in range(8):
        r = requests.get(url, params=params, headers=H, timeout=60)
        if r.status_code == 429:
            time.sleep(3 + 3 * k)
            continue
        r.raise_for_status()
        return r.json()
    raise SystemExit("429 persistente")


def universo():
    f = C / "universo.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    import os
    base = os.environ[A.BASE_URL_VAR].rstrip("/")
    a = get(base + "/v2/assets", {"asset_class": "us_equity", "status": "all"})
    s = sorted({x["symbol"] for x in a if x["exchange"] in EXCH and re.fullmatch(r"[A-Z]{1,5}", x["symbol"])
                and not BAD.search(x.get("name") or "")})
    f.write_bytes(pickle.dumps(s))
    print("universo", len(s), flush=True)
    return s


def diarias(syms):
    f = C / "diarias.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    out = {}
    for i in range(0, len(syms), 200):
        b = syms[i:i + 200]
        tok = None
        while True:
            p = {"symbols": ",".join(b), "timeframe": "1Day", "start": "2024-11-01", "end": "2026-12-01",
                 "feed": "sip", "adjustment": "split", "limit": 10000}
            if tok:
                p["page_token"] = tok
            j = get(f"{A.DATA_URL}/v2/stocks/bars", p)
            for s, xs in (j.get("bars") or {}).items():
                out.setdefault(s, []).extend((x["t"][:10], x["o"], x["h"], x["l"], x["c"], x["v"]) for x in xs)
            tok = j.get("next_page_token")
            if not tok:
                break
        if i % 2000 == 0:
            print("diarias", i, len(out), flush=True)
    f.write_bytes(pickle.dumps(out))
    return out


def elegibles(dia):
    """{fecha: set(sym)} con datos hasta el dia anterior: vol prom 14d >= 1M, ATR14 > 0.5, cierre previo > 5;
    y {(sym, fecha): ATR14}"""
    el, atr = {}, {}
    for s, xs in dia.items():
        for k in range(15, len(xs)):
            w = xs[k - 14:k]
            av = sum(x[5] for x in w) / 14
            if av < 1e6 or w[-1][4] <= 5:
                continue
            trs = [max(w[j][2] - w[j][3], abs(w[j][2] - w[j - 1][4]), abs(w[j][3] - w[j - 1][4]))
                   for j in range(1, 14)] + [max(xs[k - 14][2] - xs[k - 14][3], 0)]
            a = sum(trs) / 14
            if a <= 0.5:
                continue
            el.setdefault(xs[k][0], set()).add(s)
            atr[(s, xs[k][0])] = a
    return el, atr


def aperturas(dias, el):
    """{fecha: {sym: (o,h,l,c,v)}} vela 5m 9:30 ET"""
    f = C / "aperturas.pkl"
    out = pickle.loads(f.read_bytes()) if f.exists() else {}
    for k, d in enumerate(dias):
        if d in out:
            continue
        want = set()
        for dd in dias[k:k + 21]:
            want |= el.get(dd, set())
        want = sorted(want)
        t0 = datetime.fromisoformat(d + "T09:30").replace(tzinfo=ET)
        res = {}
        for i in range(0, len(want), 400):
            p = {"symbols": ",".join(want[i:i + 400]), "timeframe": "5Min", "feed": "sip", "adjustment": "split",
                 "start": t0.isoformat(), "end": (t0 + timedelta(minutes=4)).isoformat(), "limit": 10000}
            j = get(f"{A.DATA_URL}/v2/stocks/bars", p)
            for s, xs in (j.get("bars") or {}).items():
                x = xs[0]
                res[s] = (x["o"], x["h"], x["l"], x["c"], x["v"])
        out[d] = res
        if k % 20 == 0:
            print("aperturas", d, len(want), len(res), flush=True)
            f.write_bytes(pickle.dumps(out))
    f.write_bytes(pickle.dumps(out))
    return out


def velas_1m(d, syms):
    """{sym: [(min_ET, o,h,l,c)]} 9:30-16:00 del dia d, cacheado por dia"""
    f = C / "m1" / f"{d}.pkl"
    have = pickle.loads(f.read_bytes()) if f.exists() else {}
    falta = [s for s in syms if s not in have]
    if falta:
        t0 = datetime.fromisoformat(d + "T09:30").replace(tzinfo=ET)
        tok = None
        while True:
            p = {"symbols": ",".join(falta), "timeframe": "1Min", "feed": "sip", "adjustment": "split",
                 "start": t0.isoformat(), "end": (t0 + timedelta(minutes=389)).isoformat(), "limit": 10000}
            if tok:
                p["page_token"] = tok
            j = get(f"{A.DATA_URL}/v2/stocks/bars", p)
            for s, xs in (j.get("bars") or {}).items():
                for x in xs:
                    t = datetime.fromisoformat(x["t"].replace("Z", "+00:00")).astimezone(ET)
                    have.setdefault(s, []).append((t.hour * 60 + t.minute, x["o"], x["h"], x["l"], x["c"]))
            tok = j.get("next_page_token")
            if not tok:
                break
        for s in falta:
            have.setdefault(s, [])
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(pickle.dumps(have))
    return have


if __name__ == "__main__":
    u = universo()
    dia = diarias(u)
    print("diarias", len(dia), "simbolos", flush=True)
    el, _ = elegibles(dia)
    dias = sorted(d for d in el if "2024-12-01" <= d <= "2026-11-30")
    print("dias", len(dias), "elegibles promedio", sum(len(el[d]) for d in dias) // len(dias), flush=True)
    aperturas(dias, el)
    print("listo", flush=True)
