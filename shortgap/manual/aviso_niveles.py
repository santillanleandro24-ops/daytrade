"""Solo lectura: avisa (termina) cuando TICKER toca ARRIBA o ABAJO. Uso: python aviso_niveles.py CRWV 51.91 51.39"""
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

D = r"C:\Users\lean2\projects\openclaw\daytrading"
sys.path.insert(0, D)
import alpaca_common as A  # noqa: E402

CT = ZoneInfo("America/Chicago")
sym, arriba, abajo = sys.argv[1].upper(), float(sys.argv[2]), float(sys.argv[3])
A.load_env()
h = A.headers()
print(f"{datetime.now(CT):%H:%M:%S} CT avisando {sym}: >= {arriba} o <= {abajo}", flush=True)
while datetime.now(CT).strftime("%H:%M") < "14:45":
    try:
        px = float(requests.get(f"{A.DATA_URL}/v2/stocks/{sym}/trades/latest", params={"feed": "iex"},
                                headers=h, timeout=10).json()["trade"]["p"])
        if px >= arriba or px <= abajo:
            print(f"{datetime.now(CT):%H:%M:%S} CT AVISO {sym} {px:.2f} toco {'ARRIBA ' + str(arriba) if px >= arriba else 'ABAJO ' + str(abajo)}", flush=True)
            break
    except (requests.RequestException, KeyError, ValueError) as e:
        print(f"error, sigo: {e}", flush=True)
    time.sleep(2)
