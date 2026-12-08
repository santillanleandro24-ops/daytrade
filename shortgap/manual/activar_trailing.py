"""Cuenta Reddit paper: cuando TICKER toca DISPARO, cancela sus ordenes abiertas (OCO) y pone trailing stop de TRAIL $.
Uso: python activar_trailing.py AMD 454.00 1.50   (termina al activar, si la posicion se cierra, o a las 14:45 CT)
"""
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

D = r"C:\Users\lean2\projects\openclaw\daytrading"
sys.path.insert(0, D)
sys.path.insert(0, D + r"\reddit")
import common as RC  # noqa: E402
import alpaca_common as A  # noqa: E402

CUENTA = "PA34IWQOLVVB"
CT = ZoneInfo("America/Chicago")
sym, disparo, trail = sys.argv[1].upper(), float(sys.argv[2]), float(sys.argv[3])
b = RC.load_env()
acct = RC.verify_account(b)
if acct["account_number"] != CUENTA or "paper" not in b:
    raise SystemExit(f"FRENO: cuenta {acct['account_number']} / {b}: solo opero en {CUENTA} paper.")
h = RC.headers()


def ahora():
    return datetime.now(CT).strftime("%H:%M:%S")


print(f"{ahora()} CT vigilando {sym}: si toca {disparo} -> trailing stop ${trail}", flush=True)
ultimo_log = 0
while datetime.now(CT).strftime("%H:%M") < "14:45":
    try:
        pos = requests.get(f"{b}/v2/positions/{sym}", headers=h, timeout=10)
        if pos.status_code == 404:
            print(f"{ahora()} CT {sym}: posicion cerrada (target/stop). Fin.", flush=True)
            break
        px = float(requests.get(f"{A.DATA_URL}/v2/stocks/{sym}/trades/latest", params={"feed": "iex"},
                                headers=h, timeout=10).json()["trade"]["p"])
        if time.time() - ultimo_log > 60:
            print(f"{ahora()} CT {sym} {px:.2f}", flush=True)
            ultimo_log = time.time()
        if px >= disparo:
            for o in requests.get(f"{b}/v2/orders", params={"status": "open", "symbols": sym}, headers=h, timeout=10).json():
                requests.delete(f"{b}/v2/orders/{o['id']}", headers=h, timeout=10)
            for _ in range(20):
                if not requests.get(f"{b}/v2/orders", params={"status": "open", "symbols": sym}, headers=h, timeout=10).json():
                    break
                time.sleep(0.3)
            pos = requests.get(f"{b}/v2/positions/{sym}", headers=h, timeout=10)
            if pos.status_code == 404:
                print(f"{ahora()} CT {sym}: se cerro en el target mientras cancelaba. Fin.", flush=True)
                break
            qty = int(float(pos.json()["qty"]))
            r = requests.post(f"{b}/v2/orders", headers=h, timeout=10, json={
                "symbol": sym, "qty": str(qty), "side": "sell", "type": "trailing_stop", "time_in_force": "day",
                "trail_price": f"{trail:.2f}"}).json()
            print(f"{ahora()} CT {sym} toco {px:.2f} -> OCO cancelada, trailing ${trail} qty {qty}: "
                  f"{r.get('status', r)} stop inicial {r.get('stop_price')} hwm {r.get('hwm')}", flush=True)
            break
    except (requests.RequestException, KeyError, ValueError) as e:
        print(f"{ahora()} CT error, sigo: {e}", flush=True)
    time.sleep(1)
