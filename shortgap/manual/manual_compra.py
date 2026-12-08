"""Compra manual de Lean en la cuenta Reddit paper PA34IWQOLVVB: market buy + OCO (target +$X / stop -$Y desde el fill).
Uso: python manual_compra.py TICKER QTY --gana 250 --stop 25.10   (stop tecnico, referencia desde 02/12)
     python manual_compra.py TICKER QTY --gana 250 --pierde 400  (stop en $)
"""
import argparse
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

D = r"C:\Users\lean2\projects\openclaw\daytrading"
sys.path.insert(0, D)
sys.path.insert(0, D + r"\reddit")
import common as RC  # noqa: E402

CUENTA = "PA34IWQOLVVB"
CT = ZoneInfo("America/Chicago")

ap = argparse.ArgumentParser()
ap.add_argument("ticker")
ap.add_argument("qty", type=int)
ap.add_argument("--gana", type=float, default=250)
ap.add_argument("--pierde", type=float, default=400)
ap.add_argument("--stop", type=float,
                help="stop tecnico (precio). Referencia desde 02/12 (pedido de Lean); reemplaza a --pierde")
a = ap.parse_args()
sym = a.ticker.upper()

b = RC.load_env()
acct = RC.verify_account(b)
if acct["account_number"] != CUENTA or "paper" not in b:
    raise SystemExit(f"FRENO: cuenta {acct['account_number']} / {b}: solo opero en {CUENTA} paper.")
h = RC.headers()
ts = datetime.now(CT).strftime("%H%M%S")
o = requests.post(f"{b}/v2/orders", headers=h, timeout=10, json={
    "symbol": sym, "qty": str(a.qty), "side": "buy", "type": "market", "time_in_force": "day",
    "client_order_id": f"manual-lean-{sym}-{ts}"}).json()
if "id" not in o:
    raise SystemExit(f"{sym} compra rechazada: {o}")
print(f"{sym} compra enviada {datetime.now(CT):%H:%M:%S} CT qty {a.qty}", flush=True)
for _ in range(30):
    o = requests.get(f"{b}/v2/orders/{o['id']}", headers=h, timeout=10).json()
    if o["status"] == "filled":
        break
    time.sleep(1)
if o["status"] != "filled":
    raise SystemExit(f"{sym} sin fill completo: {o['status']} {o.get('filled_qty')}")
fill = float(o["filled_avg_price"])
tp = round(fill + a.gana / a.qty, 2)
sl = round(a.stop, 2) if a.stop else round(fill - a.pierde / a.qty, 2)
if sl >= fill:
    print(f"{sym} AVISO: fill {fill:.4f} quedo en o debajo del stop tecnico {sl:.2f}; la OCO puede ser rechazada. "
          f"Revisar la posicion YA.", flush=True)
oco = requests.post(f"{b}/v2/orders", headers=h, timeout=10, json={
    "symbol": sym, "qty": str(a.qty), "side": "sell", "type": "limit", "time_in_force": "day",
    "order_class": "oco", "take_profit": {"limit_price": f"{tp:.2f}"}, "stop_loss": {"stop_price": f"{sl:.2f}"},
    "client_order_id": f"manual-lean-{sym}-oco-{ts}"}).json()
if "id" not in oco:
    print(f"{sym} FILL {a.qty} @ {fill:.4f} pero OCO RECHAZADA: {oco}", flush=True)
    raise SystemExit(2)
print(f"{sym} FILL {a.qty} @ {fill:.4f} ({o['filled_at']}) | OCO target {tp:.2f} (+${(tp - fill) * a.qty:.0f}) "
      f"/ stop {sl:.2f} (-${(fill - sl) * a.qty:.0f})", flush=True)
