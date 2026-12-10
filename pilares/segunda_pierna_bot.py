"""Bot "segunda pierna" (sp-) - SOMBRA + PAPER (08/12/2026 sombra; 09/12 Lean "Las dos": paper en la cuenta Reddit
con pilares/ejecutor_sp.py en las fechas de pilares/paper_sp_dias.txt; ordenes client_order_id "sp-").
SOLO LECTURA: NO manda ordenes, no toca ross_v2.py / vivo.py / ejecutor_reddit.py ni los bots IBIT / Qull / Jarvis.
Cuando Lean de el OK para paper, el ejecutor (cuenta Reddit PA34IWQOLVVB, client_order_id "sp-") se agrega aparte.

Estrategia = variante TODO CAL de segunda_pierna_bt.py (controles de robustez A/B/C del 08/12):
  LISTA CALIENTE (antes de la apertura, solo datos previos): cierre previo <= $18.5 y
    reverse split con fecha ex en los ultimos 30 dias, o corredora (maximo >= +50% sobre el cierre previo) en alguna
    de las ultimas 10 sesiones (sin contar dias de split). Los dias con split ese mismo dia quedan afuera.
  ENTRADA (velas 1m, 07:00-11:00 ET): el dia sube >= +50%, pierna >= +30%, retroceso 38-70% de la pierna, >= 3 velas
    despues del maximo, minimo mas alto y despues el "curl": supera el maximo de la vela anterior + $0.01, con el
    precio arriba del VWAP (desde las 04:00). Stop = nivel del 70% de la pierna - $0.01; riesgo 1%-15% del precio.
  SALIDA PARTIDA: mitad en +2R, mitad corredora (BE en +1R, despues debajo del minimo de las 2 velas previas);
    bailout 10 min si no llego a +0.5R; tope 60 min o 11:30 ET.
  REGLAS DE CUENTA: 1 posicion a la vez, 3 perdidas seguidas = fin del dia, $500 por R, nocional <= $25k.
  (Para paper: no entra si la cuenta ya tiene posicion u ordenes abiertas en ese ticker - bot Ross, Qull, Lean.)

Datos en vivo (plan gratis): velas SIP hasta hace 16 min + velas IEX de los ultimos minutos + vela parcial del minuto
actual armada con trades IEX. La logica de entrada es la misma funcion del backtest (segunda_pierna.simular).

Modos:
  python -u pilares/segunda_pierna_bot.py                  vivo (arrancar ~05:45 CT; termina solo ~10:50 CT)
  python -u pilares/segunda_pierna_bot.py --replay FECHA   mismo armado de lista caliente con velas SIP de ese dia
Salidas: pilares/senales_sp.csv (cada senal en vivo con la hora en que se detecto) y pilares/journal_sp.csv
  (Modo "sombra IEX" = senales en vivo con salidas simuladas en SIP; "backtest SIP" = lo que hubiera dado el
  backtest ese dia; "replay SIP" = modo replay). Log: pilares/logs/sp_<FECHA>.txt
"""
import argparse
import csv
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import segunda_pierna as SP  # noqa: E402
import shadow as V1  # noqa: E402
from alpaca_common import DATA_URL, headers, load_env  # noqa: E402

ET, CT = SP.ET, SP.CT
TODO = {"bail": 10, "stop": "62", "maxr": 0.70, "maxrisk": 0.15, "slip_in": 0.01, "slip_out": 0.02}
SP.CFG.update(TODO)
SIG = HERE / "senales_sp.csv"
JOUR = HERE / "journal_sp.csv"
SIG_COLS = ["Fecha", "Modo", "Ticker", "Hora senal ET", "Detectada ET", "Demora s", "Gatillo", "Entrada est", "Stop",
            "Riesgo %", "Pierna", "Retroceso", "Caliente", "Precio ahora"]
J_COLS = ["Fecha", "Modo", "Ticker", "Hora ET", "Hora CT", "Detectada ET", "Caliente", "Entrada", "Stop", "Acciones",
          "Salida A", "Salida B", "Hora salida ET", "Motivo salida", "R", "$", "Pierna", "Retroceso", "Trade del dia"]
PX_MIN = 2.0           # el backtest solo tenia acciones con maximo del dia >= $2 (aca: maximo de la pierna >= $2)
ACT_UP = 1.25          # se empieza a seguir una caliente cuando cotiza >= +25% (la entrada pide >= +50% en el dia)
SIN = "(sin trades)"     # fila marcadora en journal_sp.csv: el bot corrio ese dia y no hubo trades
BAD_COND = set("BW4PZUCNRGHQM79")
S = requests.Session()
H = {}


def log(*a):
    print(datetime.now(CT).strftime("%H:%M:%S"), *a, flush=True)


def now_et():
    return datetime.now(ET)


def get(url, params, tries=4):
    """Nunca hace sys.exit: en vivo un error no tiene que tirar el bot."""
    for k in range(tries):
        try:
            r = S.get(url, headers=H, params=params, timeout=30)
            if r.status_code == 429:
                time.sleep(3 * (k + 1))
                continue
            if r.status_code >= 400:
                log(f"HTTP {r.status_code} {url.rsplit('/', 1)[-1]}: {r.text[:120]}")
                return {}
            return r.json()
        except requests.RequestException as e:
            log("reintento", type(e).__name__)
            time.sleep(2 * (k + 1))
    return {}


def bars(syms, tf, start, end=None, feed="sip"):
    out = defaultdict(list)
    for i in range(0, len(syms), 100):
        tok = None
        while True:
            p = {"symbols": ",".join(syms[i:i + 100]), "timeframe": tf, "start": start, "feed": feed,
                 "adjustment": "raw", "limit": 10000}
            if end:
                p["end"] = end
            if tok:
                p["page_token"] = tok
            j = get(DATA_URL + "/v2/stocks/bars", p)
            for s, b in (j.get("bars") or {}).items():
                out[s] += b
            tok = j.get("next_page_token")
            if not tok:
                break
    return out


def iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tet(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(ET)


def tup(x):
    return (tet(x["t"]), x["o"], x["h"], x["l"], x["c"], x["v"])


# ---------------------------------------------------------------- lista caliente
def splits(desde, hasta):
    out, tok = defaultdict(list), None
    while True:
        p = {"types": "reverse_split,forward_split", "start": desde, "end": hasta, "limit": 1000}
        if tok:
            p["page_token"] = tok
        j = get(DATA_URL + "/v1/corporate-actions", p)
        for k, lst in (j.get("corporate_actions") or {}).items():
            for x in lst:
                out[x["symbol"]].append((x["ex_date"], k))
        tok = j.get("next_page_token")
        if not tok:
            return out


def lista_caliente(base, d):
    """{sym: (cierre previo, motivo)} con la misma regla que el backtest (solo datos anteriores a d)."""
    V1.H = H
    syms = V1.universe(base)
    dd = date.fromisoformat(d)
    spl = splits((dd - timedelta(days=45)).isoformat(), d)
    hot = {}
    start = (dd - timedelta(days=25)).isoformat()
    end = iso(datetime.fromisoformat(d).replace(tzinfo=ET))       # 00:00 ET de d: solo sesiones anteriores
    for i in range(0, len(syms), 200):
        b = bars(syms[i:i + 200], "1Day", start, end)
        for s, x in b.items():
            hb = [(y["t"][:10], y["h"], y["c"]) for y in x if y["t"][:10] < d]
            if len(hb) < 2 or hb[-1][2] > 18.5:
                continue
            ex = spl.get(s, [])
            if any(e == d for e, _ in ex):
                continue                                               # split hoy: afuera (como el backtest)
            exd = {e for e, _ in ex}
            rs30 = any(k == "reverse_splits" and (dd - timedelta(days=30)).isoformat() <= e <= d for e, k in ex)
            run = any(hb[k][1] >= 1.5 * hb[k - 1][2] and hb[k][0] not in exd
                      for k in range(max(1, len(hb) - 10), len(hb)))
            if rs30 or run:
                hot[s] = (hb[-1][2], "+".join(m for m, v in (("RS", rs30), ("RUN", run)) if v))
    log(f"lista caliente {d}: {len(hot)} acciones (RS {sum('RS' in v[1] for v in hot.values())}, "
        f"RUN {sum('RUN' in v[1] for v in hot.values())}) de {len(syms)} del universo")
    return hot


# ---------------------------------------------------------------- simulacion / journal
def elegir(trs):
    sel, libre, perd = [], None, 0
    for x in sorted(trs, key=lambda z: z["t"]):
        if libre is not None and x["t"] < libre:
            continue
        if perd >= 3:
            break
        sel.append(x)
        libre = x["out"]
        perd = perd + 1 if x["R"] < 0 else 0
    return sel


def ventana(b):
    return [x for x in b if "04:00" <= x[0].strftime("%H:%M") <= "11:30"]


def fila(d, modo, x, hot):
    return {"Fecha": d, "Modo": modo, "Ticker": x["sym"], "Hora ET": x["t"].strftime("%H:%M"),
            "Hora CT": x["t"].astimezone(CT).strftime("%H:%M"), "Detectada ET": x.get("det", ""),
            "Caliente": hot.get(x["sym"], ("", ""))[1], "Entrada": round(x["fill"], 4), "Stop": round(x["stop"], 4),
            "Acciones": x["sh"], "Salida A": round(x["salA"], 4), "Salida B": round(x["salB"], 4),
            "Hora salida ET": x["out"].strftime("%H:%M"), "Motivo salida": x["why"], "R": round(x["R"], 2),
            "$": round(x["$"], 2), "Pierna": f"{x['L0']:.2f}->{x['H']:.2f}", "Retroceso": f"{x['retr']:.0%}",
            "Trade del dia": x.get("n", "")}


def escribir(path, cols, rows, keep):
    old = []
    if path.exists():
        old = [r for r in csv.DictReader(path.open(encoding="utf-8")) if not keep(r)]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(old + [{c: r.get(c, "") for c in cols} for r in rows])


def backtest_dia(d, hot, syms=None):
    """Lo que daria el backtest ese dia: simular con velas SIP completas 04:00-11:30 ET de las calientes."""
    syms = sorted(syms if syms is not None else hot)
    st = iso(datetime.fromisoformat(f"{d}T04:00").replace(tzinfo=ET))
    en = iso(datetime.fromisoformat(f"{d}T11:31").replace(tzinfo=ET))
    m1 = bars(syms, "1Min", st, en)
    trs = []
    for s in syms:
        b = ventana([tup(y) for y in m1.get(s, [])])
        if not b or max(y[2] for y in b) < 1.5 * hot[s][0]:
            continue
        for tr in SP.simular(b, hot[s][0]):
            if tr["H"] < PX_MIN:
                continue
            tr["sym"] = s
            trs.append(tr)
    return trs, m1


def informe(d, modo, sel, hot):
    for k, x in enumerate(sel, 1):
        x["n"] = k
    filas = [fila(d, modo, x, hot) for x in sel] or [{"Fecha": d, "Modo": modo, "Ticker": SIN, "R": 0, "$": 0}]
    escribir(JOUR, J_COLS, filas, lambda r: r["Fecha"] == d and r["Modo"] == modo)
    log(f"{d} {modo}: {len(sel)} trades, {sum(x['R'] for x in sel):+.2f}R, ${sum(x['$'] for x in sel):+,.0f}"
        f" -> {JOUR.name}")
    for x in sel:
        log(f"  {x['t'].astimezone(CT).strftime('%H:%M')} CT {x['sym']:5} ({hot[x['sym']][1]}) pierna "
            f"{x['L0']:.2f}->{x['H']:.2f} retroceso {x['retr']:.0%} | entra {x['fill']:.2f} stop {x['stop']:.2f} -> "
            f"A {x['salA']:.2f} B {x['salB']:.2f} ({x['why']}) {x['R']:+.2f}R ${x['$']:+,.0f}")


# ---------------------------------------------------------------- modos
def replay(base, d):
    hot = lista_caliente(base, d)
    trs, _ = backtest_dia(d, hot)
    log(f"replay {d}: {len(trs)} senales brutas en {len({x['sym'] for x in trs})} acciones")
    informe(d, "replay SIP", elegir(trs), hot)


def parcial(syms, desde):
    """Vela 1m parcial del minuto actual con trades IEX (o, h, l, c, v) por simbolo."""
    out = {}
    tok = None
    while True:
        p = {"symbols": ",".join(syms), "start": iso(desde), "feed": "iex", "limit": 10000}
        if tok:
            p["page_token"] = tok
        j = get(DATA_URL + "/v2/stocks/trades", p, tries=2)
        for s, ts in (j.get("trades") or {}).items():
            for x in ts:
                if BAD_COND & set(x.get("c") or []):
                    continue
                y = out.get(s)
                if y is None:
                    out[s] = [desde, x["p"], x["p"], x["p"], x["p"], x["s"]]
                else:
                    y[2], y[3], y[4] = max(y[2], x["p"]), min(y[3], x["p"]), x["p"]
                    y[5] += x["s"]
        tok = j.get("next_page_token")
        if not tok:
            return {s: tuple(y) for s, y in out.items()}


def vivo(base, d):
    hot = lista_caliente(base, d)
    if not hot:
        log("lista caliente vacia: no hay nada que seguir hoy")
    st = datetime.fromisoformat(f"{d}T04:00").replace(tzinfo=ET)
    activas, sip, iex, det, senales = set(), {}, {}, {}, []
    ej = None
    try:   # 09/12 (Lean "Las dos"): paper en la cuenta Reddit SOLO en las fechas de pilares/paper_sp_dias.txt
        import ejecutor_sp as EJ
        if EJ.activo_hoy():
            ej = EJ.EjecutorSP(log)
        else:
            log("ejecutor sp-: hoy no esta en paper_sp_dias.txt -> solo sombra")
    except (SystemExit, Exception) as e:  # noqa: BLE001  si el ejecutor no arranca, la sombra sigue igual
        log("EJECUTOR SP no arranco (la sombra sigue):", type(e).__name__, str(e)[:150])
        ej = None
    last_act = last_sip = last_iex = last_log = 0.0
    syms = sorted(hot)
    while now_et().strftime("%H:%M") < "11:31":
        t0 = time.time()
        ahora = now_et()
        try:
            if t0 - last_act >= 30 and syms:
                for i in range(0, len(syms), 400):
                    j = get(DATA_URL + "/v2/stocks/snapshots", {"symbols": ",".join(syms[i:i + 400]), "feed": "iex"})
                    for s, x in (j or {}).items():
                        p = ((x or {}).get("latestTrade") or {}).get("p")
                        if s not in activas and p and p >= ACT_UP * hot[s][0]:
                            activas.add(s)
                            log(f"sigo {s} ({hot[s][1]}): {p} = {p / hot[s][0] - 1:+.0%} sobre el cierre previo")
                last_act = t0
            act = sorted(activas)
            corte = (ahora - timedelta(minutes=16)).replace(second=0, microsecond=0)
            if act and t0 - last_sip >= 60:
                if corte > st:
                    b = bars(act, "1Min", iso(st), iso(corte))
                    sip = {s: [tup(y) for y in b.get(s, [])] for s in act}
                last_sip = t0
            if act and t0 - last_iex >= 10:
                b = bars(act, "1Min", iso(max(st, corte)), feed="iex")
                iex = {s: [tup(y) for y in b.get(s, [])] for s in act}
                last_iex = t0
            hm = ahora.strftime("%H:%M")
            if act and "07:00" <= hm < "11:00":
                m0 = ahora.replace(second=0, microsecond=0)
                pv = parcial(act, m0)
                for s in act:
                    cur = [y for y in sip.get(s, []) if y[0] < corte] + [y for y in iex.get(s, []) if corte <= y[0] < m0]
                    if s not in pv or not cur:
                        continue
                    if ahora.second < 8 and cur[-1][0] < m0 - timedelta(minutes=1):
                        continue                       # la vela del minuto anterior puede no estar publicada aun
                    b = ventana(cur + [pv[s]])
                    for tr in SP.simular(b, hot[s][0]):
                        if tr["t"] != m0 or (s, m0) in det or tr["H"] < PX_MIN:
                            continue
                        det[(s, m0)] = now_et()
                        trig = b[-2][2] + 0.01
                        rk = tr["fill"] - tr["stop"]
                        dem = round((det[(s, m0)] - m0).total_seconds())
                        log(f"SENAL {s} {m0.astimezone(CT).strftime('%H:%M')} CT gatillo {trig:.2f} entrada est "
                            f"{tr['fill']:.2f} stop {tr['stop']:.2f} (riesgo {rk / tr['fill']:.1%}) pierna "
                            f"{tr['L0']:.2f}->{tr['H']:.2f} retroceso {tr['retr']:.0%} ahora {pv[s][4]} "
                            f"[{'PAPER sp-' if ej is not None else 'SOMBRA: no se manda orden'}]")
                        escribir(SIG, SIG_COLS, [{"Fecha": d, "Modo": "sombra IEX", "Ticker": s,
                                                  "Hora senal ET": m0.strftime("%H:%M"),
                                                  "Detectada ET": det[(s, m0)].strftime("%H:%M:%S"), "Demora s": dem,
                                                  "Gatillo": round(trig, 4), "Entrada est": round(tr["fill"], 4),
                                                  "Stop": round(tr["stop"], 4),
                                                  "Riesgo %": round(100 * rk / tr["fill"], 1),
                                                  "Pierna": f"{tr['L0']:.2f}->{tr['H']:.2f}",
                                                  "Retroceso": f"{tr['retr']:.0%}", "Caliente": hot[s][1],
                                                  "Precio ahora": pv[s][4]}], lambda r: False)
                        senales.append({"sym": s, "t": m0, "fill": tr["fill"], "stop": tr["stop"], "L0": tr["L0"],
                                        "H": tr["H"], "retr": tr["retr"], "P": tr["P"],
                                        "det": det[(s, m0)].strftime("%H:%M:%S")})
                        if ej is not None:
                            try:
                                ej.senal(s, m0, tr["fill"], tr["stop"], hot[s][1], f"{tr['L0']:.2f}->{tr['H']:.2f}",
                                         f"{tr['retr']:.0%}", det[(s, m0)])
                            except Exception as e:  # noqa: BLE001
                                log("EJECUTOR SP error en senal (sigo):", type(e).__name__, str(e)[:150])
            if t0 - last_log >= 300:
                log(f"vivo: {len(hot)} calientes, siguiendo {len(activas)}: {','.join(act) or '-'}; "
                    f"{len(senales)} senales")
                last_log = t0
        except Exception as e:  # noqa: BLE001  el bot sombra nunca se cae por un ciclo
            log("error del ciclo (sigo):", type(e).__name__, str(e)[:150])
        time.sleep(max(1.0, 5 - (time.time() - t0)))
    if ej is not None:
        try:
            ej.cerrar()
        except Exception as e:  # noqa: BLE001
            log("EJECUTOR SP error al cerrar:", type(e).__name__, str(e)[:150])
    cierre(d, hot, senales, activas)


def cierre(d, hot, senales, activas):
    """Despues de las 11:46 ET (SIP disponible): salidas de las senales en vivo con velas SIP + backtest del dia."""
    while now_et().strftime("%H:%M") < "11:47":
        time.sleep(20)
    trs, m1 = backtest_dia(d, hot)
    informe(d, "backtest SIP", elegir(trs), hot)
    sv = []
    for x in senales:
        b = ventana([tup(y) for y in m1.get(x["sym"], [])])
        i = next((k for k, y in enumerate(b) if y[0] == x["t"]), None)
        if i is None:
            log(f"  {x['sym']} {x['t'].strftime('%H:%M')} ET: sin vela SIP en el minuto de la senal")
            continue
        fill = x["fill"]                       # entrada estimada en vivo (gatillo IEX + $0.01)
        r = fill - x["stop"]
        if r <= 0 or b[i][2] < fill - SP.CFG["slip_in"]:
            log(f"  {x['sym']} {x['t'].strftime('%H:%M')} ET: SIP no llego al gatillo {fill - 0.01:.2f} (sin fill)")
            continue
        res = SP.salir(b, i, fill, x["stop"])
        pxA, pxB, j, why = res
        px = (pxA + pxB) / 2
        sh = int(min(SP.RIESGO / r, SP.CAP / fill))
        sv.append({**x, "fill": fill, "salA": pxA, "salB": pxB, "R": (px - fill) / r, "$": sh * (px - fill),
                   "sh": sh, "out": b[j][0], "why": why})
    informe(d, "sombra IEX", elegir(sv), hot)
    bt = {(x["sym"], x["t"]) for x in trs}
    vv = {(x["sym"], x["t"]) for x in senales}
    log(f"senales: en vivo {len(vv)}, backtest SIP {len(bt)}, coinciden {len(bt & vv)}; "
        f"solo vivo {sorted((s, t.strftime('%H:%M')) for s, t in vv - bt)}; "
        f"solo backtest {sorted((s, t.strftime('%H:%M')) for s, t in bt - vv)}")
    try:   # linea combinada v5 + segunda pierna (Lean 08/12); nunca frena el cierre
        import subprocess
        r = subprocess.run([sys.executable, "-u", str(HERE / "combo_v5_sp.py"), "--fecha", d], capture_output=True,
                           text=True, timeout=240)
        for ln in (r.stdout or "").splitlines()[-2:]:
            log(ln)
    except Exception as e:  # noqa: BLE001
        log("combo v5 + segunda pierna fallo:", type(e).__name__, str(e)[:150])


def main():
    global H
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", help="AAAA-MM-DD")
    a = ap.parse_args()
    base = load_env()
    H = headers()
    SP.H = H
    hoy = a.replay or now_et().date().isoformat()
    cal = get(base + "/v2/calendar", {"start": (date.fromisoformat(hoy) - timedelta(days=7)).isoformat(), "end": hoy})
    if not cal or cal[-1]["date"] != hoy:
        log(hoy, "no hay mercado; salgo")
        return
    log(f"bot segunda pierna (sp-) {'replay ' + hoy if a.replay else 'vivo ' + hoy}: paper sp- solo en las fechas de paper_sp_dias.txt")
    if a.replay:
        replay(base, hoy)
    else:
        vivo(base, hoy)


if __name__ == "__main__":
    main()
