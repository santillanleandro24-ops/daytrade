"""Helpers de la estrategia "Reddit" (cuenta paper propia, separada de Jarvis).

Cuenta: PA34IWQOLVVB (paper). Keys en ../.env como APCA_REDDIT_API_KEY_ID / _SECRET_KEY / _BASE_URL.
Nunca usa las keys de Jarvis (APCA_API_*) ni las LIVE.
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
ACCOUNT = "PA34IWQOLVVB"
START_EQUITY = 99_849.97          # equity al arrancar la prueba (18/11/2026)
DATA_URL = "https://data.alpaca.markets"
_K, _S, _B = "APCA_REDDIT_API_KEY_ID", "APCA_REDDIT_API_SECRET_KEY", "APCA_REDDIT_API_BASE_URL"


def load_env():
    load_dotenv(HERE.parent / ".env", override=True)
    miss = [k for k in (_K, _S, _B) if not os.getenv(k)]
    if miss:
        sys.exit(f"ERROR: faltan {', '.join(miss)} en .env")
    base = os.environ[_B].rstrip("/")
    if base.endswith("/v2"):
        base = base[:-3]
    if "paper-api" not in base:
        sys.exit("ERROR: APCA_REDDIT_API_BASE_URL no es paper. Abortando.")
    return base


def headers():
    return {"APCA-API-KEY-ID": os.environ[_K], "APCA-API-SECRET-KEY": os.environ[_S]}


def verify_account(base):
    import requests
    a = requests.get(f"{base}/v2/account", headers=headers(), timeout=10).json()
    if a.get("account_number") != ACCOUNT:
        sys.exit(f"ERROR: cuenta {a.get('account_number')!r} != {ACCOUNT}. Abortando.")
    return a
