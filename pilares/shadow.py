"""Scanner EN SOMBRA estilo Ross Cameron ("5 pilares" + primer pullback). SOLO LECTURA: no manda ordenes.
Creado 30/11/2026 a pedido de Lean (video "DAY 1 of My New Small Account Challenge", Warrior Trading).

Pilares (todos medidos con velas 1m SIP cerradas, sin mirar el futuro):
  1. Sube >= 10% sobre el cierre anterior.
  2. Volumen relativo >= 5x (volumen acumulado del dia vs promedio 50 dias, ajustado por la hora; ver rvol_frac).
  3. Noticia: NO se exige (Ross entro sin noticia en los 3 trades del video). Se anota Si/No con el titular.
  4. Precio entre $2 y $20.
  5. Float < 20M: Yahoo bloquea scripts, asi que se usa como proxy ACCIONES EN CIRCULACION < 40M (SEC EDGAR,
     ultimo dato presentado antes de ese dia). Las chinas/IPO chicas tienen float << circulacion (HCAI: 30M vs
     ~400k), por eso 40M y no 20M. Sin dato (ticker viejo/sin XBRL) = "?" y se deja pasar.

Entrada "primer pullback" (micro pullback en 1m), ventana 07:00-11:00 ET (06:00-10:00 CT, incluye premarket):
  - Una vela hace maximo de 15 velas (el "empuje"); despues 1 a 5 velas sin nuevo maximo (pullback),
    al menos una roja, retroceso <= 50% del empuje.
  - La ultima vela del pullback cierra arriba del VWAP y con MACD(12,26) > 0.
  - Compra cuando una vela supera el maximo de la ultima vela del pullback (+0.01), +$0.02 de deslizamiento
    (Ross compra al ask +10c). Si la vela abre > 3% arriba del gatillo, no persigue.
  - Stop = minimo del pullback - 0.01. Riesgo por accion <= 10% del precio.
Salida principal: target 2R o stop; si nada en 30 min, vende al cierre de esa vela. Stop y target en la misma
  vela = stop. En la vela de entrada solo cuenta el cierre (no se sabe si el minimo fue antes de entrar).
  Alternativas anotadas: target 1R ("Alt 1R") y maximo a favor en R ("MFE R").
Hasta 3 trades por accion por dia; una sola posicion a la vez en toda la cuenta (como Ross); 3 perdidas
  seguidas = fin del dia.
Tamano (solo para medir en $): capital $25,000, riesgo 2% ($500), nocional <= capital y <= 10% del volumen
  de las ultimas 5 velas (liquidez).

Uso:
  python -u pilares/shadow.py                         # ultimo dia habil (correr despues de 15:20 CT)
  python -u pilares/shadow.py --desde 2025-01-02      # backtest (cachea velas en data/pilares)
Escribe pilares/journal_sombra.csv (reemplaza las filas del rango corrido) e imprime el resumen por anio.
"""
import argparse
import csv
import math
import pickle
import re
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent))
from alpaca_common import DATA_URL, headers, load_env  # noqa: E402

CACHE = HERE.parent / "data" / "pilares"
M1 = CACHE / "m1"
JOURNAL = HERE / "journal_sombra.csv"
ET = ZoneInfo("America/New_York")

MIN_UP, MIN_RVOL, PX_MIN, PX_MAX, MAX_FLOAT = 0.10, 5.0, 2.0, 20.0, 20e6
WIN_START, WIN_END, FETCH_END = "07:00", "11:00", "12:00"
SWING, MAX_PB, MAX_DEPTH, NO_CHASE, MAX_RISK_PCT = 15, 5, 0.50, 0.03, 0.10
SLIP, RR, TIME_STOP, MAX_PER_SYM = 0.02, 2.0, 30, 3
CAP, RISK, LIQ = 25_000.0, 0.02, 0.10
EXCH = {"NASDAQ", "NYSE", "AMEX", "ARCA", "BATS"}
BAD_NAME = re.compile(r"\b(warrants?|rights?|units?|etfs?|fund|notes|preferred|debentures?|proshares|direxion|"
                      r"ishares|[23]x)\b", re.I)
MAX_SHARES = 40e6  # proxy del float: acciones en circulacion SEC (ver sec_shares)
SEC_UA = {"User-Agent": "OpenClaw research script contact@openclaw.invalid"}
COLS = ["Fecha", "Ticker", "Hora ET", "Hora CT", "Sube %", "RVOL", "Velas pullback", "Entrada", "Stop", "Target",
        "Riesgo/acc", "Acciones", "Salida", "Hora salida ET", "Motivo salida", "R", "$", "Alt 1R", "Alt 1R $",
        "MFE R", "Acciones circ", "Noticia", "Titular", "Trade del dia", "Nota"]

S = requests.Session()
END_OK = ""
H = {}


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def get(url, params):
    for k in range(8):
        try:
            r = S.get(url, headers=H, params=params, timeout=60)
            if r.status_code == 429:
                time.sleep(5 * (k + 1))
                continue
            if 400 <= r.status_code < 500:
                sys.exit(f"ERROR {r.status_code} {r.text[:200]}")
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            if k == 7:
                raise
            log("reintento", type(e).__name__)
            time.sleep(3 * (k + 1))


def bars(syms, tf, start, end):
    out, tok = defaultdict(list), None
    while True:
        p = {"symbols": ",".join(syms), "timeframe": tf, "start": start, "end": end, "feed": "sip",
             "adjustment": "raw", "limit": 10000}
        if tok:
            p["page_token"] = tok
        j = get(DATA_URL + "/v2/stocks/bars", p)
        for s, b in (j.get("bars") or {}).items():
            out[s].extend(b)
        tok = j.get("next_page_token")
        if not tok:
            return out


def universe(base):
    a = get(base + "/v2/assets", {"asset_class": "us_equity", "status": "all"})
    syms = {x["symbol"] for x in a if x["exchange"] in EXCH and re.fullmatch(r"[A-Z]{1,5}", x["symbol"])
            and not BAD_NAME.search(x.get("name") or "")}
    return sorted(syms)


def splits(start, end):
    """{sym: set(ex_date)} de splits (normales e inversos): ese dia el % contra el cierre anterior es falso."""
    out = defaultdict(set)
    d = date.fromisoformat(start)
    while d <= date.fromisoformat(end):
        e = min(d + timedelta(days=60), date.fromisoformat(end))
        tok = None
        while True:
            p = {"types": "reverse_split,forward_split", "start": d.isoformat(), "end": e.isoformat(), "limit": 1000}
            if tok:
                p["page_token"] = tok
            j = get(DATA_URL + "/v1/corporate-actions", p)
            for lst in (j.get("corporate_actions") or {}).values():
                for x in lst:
                    out[x["symbol"]].add(x["ex_date"])
            tok = j.get("next_page_token")
            if not tok:
                break
        d = e + timedelta(days=1)
    return out


def candidatos(syms, desde, hasta, spl):
    """Prefiltro diario (superconjunto de lo que puede gatillar): maximo >= max($2, +10%), cierre anterior <= $18.5,
    volumen del dia >= 1.5x promedio 50d. Devuelve {fecha: {sym: (prevc, avg50)}}."""
    start = (date.fromisoformat(desde) - timedelta(days=90)).isoformat()
    out, n = defaultdict(dict), 0
    for i in range(0, len(syms), 200):
        b = bars(syms[i:i + 200], "1Day", start, min(hasta + "T23:59:00Z", END_OK))
        for s, x in b.items():
            for k in range(20, len(x)):
                d = x[k]["t"][:10]
                if d < desde or d > hasta or d in spl.get(s, ()):
                    continue
                pc = x[k - 1]["c"]
                avg = sum(y["v"] for y in x[max(0, k - 50):k]) / len(x[max(0, k - 50):k])
                if pc <= 18.5 and avg > 0 and x[k]["h"] >= max(PX_MIN, pc * (1 + MIN_UP)) and x[k]["v"] >= 1.5 * avg:
                    out[d][s] = (pc, avg)
                    n += 1
        log(f"diario {min(i + 200, len(syms))}/{len(syms)} simbolos, {n} candidatos")
    return out


def m1_day(d, syms):
    """Velas 1m 04:00-12:00 ET del dia d para syms (cache por dia)."""
    M1.mkdir(parents=True, exist_ok=True)
    f = M1 / f"{d}.pkl"
    have = pickle.loads(f.read_bytes()) if f.exists() else {}
    falta = [s for s in syms if s not in have]
    if falta:
        st = datetime.fromisoformat(f"{d}T04:00").replace(tzinfo=ET).astimezone(timezone.utc).isoformat()
        en = datetime.fromisoformat(f"{d}T{FETCH_END}").replace(tzinfo=ET).astimezone(timezone.utc).isoformat()
        for i in range(0, len(falta), 100):
            b = bars(falta[i:i + 100], "1Min", st, en)
            for s in falta[i:i + 100]:
                have[s] = [(x["t"], x["o"], x["h"], x["l"], x["c"], x["v"], x.get("vw") or x["c"]) for x in b.get(s, [])]
        f.write_bytes(pickle.dumps(have))
    return {s: have.get(s, []) for s in syms}


def rvol_frac(m):
    """Fraccion de un dia normal de volumen ya transcurrida a los m minutos desde las 04:00 ET:
    premarket = 5% del dia (lineal), regular lineal en 390 min."""
    if m < 330:
        return max(0.005, 0.05 * m / 330)
    return 0.05 + 0.95 * min(m - 330, 390) / 390


def sim(sym, d, b, pc, avg):
    """Trades de un simbolo en el dia (secuenciales, sin superponerse)."""
    if len(b) < SWING + 5:
        return []
    t = [datetime.fromisoformat(x[0].replace("Z", "+00:00")).astimezone(ET) for x in b]
    o, h, l, c, v = ([x[k] for x in b] for k in range(1, 6))
    n = len(b)
    vwap, rvol, macd = [0.0] * n, [0.0] * n, [0.0] * n
    pv = cv = 0.0
    e12 = e26 = c[0]
    for i in range(n):
        pv += b[i][6] * v[i]
        cv += v[i]
        vwap[i] = pv / cv if cv else c[i]
        mins = (t[i].hour - 4) * 60 + t[i].minute + 1
        rvol[i] = cv / (avg * rvol_frac(mins))
        e12 += (c[i] - e12) * 2 / 13
        e26 += (c[i] - e26) * 2 / 27
        macd[i] = e12 - e26
    out, i = [], SWING + 1
    while i < n and len(out) < MAX_PER_SYM:
        hm = t[i].strftime("%H:%M")
        if hm >= WIN_END:
            break
        j = i - 1
        if hm < WIN_START or not (c[j] >= pc * (1 + MIN_UP) and PX_MIN <= c[j] <= PX_MAX and rvol[j] >= MIN_RVOL
                                  and c[j] > vwap[j] and macd[j] > 0):
            i += 1
            continue
        k = 0
        while k < MAX_PB and j - k >= SWING and h[j - k] <= max(h[j - k - SWING:j - k]):
            k += 1
        p0 = j - k  # vela del empuje (nuevo maximo de 15)
        if k == 0 or k == MAX_PB or p0 < SWING or h[p0] <= max(h[p0 - SWING:p0]):
            i += 1
            continue
        top, low = h[p0], min(l[p0 + 1:j + 1])
        base = min(l[p0 - SWING:p0 + 1])
        if not any(c[q] < o[q] for q in range(p0 + 1, j + 1)) or top - low > MAX_DEPTH * (top - base):
            i += 1
            continue
        trig = round(h[j] + 0.01, 4)
        if h[i] < trig:
            i += 1
            continue
        if o[i] > trig * (1 + NO_CHASE):
            i += 1
            continue
        fill = max(trig, o[i]) + SLIP
        stop = round(low - 0.01, 4)
        r = fill - stop
        if r <= 0.01 or r > MAX_RISK_PCT * fill:
            i += 1
            continue
        tgt, tgt1 = fill + RR * r, fill + r
        liq = sum(v[max(0, j - 4):j + 1]) * LIQ
        sh = int(min(CAP * RISK / r, CAP / fill, liq))
        # salida
        ex = why = None
        alt1 = None
        mfe = (c[i] - fill) / r
        if c[i] <= stop:
            ex, why, m = c[i], "Stop", i
        elif c[i] >= tgt:
            ex, why, m = c[i], "Target 2R", i
        else:
            if c[i] >= tgt1:
                alt1 = c[i]
            m = i + 1
            while m < n:
                if l[m] <= stop:
                    ex, why = min(stop, o[m]) - SLIP, "Stop"
                    break
                mfe = max(mfe, (h[m] - fill) / r)
                if alt1 is None and h[m] >= tgt1:
                    alt1 = max(tgt1, o[m])
                if h[m] >= tgt:
                    ex, why = max(tgt, o[m]), "Target 2R"
                    break
                if (t[m] - t[i]).total_seconds() >= TIME_STOP * 60:
                    ex, why = c[m], "Tiempo 30 min"
                    break
                m += 1
            if ex is None:
                m = n - 1
                ex, why = c[m], "Fin datos"
        if alt1 is None:  # el trade alt 1R sale igual que el principal si nunca toco +1R
            alt1 = ex
        rr = (ex - fill) / r
        out.append({"Fecha": d, "Ticker": sym, "Hora ET": t[i].strftime("%H:%M"),
                    "Hora CT": (t[i] - timedelta(hours=1)).strftime("%H:%M"),
                    "Sube %": round((c[j] / pc - 1) * 100, 1), "RVOL": round(rvol[j], 1), "Velas pullback": k,
                    "Entrada": round(fill, 4), "Stop": stop, "Target": round(tgt, 4), "Riesgo/acc": round(r, 4),
                    "Acciones": sh, "Salida": round(ex, 4), "Hora salida ET": t[m].strftime("%H:%M"),
                    "Motivo salida": why, "R": round(rr, 2), "$": round(sh * (ex - fill), 2),
                    "Alt 1R": round((alt1 - fill) / r, 2), "Alt 1R $": round(sh * (alt1 - fill), 2),
                    "MFE R": round(max(mfe, rr), 2), "_t_in": t[i], "_t_out": t[m]})
        i = m + 1
    return out


def sec_shares(syms):
    """{sym: [(fecha_presentacion, acciones)]} de la SEC (dei:EntityCommonStockSharesOutstanding), cacheado en
    data/pilares/sec. Se usa el ultimo dato PRESENTADO antes del dia del trade (sin mirar el futuro)."""
    import json
    d = CACHE / "sec"
    d.mkdir(parents=True, exist_ok=True)
    tf = d / "company_tickers.json"
    if not tf.exists() or time.time() - tf.stat().st_mtime > 7 * 86400:
        tf.write_text(requests.get("https://www.sec.gov/files/company_tickers.json", headers=SEC_UA,
                                   timeout=60).text)
    cik = {v["ticker"]: v["cik_str"] for v in json.loads(tf.read_text()).values()}
    out = {}
    for n, s in enumerate(syms, 1):
        c = cik.get(s)
        if not c:
            out[s] = []
            continue
        f = d / f"{c}.json"
        if not f.exists() or time.time() - f.stat().st_mtime > 7 * 86400:
            time.sleep(0.15)
            r = requests.get(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{c:010d}/dei/"
                             "EntityCommonStockSharesOutstanding.json", headers=SEC_UA, timeout=60)
            f.write_text(r.text if r.status_code == 200 else "{}")
        try:
            u = json.loads(f.read_text()).get("units", {}).get("shares", [])
        except ValueError:
            u = []
        out[s] = sorted((x["filed"], x["val"]) for x in u if x.get("filed"))
        if n % 100 == 0:
            log(f"SEC {n}/{len(syms)}")
    return out


def shares_at(hist, d):
    v = [x for f, x in hist if f <= d]
    return v[-1] if v else None


def news(sym, prev_d, t_in):
    """Noticia desde las 16:00 ET del dia habil anterior hasta la entrada."""
    st = datetime.fromisoformat(prev_d).replace(hour=16, tzinfo=ET).astimezone(timezone.utc)
    j = get(DATA_URL + "/v1beta1/news", {"symbols": sym, "start": st.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                         "end": t_in.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                         "limit": 5})
    nw = j.get("news") or []
    return ("Si", nw[0]["headline"][:120]) if nw else ("No", "")


def resumen(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["Fecha"][:4]].append(r)
    print("\nAnio | trades | % gan | R prom | $ total | Alt 1R $ | dias con trade")
    for y in sorted(by):
        x = by[y]
        g = sum(float(r["R"]) > 0 for r in x)
        print(f"{y} | {len(x)} | {g / len(x) * 100:.0f}% | {sum(float(r['R']) for r in x) / len(x):+.2f} | "
              f"${sum(float(r['$']) for r in x):+,.0f} | ${sum(float(r['Alt 1R $']) for r in x):+,.0f} | "
              f"{len({r['Fecha'] for r in x})}")


def main():
    global H
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde")
    ap.add_argument("--hasta")
    a = ap.parse_args()
    base = load_env()
    H = headers()
    global END_OK
    end_ok = datetime.now(timezone.utc) - timedelta(minutes=16)
    END_OK = end_ok.strftime("%Y-%m-%dT%H:%M:%SZ")
    cal = get(base + "/v2/calendar", {"start": "2024-10-01", "end": end_ok.date().isoformat()})
    dias = [x["date"] for x in cal]
    hasta = a.hasta or dias[-1]
    if datetime.fromisoformat(f"{hasta}T{FETCH_END}").replace(tzinfo=ET) > end_ok:
        hasta = dias[-2]
        log("el SIP de hoy todavia no llega a las 12:00 ET + 16 min; uso", hasta)
    desde = a.desde or hasta
    rango = [d for d in dias if desde <= d <= hasta]
    log(f"rango {rango[0]} a {rango[-1]} ({len(rango)} dias)")
    syms = universe(base)
    log(f"universo {len(syms)} simbolos (sin OTC/warrants/ETFs)")
    spl = splits((date.fromisoformat(desde) - timedelta(days=5)).isoformat(), hasta)
    cand = candidatos(syms, desde, hasta, spl)
    trades = []
    for n, d in enumerate(rango, 1):
        c = cand.get(d, {})
        if not c:
            continue
        b = m1_day(d, sorted(c))
        for s, (pc, avg) in c.items():
            trades += sim(s, d, b[s], pc, avg)
        if n % 10 == 0 or n == len(rango):
            log(f"intradia {n}/{len(rango)} dias, {len(trades)} trades brutos")
    sec = sec_shares(sorted({x["Ticker"] for x in trades}))
    rows = []
    byday = defaultdict(list)
    for x in trades:
        f = shares_at(sec.get(x["Ticker"], []), x["Fecha"])
        if f is not None and f >= MAX_SHARES:
            continue
        x["Acciones circ"] = f if f is not None else "?"
        byday[x["Fecha"]].append(x)
    for d in sorted(byday):
        libre, perd, k = None, 0, 0
        for x in sorted(byday[d], key=lambda z: z["_t_in"]):
            if perd >= 3 or (libre and x["_t_in"] <= libre):
                continue
            k += 1
            x["Trade del dia"] = k
            x["Noticia"], x["Titular"] = news(x["Ticker"], dias[dias.index(d) - 1], x["_t_in"])
            x["Nota"] = "" if x["Acciones circ"] != "?" else "acciones en circulacion desconocidas"
            libre = x["_t_out"]
            perd = perd + 1 if x["R"] < 0 else 0
            rows.append({c: x.get(c, "") for c in COLS})
    old = []
    if JOURNAL.exists():
        old = [r for r in csv.DictReader(JOURNAL.open(encoding="utf-8")) if not (desde <= r["Fecha"] <= hasta)]
    allr = sorted(old + rows, key=lambda r: (r["Fecha"], r["Hora ET"]))
    with JOURNAL.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerows(allr)
    log(f"{len(rows)} trades en el rango -> {JOURNAL.name} ({len(allr)} filas en total)")
    for r in rows[-15:] if len(rango) == 1 else []:
        print(r["Fecha"], r["Ticker"], r["Hora CT"], "CT entrada", r["Entrada"], "stop", r["Stop"], "->",
              r["Motivo salida"], r["R"], "R", f"${float(r['$']):+,.0f}", "| noticia", r["Noticia"])
    resumen(allr)


if __name__ == "__main__":
    main()
