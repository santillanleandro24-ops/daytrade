"""Cuenta Reddit paper: cancela las ordenes abiertas de TICKER y pone OCO nueva por la posicion restante.
Uso: python reponer_oco.py AMD 454.02 452.50
"""
import sys
import time

import requests

D = r"C:\Users\lean2\projects\openclaw\daytrading"
sys.path.insert(0, D)
sys.path.insert(0, D + r"\reddit")
import common as RC  # noqa: E402

CUENTA = "PA34IWQOLVVB"
sym, tp, sl = sys.argv[1].upper(), float(sys.argv[2]), float(sys.argv[3])
b = RC.load_env()
acct = RC.verify_account(b)
if acct["account_number"] != CUENTA or "paper" not in b:
    raise SystemExit(f"FRENO: cuenta {acct['account_number']} / {b}: solo opero en {CUENTA} paper.")
h = RC.headers()
for o in requests.get(f"{b}/v2/orders", params={"status": "open", "symbols": sym}, headers=h, timeout=10).json():
    r = requests.delete(f"{b}/v2/orders/{o['id']}", headers=h, timeout=10)
    print("cancelo", o["id"][:8], o["type"], o["qty"], "->", r.status_code, flush=True)
for _ in range(20):
    if not requests.get(f"{b}/v2/orders", params={"status": "open", "symbols": sym}, headers=h, timeout=10).json():
        break
    time.sleep(0.5)
pos = requests.get(f"{b}/v2/positions/{sym}", headers=h, timeout=10).json()
qty = int(float(pos["qty"]))
print("posicion", qty, "precio", pos["current_price"], flush=True)
if qty <= 0:
    raise SystemExit("sin posicion")
oco = requests.post(f"{b}/v2/orders", headers=h, timeout=10, json={
    "symbol": sym, "qty": str(qty), "side": "sell", "type": "limit", "time_in_force": "day", "order_class": "oco",
    "take_profit": {"limit_price": f"{tp:.2f}"}, "stop_loss": {"stop_price": f"{sl:.2f}"}}).json()
print("OCO", oco.get("id", oco), oco.get("status"), f"target {tp:.2f} stop {sl:.2f} qty {qty}", flush=True)
