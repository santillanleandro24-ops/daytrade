"""Sombra EN VIVO de la v2 "Ross" (variante stop fijo 10% + bailout 2 min). SOLO LECTURA: NO manda ordenes.
Creado 30/11/2026 (opcion 1 de Lean): medir cuanto se degrada la estrategia con datos en tiempo real (IEX, el feed
gratis) vs el backtest con SIP completo.

Modo vivo (correr 05:50 CT, termina solo 10:15 CT):
  python -u pilares/vivo.py
  - Al arrancar: universo (cierre anterior <= $18.5, < 40M acciones SEC) con volumen promedio 50d del feed IEX
    (el RVOL se mide IEX contra IEX).
  - Cada 60 s: snapshots IEX -> candidatas (+10%, $2-$20). Cada 15 s: velas 1m IEX de las candidatas y trades IEX
    de las 3 lideres -> velas 10s -> misma logica que ross_v2.sim. Cada senal nueva se anota en senales_vivo.csv
    con la hora en que se detecto (demora).
  - 11:15 ET: simula las salidas con los datos IEX del dia y escribe journal_vivo.csv (1 posicion a la vez, 3
    perdidas seguidas = fin del dia, igual que el backtest).
Modo replay (mismo codigo, datos IEX de un dia pasado, sin demora real):
  python -u pilares/vivo.py --replay 2026-11-30
Comparar con SIP: python -u pilares/comparar_vivo.py
"""
import argparse
import csv
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

import ross_v2 as R2
import shadow as V1
from alpaca_common import DATA_URL, headers, load_env

HERE = Path(__file__).resolve().parent
SIG = HERE / "senales_vivo.csv"
JV = HERE / "journal_vivo.csv"
ET = V1.ET
R2.STOP_MODE, R2.BAIL_SECS = "fijo10", 120
FEED = "iex"
SIG_COLS = ["Fecha", "Modo", "Ticker", "Hora senal ET", "Detectada ET", "Demora s", "Entrada", "Stop", "Ranking",
            "Sube %", "RVOL"]
JV_COLS = ["Modo"] + R2.COLS + ["Detectada ET", "Demora s"]


def now_et():
    return datetime.now(ET)


def bars_feed(syms, tf, start, end=None):
    out, tok = defaultdict(list), None
    while True:
        p = {"symbols": ",".join(syms), "timeframe": tf, "start": start, "feed": FEED, "adjustment": "raw",
             "limit": 10000}
        if end:
            p["end"] = end
        if tok:
            p["page_token"] = tok
        j = V1.get(DATA_URL + "/v2/stocks/bars", p)
        for s, b in (j.get("bars") or {}).items():
            out[s].extend(b)
        tok = j.get("next_page_token")
        if not tok:
            return out


def splits_del_dia(d):
    """{sym: factor} de los splits con fecha ex = d (factor = old_rate / new_rate: reverse 1:5 -> 5).
    Las barras diarias se piden 'raw', asi que sin esto un reverse split el mismo dia infla el % de suba
    (TRUG 01/12: 1:5, cierre raw 0.257 en vez de 1.285 -> '+1378%')."""
    out = {}
    try:
        # requests directo: V1.get hace sys.exit ante un 4xx y no queremos tirar la sombra por esto
        j = requests.get(DATA_URL + "/v1beta1/corporate-actions", headers=V1.H, timeout=30,
                         params={"types": "reverse_split,forward_split", "start": d, "end": d,
                                 "limit": 1000}).json()
        for k in ("reverse_splits", "forward_splits"):
            for x in (j.get("corporate_actions") or {}).get(k) or []:
                if x.get("ex_date") == d and x.get("old_rate") and x.get("new_rate"):
                    out[x["symbol"]] = float(x["old_rate"]) / float(x["new_rate"])
    except Exception as e:  # noqa: BLE001
        V1.log(f"splits_del_dia fallo: {e}")
    if out:
        V1.log("splits con fecha ex hoy (cierre previo ajustado): "
               + ", ".join(f"{s} x{f:g}" for s, f in sorted(out.items())))
    return out


def preparar(base, d, prev):
    """{sym: (cierre anterior SIP, volumen diario promedio 50d IEX)} para el universo filtrado.
    Cierre previo y volumen ajustados por splits con fecha ex = d (ver splits_del_dia)."""
    syms = V1.universe(base)
    spl = splits_del_dia(d)
    start = (date.fromisoformat(prev) - timedelta(days=90)).isoformat()
    end = prev + "T23:59:00Z"
    info = {}
    for i in range(0, len(syms), 200):
        ch = syms[i:i + 200]
        sip = V1.bars(ch, "1Day", start, end)
        pcs = {s: b[-1]["c"] * spl.get(s, 1.0) for s, b in sip.items() if len(b) >= 20
               and b[-1]["t"][:10] == prev and b[-1]["c"] * spl.get(s, 1.0) <= 18.5}
        if not pcs:
            continue
        iex = bars_feed(sorted(pcs), "1Day", start, end)
        for s, pc in pcs.items():
            v = [x["v"] for x in iex.get(s, [])[-50:]]
            if len(v) >= 10 and sum(v) > 0:
                info[s] = (pc, sum(v) / len(v) / spl.get(s, 1.0))
    sec = V1.sec_shares(sorted(info))
    info = {s: v for s, v in info.items() if (V1.shares_at(sec.get(s, []), d) or 0) < V1.MAX_SHARES}
    V1.log(f"universo listo: {len(info)} acciones (cierre <= $18.5, < 40M acciones, con volumen IEX)")
    return info, sec


def snap_candidatas(info):
    out = []
    syms = sorted(info)
    for i in range(0, len(syms), 400):
        j = V1.get(DATA_URL + "/v2/stocks/snapshots", {"symbols": ",".join(syms[i:i + 400]), "feed": FEED})
        for s, x in (j or {}).items():
            p = ((x or {}).get("latestTrade") or {}).get("p")
            pc = info[s][0]
            if p and p >= max(V1.PX_MIN, pc * (1 + V1.MIN_UP)) and p <= V1.PX_MAX * 1.05:
                out.append(s)
    return out


def tup(x):
    return (x["t"], x["o"], x["h"], x["l"], x["c"], x["v"], x.get("vw") or x["c"])


def add_trades(b10, trades):
    for x in trades:
        if R2.BAD_COND & set(x.get("c") or []):
            continue
        k = x["t"][:18] + "0"
        px, sz = x["p"], x["s"]
        y = b10.get(k)
        if y is None:
            b10[k] = [px, px, px, px, sz, px * sz]
        else:
            y[1], y[2], y[3] = max(y[1], px), min(y[2], px), px
            y[4] += sz
            y[5] += px * sz


def trades_since(syms, start, end=None):
    out, tok = defaultdict(list), None
    while True:
        p = {"symbols": ",".join(syms), "start": start, "feed": FEED, "limit": 10000}
        if end:
            p["end"] = end
        if tok:
            p["page_token"] = tok
        j = V1.get(DATA_URL + "/v2/stocks/trades", p)
        for s, t in (j.get("trades") or {}).items():
            out[s].extend(t)
        tok = j.get("next_page_token")
        if not tok:
            return out


def actualizar(s, d10, tfrom):
    """Trades IEX nuevos de s. La ultima vela 10s puede haber quedado incompleta: se borra y se rearma pidiendo
    los trades desde su inicio."""
    dd = d10.setdefault(s, {})
    if dd:
        k = max(dd)
        dd.pop(k)
        tfrom[s] = R2.tparse(k)
    t = trades_since([s], tfrom[s].astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    add_trades(dd, t.get(s, []))


def b10_list(d10):
    return [(R2.tparse(k), *d10[k]) for k in sorted(d10)]


def lideres(lead, mm):
    pm = (datetime.strptime(mm, "%H:%M") - timedelta(minutes=1)).strftime("%H:%M")
    return {s for _, s in lead.get(mm, [])[:R2.TOP_N]} | {s for _, s in lead.get(pm, [])[:R2.TOP_N]}


def seleccionar(trades):
    """Misma regla de cuenta que el backtest: 1 posicion a la vez, 3 perdidas seguidas = fin del dia."""
    rows, libre, perd, k = [], None, 0, 0
    for x in sorted(trades, key=lambda z: z["_t_in"]):
        if perd >= 3 or (libre and x["_t_in"] <= libre):
            continue
        k += 1
        x["Trade del dia"] = k
        libre = x["_t_out"]
        perd = perd + 1 if x["R"] < 0 else 0
        rows.append(x)
    return rows


def write_rows(path, cols, rows, keep):
    old = []
    if path.exists():
        old = [r for r in csv.DictReader(path.open(encoding="utf-8")) if not keep(r)]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(old + [{c: r.get(c, "") for c in cols} for r in rows])


def noticia_combinada(sym, prev, t_in):
    """RSS de PR Newswire/Business Wire (pilares/noticias.py, sondeado en vivo) y, si no hay, el feed de Alpaca.
    Rango: desde las 16:00 ET del dia habil anterior hasta la entrada."""
    import noticias as NW
    desde = datetime.fromisoformat(prev).replace(hour=16, tzinfo=ET)
    si, tit = NW.noticia(sym, desde, t_in)
    if si == "Si":
        return si, "RSS " + tit
    return V1.news(sym, prev, t_in)


def cerrar_dia(d, modo, info, b1, d10, det, prev, sec, extras=True):
    states = {s: R2.minute_states(b1[s], *info[s]) for s in b1 if b1[s]}
    lead = R2.leaders_by_minute(states)
    allt = []
    for s, dd in d10.items():
        if s in states and dd:
            allt += R2.sim(s, d, states[s], b10_list(dd), *info[s], lead)
    rows = seleccionar(allt)
    for x in rows:
        # tamano sin tope de liquidez: el volumen IEX es una fraccion del real y achicaria todo (se compara en R)
        r = x["Riesgo/acc"]
        x["Acciones"] = int(min(V1.CAP * V1.RISK / r, V1.CAP / x["Entrada"]))
        x["$"] = round(x["Acciones"] * x["R"] * r, 2)
        x["Alt 2R $"] = round(x["Acciones"] * x["Alt 2R"] * r, 2)
        f = V1.shares_at(sec.get(x["Ticker"], []), d)
        x["Acciones circ"] = f if f is not None else "?"
        x["Noticia"], x["Titular"] = noticia_combinada(x["Ticker"], prev, x["_t_in"])
        x["Modo"] = modo
        dt = det.get((x["Ticker"], x["Hora ET"]))
        if dt:
            x["Detectada ET"] = dt.strftime("%H:%M:%S")
            x["Demora s"] = round((dt - x["_t_in"]).total_seconds())
    write_rows(JV, JV_COLS, rows, lambda r: r["Fecha"] == d and r["Modo"] == modo)
    tot = sum(x["$"] for x in rows)
    V1.log(f"{d} {modo}: {len(rows)} trades, {sum(x['R'] for x in rows):+.2f}R, ${tot:+,.0f} -> {JV.name}")
    for x in rows:
        print(" ", x["Ticker"], x["Hora CT"], "CT", f"#{x['Ranking']}", "entrada", x["Entrada"], "stop", x["Stop"],
              "->", x["Motivo salida"], x["R"], "R", f"${x['$']:+,.0f}", "| demora", x.get("Demora s", "-"), "s",
              flush=True)
    if not extras:
        return
    try:
        v3_dia(d, modo + " v3", info, b1, d10, allt, det)
        v3_dia(d, modo + " v4", info, b1, d10, allt, det, resist=False)
    except Exception as e:  # noqa: BLE001  la v3 es un agregado: si falla, la v2 ya quedo escrita
        V1.log("v3 fallo (la v2 quedo escrita):", type(e).__name__, str(e)[:200])
    try:
        v5_dia(d, modo + " v5", rows, b1)
    except Exception as e:  # noqa: BLE001
        V1.log("v5 fallo (la v2 quedo escrita):", type(e).__name__, str(e)[:200])


def v5_dia(d, modo, rows, b1):
    """v5 (03/12, Lean): de los trades v2 del dia, solo la 1ra entrada en cada accion y que la accion haya caido
    >= 30% desde un maximo en los 60 min previos O suba >= 100% en el dia. Salida v2. Ver v5_eval.py
    (2025 +0.024R, 2026 ene-jun +0.218R, jul-nov +0.059R; regla elegida mirando esos datos: 2024 = fuera de muestra)."""
    import ross_v3_filtros as V3
    import v5_eval as V5
    out, vistas = [], set()
    for x in sorted(rows, key=lambda z: z["_t_in"]):
        if x["Ticker"] in vistas:
            continue
        vistas.add(x["Ticker"])
        y = dict(x)
        y["_t"] = x["_t_in"]
        # velas 1m SIP hasta la entrada (al cierre de la ventana ya tienen > 15 min: permitido); IEX tiene muy
        # pocas velas de premarket en small caps (GIXI 03/12: IEX sin dato, SIP caida 47.8%)
        fin = min(x["_t_in"], datetime.now(timezone.utc) - timedelta(minutes=16))
        try:
            sip = V1.bars([x["Ticker"]], "1Min", f"{d}T08:00:00Z",
                          fin.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")).get(x["Ticker"], [])
            s1 = [(z["t"], z["o"], z["h"], z["l"], z["c"], z["v"], z.get("vw") or z["c"]) for z in sip]
        except (requests.RequestException, SystemExit):
            s1 = []
        caida = None
        for velas in (s1, b1.get(x["Ticker"], [])):
            try:
                caida = V3.feats_1m(y, velas, 1).get("Caida 60m %")
            except (ZeroDivisionError, ValueError, KeyError):
                caida = None
            if caida is not None:
                break
        if V5.cumple(float(x["Sube %"]), caida):
            y["Modo"] = modo
            y["Trade del dia"] = len(out) + 1
            out.append(y)
    write_rows(JV, JV_COLS, out, lambda r: r["Fecha"] == d and r["Modo"] == modo)
    V1.log(f"{d} {modo}: {len(out)} trades, {sum(y['R'] for y in out):+.2f}R, "
           f"${sum(y['$'] for y in out):+,.0f} -> {JV.name}")
    for y in out:
        print(" ", y["Ticker"], y["Hora CT"], "CT", "entrada", y["Entrada"], "->", y["Motivo salida"], y["R"], "R",
              f"${y['$']:+,.0f}", flush=True)


def v3_dia(d, modo, info, b1, d10, allt, det, resist=True):
    """Reglas v3 (01/12, Lean: medir unas semanas en sombra). Sobre las mismas senales de la v2:
    solo la PRIMERA entrada del dia en cada accion, 0 rechazos en el nivel (60 min previos), resistencia diaria
    a >= 10% o cielo libre, fin del dia si pasa de verde a rojo, y salida por mecha superior 1m (topping tail).
    Backtest (ross_v3_filtros.py, elegida entre ~40 variantes): 2025 -0.015R, 2026 ene-jun +0.121R, jul-nov +0.044R.
    resist=False -> v4 (03/12, Lean): igual pero SIN el filtro de resistencia diaria, que el 03/12 bloqueo QXL y GIXI
    (las dos ganadoras de Ross). Backtest v4_eval.py (v4d): 2025 -0.075R, 2026 ene-jun +0.092R, jul-nov -0.018R
    (peor que v3 en 2025 y jul-nov); se mide en sombra al lado de v3."""
    import ross_v3_filtros as V3
    if not allt:
        write_rows(JV, JV_COLS, [], lambda r: r["Fecha"] == d and r["Modo"] == modo)
        return
    syms = sorted({x["Ticker"] for x in allt})
    ini = (date.fromisoformat(d) - timedelta(days=400)).isoformat()
    dd = {s: [(y["t"][:10], y["o"], y["h"], y["l"], y["c"], y["v"]) for y in b]
          for s, b in V1.bars(syms, "1Day", ini, d + "T00:00:00Z").items()}
    spl = V1.splits(ini, d)
    cand = []
    for x in sorted(allt, key=lambda z: z["_t_in"]):
        x["_t"] = x["_t_in"]
        f = V3.feats_diarias(x, dd.get(x["Ticker"], []), spl)
        f.update(V3.feats_1m(x, b1.get(x["Ticker"], []), info[x["Ticker"]][1]))
        res = f.get("Resist diaria %", "")
        if f.get("Rechazos", 1) != 0 or (resist and not (res == "" or res >= 10)):
            continue
        b = b10_list(d10.get(x["Ticker"], {}))
        k = next((i for i, y in enumerate(b) if y[0] == x["_t_in"]), None)
        if k is None:
            continue
        ex, why, i_out = V3.salida(b, k, x["Entrada"], x["Stop"], "mecha")
        r = x["Riesgo/acc"]
        y = dict(x)
        y.update({"Salida": round(ex, 4), "Motivo salida": why, "R": round((ex - x["Entrada"]) / r, 2),
                  "Acciones": int(min(V1.CAP * V1.RISK / r, V1.CAP / x["Entrada"]))})
        y["$"] = round(y["Acciones"] * (ex - x["Entrada"]), 2)
        y["_t_out"] = b[i_out][0]
        y["Hora salida ET"] = y["_t_out"].strftime("%H:%M:%S")
        y["Modo"] = modo
        cand.append(y)
    rows, libre, perd, cum, pk, vistas = [], None, 0, 0.0, 0.0, set()
    for y in cand:
        if perd >= 3 or (pk > 0 and cum <= 0):
            break
        if y["Ticker"] in vistas or (libre and y["_t_in"] <= libre):
            continue
        vistas.add(y["Ticker"])
        libre = y["_t_out"]
        perd = perd + 1 if y["R"] < 0 else 0
        cum += y["$"]
        pk = max(pk, cum)
        y["Trade del dia"] = len(rows) + 1
        dt = det.get((y["Ticker"], y["Hora ET"]))
        if dt:
            y["Detectada ET"] = dt.strftime("%H:%M:%S")
            y["Demora s"] = round((dt - y["_t_in"]).total_seconds())
        rows.append(y)
    write_rows(JV, JV_COLS, rows, lambda r: r["Fecha"] == d and r["Modo"] == modo)
    V1.log(f"{d} {modo}: {len(rows)} trades, {sum(y['R'] for y in rows):+.2f}R, ${cum:+,.0f} -> {JV.name}")
    for y in rows:
        print(" ", y["Ticker"], y["Hora CT"], "CT", "entrada", y["Entrada"], "stop", y["Stop"], "->",
              y["Motivo salida"], y["R"], "R", f"${y['$']:+,.0f}", flush=True)


def replay(base, d, prev):
    info, sec = preparar(base, d, prev)
    replay_core(d, prev, info, sec, "replay IEX")
    px1_dia(d, prev, info, sec, "replay IEX px1")
    px1_sip_dia(d, prev, info, sec, "replay SIP px1")


PX1 = 1.0


def px1_dia(d, prev, info, sec, modo):
    """Modo sombra "px1" (09/12/2026, Lean: "Sombra $1, paper $2"): la misma v2 pero con precio minimo $1 en vez
    de $2, para medir en vivo cuanto se acerca a las acciones de Ross (MOBX 09/12 opero a $1.41-1.91). Se calcula
    al cierre de la ventana repitiendo el dia con los datos IEX (como un replay), solo escribe filas Modo "... px1"
    en journal_vivo.csv: NO pasa por el ejecutor (el paper sigue con $2) ni cambia los modos v2/v3/v4/v5.
    Backtest 2024-26 (px_min_eval.py): las entradas < $2 dieron -0.29R/trade, negativas en los 5 periodos."""
    global FEED
    viejo, feed_viejo = V1.PX_MIN, FEED
    try:
        V1.PX_MIN = PX1
        replay_core(d, prev, info, sec, modo, extras=False)
    except Exception as e:  # noqa: BLE001  es un agregado: si falla, los demas modos ya quedaron escritos
        V1.log("px1 fallo (los demas modos quedaron escritos):", type(e).__name__, str(e)[:200])
    finally:
        V1.PX_MIN, FEED = viejo, feed_viejo


def px1_sip_dia(d, prev, info, sec, modo):
    """Modo sombra "SIP px1" (09/12/2026, Lean): igual que px1 ($1 minimo) pero con datos SIP (todas las bolsas) en
    vez de IEX, para medir cuanto se pierde por el feed gratis (CODX 09/12: lider #1, IEX sin senal; SIP +2.71R).
    Alpaca gratis no deja pedir SIP de los ultimos 15 min: en vivo espera a las 11:27 ET (las salidas de una entrada
    de las 10:59 terminan como mucho 11:09 + 16 min). RVOL con volumen promedio SIP. Solo escribe journal_vivo.csv."""
    global FEED
    viejo, feed_viejo = V1.PX_MIN, FEED
    try:
        listo = datetime.fromisoformat(f"{d}T11:27").replace(tzinfo=ET)
        while now_et() < listo:
            time.sleep(min(60.0, max(1.0, (listo - now_et()).total_seconds())))
        spl = splits_del_dia(d)
        start = (date.fromisoformat(prev) - timedelta(days=90)).isoformat()
        syms, info_sip = sorted(info), {}
        for i in range(0, len(syms), 200):
            for s, b in V1.bars(syms[i:i + 200], "1Day", start, prev + "T23:59:00Z").items():
                v = [x["v"] for x in b[-50:]]
                if b and b[-1]["t"][:10] == prev and len(v) >= 10 and sum(v) > 0:
                    info_sip[s] = (info[s][0], sum(v) / len(v) / spl.get(s, 1.0))
        V1.PX_MIN, FEED = PX1, "sip"
        replay_core(d, prev, info_sip, sec, modo, extras=False)
    except Exception as e:  # noqa: BLE001
        V1.log("SIP px1 fallo (los demas modos quedaron escritos):", type(e).__name__, str(e)[:200])
    finally:
        V1.PX_MIN, FEED = viejo, feed_viejo


def replay_core(d, prev, info, sec, modo, extras=True):
    st =datetime.fromisoformat(f"{d}T04:00").replace(tzinfo=ET).astimezone(timezone.utc).isoformat()
    en = datetime.fromisoformat(f"{d}T{V1.FETCH_END}").replace(tzinfo=ET).astimezone(timezone.utc).isoformat()
    # candidatas: las que en algun momento 07:00-11:00 ET cotizaron +10% y $2-$20 (velas 1m IEX)
    b1 = {}
    syms = sorted(info)
    for i in range(0, len(syms), 200):
        b = bars_feed(syms[i:i + 200], "1Min", st, en)
        for s, x in b.items():
            pc = info[s][0]
            if any(y["h"] >= max(V1.PX_MIN, pc * (1 + V1.MIN_UP)) and y["l"] <= V1.PX_MAX for y in x):
                b1[s] = [tup(y) for y in x]
    V1.log(f"replay {d}: {len(b1)} candidatas {FEED.upper()}")
    states = {s: R2.minute_states(b1[s], *info[s]) for s in b1}
    lead = R2.leaders_by_minute(states)
    d10 = {}
    for s in b1:
        for a, b in R2.windows(s, states[s], lead):
            ws = datetime.fromisoformat(f"{d}T{a}").replace(tzinfo=ET).astimezone(timezone.utc)
            we = datetime.fromisoformat(f"{d}T{b}").replace(tzinfo=ET).astimezone(timezone.utc)
            t = trades_since([s], ws.strftime("%Y-%m-%dT%H:%M:%SZ"), we.strftime("%Y-%m-%dT%H:%M:%SZ"))
            add_trades(d10.setdefault(s, {}), t.get(s, []))
    cerrar_dia(d, modo, info, b1, d10, {}, prev, sec, extras=extras)


def vivo(base, d, prev):
    info, sec = preparar(base, d, prev)
    st = datetime.fromisoformat(f"{d}T04:00").replace(tzinfo=ET).astimezone(timezone.utc)
    activas, b1, d10, tfrom, det = set(), {}, {}, {}, {}
    last_snap = last_log = last_nw = 0.0
    import noticias as NW
    ej = None
    try:
        import ejecutor_reddit as EJ
        if EJ.activo_hoy():   # prueba paper en la cuenta Reddit SOLO en las fechas de pilares/paper_reddit_dias.txt
            ej = EJ.Ejecutor(V1.log)
    except (SystemExit, Exception) as e:  # noqa: BLE001  si el ejecutor no arranca, la sombra sigue igual
        V1.log("EJECUTOR no arranco (la sombra sigue):", type(e).__name__, str(e)[:150])
        ej = None
    while now_et().strftime("%H:%M") < "11:15":
        t0 = time.time()
        if t0 - last_nw >= 120:   # RSS de noticias (solo lectura); nunca corta el ciclo
            try:
                n = NW.sondear()
                if n:
                    V1.log(f"noticias RSS: {n} nuevas")
            except Exception as e:  # noqa: BLE001
                V1.log("noticias RSS error (sigo):", type(e).__name__)
            last_nw = t0
        try:
            if t0 - last_snap >= 60:
                nuevas = set(snap_candidatas(info)) - activas
                if nuevas:
                    V1.log("candidatas nuevas:", ",".join(sorted(nuevas)))
                activas |= nuevas
                last_snap = t0
            if activas:
                b = bars_feed(sorted(activas), "1Min", st.strftime("%Y-%m-%dT%H:%M:%SZ"))
                b1 = {s: [tup(y) for y in b.get(s, [])] for s in activas}
                states = {s: R2.minute_states(b1[s], *info[s]) for s in activas if b1[s]}
                lead = R2.leaders_by_minute(states)
                mm = now_et().strftime("%H:%M")
                lid = lideres(lead, mm) if "07:00" <= mm < V1.WIN_END else set()
                for s in lid:
                    tfrom.setdefault(s, now_et() - timedelta(minutes=3))
                seguir = list(tfrom)
                for s in seguir:
                    actualizar(s, d10, tfrom)
                for s in seguir:
                    if s not in states or not d10.get(s):
                        continue
                    for x in R2.sim(s, d, states[s], b10_list(d10[s]), *info[s], lead):
                        key = (s, x["Hora ET"])
                        if key in det:
                            continue
                        det[key] = now_et()
                        dem = round((det[key] - x["_t_in"]).total_seconds())
                        V1.log(f"SENAL {s} {x['Hora CT']} CT #{x['Ranking']} +{x['Sube %']}% entrada {x['Entrada']}"
                               f" stop {x['Stop']} (detectada {dem}s despues)")
                        write_rows(SIG, SIG_COLS, [{"Fecha": d, "Modo": "vivo IEX", "Ticker": s,
                                                    "Hora senal ET": x["Hora ET"],
                                                    "Detectada ET": det[key].strftime("%H:%M:%S"),
                                                    "Demora s": dem, "Entrada": x["Entrada"], "Stop": x["Stop"],
                                                    "Ranking": x["Ranking"], "Sube %": x["Sube %"],
                                                    "RVOL": x["RVOL"]}], lambda r: False)
                        if ej is not None:
                            try:
                                ej.senal(x, det[key])
                            except Exception as e:  # noqa: BLE001
                                V1.log("EJECUTOR error en senal (sigo):", type(e).__name__, str(e)[:150])
            if t0 - last_log >= 300:
                V1.log(f"vivo: {len(activas)} candidatas, siguiendo {len(tfrom)} lideres, {len(det)} senales")
                last_log = t0
        except (requests.RequestException, SystemExit, KeyError, ValueError) as e:
            V1.log("error del ciclo (sigo):", type(e).__name__, str(e)[:150])
        time.sleep(max(1.0, 15 - (time.time() - t0)))
    if ej is not None:
        try:
            ej.cerrar()
        except Exception as e:  # noqa: BLE001
            V1.log("EJECUTOR error al cerrar:", type(e).__name__, str(e)[:150])
    # al cierre de la ventana: trades IEX completos de las seguidas y simulacion final
    for s in tfrom:
        actualizar(s, d10, tfrom)
    cerrar_dia(d, "vivo IEX", info, b1, d10, det, prev, sec)
    px1_dia(d, prev, info, sec, "vivo IEX px1")
    px1_sip_dia(d, prev, info, sec, "vivo SIP px1")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", help="AAAA-MM-DD: corre el mismo codigo con datos IEX de ese dia")
    a = ap.parse_args()
    base = load_env()
    V1.H = headers()
    V1.END_OK = (datetime.now(timezone.utc) - timedelta(minutes=16)).strftime("%Y-%m-%dT%H:%M:%SZ")
    hoy = a.replay or now_et().date().isoformat()
    cal = V1.get(base + "/v2/calendar", {"start": (date.fromisoformat(hoy) - timedelta(days=10)).isoformat(),
                                         "end": hoy})
    dias = [x["date"] for x in cal]
    if dias[-1] != hoy:
        V1.log(hoy, "no hay mercado; salgo")
        return
    if a.replay:
        replay(base, hoy, dias[-2])
    else:
        vivo(base, hoy, dias[-2])


if __name__ == "__main__":
    main()
