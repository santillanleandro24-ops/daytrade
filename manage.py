"""Gestion de posiciones abiertas (Alpaca PAPER por defecto; LIVE con --live). Corre en loop cada 60s mientras haya posiciones
o entradas pendientes del journal.

Reglas por posicion (R = (precio - fill) / (fill - stop inicial del journal)):
  - Cierre: vela 5m (cerrada despues de la entrada) cierra debajo del VWAP con volumen
    mayor al promedio de las 5 velas anteriores -> cancela las piernas y cierra a mercado.
  - +1R:   stop a breakeven (fill).
  - +1.5R: stop 1c debajo del ultimo higher low en velas de 1m.
  - 11:30 CT: cancela entradas del journal que no llenaron.
  - Lock: con pico >= +1R y pico de ganancia >= 1% del equity, el stop asegura el 50% del pico (velas 1m).
          En prueba (06/11): tambien con pico de ganancia >= $400 aunque no llegue a +1R.
  - El stop nunca baja. Se mueve con replace (PATCH) de la orden stop hija del bracket.
  - 14:45 CT: flatten.py --force y termina.
Al cerrarse cada trade completa en journal.csv: Precio salida, Hora salida, Resultado R, Motivo salida.

Uso:
  python manage.py                      # real
  python manage.py --dry-run            # lee posiciones reales, no toca nada
  python manage.py --simulate CCC 7.60 7.50 7.90 [--sim-qty 100] [--sim-entry 11:30]
                                        # posicion simulada con datos reales (implica --dry-run)
"""
import argparse
import math
import subprocess
import sys
import time as time_mod
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import requests

from alpaca_common import HERE, LIVE, MODE, headers, horarios_del_dia, load_env, trading_equity, verify_account
from analyze import completed, get_bars, vwap
from journal import read_rows, write_rows
from order import last_trade, px

CT = ZoneInfo("America/Chicago")
ET = ZoneInfo("America/New_York")
INTERVAL_S = 60
BE_R = 1.0
TRAIL_R = 1.5
VOL_AVG_N = 5
FLATTEN_AT = time(14, 45)
ENTRY_CUTOFF = time(11, 30)
VWAP_EXIT = False  # apagada por defecto (RITM 23/10); se evalua igual "en sombra" y se anota en el journal
LOCK_MIN_PCT = 0.01  # lock activo cuando el pico de ganancia >= 1% del equity...
LOCK_MIN_R = 1.0     # ...y el pico llego a +1R (antes, el trade respira; simulacion 28/10)
LOCK_KEEP = 0.50     # el stop asegura este % del pico (nunca devolver mas del 50%)
LOCK_USD = 400.0     # EN PRUEBA desde 06/11 hasta ~30 trades: con pico >= $400 el lock se activa aunque
                     # no haya llegado a +1R (caso LUNR 06/11: +$487 a +0.96R y termino en stop).
                     # Backtest 23 trades: +$769, no frena ganadores. Evaluar a los 30 trades.
TIME_STOP_MIN = 90   # trade que no llego a +1R en 90 min: se vende cuando vuelve a 0 (ganadores pasados: +1R en <=85 min)
NERV_TP_R = 0.5      # EN PRUEBA desde 30/11 (pedido de Lean 26/11), SOLO PAPER: en dias NERVIOSO (regimen_diario.csv)
                     # el target del bracket se mueve a +0.5R y se vende todo ahi (sin salida por tiempo).
                     # Backtest 27 trades nerviosos: ganadores 11 -> 17, -2.50R -> -1.50R, -$235 -> +$799.
                     # sombra_05r.py anota despues del cierre como habria terminado con el plan normal.
NERV_REASON = f"Target +{NERV_TP_R}R (nervioso)"
NERV_MODE = False    # se decide en main(): paper y regimen de hoy == NERVIOSO
FINAL = ("filled", "canceled", "expired", "rejected", "replaced")


def regimen_hoy():
    """Regimen del dia segun regimen_diario.csv (lo escribe regimen.py a las 08:00), o None."""
    import csv
    hoy = datetime.now(CT).date().isoformat()
    try:
        with (HERE / "regimen_diario.csv").open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                if r["Fecha"] == hoy:
                    return r["Regimen"]
    except FileNotFoundError:
        pass
    return None


# ---------- Alpaca ----------

def api(method, base, path, **kw):
    r = requests.request(method, f"{base}{path}", headers=headers(), timeout=15, **kw)
    r.raise_for_status()
    return r.json() if r.content else None


def get_order(base, oid):
    return api("GET", base, f"/v2/orders/{oid}", params={"nested": "true"})


def stop_leg(base, parent_id, sym):
    """Orden stop hija activa. Busca primero por el padre del journal y si no, en las abiertas del simbolo."""
    cands = []
    if parent_id:
        try:
            cands = get_order(base, parent_id).get("legs") or []
        except requests.HTTPError:
            pass
    if not any(o["status"] not in FINAL for o in cands):
        cands = api("GET", base, "/v2/orders", params={"status": "open", "symbols": sym, "nested": "false"})
    for o in cands:
        if o["side"] == "sell" and o["type"] in ("stop", "stop_limit") and o["status"] not in FINAL:
            return o
    return None


def tp_leg(base, parent_id, sym):
    """Orden limit de venta (take profit) activa del bracket, o None."""
    cands = []
    if parent_id:
        try:
            cands = get_order(base, parent_id).get("legs") or []
        except requests.HTTPError:
            pass
    if not any(o["status"] not in FINAL for o in cands):
        cands = api("GET", base, "/v2/orders", params={"status": "open", "symbols": sym, "nested": "false"})
    for o in cands:
        if o["side"] == "sell" and o["type"] == "limit" and o["status"] not in FINAL:
            return o
    return None


def sell_fills_since(base, sym, since):
    acts = api("GET", base, "/v2/account/activities/FILL",
               params={"after": since.isoformat(), "direction": "asc", "page_size": 100})
    return [a for a in acts if a["symbol"] == sym and a["side"].startswith("sell")]


# ---------- Senales ----------

def pivot_higher_low(bars):
    """Ultimo minimo local que es mas alto que el minimo local anterior (o None)."""
    piv = [bars[i]["l"] for i in range(1, len(bars) - 1)
           if bars[i]["l"] < bars[i - 1]["l"] and bars[i]["l"] <= bars[i + 1]["l"]]
    return piv[-1] if len(piv) >= 2 and piv[-1] > piv[-2] else None


def vwap_exit(rth1, c5, entry_t):
    """(bool, detalle) segun la ultima vela 5m cerrada despues de la entrada."""
    if len(c5) < VOL_AVG_N + 1:
        return False, "pocas velas 5m"
    last = c5[-1]
    end = last["t"] + timedelta(minutes=5)
    if end <= entry_t:
        return False, "sin vela 5m cerrada post-entrada"
    vw = vwap([b for b in rth1 if b["t"] < end])
    avg = sum(b["v"] for b in c5[-VOL_AVG_N - 1:-1]) / VOL_AVG_N
    hit = vw is not None and last["c"] < vw and last["v"] > avg
    return hit, f"5m {last['t']:%H:%M}ET c={last['c']:.2f} vwap={f'{vw:.2f}' if vw else 'n/a'} vol={last['v']} avg5={avg:.0f}"


# ---------- Journal ----------

def open_row_idx(rows, sym):
    for i in range(len(rows) - 1, -1, -1):
        if rows[i]["Ticker"] == sym and not rows[i]["Motivo salida"]:
            return i
    return None


def entry_time(row):
    try:
        hhmmss = row["Hora orden"].split()[0]
        return datetime.combine(datetime.fromisoformat(row["Fecha"]).date(), time.fromisoformat(hhmmss), CT)
    except (ValueError, KeyError, IndexError):
        return datetime.now(CT).replace(hour=8, minute=30, second=0, microsecond=0)


_FILL_T = {}


def fill_time(base, row):
    """Hora real del fill de la entrada (filled_at de Alpaca). Fix 25/11 (HPQ): antes se usaba la hora de envio
    ("Hora orden"); una limit que tardo 5 min en llenar tomo como pico un maximo previo al fill y subio el stop a
    breakeven al instante. Si no se puede leer, vuelve a la hora de envio."""
    oid = row.get("Order ID")
    if oid and oid not in _FILL_T:
        try:
            fa = get_order(base, oid).get("filled_at")
            if fa:
                _FILL_T[oid] = datetime.fromisoformat(fa.replace("Z", "+00:00")).astimezone(CT)
        except requests.RequestException:
            pass
    return _FILL_T.get(oid) or entry_time(row)


def r_of(price, entry, init_stop):
    risk = entry - init_stop
    return (price - entry) / risk if risk > 0 else None


def record_shadow(sym, text, dry):
    """Anota la primera senal de salida VWAP en sombra en la fila abierta del journal."""
    rows = read_rows()
    i = open_row_idx(rows, sym)
    if i is None or rows[i]["Sombra VWAP"]:
        return False
    rows[i]["Sombra VWAP"] = text
    if not dry:
        write_rows(rows)
    return True


def close_row(row, price, when, reason):
    entry = float(row["Fill entrada"] or row["Entrada plan"])
    r = r_of(price, entry, float(row["Stop"]))
    row.update({"Precio salida": f"{price:.2f}", "Hora salida": f"{when:%H:%M:%S} CT",
                "Resultado R": f"{r:+.2f}" if r is not None else "", "Motivo salida": reason,
                # Solo una salida que manage.py/bracket no explica (venta manual) cuenta como fuera de plan.
                "Salida según plan": "No" if reason.startswith("Cierre manual") else "Sí",
                "Sombra VWAP": row.get("Sombra VWAP") or "No se activó"})


def reconcile(base, positions, reasons, dry):
    """Completa Fill de entradas y la salida de trades ya cerrados. Devuelve n entradas pendientes."""
    rows, changed, pending = read_rows(), False, 0
    held = {p["symbol"] for p in positions}
    for row in rows:
        if row["Motivo salida"] or not row["Order ID"]:
            continue
        try:
            parent = get_order(base, row["Order ID"])
        except requests.HTTPError:
            continue
        if parent.get("filled_avg_price") and not row["Fill entrada"]:
            row["Fill entrada"], changed = f"{float(parent['filled_avg_price']):.2f}", True
        if parent["status"] in ("canceled", "expired", "rejected") and not float(parent["filled_qty"] or 0):
            row["Motivo salida"], changed = f"Sin fill ({parent['status']})", True
            continue
        if parent["status"] != "filled":
            pending += 1
            continue
        if row["Ticker"] in held:
            continue
        legs = [l for l in parent.get("legs") or [] if l["status"] == "filled"]
        if legs:
            leg = legs[0]
            price = float(leg["filled_avg_price"])
            when = datetime.fromisoformat(leg["filled_at"].replace("Z", "+00:00")).astimezone(CT)
            if leg["type"] == "limit":
                # target movido a +0.5R en dia nervioso: el limit quedo debajo del target del plan
                reason = NERV_REASON if float(leg["limit_price"]) < float(row["Target"]) - 0.005 else "Target"
            elif abs(float(leg["stop_price"]) - float(row["Stop"])) < 0.005:
                reason = "Stop"
            else:
                reason = f"Stop movido ({float(leg['stop_price']):.2f})"
        else:
            since = datetime.fromisoformat(parent["filled_at"].replace("Z", "+00:00"))
            sells = sell_fills_since(base, row["Ticker"], since)
            if not sells:
                continue
            qty = sum(float(s["qty"]) for s in sells)
            price = sum(float(s["qty"]) * float(s["price"]) for s in sells) / qty
            when = datetime.fromisoformat(sells[-1]["transaction_time"].replace("Z", "+00:00")).astimezone(CT)
            reason = reasons.get(row["Ticker"], "Cierre manual/flatten")
        close_row(row, price, when, reason)
        changed = True
        print(f"  Journal: {row['Ticker']} salida {row['Precio salida']} {row['Hora salida']} "
              f"{row['Resultado R']}R  [{reason}]")
    if changed and not dry:
        write_rows(rows)
    return pending


# ---------- Ciclo ----------

def manage_one(base, pos, mkt, dry, reasons):
    """Aplica las reglas a una posicion. Devuelve (accion, cerrada)."""
    sym, price, entry, init_stop = pos["sym"], pos["price"], pos["entry"], pos["init_stop"]
    r = r_of(price, entry, init_stop)
    leg = pos["leg"]
    cur = float(leg["stop_price"]) if leg else None
    tag = "[dry] " if dry else ""

    def close_now(reason, detail):
        """Cancela las piernas del bracket y cierra a mercado."""
        reasons[sym] = reason
        if not dry:
            for o in api("GET", base, "/v2/orders", params={"status": "open", "symbols": sym}):
                api("DELETE", base, f"/v2/orders/{o['id']}")
            time_mod.sleep(1)
            api("DELETE", base, f"/v2/positions/{sym}")
        return r, cur, f"{tag}CERRAR: {detail}", True

    # 1) Salida por VWAP: activa con --vwap-exit. Si esta apagada se evalua igual y se anota
    #    en el journal ("Sombra VWAP") la primera vez que se hubiera disparado, sin cerrar nada.
    hit, detail = vwap_exit(mkt["rth1"], mkt["c5"], pos["entry_t"])
    if hit and not VWAP_EXIT:
        c = mkt["c5"][-1]
        shadow = f"{(c['t'] + timedelta(minutes=5)).astimezone(CT):%H:%M} CT @ {c['c']:.2f} ({r_of(c['c'], entry, init_stop):+.2f}R)"
        if record_shadow(sym, shadow, dry):
            print(f"  [sombra] la salida VWAP se hubiera disparado: {shadow}")
        hit = False
    if hit:
        return close_now("VWAP 5m", detail)

    if r is None:
        return r, cur, "R no calculable (fill <= stop inicial)", False
    if leg is None:
        return r, cur, "AVISO: sin orden stop activa", False

    # 2) Stop: breakeven / lock de ganancia / higher low; nunca bajar.
    # El pico es el maximo de las velas 1m desde la entrada (no solo el ultimo precio),
    # asi un toque entre dos revisiones tambien cuenta.
    entry_min = pos["entry_t"].replace(second=0, microsecond=0)
    peak = max([price] + [b["h"] for b in mkt["rth1"] if b["t"] >= entry_min])
    peak_r = r_of(peak, entry, init_stop)
    peak_usd = (peak - entry) * pos["qty"]
    # Dia NERVIOSO (solo paper, en prueba): vender todo en +0.5R. Mueve el limit del bracket; si el precio
    # ya esta en el nivel, vende a mercado.
    if NERV_MODE:
        tp = px(entry + NERV_TP_R * (entry - init_stop))
        if price >= tp:
            return close_now(NERV_REASON, f"precio {price:.2f} >= +{NERV_TP_R}R {tp:.2f} (dia nervioso)")
        tl = pos.get("tp_leg")
        if tl and abs(float(tl["limit_price"]) - tp) > 0.004:
            if not dry:
                try:
                    pos["tp_leg"] = api("PATCH", base, f"/v2/orders/{tl['id']}", json={"limit_price": f"{tp}"})
                except requests.HTTPError as e:
                    return r, cur, f"ERROR al mover target a {tp:.2f}: {e.response.status_code} {e.response.text[:80]}", False
            else:
                pos["tp_leg"] = {**tl, "limit_price": str(tp)}
            return r, cur, f"{tag}TARGET {float(tl['limit_price']):.2f} -> {tp:.2f} (+{NERV_TP_R}R, dia nervioso)", False
    # Tiempo: si en TIME_STOP_MIN nunca llego a +1R y vuelve a la entrada, salir en 0 (no en dia nervioso).
    held = (pos.get("now") or datetime.now(CT)) - pos["entry_t"]
    if not NERV_MODE and peak_r < BE_R and held >= timedelta(minutes=TIME_STOP_MIN) and price >= entry:
        return close_now(f"Tiempo {TIME_STOP_MIN} min",
                         f"{held.total_seconds() / 60:.0f} min sin llegar a +1R, precio {price:.2f} >= entrada {entry:.2f}")

    cands, lock = [], None
    if peak_r >= BE_R:
        cands.append((px(entry), "breakeven"))
    lock_r = peak_r >= LOCK_MIN_R and peak_usd >= LOCK_MIN_PCT * pos["equity"]
    lock_usd = peak_usd >= LOCK_USD  # en prueba desde 06/11 (ver LOCK_USD)
    if lock_r or lock_usd:
        lock_name = f"Lock {LOCK_KEEP:.0%}" if lock_r else f"Lock ${LOCK_USD:,.0f}"
        keep = peak_usd * LOCK_KEEP
        lock = math.ceil((entry + keep / pos["qty"]) * 100) / 100
        # Si el precio ya esta en el nivel del lock, no hay lugar para un stop: vender ya.
        if price <= lock:
            return close_now(lock_name,
                             f"precio {price:.2f} <= lock {lock:.2f} (pico +${peak_usd:,.0f})")
        cands.append((lock, f"{lock_name}: asegura +${keep:,.0f} ({LOCK_KEEP:.0%} del pico +${peak_usd:,.0f})"))
    if peak_r >= TRAIL_R:
        hl = pivot_higher_low(mkt["c1"])
        if hl is not None:
            cands.append((px(hl - 0.01), f"HL 1m {hl:.2f}"))
    cands = [(s, why) for s, why in cands if s > cur + 0.004]
    too_high = [(s, why) for s, why in cands if s >= price]
    cands = [c for c in cands if c not in too_high]
    if not cands:
        note = f"stop candidato {too_high[0][0]:.2f} >= precio, sin cambio" if too_high else "sin cambio"
        return r, cur, note, False
    new, why = max(cands)
    if not dry:
        try:
            pos["leg"] = api("PATCH", base, f"/v2/orders/{leg['id']}", json={"stop_price": f"{new}"})
        except requests.HTTPError as e:
            # Alpaca rechaza un stop pegado al bid. Si era el lock, se respeta igual vendiendo.
            if new == lock:
                return close_now(lock_name, f"stop {new:.2f} rechazado ({e.response.status_code}), "
                                                          f"cierro a mercado para asegurar")
            return r, cur, f"ERROR al mover stop a {new:.2f}: {e.response.status_code} {e.response.text[:80]}", False
    else:
        pos["leg"] = {**leg, "stop_price": str(new)}
    return r, cur, f"{tag}STOP {cur:.2f} -> {new:.2f} ({why})", False


def market_data(syms):
    now = datetime.now(ET)
    open_ = datetime.combine(now.date(), time(9, 30), ET)
    out = {}
    bars = {tf: get_bars(syms, tf, open_, now) for tf in ("1Min", "5Min")}
    for s in syms:
        out[s] = {"rth1": bars["1Min"][s], "c1": completed(bars["1Min"][s], 1, now),
                  "c5": completed(bars["5Min"][s], 5, now)}
    return out


def real_positions(base, rows):
    out = []
    for p in api("GET", base, "/v2/positions"):
        sym = p["symbol"]
        i = open_row_idx(rows, sym)
        if i is None:
            out.append({"sym": sym, "untracked": True, "price": float(p["current_price"])})
            continue
        row = rows[i]
        out.append({"sym": sym, "qty": float(p["qty"]), "entry": float(p["avg_entry_price"]),
                    "init_stop": float(row["Stop"]), "target": float(row["Target"]),
                    "entry_t": fill_time(base, row), "leg": stop_leg(base, row["Order ID"], sym),
                    "tp_leg": tp_leg(base, row["Order ID"], sym) if NERV_MODE else None})
    return out


def cancel_pending_entries(base, dry):
    """Pasado el corte de entradas, cancela las ordenes de entrada del journal que no llenaron."""
    for row in read_rows():
        if row["Motivo salida"] or not row["Order ID"]:
            continue
        try:
            parent = get_order(base, row["Order ID"])
        except requests.HTTPError:
            continue
        if parent["status"] not in FINAL and parent["status"] != "partially_filled":
            print(f"  {'[dry] ' if dry else ''}Corte {ENTRY_CUTOFF:%H:%M} CT: cancelo entrada sin fill {row['Ticker']}")
            if not dry:
                api("DELETE", base, f"/v2/orders/{parent['id']}")


def run_flatten(dry):
    if dry:
        print("  [dry] flatten.py --force")
        return
    subprocess.run([sys.executable, str(HERE / "flatten.py"), "--force"] + (["--live"] if LIVE else []), check=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--simulate", nargs=4, metavar=("TICKER", "FILL", "STOP", "TARGET"))
    ap.add_argument("--sim-qty", type=int, default=100)
    ap.add_argument("--sim-entry", help="hora de entrada simulada HH:MM CT (default: hace 30 min)")
    ap.add_argument("--sim-stop", type=float, help="stop actual simulado (default: stop inicial)")
    ap.add_argument("--now", help="hora simulada HH:MM CT (solo dry-run, para probar el corte 14:45)")
    ap.add_argument("--cycles", type=int, help="cantidad de ciclos (default: infinito; 1 con --simulate)")
    ap.add_argument("--vwap-exit", action="store_true", help="activa el cierre por vela 5m debajo de VWAP")
    ap.add_argument("--no-vwap-exit", action="store_true", help="(default) solo la registra en sombra")
    ap.add_argument("--live", action="store_true",
                    help="CUENTA REAL (keys APCA_LIVE_*, journal_real.csv). Admite automatizacion.")
    a = ap.parse_args()
    global VWAP_EXIT, NERV_MODE
    VWAP_EXIT = a.vwap_exit and not a.no_vwap_exit
    reg = regimen_hoy()
    NERV_MODE = (not LIVE) and reg == "NERVIOSO"
    print(f"Regimen de hoy: {reg or 'sin dato (correr regimen.py)'}"
          + (f"  -> MODO NERVIOSO: target +{NERV_TP_R}R, sin salida por tiempo (solo paper)" if NERV_MODE else ""))
    dry = a.dry_run or bool(a.simulate)
    if a.now and not dry:
        sys.exit("--now solo con --dry-run")
    cycles = a.cycles or (1 if a.simulate else None)

    base = load_env()
    acct = verify_account(base)
    # Cierre temprano (Black Friday, vispera de Navidad...): corte = cierre - 60 min, flatten = cierre - 15 min (26/11)
    global ENTRY_CUTOFF, FLATTEN_AT
    ENTRY_CUTOFF, FLATTEN_AT = horarios_del_dia(base, ENTRY_CUTOFF, FLATTEN_AT)
    print(f"Horario de hoy: corte de entradas {ENTRY_CUTOFF:%H:%M} CT, flatten {FLATTEN_AT:%H:%M} CT")
    print(f"manage.py  cuenta {acct['account_number']} ({MODE})  {'DRY-RUN' if dry else 'ACTIVO'}"
          f"{'  SIMULACION' if a.simulate else ''}  salida VWAP: {'SI' if VWAP_EXIT else 'NO (sombra)'}")

    sim = None
    if a.simulate:
        sym, fill, stop, target = a.simulate[0].upper(), *map(float, a.simulate[1:])
        today = datetime.now(CT)
        et = (datetime.combine(today.date(), time.fromisoformat(a.sim_entry), CT) if a.sim_entry
              else today - timedelta(minutes=30))
        sim = {"sym": sym, "qty": a.sim_qty, "entry": fill, "init_stop": stop, "target": target, "entry_t": et,
               "leg": {"id": "SIM", "stop_price": str(a.sim_stop or stop)}}
        print(f"Posicion simulada: {sym} {a.sim_qty} @ {fill:.2f}  stop {stop:.2f}  target {target:.2f}  "
              f"entrada {et:%H:%M} CT")

    reasons, n = {}, 0
    while True:
        now_ct = datetime.now(CT)
        if a.now:
            now_ct = datetime.combine(now_ct.date(), time.fromisoformat(a.now), CT)
        print(f"\n--- {now_ct:%H:%M:%S} CT ---")

        if now_ct.time() >= FLATTEN_AT:
            print(f"{FLATTEN_AT:%H:%M} CT: flatten y fin.")
            run_flatten(dry)
            if not dry:
                time_mod.sleep(3)
                reconcile(base, [], {**{r["Ticker"]: "Flatten 14:45" for r in read_rows()}, **reasons}, dry)
            return

        if not sim and now_ct.time() > ENTRY_CUTOFF:
            cancel_pending_entries(base, dry)
        rows = read_rows()
        positions = [sim] if sim else real_positions(base, rows)
        pending = 0 if sim else reconcile(base, [{"symbol": p["sym"]} for p in positions], reasons, dry)
        if not positions and not pending:
            print("Sin posiciones ni entradas pendientes. Fin.")
            return

        tracked = [p for p in positions if not p.get("untracked")]
        mkt = market_data([p["sym"] for p in tracked]) if tracked else {}
        equity = trading_equity(api("GET", base, "/v2/account"))  # umbral del lock (1% del capital)
        for p in positions:
            if p.get("untracked"):
                print(f"{p['sym']:<6} precio {p['price']:.2f}  -> AVISO: posicion sin fila abierta en journal, no se gestiona")
                continue
            p["price"] = last_trade(p["sym"])[0] or p["entry"]
            p["equity"] = equity
            p["now"] = now_ct
            r, cur, action, closed = manage_one(base, p, mkt[p["sym"]], dry, reasons)
            print(f"{p['sym']:<6} precio {p['price']:.2f}  R {f'{r:+.2f}' if r is not None else 'n/a':>6}  "
                  f"stop {f'{cur:.2f}' if cur is not None else 'n/a'}  -> {action}")
            if closed and sim:
                row = {"Fill entrada": f"{sim['entry']}", "Entrada plan": "", "Stop": f"{sim['init_stop']}"}
                close_row(row, p["price"], now_ct, reasons[p["sym"]])
                print(f"  [dry] journal: Precio salida {row['Precio salida']}  Hora salida {row['Hora salida']}  "
                      f"Resultado R {row['Resultado R']}  Motivo {row['Motivo salida']}")
                return
        if pending:
            print(f"Entradas pendientes de fill: {pending}")
        if not sim and not dry:
            reconcile(base, api("GET", base, "/v2/positions"), reasons, dry)

        n += 1
        if cycles and n >= cycles:
            return
        time_mod.sleep(INTERVAL_S)


if __name__ == "__main__":
    main()
