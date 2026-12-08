"""Helpers compartidos para los scripts de Alpaca (PAPER por defecto, LIVE solo con --live).

Nunca imprime las keys.

Modo: si el comando incluye --live (python order.py ... --live) TODOS los modulos se configuran para la cuenta
real: keys APCA_LIVE_* del .env, endpoint https://api.alpaca.markets, cuenta LIVE_ACCOUNT, capital = equity real,
journal_real.csv / descartados_real.csv. Sin --live todo queda igual que siempre (paper PA3YVWVSEVR7).
Se decide al importar, para que las constantes que otros modulos importan (VIRTUAL_CAPITAL, JOURNAL, ...) ya
salgan del modo correcto. La automatizacion puede operar en LIVE sin confirmacion por trade cuando
la ejecucion esta configurada explicitamente en ese modo; conserva los controles de cuenta y riesgo.
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
LIVE = "--live" in sys.argv
MODE = "LIVE" if LIVE else "paper"
PAPER_ACCOUNT = "PA3YVWVSEVR7"
LIVE_ACCOUNT = "196985472"
LIVE_BASE_URL = "https://api.alpaca.markets"
EXPECTED_ACCOUNT = LIVE_ACCOUNT if LIVE else PAPER_ACCOUNT
DATA_URL = "https://data.alpaca.markets"
KEY_ID_VAR, SECRET_VAR, BASE_URL_VAR = (
    ("APCA_LIVE_API_KEY_ID", "APCA_LIVE_API_SECRET_KEY", "APCA_LIVE_API_BASE_URL") if LIVE
    else ("APCA_API_KEY_ID", "APCA_API_SECRET_KEY", "APCA_API_BASE_URL"))
REQUIRED = (KEY_ID_VAR, SECRET_VAR, BASE_URL_VAR)

# Capital virtual (solo paper): los trades se dimensionan como si la cuenta tuviera VIRTUAL_CAPITAL, reinvirtiendo
# ganancias y descontando perdidas desde VIRTUAL_BASE_EQUITY (equity real al arrancar, 28/10/2026).
# None = usar el equity real de la cuenta (siempre en LIVE).
VIRTUAL_CAPITAL = None if LIVE else 25_000.00
VIRTUAL_BASE_EQUITY = 97_475.70
# Historia de la base: 99_226.37 (29/10) -> -318.24 (HMY y DAL del 02/11 no cuentan) -> -1_417.30 (03/11: suma
# los 5 trades del 22-28/10 escalados a $25k, tambien del bot) -> -10.58 (ajuste journal vs. equity real; escala fija 25k/99_226.37) para que
# el capital virtual coincida con el dashboard (25.000 + todos los trades del journal).


def load_env():
    """Carga las APCA_* del .env (override: el .env manda sobre el entorno)."""
    load_dotenv(HERE / ".env", override=True)
    missing = [k for k in REQUIRED if not os.getenv(k)]
    if missing:
        sys.exit(f"ERROR: faltan variables en .env: {', '.join(missing)}")

    base = os.environ[BASE_URL_VAR].rstrip("/")
    if base.endswith("/v2"):
        base = base[:-3]
    if LIVE:
        if base != LIVE_BASE_URL:
            sys.exit(f"ERROR: {BASE_URL_VAR} no es {LIVE_BASE_URL}. Abortando.")
        print("*** MODO LIVE: CUENTA REAL, DINERO REAL ***", flush=True)
    elif "paper-api" not in base:
        sys.exit("ERROR: APCA_API_BASE_URL no es el endpoint PAPER. Abortando.")
    return base


def verify_account(base):
    """Devuelve la cuenta; frena si no es la cuenta esperada (paper PA3YVWVSEVR7, o LIVE_ACCOUNT con --live)."""
    import requests

    r = requests.get(f"{base}/v2/account", headers=headers(), timeout=10)
    r.raise_for_status()
    acct = r.json()
    if acct.get("account_number") != EXPECTED_ACCOUNT:
        sys.exit(f"ERROR: account_number {acct.get('account_number')!r} != {EXPECTED_ACCOUNT}. Abortando.")
    return acct


def trading_equity(acct):
    """Capital sobre el que se calculan riesgo, tope de nocional y lock (virtual si esta configurado)."""
    real = float(acct["equity"])
    if VIRTUAL_CAPITAL is None:
        return real
    return VIRTUAL_CAPITAL + (real - VIRTUAL_BASE_EQUITY)


def capital_label():
    return "capital virtual" if VIRTUAL_CAPITAL is not None else "equity"


def headers():
    return {
        "APCA-API-KEY-ID": os.environ[KEY_ID_VAR],
        "APCA-API-SECRET-KEY": os.environ[SECRET_VAR],
    }


def cierre_hoy_ct(base):
    """Hora de cierre de HOY en CT segun el calendario de Alpaca (13:00 ET en dias de cierre temprano como
    Black Friday). None si hoy no hay mercado o no se pudo leer. Agregado 26/11."""
    import requests
    from datetime import datetime
    from zoneinfo import ZoneInfo

    ct, et = ZoneInfo("America/Chicago"), ZoneInfo("America/New_York")
    hoy = datetime.now(ct).date().isoformat()
    try:
        r = requests.get(f"{base}/v2/calendar", params={"start": hoy, "end": hoy}, headers=headers(), timeout=10)
        r.raise_for_status()
        d = [x for x in r.json() if x["date"] == hoy]
    except Exception:  # noqa: BLE001
        return None
    if not d:
        return None
    h, m = map(int, d[0]["close"].split(":"))
    return datetime.fromisoformat(hoy).replace(hour=h, minute=m, tzinfo=et).astimezone(ct)


def horarios_del_dia(base, corte_normal, flatten_normal):
    """(corte de entradas, flatten) ajustados a un cierre temprano: corte = cierre - 60 min, flatten = cierre - 15 min,
    nunca mas tarde que los horarios normales."""
    from datetime import timedelta

    c = cierre_hoy_ct(base)
    if c is None:
        return corte_normal, flatten_normal
    return min(corte_normal, (c - timedelta(minutes=60)).time()), min(flatten_normal, (c - timedelta(minutes=15)).time())
