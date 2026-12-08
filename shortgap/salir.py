"""Salida rapida de un trade MANUAL de Lean en la cuenta Reddit paper (PA34IWQOLVVB).

Uso:  python salir.py HPQ
      python salir.py HPQ --precio 30.95   (limit en vez de market)
Tambien lo usa el boton de escritorio "VENDER MANUAL" (boton_manual.pyw).

Problema que resuelve (25/11, HPQ): el boton Liquidate de Alpaca no anda si ya hay una orden de venta
(target/stop) reservando las acciones. Hay que cancelarla primero y para cuando se vende el precio ya bajo.
Esto hace las dos cosas en un paso: cancela TODAS las ordenes abiertas del ticker, espera a que se
confirmen canceladas y cierra la posicion completa a mercado (o al limit que se pase).

Solo cuenta paper Reddit; nunca toca Jarvis ni la cuenta real.
"""
import argparse
import csv
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "reddit"))
import common as RC  # noqa: E402  (SOLO cuenta Reddit PA34IWQOLVVB)

CUENTA = "PA34IWQOLVVB"
CT = ZoneInfo("America/Chicago")
_BASE = None


def base():
    """Carga y verifica la cuenta una sola vez."""
    global _BASE
    if _BASE is None:
        b = RC.load_env()
        acct = RC.verify_account(b)
        if acct["account_number"] != CUENTA or "paper" not in b:
            raise SystemExit(f"FRENO: cuenta {acct['account_number']} / {b}: solo opero en {CUENTA} paper.")
        _BASE = b
    return _BASE


def tickers_del_bot():
    """Tickers con trade del bot Reddit abierto hoy (journal_paper.csv sin salida): esos NO son manuales."""
    hoy = datetime.now(CT).date().isoformat()
    try:
        with open(HERE / "journal_paper.csv", encoding="utf-8-sig", newline="") as f:
            return {r["Ticker"].upper() for r in csv.DictReader(f)
                    if r.get("Fecha") == hoy and r.get("Ticker") and not r.get("Motivo salida")}
    except FileNotFoundError:
        return set()


def posiciones():
    """Posiciones abiertas de la cuenta Reddit (solo lectura)."""
    r = requests.get(f"{base()}/v2/positions", headers=RC.headers(), timeout=8)
    r.raise_for_status()
    return r.json()


def ultimos_precios(syms):
    """Ultimo trade en vivo (feed IEX) de cada ticker: {sym: precio}. Mas fresco que current_price de la posicion."""
    if not syms:
        return {}
    base()  # carga las keys de la cuenta Reddit
    r = requests.get("https://data.alpaca.markets/v2/stocks/trades/latest",
                     params={"symbols": ",".join(syms), "feed": "iex"}, headers=RC.headers(), timeout=5)
    r.raise_for_status()
    return {s: float(t["p"]) for s, t in r.json().get("trades", {}).items()}


def salir(sym, precio=None, out=print):
    """Cancela las ordenes abiertas de sym y cierra la posicion. Devuelve True si se lleno."""
    sym = sym.upper()
    b, h, t0 = base(), RC.headers(), time.time()
    if sym in tickers_del_bot():
        out(f"FRENO: {sym} es un trade del bot Reddit (journal_paper.csv). No lo cierro desde aca.")
        return False
    pos = requests.get(f"{b}/v2/positions/{sym}", headers=h, timeout=10)
    if pos.status_code == 404:
        out(f"No hay posicion abierta en {sym}.")
        return False
    pos.raise_for_status()
    p = pos.json()
    qty, side, entry = abs(float(p["qty"])), p["side"], float(p["avg_entry_price"])
    out(f"{sym}: {side} {qty:g} @ {entry:.2f}  ultimo {float(p['current_price']):.2f}  "
        f"P&L {float(p['unrealized_pl']):+,.2f}")

    abiertas = requests.get(f"{b}/v2/orders", params={"status": "open", "symbols": sym, "nested": "true"},
                            headers=h, timeout=10).json()
    ids = []
    for o in abiertas:
        ids.append(o["id"])
        ids += [leg["id"] for leg in o.get("legs") or []]
    for oid in ids:
        requests.delete(f"{b}/v2/orders/{oid}", headers=h, timeout=10)
    for _ in range(25):  # espera a que Alpaca libere las acciones (hasta 5 s)
        quedan = requests.get(f"{b}/v2/orders", params={"status": "open", "symbols": sym},
                              headers=h, timeout=10).json()
        if not quedan:
            break
        time.sleep(0.2)
    else:
        out(f"ERROR: no se pudieron cancelar todas las ordenes de {sym}. No vendi nada.")
        return False
    out(f"Canceladas {len(ids)} ordenes ({time.time() - t0:.1f} s)")

    body = {"symbol": sym, "qty": f"{qty:g}", "side": "sell" if side == "long" else "buy",
            "time_in_force": "day", "type": "market"}
    if precio:
        body.update(type="limit", limit_price=f"{precio:.2f}")
    r = requests.post(f"{b}/v2/orders", headers=h, json=body, timeout=10)
    if r.status_code >= 300:
        out(f"ERROR: Alpaca rechazo la venta: {r.status_code} {r.text}")
        return False
    oid = r.json()["id"]
    o = {}
    for _ in range(25):
        o = requests.get(f"{b}/v2/orders/{oid}", headers=h, timeout=10).json()
        if o["status"] in ("filled", "canceled", "rejected", "expired"):
            break
        time.sleep(0.2)
    fill = o.get("filled_avg_price")
    pl = (float(fill) - entry) * qty * (1 if side == "long" else -1) if fill else None
    out(f"Venta {o.get('status')} {o.get('filled_qty')} @ {fill}  ({time.time() - t0:.1f} s)"
        + (f"  resultado {pl:+,.2f}" if pl is not None else ""))
    return o.get("status") == "filled"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker")
    ap.add_argument("--precio", type=float, help="limit de venta (default: market)")
    a = ap.parse_args()
    sys.exit(0 if salir(a.ticker, a.precio) else 1)
