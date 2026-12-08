"""FLATTEN: cancela ordenes abiertas y cierra posiciones.

PAPER (default): cuenta del experimento PA3YVWVSEVR7, cancela TODO y cierra TODAS las posiciones (como siempre).
LIVE (--live): cuenta real; filtra por tickers del bot (filas del journal_real.csv sin salida).
Cierra la posicion completa y cancela las ordenes de cada ticker incluido: no separa acciones propias
del usuario y del bot en un mismo simbolo. Los demas tickers no se tocan.

Uso: python flatten.py [--force] [--live] [--only TICKER[,TICKER]]
--only: cierra solo esos tickers (botones "VENDER <TICKER>" del BOTON TRADING).
Sin --force pide escribir SI. --force es solo para el cierre automatico (manage.py).
La automatizacion LIVE usa --live --force para el cierre previsto, sin intervencion del usuario.
"""
import argparse
import sys

import requests

from alpaca_common import LIVE, MODE, headers, load_env, verify_account
from journal import read_rows


def bot_symbols():
    """Tickers del bot con posicion o entrada todavia sin salida en el journal del modo."""
    return {r["Ticker"].upper() for r in read_rows() if r["Ticker"] and not r["Motivo salida"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="no pedir confirmacion")
    ap.add_argument("--live", action="store_true", help="CUENTA REAL: solo cierra lo del bot")
    ap.add_argument("--only", default="", help="cerrar solo estos tickers (separados por coma)")
    a = ap.parse_args()

    base = load_env()  # frena si el endpoint no es el del modo
    acct = verify_account(base)  # frena si la cuenta no es la esperada del modo
    h = headers()

    positions = requests.get(f"{base}/v2/positions", headers=h, timeout=10).json()
    orders = requests.get(f"{base}/v2/orders", headers=h, params={"status": "open", "nested": "true"},
                          timeout=10).json()
    if LIVE:
        mine = bot_symbols()
        positions = [p for p in positions if p["symbol"].upper() in mine]
        orders = [o for o in orders if o["symbol"].upper() in mine]
        print(f"LIVE: solo tickers del bot {sorted(mine) or '(ninguno)'}; el resto de la cuenta no se toca")
    only = {t.strip().upper() for t in a.only.split(",") if t.strip()}
    if only:
        positions = [p for p in positions if p["symbol"].upper() in only]
        orders = [o for o in orders if o["symbol"].upper() in only]
        print(f"Solo {sorted(only)}")
    print(f"Cuenta {acct['account_number']} ({MODE}): {len(positions)} posiciones, {len(orders)} ordenes abiertas")
    for p in positions:
        print(f"  {p['symbol']}: {p['qty']} @ {float(p['avg_entry_price']):,.2f}  "
              f"P&L ${float(p['unrealized_pl']):,.2f}")

    if not a.force:
        try:
            ans = input("Escribi SI para cancelar y cerrar lo listado: ")
        except EOFError:
            ans = ""
        if ans.strip() != "SI":
            sys.exit("Cancelado. No se toco nada.")

    if LIVE or only:
        flatten_live(base, h, positions, orders)
        return

    r = requests.delete(f"{base}/v2/orders", headers=h, timeout=15)
    r.raise_for_status()
    canceled = r.json() if r.content else []
    print(f"Ordenes canceladas: {len(canceled)}")

    # cancel_orders=true por si quedo alguna pierna de bracket viva entre los dos llamados.
    r = requests.delete(f"{base}/v2/positions", headers=h, params={"cancel_orders": "true"}, timeout=15)
    r.raise_for_status()
    closed = r.json() if r.content else []
    if not closed:
        print("Sin posiciones abiertas.")
    for p in closed:
        body = p.get("body") or {}
        print(f"  {p.get('symbol')}: http {p.get('status')}  "
              f"{body.get('side', '')} {body.get('qty', '')} ({body.get('type', '')}) {body.get('message', '')}")


def flatten_live(base, h, positions, orders):
    """Cancela solo las ordenes de los tickers del bot y cierra solo esas posiciones."""
    n = 0
    for o in orders:  # cancelar la orden padre cancela tambien las piernas del bracket
        r = requests.delete(f"{base}/v2/orders/{o['id']}", headers=h, timeout=15)
        n += r.status_code in (200, 204)
        if r.status_code not in (200, 204, 404, 422):
            print(f"  aviso: cancelar {o['symbol']} {o['id']} -> http {r.status_code}")
    print(f"Ordenes canceladas: {n}")
    if not positions:
        print("Sin posiciones del bot abiertas.")
    for p in positions:
        r = requests.delete(f"{base}/v2/positions/{p['symbol']}", headers=h, timeout=15)
        print(f"  {p['symbol']}: cerrar -> http {r.status_code}")


if __name__ == "__main__":
    main()
