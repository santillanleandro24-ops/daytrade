"""Baja y cachea velas 1m SIP (con premarket) de QQQ/SPY para el backtest de Riley Coleman. SOLO LECTURA."""
import pickle
import sys
from pathlib import Path

import requests

D = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(D))
import alpaca_common as A  # noqa: E402

CACHE = D / "data" / "riley"


def velas(sym, start="2025-01-01T09:00:00Z", end="2026-12-01T00:00:00Z"):
    f = CACHE / f"{sym}_1m.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    A.load_env()
    H = A.headers()
    out, tok, n = [], None, 0
    while True:
        p = {"timeframe": "1Min", "start": start, "end": end, "feed": "sip", "adjustment": "split", "limit": 10000}
        if tok:
            p["page_token"] = tok
        j = requests.get(f"{A.DATA_URL}/v2/stocks/{sym}/bars", params=p, headers=H, timeout=60).json()
        out += [(x["t"], x["o"], x["h"], x["l"], x["c"], x["v"]) for x in j.get("bars") or []]
        tok = j.get("next_page_token")
        n += 1
        if n % 10 == 0:
            print(sym, n, "paginas", len(out), out[-1][0], flush=True)
        if not tok:
            break
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_bytes(pickle.dumps(out))
    print(sym, len(out), "velas", out[0][0], "->", out[-1][0], flush=True)
    return out


if __name__ == "__main__":
    for s in sys.argv[1:] or ["QQQ", "SPY"]:
        velas(s)
