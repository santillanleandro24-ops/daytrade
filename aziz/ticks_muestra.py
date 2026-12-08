"""Resuelve con TICKS (trades SIP) el minuto de entrada del ORB "Stocks in Play": con stop de 10% ATR la vela 1m
no dice si el stop se toco antes o despues de la ruptura. Muestra aleatoria de N trades del backtest (top 20, 10% ATR).
Fill = primer trade que toca el nivel (stop order); stop si un trade posterior del mismo minuto toca entrada - 0.1 ATR;
si no, sigue con velas 1m como bt_sip. Compara con optimista/pesimista en la MISMA muestra. SOLO LECTURA.
Uso: python -u aziz/ticks_muestra.py [N]
"""
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bt_sip as B  # noqa: E402
import datos_sip as DS  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 500
K = 0.10
BAD = set("BW4PZUCNRGHQM79I")  # condiciones que no forman precio (como pilares/ross_v2) + odd lots


def ticks(sym, d, m):
    t0 = datetime.fromisoformat(d + "T00:00").replace(tzinfo=DS.ET) + timedelta(minutes=m)
    out, tok = [], None
    while True:
        p = {"start": t0.isoformat(), "end": (t0 + timedelta(seconds=59.999)).isoformat(), "feed": "sip",
             "limit": 10000}
        if tok:
            p["page_token"] = tok
        j = DS.get(f"{DS.A.DATA_URL}/v2/stocks/{sym}/trades", p)
        out += [x["p"] for x in j.get("trades") or [] if not (BAD & set(x.get("c") or []))]
        tok = j.get("next_page_token")
        if not tok or len(out) > 60000:
            break
    # los ticks vienen SIN ajustar por splits y las velas SI: escalar con la vela 1m cruda vs ajustada
    q = {"timeframe": "1Min", "start": t0.isoformat(), "end": (t0 + timedelta(seconds=59)).isoformat(), "feed": "sip"}
    raw = (DS.get(f"{DS.A.DATA_URL}/v2/stocks/{sym}/bars", {**q, "adjustment": "raw"}).get("bars") or [{}])[0]
    adj = (DS.get(f"{DS.A.DATA_URL}/v2/stocks/{sym}/bars", {**q, "adjustment": "split"}).get("bars") or [{}])[0]
    f = adj["c"] / raw["c"] if raw.get("c") and adj.get("c") else 1.0
    return [x * f for x in out]


def casos(cands):
    out = []
    for d, cs in sorted(cands.items()):
        m1 = DS.velas_1m(d, [s for _, s, _, _ in cs])
        for rv, s, (o, h, l, c, v), a in cs:
            lado = 1 if c > o else -1
            nivel = h if lado == 1 else l
            bars = [b for b in m1.get(s, []) if b[0] >= 575]
            for i, b in enumerate(bars):
                if (b[2] >= nivel) if lado == 1 else (b[3] <= nivel):
                    out.append((d, s, lado, nivel, a, bars, i))
                    break
    return out


def resto(lado, e, st, bars, i0):
    for m, bo, bh, bl, bc in bars[i0:]:
        if (bl <= st) if lado == 1 else (bh >= st):
            return min(st, bo) if lado == 1 else max(st, bo)
    return bars[-1][4]


def r_de(lado, e, px, a):
    return ((px - e) * lado - 2 * B.COM) / (K * a)


if __name__ == "__main__":
    random.seed(7)
    cs = casos(B.candidatos(20))
    muestra = random.sample(cs, N)
    res = []
    for n, (d, s, lado, nivel, a, bars, i) in enumerate(muestra):
        m, bo, bh, bl, bc = bars[i]
        # optimista / pesimista (como bt_sip)
        e = max(nivel, bo) if lado == 1 else min(nivel, bo)
        st = e - K * a * lado
        opt = st if ((bc <= st) if lado == 1 else (bc >= st)) else resto(lado, e, st, bars, i + 1)
        pes = st if ((bl <= st) if lado == 1 else (bh >= st)) else resto(lado, e, st, bars, i + 1)
        # ticks
        tk = ticks(s, d, m)
        k0 = next((k for k, p in enumerate(tk) if (p >= nivel if lado == 1 else p <= nivel)), None)
        if k0 is None:
            continue
        et = tk[k0]
        stt = et - K * a * lado
        hit = next((p for p in tk[k0 + 1:] if (p <= stt if lado == 1 else p >= stt)), None)
        tpx = hit if hit is not None else resto(lado, et, stt, bars, i + 1)
        res.append((d, r_de(lado, e, opt, a), r_de(lado, e, pes, a), r_de(lado, et, tpx, a),
                    (et - nivel) * lado / (K * a), hit is not None))
        if abs(res[-1][3]) > 3 or res[-1][4] > 2:
            print("  raro:", d, s, "lado", lado, "nivel", nivel, "fill tick", et, "barra", (bo, bh, bl, bc), "ATR", round(a, 2),
                  "R ticks", round(res[-1][3], 2), flush=True)
        if n % 50 == 0:
            print(n, d, s, flush=True)
    import csv
    with open(Path(__file__).resolve().parents[1] / "reportes" / "aziz_ticks.csv", "w", newline="") as fh:
        csv.writer(fh).writerows([("fecha", "R_opt", "R_pes", "R_ticks", "slip_entrada_R", "stop_minuto_entrada")] + res)
    R = np.array([x[1:5] for x in res], dtype=float)
    print(f"\nMuestra {len(res)} trades (de {len(cs)}), R/trade:")
    print(f"  optimista 1m  {R[:, 0].mean():+.3f}R")
    print(f"  pesimista 1m  {R[:, 1].mean():+.3f}R")
    print(f"  TICKS (real)  {R[:, 2].mean():+.3f}R   win {np.mean(R[:, 2] > 0) * 100:.0f}%   "
          f"stop en el minuto de entrada {np.mean([x[5] for x in res]) * 100:.0f}%   "
          f"slippage de entrada promedio {R[:, 3].mean():+.3f}R")
    print(f"  TICKS mediana {np.median(R[:, 2]):+.2f}R | media sin el 1% extremo de cada lado "
          f"{np.mean(np.sort(R[:, 2])[len(R) // 100:-max(1, len(R) // 100)]):+.3f}R")
    for nom, a_, b_ in B.PERIODOS:
        x = np.array([r[3] for r in res if a_ <= r[0] <= b_])
        if len(x):
            print(f"  {nom:13s} {len(x):4d} tr  ticks {x.mean():+.3f}R")
