"""Orden BRACKET long en Alpaca (PAPER; con --live, cuenta REAL) con reglas de riesgo del experimento.
Con --live: keys APCA_LIVE_*, capital = equity real, journal_real.csv. Permite ejecucion automatica sin confirmacion por trade.

Uso: python order.py TICKER ENTRADA STOP TARGET --setup {ORB,VWAP,HOD} [--dry-run] [--entry-mode ...]

Entrada segun setup:
  VWAP     -> bracket limit a ENTRADA.
  ORB/HOD  -> bracket stop-limit (stop = ENTRADA, limit = ENTRADA + 0.3%).
              La doc de Alpaca no confirma que bracket acepte entrada stop_limit, asi que con
              --entry-mode auto (default) se intenta nativo y, si Alpaca lo rechaza, se pasa a
              polling: cada 5s mira el ultimo precio; cuando toca ENTRADA manda un bracket limit
              a ENTRADA + 0.3%. Si en 15 min no lo toca, cancela (no envia nada).

--dry-run evalua todos los chequeos y muestra lo que se enviaria, sin enviar ni escribir el journal.
"""
import argparse
import math
import sys
import time as time_mod
from collections import defaultdict
import csv
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

import requests

from alpaca_common import (DATA_URL, HERE, LIVE, MODE, capital_label, headers, horarios_del_dia, load_env,
                            trading_equity, verify_account)
from journal import JOURNAL, append_discard, append_row, read_rows
import puntaje4 as P4

CT = ZoneInfo("America/Chicago")
ET = ZoneInfo("America/New_York")
CUTOFF_CT = time(11, 30)
NO_ENTRY_BEFORE_CT = time(9, 0)  # regla 09:00, ver main()
MAX_TRADES = 4
MAX_CONSEC_LOSSES = 3
MIN_R = 2.0
RISK_PCT = 0.02
MAX_NOTIONAL_PCT = 1.00
CHASE_PCT = 0.3
BREAKOUT_LIMIT_PCT = 0.3
POLL_S = 5
POLL_MAX_S = 15 * 60
FILL_WAIT_S = 60
BREAKOUT_SETUPS = ("ORB", "HOD")
# Opcion D de la revision de 60 trades (Lean 08/12): cuenta REAL en pausa. Vuelve cuando 20 trades paper
# con P4 >= 70 (desde el 09/12) den resultado positivo y Lean lo decida. Para reactivar: False.
LIVE_PAUSED = True
LIVE_EXCLUDED_SETUPS = ("ORB",)  # setups que solo se operan en paper (ver chequeo en main)
LIVE_MAX_PRICE = 100.0           # 23/11: escaneres suben a $200; > $100 en real solo como excepcion:
LIVE_MAX_PRICE_MIN_SCORE = 80    #   --permitir-mas-100 + --puntaje >= 80, con aprobacion de Lean por trade
# Regla A (pedido del usuario 04/11, se evalua a los 30 trades): ORB/HOD que llenan antes de las 08:55 CT
# van con la mitad de las acciones. Los 5 HOD/ORB que llenaron antes de 08:55 hasta el 04/11 perdieron
# (GEN, CDE, INTC, NVO, RKT); los 3 ganadores llenaron 08:56 o despues, asi que no frena ganadores.
# Para decidir el tamano por hora de FILL (no de envio), antes de 08:55 se usa polling: la orden se manda
# cuando el precio toca la entrada, con media posicion si eso pasa antes de 08:55 y completa si pasa despues.
EARLY_HALF_UNTIL = time(8, 55)
EARLY_HALF_TAG = "Mitad de tamaño (fill antes de 08:55 CT)"
# Modo sombra: los setups de SHADOW_SETUPS NO se operan; se registran en sombra.csv con el tamano que
# habrian tenido y sombra_eval.py simula el resultado con velas 1m. 08/11: se armo para HOD, pero el usuario
# decidio seguir operando HOD con las reglas nuevas (08:55 y lock $400) -> vacio. Para activarlo: ("HOD",).
SHADOW_SETUPS = ()
SHADOW_FROM = date(2026, 11, 9)
# EN PRUEBA desde 09/11 hasta ~30 trades (pedido del usuario 08/11): un HOD solo se opera si rompe un maximo con
# al menos HOD_MIN_BASE minutos de base (minutos desde que se hizo el maximo del dia). Con los 8 HOD al 06/11:
# ganadores 16-35 min de base, 4 de 5 perdedores 0-8 min; la regla habria dado +2,76R vs -1,31R real.
# Si al enviar la base es menor, espera a que llegue; si el precio toca la entrada antes, se descarta.
HOD_MIN_BASE = 15
BASE_POLL_S = 15
SHADOW_FILE = HERE / "sombra.csv"
SHADOW_COLS = ["Fecha", "Ticker", "Setup", "Hora señal", "Hora registro", "Entrada plan", "Limit", "Stop", "Target",
               "Acciones", "Capital", "Frenos", "Motivo selección", "Fill entrada", "Hora fill", "Min base", "Acciones fill",
               "Precio salida", "Hora salida", "Resultado R", "Resultado $", "Motivo salida"]


def px(v):
    return round(v, 2) if v >= 1 else round(v, 4)


def todays_fills(base):
    start = datetime.combine(datetime.now(ET).date(), time(0, 0), ET)
    params = {"after": start.isoformat(), "direction": "asc", "page_size": 100}
    fills = []
    while True:
        r = requests.get(f"{base}/v2/account/activities/FILL", headers=headers(), params=params, timeout=10)
        r.raise_for_status()
        page = r.json()
        fills.extend(page)
        if len(page) < params["page_size"]:
            return fills
        params["page_token"] = page[-1]["id"]


def trades_today(fills):
    """Reconstruye trades por simbolo (0 -> posicion -> 0). Devuelve (n_trades, [pnl de cerrados en orden])."""
    pos, cash = defaultdict(float), defaultdict(float)
    n, closed = 0, []
    for f in fills:
        sym, qty, price = f["symbol"], float(f["qty"]), float(f["price"])
        signed = qty if f["side"] == "buy" else -qty
        if pos[sym] == 0:
            n += 1
            cash[sym] = 0.0
        cash[sym] -= signed * price
        pos[sym] = round(pos[sym] + signed, 6)
        if pos[sym] == 0:
            closed.append((f["transaction_time"], cash[sym]))
    closed.sort()
    return n, [p for _, p in closed]


def trailing_losses(pnls):
    k = 0
    for p in reversed(pnls):
        if p >= 0:
            break
        k += 1
    return k


def last_trade(sym):
    r = requests.get(f"{DATA_URL}/v2/stocks/trades/latest", headers=headers(),
                     params={"symbols": sym, "feed": "iex"}, timeout=10)
    r.raise_for_status()
    t = (r.json().get("trades") or {}).get(sym)
    if not t:
        return None, None
    return t["p"], datetime.fromisoformat(t["t"].replace("Z", "+00:00")).astimezone(CT)


def industries(syms):
    """Industria de TradingView por ticker (ej. 'Precious Metals')."""
    r = requests.post("https://scanner.tradingview.com/america/scan", timeout=15,
                      headers={"User-Agent": "Mozilla/5.0"},
                      json={"markets": ["america"], "columns": ["name", "industry"], "range": [0, 100],
                            "filter": [{"left": "name", "operation": "in_range", "right": syms}]})
    out = {}
    for row in r.json().get("data", []):
        out.setdefault(row["d"][0], row["d"][1])
    return out


def bracket(sym, qty, entry_type, stop, target, limit=None, trigger=None):
    o = {"symbol": sym, "qty": str(qty), "side": "buy", "type": entry_type, "time_in_force": "day",
         "order_class": "bracket", "take_profit": {"limit_price": f"{target}"},
         "stop_loss": {"stop_price": f"{stop}"}}
    if limit is not None:
        o["limit_price"] = f"{limit}"
    if trigger is not None:
        o["stop_price"] = f"{trigger}"
    return o


def submit(base, order):
    r = requests.post(f"{base}/v2/orders", headers=headers(), json=order, timeout=10)
    return r.ok, (r.json() if r.ok else f"{r.status_code} {r.text}")


def wait_fill(base, order_id):
    deadline = time_mod.monotonic() + FILL_WAIT_S
    while True:
        r = requests.get(f"{base}/v2/orders/{order_id}", headers=headers(), timeout=10)
        r.raise_for_status()
        o = r.json()
        if o["status"] in ("filled", "canceled", "rejected", "expired") or time_mod.monotonic() > deadline:
            return o
        time_mod.sleep(2)


def base_minutes(day_bars, t):
    """Minutos de base: cuanto hacia que se habia hecho el maximo del dia, mirando las velas 1m anteriores al
    minuto t (0 = el maximo es de la ultima vela, sin base). Devuelve (minutos, maximo) o (None, None)."""
    prev = [b for b in day_bars if b["t"].astimezone(CT) < t.replace(second=0, microsecond=0)]
    if not prev:
        return None, None
    hod = max(b["h"] for b in prev)
    i = max(k for k, b in enumerate(prev) if b["h"] == hod)
    return len(prev) - 1 - i, hod


def base_now(sym):
    from analyze import get_bars  # import local: analyze trae dependencias que el resto de order.py no usa
    now = datetime.now(CT)
    start = now.replace(hour=8, minute=30, second=0, microsecond=0)
    bars = get_bars([sym], "1Min", start.astimezone(timezone.utc), now.astimezone(timezone.utc)).get(sym, [])
    return base_minutes(bars, now)


def wait_for_base(sym, entry):
    """Espera a que el HOD tenga HOD_MIN_BASE minutos de base. True si llego; False si el precio toco la
    entrada antes (rompio sin base) o se paso el corte."""
    while True:
        if datetime.now(CT).time() > CUTOFF_CT:
            print(f"Corte de {CUTOFF_CT:%H:%M} CT sin llegar a {HOD_MIN_BASE} min de base. Cancelado.")
            return False
        base_min, hod = base_now(sym)
        last, _ = last_trade(sym)
        if base_min is not None and base_min >= HOD_MIN_BASE:
            print(f"BASE: {base_min} min bajo el maximo {hod:.2f} (>= {HOD_MIN_BASE}). Sigue.")
            return True
        if last is not None and last >= entry:
            print(f"BASE: el precio toco la entrada ({last}) con {base_min} min de base (< {HOD_MIN_BASE}). "
                  f"Rompio sin base: no se envia.")
            return False
        print(f"  {datetime.now(CT):%H:%M:%S} CT  base {base_min} min (max {hod})  ultimo {last}  "
              f"-> espera {HOD_MIN_BASE} min de base")
        time_mod.sleep(BASE_POLL_S)


def poll_until_touch(sym, entry, until=None):
    """Espera a que el ultimo precio IEX toque ENTRADA. True si toco; False si timeout o corte horario;
    "until" si llego la hora `until` (CT) sin tocar."""
    deadline = time_mod.monotonic() + POLL_MAX_S
    while time_mod.monotonic() < deadline:
        if until and datetime.now(CT).time() >= until:
            return "until"
        if datetime.now(CT).time() > CUTOFF_CT:
            print(f"Corte de {CUTOFF_CT:%H:%M} CT alcanzado durante la espera. Cancelado.")
            return False
        last, _ = last_trade(sym)
        print(f"  {datetime.now(CT):%H:%M:%S} CT  ultimo {last}  (entrada {entry})")
        if last is not None and last >= entry:
            return True
        time_mod.sleep(POLL_S)
    print("15 min sin tocar la entrada. Cancelado (no se envio nada).")
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ticker")
    ap.add_argument("entry", type=float)
    ap.add_argument("stop", type=float)
    ap.add_argument("target", type=float)
    ap.add_argument("--setup", required=True, choices=["ORB", "VWAP", "HOD"], type=str.upper)
    ap.add_argument("--entry-mode", choices=["auto", "native", "poll"], default="auto",
                    help="Solo ORB/HOD. auto = nativo y si se rechaza, polling.")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--live", action="store_true",
                    help="CUENTA REAL (keys APCA_LIVE_*, journal_real.csv). Admite automatizacion.")
    # Campos del journal del brief.
    ap.add_argument("--signal", help="hora de la senal HH:MM CT")
    ap.add_argument("--extended", default="No", help="Extendido (Si/No)")
    ap.add_argument("--fake-bo", default="", help="alerta de fake breakout: Si/No y por que")
    ap.add_argument("--reason", default="", help="motivo de seleccion")
    ap.add_argument("--puntaje", type=int, help="puntaje 1-100 de la senal (necesario con --permitir-mas-100)")
    ap.add_argument("--catalizador", default="No",
                    help='catalizador del dia: "No" o "tipo: detalle" (resultados, guidance, upgrade, CEO, contrato, FDA, macro...)')
    ap.add_argument("--permitir-mas-100", action="store_true",
                    help="Real: permite entrada > $100 SOLO si Lean lo aprueba para este trade y --puntaje >= 80 (23/11)")
    a = ap.parse_args()
    sym = a.ticker.upper()
    entry, stop, target = px(a.entry), px(a.stop), px(a.target)
    breakout = a.setup in BREAKOUT_SETUPS
    limit = px(entry * (1 + BREAKOUT_LIMIT_PCT / 100)) if breakout else entry

    base = load_env()  # verifica el endpoint del modo seleccionado
    acct = verify_account(base)  # verifica la cuenta del modo seleccionado
    equity = trading_equity(acct)  # capital virtual si esta configurado (alpaca_common.py)
    now_ct = datetime.now(CT)
    global CUTOFF_CT
    CUTOFF_CT, _ = horarios_del_dia(base, CUTOFF_CT, time(14, 45))  # cierre temprano (26/11): corte = cierre - 60 min

    failures, warnings = [], []

    if now_ct.time() > CUTOFF_CT:
        failures.append(f"Pasado el corte de {CUTOFF_CT:%H:%M} CT (son las {now_ct:%H:%M} CT)")
    # Regla 09:00 (Lean 01/12, desde el 02/12, solo Jarvis; los manuales no pasan por order.py).
    # Backtest 55 trades: antes de 09:00 bloquea 7 G (+$2,429) y evita 15 P (-$4,240), neto +$1,829;
    # positivo en 22/10-13/11 y 16/11-01/12. Las senales previas van a descartados.csv como "Sombra 09:00".
    if now_ct.time() < NO_ENTRY_BEFORE_CT:
        failures.append(f"Antes de las {NO_ENTRY_BEFORE_CT:%H:%M} CT no se entra (regla 02/12; son las "
                        f"{now_ct:%H:%M} CT). Anotar en descartados como 'Sombra 09:00'")

    # Opcion C de la revision de 60 trades (Lean 08/12, desde el 09/12): solo se envia con P4 >= 70
    # (puntaje4.py: volumen de la vela, base desde el HOD, hora, QQQ vs VWAP). Las de menos quedan en
    # descartados.csv como "Sombra P4" con el plan, para medirlas (revision_60.py las simula).
    p4 = None
    try:
        p4 = P4.calcular(sym, now_ct)
        a.reason = (a.reason + " | " if a.reason else "") + p4["detalle"]
        print(p4["detalle"])
        if p4["p4"] < P4.MIN_P4:
            failures.append(f"{p4['detalle']} es menor que {P4.MIN_P4}: no se envia (queda como 'Sombra P4')")
    except Exception as e:  # noqa: BLE001
        failures.append(f"No se pudo calcular el P4 ({type(e).__name__}: {str(e)[:80]}); reintentar")
    if LIVE and LIVE_PAUSED:
        failures.append("Cuenta REAL en pausa (opcion D, Lean 08/12): vuelve cuando 20 trades paper con P4 >= 70 "
                        "den positivo y Lean lo decida")

    # Pedido del usuario 17/11: ORB solo en paper hasta que demuestre que funciona (4 trades, -$32).
    # Se re-evalua en la revision de los 60 trades paper. En paper sigue igual para juntar datos.
    if LIVE and a.setup in LIVE_EXCLUDED_SETUPS:
        failures.append(f"{a.setup} esta excluido de la cuenta real (solo paper, pedido 17/11)")
    if LIVE and a.entry > LIVE_MAX_PRICE:
        if not a.permitir_mas_100:
            failures.append(f"Precio {a.entry:.2f} > ${LIVE_MAX_PRICE:.0f}: en real solo con --permitir-mas-100 "
                            f"y --puntaje >= {LIVE_MAX_PRICE_MIN_SCORE} (excepcion aprobada por Lean, 23/11)")
        elif (a.puntaje or 0) < LIVE_MAX_PRICE_MIN_SCORE:
            failures.append(f"Precio {a.entry:.2f} > ${LIVE_MAX_PRICE:.0f} con puntaje {a.puntaje}: "
                            f"la excepcion pide puntaje >= {LIVE_MAX_PRICE_MIN_SCORE}")

    n_trades, pnls = trades_today(todays_fills(base))
    losses = trailing_losses(pnls)
    if n_trades >= MAX_TRADES:
        failures.append(f"Ya hubo {n_trades} trades hoy (max {MAX_TRADES})")
    if losses >= MAX_CONSEC_LOSSES:
        failures.append(f"{losses} perdidas seguidas hoy (max {MAX_CONSEC_LOSSES - 1})")

    risk_ps = entry - stop
    r_mult = (target - entry) / risk_ps if risk_ps > 0 else None
    if risk_ps <= 0:
        failures.append("STOP debe estar debajo de la ENTRADA (solo long)")
    elif r_mult < MIN_R - 1e-9:  # tolerancia de float: 0.30/0.15 da 1.9999...
        failures.append(f"Target es {r_mult:.2f}R (< {MIN_R:.0f}R)")

    # Una sola posicion por industria (pedido del usuario 02/11: HMY y CDE, ambas Precious Metals,
    # cayeron juntas). Cuenta posiciones abiertas y entradas del journal todavia sin salida.
    open_rows = {r["Ticker"] for r in read_rows() if not r["Motivo salida"]}
    busy = {p["symbol"] for p in requests.get(f"{base}/v2/positions", headers=headers(), timeout=10).json()}
    if LIVE:  # en la cuenta real solo cuentan las posiciones del bot, no las inversiones propias de Lean
        busy &= open_rows
    busy |= open_rows
    busy.discard(sym)
    if busy:
        ind = industries([sym] + sorted(busy))
        same = sorted(s for s in busy if ind.get(s) and ind.get(s) == ind.get(sym))
        if same:
            failures.append(f"MISMA INDUSTRIA ({ind[sym]}) que {', '.join(same)}: solo una posicion por industria")

    last, last_t = last_trade(sym)
    if last is None:
        failures.append(f"Sin ultimo precio IEX para {sym}")
    elif last > entry * (1 + CHASE_PCT / 100):
        failures.append(f"NO PERSEGUIR: ultimo {last:.2f} esta {(last / entry - 1) * 100:.2f}% sobre la entrada")
    elif last < entry and not breakout:
        warnings.append(f"Ultimo {last:.2f} < entrada: la limit {entry:.2f} es marketable y llenaria ya")

    shares = 0
    if risk_ps > 0:
        shares = math.floor(equity * RISK_PCT / risk_ps)
        # Tope con el peor precio posible de fill (limit), no con la entrada.
        max_shares = math.floor(equity * MAX_NOTIONAL_PCT / limit)
        if shares > max_shares:
            warnings.append(f"Tope notional 100% {capital_label()}: acciones {shares} -> {max_shares}")
            shares = max_shares
        if shares < 1:
            failures.append("Tamano resultante < 1 accion")

    entry_desc = (f"stop-limit: stop {entry:.2f} / limit {limit:.2f}" if breakout else f"limit {entry:.2f}")
    print(f"Cuenta {acct['account_number']} ({MODE})  {capital_label()} ${equity:,.2f}  "
          f"trades hoy {n_trades}  perdidas seguidas {losses}")
    print(f"Ultimo IEX {sym}: {last if last is not None else 'n/a'}"
          f"{f'  ({last_t:%H:%M:%S} CT)' if last_t else ''}\n")
    rows = [
        ("Ticker", f"{sym}  [{a.setup}]"),
        ("Entrada", entry_desc),
        ("Acciones", shares),
        ("Stop", f"{stop:.2f}"),
        ("Target", f"{target:.2f}"),
        ("R", f"{r_mult:.2f}" if r_mult is not None else "n/a"),
        ("$ en riesgo", f"${shares * max(risk_ps, 0):,.2f}  ({shares * max(risk_ps, 0) / equity * 100:.2f}% capital)"
                        + (f"  (hasta ${shares * max(limit - stop, 0):,.2f} si llena en el limit)" if breakout else "")),
        ("Notional", f"${shares * limit:,.2f}  ({shares * limit / equity * 100:.1f}% capital, al precio limit)"),
    ]
    for k, v in rows:
        print(f"  {k:<12} {v}")
    print()
    for w in warnings:
        print(f"AVISO: {w}")
    for fl in failures:
        print(f"FRENO: {fl}")

    base_wait = False
    if a.setup == "HOD" and HOD_MIN_BASE:
        base_min, hod = base_now(sym)
        print(f"BASE: {base_min} min bajo el maximo {hod} (minimo {HOD_MIN_BASE}, en prueba)")
        if base_min is None or base_min < HOD_MIN_BASE:
            base_wait = True
            print(f"REGLA BASE: espera a {HOD_MIN_BASE} min de base antes de enviar; si toca la entrada antes, "
                  f"no se envia (rompio sin base).")

    orig_mode = a.entry_mode
    early_rule = breakout and now_ct.time() < EARLY_HALF_UNTIL
    if early_rule:
        print(f"REGLA 08:55: {a.setup} antes de las {EARLY_HALF_UNTIL:%H:%M} CT -> entrada por polling; si toca la entrada "
              f"antes de las {EARLY_HALF_UNTIL:%H:%M} van {shares // 2} acciones (mitad), si toca despues van {shares}.")
        if shares // 2 < 1:
            failures.append("Media posicion < 1 accion")
        a.entry_mode = "poll"

    if a.setup in SHADOW_SETUPS and now_ct.date() >= SHADOW_FROM:
        print(f"\nSOMBRA: {a.setup} no se opera desde el {SHADOW_FROM:%d/%m} (pedido del usuario). "
              f"Se registra en {SHADOW_FILE.name} y sombra_eval.py simula el resultado.")
        if a.dry_run:
            print("[DRY-RUN] No se escribio nada.")
            return
        new = not SHADOW_FILE.exists()
        with SHADOW_FILE.open("a", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=SHADOW_COLS)
            if new:
                w.writeheader()
            w.writerow({"Fecha": now_ct.date().isoformat(), "Ticker": sym, "Setup": a.setup,
                        "Hora señal": a.signal or "", "Hora registro": f"{now_ct:%H:%M:%S}", "Entrada plan": entry,
                        "Limit": limit, "Stop": stop, "Target": target, "Acciones": shares,
                        "Capital": f"{equity:.2f}", "Frenos": " | ".join(failures), "Motivo selección": a.reason})
        print(f"Registrado en {SHADOW_FILE.name}" + (" (con FRENO: en real no se habria enviado)" if failures else ""))
        return

    native = bracket(sym, shares, "stop_limit", stop, target, limit=limit, trigger=entry) if breakout else \
        bracket(sym, shares, "limit", stop, target, limit=entry)
    fallback = bracket(sym, shares, "limit", stop, target, limit=limit)

    if a.dry_run:
        verdict = "NO se enviaria (ver FRENO)" if failures else "se enviaria"
        print(f"\n[DRY-RUN] {verdict}.")
        if breakout and a.entry_mode != "poll":
            print(f"  Nativo:  {native}")
        if breakout and a.entry_mode != "native":
            print(f"  Polling: esperar ultimo >= {entry} (cada {POLL_S}s, max {POLL_MAX_S // 60} min), luego:\n"
                  f"           {fallback}")
        if not breakout:
            print(f"  Orden:   {native}")
        print("No se envio nada ni se escribio el journal.")
        return
    if failures:
        if p4 is not None and p4["p4"] < P4.MIN_P4 and not LIVE:
            hoy = now_ct.date().isoformat()
            with open(HERE / "descartados.csv", encoding="utf-8-sig") as fh:
                ya = any(r.get("Fecha") == hoy and r.get("Ticker") == sym and "Sombra P4" in (r.get("Motivo") or "")
                         for r in csv.DictReader(fh))
            if not ya:
                append_discard(hoy, f"{now_ct:%H:%M} CT", sym,
                               f"Sombra P4: {p4['detalle']}. Plan {a.setup}: entrada {entry} stop {stop} target "
                               f"{target}, acciones {shares}, senal {a.signal or ''} CT")
                print("Anotado en descartados.csv como 'Sombra P4'")
        sys.exit("\nOrden NO enviada.")

    if base_wait:
        if not wait_for_base(sym, entry):
            sys.exit(1)
        # Paso el tiempo: la regla 08:55 se vuelve a evaluar con la hora actual.
        now_ct = datetime.now(CT)
        early_rule = breakout and now_ct.time() < EARLY_HALF_UNTIL
        if not early_rule:
            a.entry_mode = orig_mode

    if breakout and a.entry_mode != "poll":
        # 12/11 (SMCI): si el precio ya toco la entrada cuando se envia (ej. demora del clic en el boton),
        # Alpaca rechaza la compra stop. Dentro del margen de no perseguir va como limit al precio limit.
        last2, _ = last_trade(sym)
        if last2 is not None and last2 >= entry:
            if last2 > entry * (1 + CHASE_PCT / 100):
                sys.exit(f"NO PERSEGUIR: ya rompio, ultimo {last2:.2f} esta {(last2 / entry - 1) * 100:.2f}% sobre la "
                         f"entrada. Orden NO enviada.")
            print(f"YA ROMPIO: ultimo {last2:.2f} >= entrada {entry:.2f} -> limit {limit:.2f} en vez de stop-limit")
            native = fallback

    if breakout and a.entry_mode == "poll":
        ok, res = False, "modo poll"
    else:
        sent_ct = datetime.now(CT)
        ok, res = submit(base, native)
        if not ok:
            print(f"Alpaca rechazo la orden: {res}")
            if not breakout or a.entry_mode == "native":
                sys.exit("Orden NO enviada.")
    if not ok:
        print(f"Polling: esperando que {sym} toque {entry} ...")
        touched = poll_until_touch(sym, entry, until=EARLY_HALF_UNTIL if early_rule else None)
        if not touched:
            sys.exit(1)
        sent_ct = datetime.now(CT)
        if touched == "until":
            # Llegaron las 08:55 sin tocar: sigue como siempre, stop-limit nativo con tamano completo (day).
            print(f"REGLA 08:55: no toco la entrada antes de las {EARLY_HALF_UNTIL:%H:%M} CT -> "
                  f"stop-limit nativo con tamano completo ({shares})")
            ok, res = submit(base, native)
            if not ok:
                print(f"Alpaca rechazo la orden nativa: {res}. Sigue por polling con tamano completo.")
                if not poll_until_touch(sym, entry):
                    sys.exit(1)
                sent_ct = datetime.now(CT)
                ok, res = submit(base, fallback)
        elif early_rule and sent_ct.time() < EARLY_HALF_UNTIL:
            shares = shares // 2
            fallback = bracket(sym, shares, "limit", stop, target, limit=limit)
            a.reason = (a.reason + " | " if a.reason else "") + EARLY_HALF_TAG
            print(f"REGLA 08:55: toco la entrada a las {sent_ct:%H:%M:%S} CT -> {shares} acciones (mitad)")
        if touched is True:
            ok, res = submit(base, fallback)
        if not ok:
            sys.exit(f"ERROR al enviar: {res}")

    o = res
    print(f"\nOrden enviada {sent_ct:%H:%M:%S} CT  id={o['id']}  type={o['type']}  status={o['status']}")
    o = wait_fill(base, o["id"])
    if o["status"] == "rejected" and breakout and o.get("type") == "stop_limit":
        # Rechazo asincronico del stop-limit (el precio toco la entrada entre el chequeo y el envio): reintenta
        # una vez como limit si sigue dentro del margen de no perseguir.
        last2, _ = last_trade(sym)
        print(f"Alpaca rechazo el stop-limit (status=rejected). Ultimo {last2}.")
        if last2 is not None and entry <= last2 <= entry * (1 + CHASE_PCT / 100):
            sent_ct = datetime.now(CT)
            ok, res = submit(base, fallback)
            if not ok:
                sys.exit(f"ERROR al reenviar como limit: {res}")
            print(f"Reenviada como limit {limit:.2f} a las {sent_ct:%H:%M:%S} CT  id={res['id']}")
            o = wait_fill(base, res["id"])
    fill = o.get("filled_avg_price")
    if o["status"] == "filled":
        print(f"FILL: {o['filled_qty']} @ {float(fill):.2f}")
    else:
        print(f"Sin fill completo tras {FILL_WAIT_S}s: status={o['status']} filled_qty={o.get('filled_qty')}"
              f"{f' avg {float(fill):.2f}' if fill else ''}. La orden sigue activa (day); manage.py completa el Fill entrada.")

    append_row({
        "Fecha": sent_ct.date().isoformat(), "Ticker": sym, "Setup": a.setup,
        "Hora orden": f"{sent_ct:%H:%M:%S} CT", "Entrada plan": entry,
        "Fill entrada": f"{float(fill):.2f}" if fill else "", "Stop": stop, "Target": target, "Acciones": shares,
        "Order ID": o["id"], "Hora señal": a.signal or "", "Extendido": a.extended,
        "Alerta fake BO": a.fake_bo, "Aprobado": "Sí", "Motivo selección": a.reason,
        "Puntaje": a.puntaje if a.puntaje is not None else "", "Catalizador": a.catalizador,
    })
    print(f"Journal: {JOURNAL.name}")


if __name__ == "__main__":
    main()
