"""Replay de la sombra Ross con datos SIP (09/12/2026, Lean: "como hubiesen quedado los bots con datos SIP?").
SOLO LECTURA del bot: usa las funciones de vivo.py cambiando el feed a SIP en memoria. Para cada dia escribe en
journal_vivo.csv los modos "replay SIP" (v2, $2), "replay SIP v3/v4/v5" y "replay SIP px1" ($1).
No pasa por el ejecutor (no manda ordenes).
Uso: python -u pilares/replay_sip.py --desde 2026-11-16 --hasta 2026-12-09
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shadow as V1  # noqa: E402
import vivo  # noqa: E402
from alpaca_common import headers, load_env  # noqa: E402


def info_sip(d, prev, info):
    from datetime import date, timedelta
    spl = vivo.splits_del_dia(d)
    start = (date.fromisoformat(prev) - timedelta(days=90)).isoformat()
    syms, out = sorted(info), {}
    for i in range(0, len(syms), 200):
        for s, b in V1.bars(syms[i:i + 200], "1Day", start, prev + "T23:59:00Z").items():
            v = [x["v"] for x in b[-50:]]
            if b and b[-1]["t"][:10] == prev and len(v) >= 10 and sum(v) > 0:
                out[s] = (info[s][0], sum(v) / len(v) / spl.get(s, 1.0))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", required=True)
    ap.add_argument("--hasta", required=True)
    a = ap.parse_args()
    base = load_env()
    V1.H = headers()
    from datetime import datetime, timedelta, timezone
    V1.END_OK = (datetime.now(timezone.utc) - timedelta(minutes=16)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cal = [x["date"] for x in V1.get(base + "/v2/calendar", {"start": "2026-11-01", "end": a.hasta})]
    for k, d in enumerate(cal):
        if not (a.desde <= d <= a.hasta) or k == 0:
            continue
        prev = cal[k - 1]
        info, sec = vivo.preparar(base, d, prev)
        inf = info_sip(d, prev, info)
        vivo.FEED = "sip"
        try:
            V1.PX_MIN = 2.0
            vivo.replay_core(d, prev, inf, sec, "replay SIP", extras=True)
            V1.PX_MIN = vivo.PX1
            vivo.replay_core(d, prev, inf, sec, "replay SIP px1", extras=False)
        finally:
            vivo.FEED, V1.PX_MIN = "iex", 2.0


if __name__ == "__main__":
    main()
