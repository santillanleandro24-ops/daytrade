"""Bot REDDIT (shorts "gap y caida") en PAPER, cuenta Reddit PA34IWQOLVVB (prueba desde 19/11/2026). No toca nada de Jarvis.

Reglas (las del backtest + filtro del analisis de perdedores):
  - Solo si el regimen HMM de hoy es NERVIOSO (mismo calculo que regimen.py).
  - Desde 23/11: si QQQ abre con gap > 1.5% no se opera; las senales se anotan en sombra_gap.csv.
  - Mercado: QQQ abre con gap >= 0.1% (era 0.2% hasta el 18/11) y una vela de 5 min cierra debajo del VWAP antes de las 09:00 CT.
  - Accion (universo fijo de 29): gap >= 1%, pierde el VWAP antes de las 10:00 CT, retest fallido del VWAP
    (vela de 5 min que llega al VWAP, cierra debajo y en rojo).
  - Filtro nuevo: stop >= 0.8 ATR(5m). Riesgo entre 0.1% y 3% del precio.
  - Orden: bracket de venta en corto, entrada stop-limit (stop = minimo del retest - 0.01, limit = stop - 0.3%),
    stop loss = maximo del retest + 0.02, take profit 2R, DAY. Si no llena en 2 velas (10 min), se cancela.
  - Gestion: con +1R el stop pasa a breakeven. Sin entradas nuevas despues de las 11:30 CT. 14:45 CT cierra todo.
  - Puntaje 1-100 (puntaje.py, desde 23/11): se calcula y se anota en el journal, NO frena ningun trade.
  - Tamano: capital virtual $25k + (equity - equity inicial - trades manuales de manuales.csv), 2% de riesgo, nocional <= capital. Max 4 por dia, 1 por accion.
Datos en vivo: velas de 5 min feed IEX (como Jarvis); el VWAP con IEX puede diferir un poco del SIP del backtest.

Uso:  python -u live.py              (correrlo a las 08:25 CT; termina solo despues de las 14:45 CT)
      python -u live.py --dry-run    (todo igual pero sin mandar ordenes)
      python -u live.py --dry-run --forzar --sim-hasta 10:30   (prueba fuera de hora: evalua las velas hasta esa hora ET)
"""
import csv
import statistics as st
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "reddit"))
import regimen as RG  # noqa: E402  (datos de mercado con las keys de datos de Jarvis, solo lectura)
import alpaca_common as JC  # noqa: E402
import common as RC  # noqa: E402  (ordenes: SOLO cuenta Reddit PA34IWQOLVVB)
import puntaje as PJ  # noqa: E402  (puntaje short 1-100, solo informativo, desde 23/11)

ET, CT = ZoneInfo("America/New_York"), ZoneInfo("America/Chicago")
DRY = "--dry-run" in sys.argv
FORZAR = "--forzar" in sys.argv
SIM = sys.argv[sys.argv.index("--sim-hasta") + 1] if "--sim-hasta" in sys.argv else None
SYMS = ["QQQ", "AAPL", "MSFT", "NVDA", "AMD", "TSLA", "META", "AMZN", "GOOGL", "NFLX", "AVGO", "PLTR", "COIN", "MU",
        "INTC", "SMCI", "UBER", "SHOP", "BA", "JPM", "XOM", "MSTR", "SOFI", "PYPL", "BAC", "HOOD", "RBLX", "DKNG", "SNOW"]
CAP_BASE, RISK, MAX_DIA, MIN_ATR = 25_000.0, 0.02, 4, 0.8
# 23/11 (Lean): si QQQ abre con gap > 1.5% NO se opera; las senales se anotan en sombra_gap.csv (sombra_gap_eval.py).
# Backtest: esos dias 36 trades -0.10R -$1,723 (evita $6,054 de perdedores, deja afuera $4,331 de ganadores);
# en vivo 23/11 -$860. Regla de Lean: un filtro vale si los perdedores evitados suman mas que los ganadores perdidos.
BIG_GAP = 1.5
SHADOW_GAP = False
SHADOW_FILE = HERE / "sombra_gap.csv"
SHADOW_COLS = ["Fecha", "Ticker", "Hora retest ET", "Gatillo", "Stop", "Target", "Acciones", "Riesgo $", "Gap QQQ %",
               "Motivo", "Fill", "Hora fill CT", "Salida", "Hora salida CT", "Motivo salida", "R", "$", "Puntaje"]
JOURNAL = HERE / "journal_paper.csv"
BASE = None
REG = ""
BE_DONE = {}


def log(msg):
    line = f"[{datetime.now(CT):%H:%M:%S} CT] {msg}"
    print(line, flush=True)
    if not SIM:
        (HERE / "logs").mkdir(exist_ok=True)
        with (HERE / "logs" / f"{datetime.now(CT):%Y-%m-%d}.log").open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def et2ct(hm):
    return f"{int(hm[:2]) - 1:02d}:{hm[3:]}" if hm else ""


def iso2ct(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(CT).strftime("%H:%M:%S") if s else ""


def api(method, path, **kw):
    r = requests.request(method, f"{BASE}{path}", headers=RC.headers(), timeout=15, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path} -> {r.status_code} {r.text[:300]}")
    return r.json() if r.text else {}


def regimen_hoy():
    bars = RG.qqq_daily()
    c = np.array([b["c"] for b in bars]); h = np.array([b["h"] for b in bars]); l = np.array([b["l"] for b in bars])
    X = np.column_stack([np.diff(np.log(c)) * 100, np.log(np.log(h[1:] / l[1:]) * 100)])
    rng = np.random.default_rng(7)
    mu, var, A, pi, _ = max((RG.fit(X, rng) for _ in range(5)), key=lambda r: r[4])
    o = np.argsort(mu[:, 1]); mu, var, A, pi = mu[o], var[o], A[np.ix_(o, o)], pi[o]
    lb = RG.logpdf(X, mu, var)
    alpha, _ = RG.forward(np.exp(lb - lb.max(1, keepdims=True)), pi, A)
    today = datetime.now(CT).date().isoformat()
    a = alpha[-2] if bars[-1]["t"][:10] == today else alpha[-1]      # nunca usar la vela de hoy
    p = a @ A
    return RG.NAMES[int(p.argmax())], p


def prev_closes(day):
    end = (datetime.now(timezone.utc) - timedelta(minutes=16)).isoformat()
    start = (datetime.fromisoformat(day) - timedelta(days=10)).date().isoformat()
    r = requests.get(f"{JC.DATA_URL}/v2/stocks/bars", headers=JC.headers(), timeout=15,
                     params={"symbols": ",".join(SYMS), "timeframe": "1Day", "start": start, "end": end,
                             "feed": "sip", "adjustment": "raw", "limit": 10000})
    r.raise_for_status()
    out = {}
    for s, bs in (r.json().get("bars") or {}).items():
        prev = [b for b in bs if b["t"][:10] < day]
        if prev:
            out[s] = prev[-1]["c"]
    return out


def bars5(day, hasta=None):
    """Velas de 5 min IEX de hoy desde 09:30 ET, solo las ya cerradas, con VWAP acumulado."""
    now = datetime.now(ET)
    hasta = hasta or SIM or now.strftime("%H:%M")
    out, tok = {}, None
    while True:
        start = datetime.fromisoformat(f"{day}T09:30:00").replace(tzinfo=ET).isoformat()
        p = {"symbols": ",".join(SYMS), "timeframe": "5Min", "start": start, "feed": "iex",
             "limit": 10000}
        if tok:
            p["page_token"] = tok
        r = requests.get(f"{JC.DATA_URL}/v2/stocks/bars", headers=JC.headers(), params=p, timeout=15)
        r.raise_for_status()
        j = r.json()
        for s, bs in (j.get("bars") or {}).items():
            for b in bs:
                t = datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(ET)
                hm, fin = t.strftime("%H:%M"), (t + timedelta(minutes=5)).strftime("%H:%M")
                if "09:30" <= hm < "16:00" and fin <= hasta:
                    out.setdefault(s, []).append({"t": hm, "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b["v"]})
        tok = j.get("next_page_token")
        if not tok:
            break
    for bs in out.values():
        pv = vol = 0.0
        for b in bs:
            pv += (b["h"] + b["l"] + b["c"]) / 3 * b["v"]; vol += b["v"]
            b["vw"] = pv / vol if vol else b["c"]
    return out


def qqq_ok(bs, prev_c):
    return bool(bs) and bs[0]["o"] >= prev_c * 1.001 and any(b["c"] < b["vw"] and b["t"] < "10:00" for b in bs)


def last_retest(bs, prev_c):
    """Si la ULTIMA vela cerrada es un retest fallido valido, devuelve el plan; si no, None."""
    if len(bs) < 2 or bs[0]["o"] < prev_c * 1.01:
        return None
    lost = next((j for j, b in enumerate(bs) if b["c"] < b["vw"] and b["t"] < "11:00"), None)
    i = len(bs) - 1
    if lost is None or i <= lost:
        return None
    b = bs[i]
    if b["t"] >= "12:25":
        return None
    atr = st.mean(x["h"] - x["l"] for x in bs[max(0, i - 11):i + 1])
    if not (b["h"] >= b["vw"] - 0.1 * atr and b["c"] < b["vw"] and b["c"] < b["o"]):
        return None
    trig, stop = round(b["l"] - 0.01, 2), round(b["h"] + 0.02, 2)
    risk = stop - trig
    if not (trig * 0.001 <= risk <= trig * 0.03):
        return {"skip": f"riesgo {risk:.2f} fuera de 0.1%-3%"}
    if risk / atr < MIN_ATR:
        return {"skip": f"stop {risk / atr:.2f} ATR < {MIN_ATR}"}
    motivo = (f"Gap {(bs[0]['o'] / prev_c - 1) * 100:.1f}% (abrio {bs[0]['o']:.2f} vs cierre {prev_c:.2f}); perdio VWAP "
              f"{et2ct(bs[lost]['t'])} CT; retest fallido {et2ct(b['t'])} CT (max {b['h']:.2f} vs VWAP {b['vw']:.2f}, "
              f"cerro {b['c']:.2f} en rojo); stop {risk / atr:.2f} ATR")
    return {"t": b["t"], "motivo": motivo, "trig": trig, "stop": stop, "risk": risk, "atr_mult": risk / atr,
            "tgt": round(trig - 2 * risk, 2), "gap": (bs[0]["o"] / prev_c - 1) * 100, "vw": b["vw"]}


def manual_pnl():
    """Suma de los trades manuales de Lean en esta cuenta (manuales.csv): no cuentan para el capital del bot."""
    f = HERE / "manuales.csv"
    if not f.exists():
        return 0.0
    return sum(float(r["Resultado $"] or 0) for r in csv.DictReader(f.open(encoding="utf-8")))


def capital():
    a = RC.verify_account(BASE)
    return CAP_BASE + (float(a["equity"]) - RC.START_EQUITY) - manual_pnl()


def send(sym, plan):
    asset = api("GET", f"/v2/assets/{sym}")
    if not (asset.get("shortable") and asset.get("easy_to_borrow")):
        log(f"{sym}: no se puede shortear (shortable={asset.get('shortable')}, ETB={asset.get('easy_to_borrow')}). Descartado.")
        return None
    cap = capital()
    qty = int(min(cap * RISK / plan["risk"], cap / plan["trig"]))
    if qty < 1:
        return None
    lim = round(plan["trig"] * 0.997, 2)
    body = {"symbol": sym, "qty": str(qty), "side": "sell", "type": "stop_limit", "time_in_force": "day",
            "stop_price": f"{plan['trig']}", "limit_price": f"{lim}", "order_class": "bracket",
            "take_profit": {"limit_price": f"{plan['tgt']}"}, "stop_loss": {"stop_price": f"{plan['stop']}"},
            "client_order_id": f"sg-{sym}-{datetime.now(ET):%Y%m%d%H%M%S}"}
    usd = qty * plan["risk"]
    plan["cap"] = cap
    log(f"MOTIVO {sym}: {plan['motivo']}")
    log(f"SENAL SHORT {sym}: retest {et2ct(plan['t'])} CT | gatillo {plan['trig']} | stop {plan['stop']} | target {plan['tgt']} | "
        f"{qty} acc | riesgo ${usd:,.0f} (2% de ${cap:,.0f}) | stop {plan['atr_mult']:.2f} ATR | gap {plan['gap']:.1f}%")
    if SHADOW_GAP:
        new = not SHADOW_FILE.exists()
        with SHADOW_FILE.open("a", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=SHADOW_COLS)
            if new:
                w.writeheader()
            w.writerow({"Fecha": datetime.now(ET).date().isoformat(), "Ticker": sym, "Hora retest ET": plan["t"],
                        "Gatillo": plan["trig"], "Stop": plan["stop"], "Target": plan["tgt"], "Acciones": qty,
                        "Riesgo $": round(usd, 2), "Gap QQQ %": round(plan.get("qqq_gap", 0), 2), "Motivo": plan["motivo"],
                        "Puntaje": plan.get("puntaje", "")})
        log(f"  SOMBRA (gap QQQ > {BIG_GAP}%): NO se envia, anotada en {SHADOW_FILE.name}")
        return {"id": None, "qty": qty, **plan}
    if DRY:
        log("  (dry-run: no se envia)")
        return {"id": None, "qty": qty, **plan}
    o = api("POST", "/v2/orders", json=body)
    log(f"  ORDEN ENVIADA {sym} id {o['id'][:8]} estado {o['status']}")
    return {"id": o["id"], "qty": qty, "sent": datetime.now(timezone.utc), **plan}


def jrow(day, sym, o, **kw):
    base = {"Fecha": day, "Regimen": REG, "Ticker": sym, "Lado": "SHORT", "Hora senal CT": et2ct(o["t"]),
            "Motivo entrada": o.get("motivo", ""), "Gatillo venta": o["trig"], "Stop inicial": o["stop"],
            "Target": o["tgt"], "Acciones": o["qty"], "Riesgo $": f"{o['qty'] * o['risk']:.0f}",
            "Capital $": f"{o.get('cap', 0):.0f}", "Hora entrada CT": "", "Precio entrada (venta)": "",
            "Stop a breakeven CT": "", "Stop final": o["stop"], "Hora salida CT": "", "Precio salida (recompra)": "",
            "Motivo salida": "", "R": "", "$": "", "Order id": (o.get("id") or "")[:8],
            "Puntaje": o.get("puntaje", ""), "Detalle puntaje": o.get("pdet", ""), "Catalizador": "No verificado (0)"}
    base.update(kw)
    journal_row(base)


def journal_row(row):
    new = not JOURNAL.exists()
    with JOURNAL.open("a", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def finalizar(day, sym, o):
    """Escribe la fila completa del journal de un trade (una sola vez)."""
    if o.get("done") or not o.get("id"):
        return
    full = api("GET", f"/v2/orders/{o['id']}", params={"nested": "true"})
    if not full.get("filled_at"):
        jrow(day, sym, o, **{"Motivo salida": "no lleno"})
        o["done"] = True
        return
    fill = float(full["filled_avg_price"])
    acts = api("GET", "/v2/orders", params={"status": "closed", "symbols": sym, "after": full["filled_at"],
                                            "limit": 50, "direction": "asc"})
    buy = sorted((a for a in acts if a["side"] == "buy" and a.get("filled_at")), key=lambda a: a["filled_at"])
    if not buy:
        return                                   # todavia abierta
    x = buy[0]
    ex, tex = float(x["filled_avg_price"]), x["filled_at"]
    be = BE_DONE.get(sym, "")
    why = {"limit": "target", "stop": "breakeven" if be else "stop"}.get(x["type"], "cierre 14:45 CT")
    risk = o["stop"] - fill
    r = (fill - ex) / risk if risk > 0 else 0.0
    usd = (fill - ex) * float(full["filled_qty"])
    jrow(day, sym, o, **{"Acciones": full["filled_qty"], "Hora entrada CT": iso2ct(full["filled_at"]),
                         "Precio entrada (venta)": fill, "Riesgo $": f"{risk * float(full['filled_qty']):.0f}",
                         "Stop a breakeven CT": be, "Stop final": f"{fill:.2f}" if be else o["stop"],
                         "Hora salida CT": iso2ct(tex), "Precio salida (recompra)": ex, "Motivo salida": why,
                         "R": f"{r:+.2f}", "$": f"{usd:+.2f}"})
    log(f"SALIO {sym}: recompre a {ex:.2f} a las {iso2ct(tex)} CT ({why}) | entrada {fill:.2f} | {r:+.2f}R ${usd:+,.0f}")
    o["done"] = True


def cerrar_dia(day, orders):
    if not DRY:
        try:
            api("DELETE", "/v2/orders")
            api("DELETE", "/v2/positions")
        except RuntimeError as e:
            log(f"aviso al cerrar: {e}")
        time.sleep(5)
    for sym, o in orders.items():
        finalizar(day, sym, o)


def main():
    global BASE
    JC.load_env()
    BASE = RC.load_env()
    a = RC.verify_account(BASE)
    day = datetime.now(ET).date().isoformat()
    log(f"Cuenta {a['account_number']} (paper Reddit) equity ${float(a['equity']):,.2f} | capital virtual ${capital():,.0f}"
        f"{' | DRY-RUN' if DRY else ''}")
    global REG
    reg, p = regimen_hoy()
    REG = reg
    log(f"Regimen hoy: {reg} ({' | '.join(f'{n} {x * 100:.0f}%' for n, x in zip(RG.NAMES, p))})")
    if reg != "NERVIOSO" and not FORZAR:
        log("No es NERVIOSO: hoy no se opera esta estrategia. Fin.")
        return
    pc = prev_closes(day)
    orders, seen, state = {}, set(), {"mkt": False, "sim_i": 0}
    while True:
        try:
            if tick(day, pc, orders, seen, state):
                return
        except Exception as e:  # noqa: BLE001
            log(f"ERROR (sigo): {e}")
        if SIM is None:
            time.sleep(60)


def tick(day, pc, orders, seen, state):
    """Una vuelta del loop. Devuelve True cuando el dia termino."""
    now = datetime.now(CT).strftime("%H:%M")
    if SIM is None and now < "08:35":
        return False
    if SIM:
        steps = [f"{h:02d}:{m:02d}" for h in range(9, 13) for m in range(0, 60, 5)]
        steps = [x for x in steps if "09:40" <= x <= SIM]
        hasta = steps[state["sim_i"]] if state["sim_i"] < len(steps) else SIM
        state["sim_i"] += 1
        bs = bars5(day, hasta)
        now_et = hasta
    else:
        bs = bars5(day)
        now_et = datetime.now(ET).strftime("%H:%M")
    if not state["mkt"]:
        state["mkt"] = qqq_ok(bs.get("QQQ", []), pc.get("QQQ", 1e9))
        if state["mkt"]:
            log("Filtro de mercado OK: QQQ con gap arriba y perdio el VWAP.")
            global SHADOW_GAP
            qg = (bs["QQQ"][0]["o"] / pc["QQQ"] - 1) * 100
            state["qqq_gap"] = qg
            if qg > BIG_GAP:
                SHADOW_GAP = True
                log(f"QQQ gap {qg:+.2f}% > {BIG_GAP}%: hoy NO se opera (regla 23/11). Las senales van a la sombra.")
        elif now_et >= "10:00":
            log("QQQ no hizo gap y caida antes de las 09:00 CT: hoy no hay trades. Fin.")
            return True
    if state["mkt"] and now_et < "12:30":
        for s in SYMS:
            if s in orders or s not in pc or len(orders) >= MAX_DIA:
                continue
            b = bs.get(s, [])
            key = (s, b[-1]["t"]) if b else None
            if not key or key in seen:
                continue
            seen.add(key)
            plan = last_retest(b, pc[s])
            if plan and "skip" in plan:
                log(f"{s}: retest {b[-1]['t']} ET descartado ({plan['skip']})")
            elif plan:
                q = bs["QQQ"][-1]
                plan["qqq_gap"] = (bs['QQQ'][0]['o'] / pc['QQQ'] - 1) * 100
                plan["motivo"] += (f"; QQQ gap {plan['qqq_gap']:+.2f}%"
                                   f"{' (SOMBRA: no se opera)' if SHADOW_GAP else ''}, "
                                   f"{(q['c'] / bs['QQQ'][0]['o'] - 1) * 100:+.2f}% desde la apertura, "
                                   f"{'debajo' if q['c'] < q['vw'] else 'arriba'} de su VWAP")
                plan["puntaje"], plan["pdet"] = PJ.score(b, bs["QQQ"], len(b) - 1, pc[s], plan["trig"], plan["tgt"])
                log(f"PUNTAJE {s}: {plan['puntaje']} ({PJ.banda(plan['puntaje'])}) | {plan['pdet']}")
                o = send(s, plan)
                if o:
                    orders[s] = o
    if SIM:
        if now_et >= SIM:
            log(f"Simulacion hasta {SIM} ET terminada: {len(orders)} senales.")
            return True
        return False
    # gestion: cancelar entradas viejas, breakeven en +1R
    for s, o in list(orders.items()):
        if not o.get("id"):
            continue
        full = api("GET", f"/v2/orders/{o['id']}", params={"nested": "true"})
        if not full.get("filled_at"):
            if full["status"] in ("new", "accepted", "pending_new", "rejected", "canceled", "expired") and (
                    full["status"] in ("rejected", "canceled", "expired")
                    or datetime.now(timezone.utc) - o["sent"] > timedelta(minutes=10) or now >= "11:30"):
                if full["status"] not in ("rejected", "canceled", "expired"):
                    api("DELETE", f"/v2/orders/{o['id']}")
                log(f"{s}: entrada {full['status'] if full['status'] == 'rejected' else 'cancelada'} "
                    f"(no lleno en 10 min / 11:30); puede volver a dar senal en otro retest")
                jrow(day, s, o, **{"Motivo salida": f"no lleno ({full['status']})"})
                del orders[s]
            continue
        if o.get("done"):
            continue
        pos = requests.get(f"{BASE}/v2/positions/{s}", headers=RC.headers(), timeout=10)
        if pos.status_code == 404 and o.get("fill_logged"):
            finalizar(day, s, o)
            continue
        if s in BE_DONE:
            continue
        fill = float(full["filled_avg_price"])
        if not o.get("fill_logged"):
            o["fill_logged"] = True
            log(f"ENTRO {s}: vendi en corto {full['filled_qty']} a {fill:.2f} a las {iso2ct(full['filled_at'])} CT | "
                f"stop {o['stop']} | target {o['tgt']}")
        lows = [x["l"] for x in bs.get(s, []) if x["t"] >= datetime.fromisoformat(
            full["filled_at"].replace("Z", "+00:00")).astimezone(ET).strftime("%H:%M")]
        try:
            q = requests.get(f"{JC.DATA_URL}/v2/stocks/{s}/trades/latest", headers=JC.headers(),
                             params={"feed": "iex"}, timeout=10).json()["trade"]["p"]
            lows.append(q)
        except Exception:
            pass
        if lows and fill - min(lows) >= o["risk"]:
            leg = next((l for l in full.get("legs") or [] if l["type"] == "stop" and l["status"] in ("new", "held", "accepted")), None)
            if leg:
                api("PATCH", f"/v2/orders/{leg['id']}", json={"stop_price": f"{fill:.2f}"})
                BE_DONE[s] = datetime.now(CT).strftime("%H:%M:%S")
                log(f"{s}: +1R alcanzado, stop a breakeven {fill:.2f}")
    if now >= "14:45":
        log("14:45 CT: cierro todo y escribo el journal.")
        cerrar_dia(day, orders)
        return True
    return False


if __name__ == "__main__":
    main()
