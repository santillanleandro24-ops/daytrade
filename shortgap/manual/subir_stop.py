"""Vigilante trade manual (cuenta Reddit paper PA34IWQOLVVB): si TICKER toca DISPARO, sube el stop de la OCO a NUEVO.
Uso: python subir_stop.py XYZ 81.25 81.00   (termina al modificar, si la posicion se cierra, o a las 14:45 CT)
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
import alpaca_common as A  # noqa: E402  (solo para DATA_URL)

CUENTA = "PA34IWQOLVVB"
CT = ZoneInfo("America/Chicago")
sym, disparo, nuevo = sys.argv[1].upper(), float(sys.argv[2]), float(sys.argv[3])

b = RC.load_env()
acct = RC.verify_account(b)
if acct["account_number"] != CUENTA or "paper" not in b:
    raise SystemExit(f"FRENO: cuenta {acct['account_number']} / {b}: solo opero en {CUENTA} paper.")
h = RC.headers()


def stop_leg():
    for o in requests.get(f"{b}/v2/orders", params={"status": "open", "symbols": sym, "nested": "true"},
                          headers=h, timeout=10).json():
        for x in [o] + (o.get("legs") or []):
            if x["side"] == "sell" and x["type"] in ("stop", "stop_limit") and x["status"] not in ("filled", "canceled"):
                return x
    return None


def ahora():
    return datetime.now(CT).strftime("%H:%M:%S")


print(f"{ahora()} CT vigilando {sym}: si toca {disparo} -> stop a {nuevo}", flush=True)
ultimo_log = 0
while datetime.now(CT).strftime("%H:%M") < "14:45":
    try:
        pos = requests.get(f"{b}/v2/positions/{sym}", headers=h, timeout=10)
        if pos.status_code == 404:
            print(f"{ahora()} CT {sym}: posicion cerrada. Fin.", flush=True)
            break
        q = requests.get(f"{A.DATA_URL}/v2/stocks/{sym}/trades/latest", params={"feed": "iex"},
                         headers=h, timeout=10).json()
        px = float(q["trade"]["p"])
        if time.time() - ultimo_log > 60:
            print(f"{ahora()} CT {sym} {px:.2f}", flush=True)
            ultimo_log = time.time()
        if px >= disparo:
            leg = stop_leg()
            if not leg:
                print(f"{ahora()} CT {sym} toco {px:.2f} pero no hay stop abierto. Fin.", flush=True)
                break
            r = requests.patch(f"{b}/v2/orders/{leg['id']}", json={"stop_price": f"{nuevo:.2f}"}, headers=h, timeout=10)
            print(f"{ahora()} CT {sym} toco {px:.2f} -> stop {leg.get('stop_price')} -> {nuevo:.2f}: "
                  f"HTTP {r.status_code} {r.text[:200]}", flush=True)
            break
    except (requests.RequestException, KeyError, ValueError) as e:
        print(f"{ahora()} CT error, sigo: {e}", flush=True)
    time.sleep(2)
