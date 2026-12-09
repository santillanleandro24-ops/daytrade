"""Replay IEX de la sombra Ross con el codigo actual (v2-v5 y px1) para comparar contra replay_sip.py. 09/12/2026.
SOLO LECTURA (no pasa por el ejecutor). Uso: python -u pilares/replay_iex.py --desde 2026-11-16 --hasta 2026-12-09"""
import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shadow as V1  # noqa: E402
import vivo  # noqa: E402
from alpaca_common import headers, load_env  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--desde", required=True)
ap.add_argument("--hasta", required=True)
a = ap.parse_args()
base = load_env()
V1.H = headers()
V1.END_OK = (datetime.now(timezone.utc) - timedelta(minutes=16)).strftime("%Y-%m-%dT%H:%M:%SZ")
cal = [x["date"] for x in V1.get(base + "/v2/calendar", {"start": "2026-11-01", "end": a.hasta})]
for k, d in enumerate(cal):
    if k == 0 or not (a.desde <= d <= a.hasta):
        continue
    info, sec = vivo.preparar(base, d, cal[k - 1])
    vivo.replay_core(d, cal[k - 1], info, sec, "replay IEX", extras=True)
    vivo.px1_dia(d, cal[k - 1], info, sec, "replay IEX px1")
