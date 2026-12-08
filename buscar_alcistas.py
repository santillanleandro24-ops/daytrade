"""Busca acciones con tendencia alcista para trades manuales de Lean (27/11). Solo lectura.
Universo: movers + most-actives de Alpaca (como vigia_hod.py), >= $5 y >= +1.5% en el dia, sin ETFs/apalancados.
Puntua: precio > VWAP, VWAP subiendo (15 min), minimos crecientes en 5m (ultimas 3 velas), minimos 1m sin romper.
Uso: python -u buscar_alcistas.py   (en el mercado; datos IEX)
"""
import vigia_hod as V, requests
from datetime import datetime
from alpaca_common import load_env
load_env()
hoy = datetime.now(V.CT).date()
syms = V.candidatos(set())
prev = V.cierre_anterior(syms, hoy)
snap = requests.get(V.D + "/v2/stocks/snapshots", params={"symbols": ",".join(syms), "feed": "iex"}, headers=V.hdr(), timeout=15).json()
pre = [s for s in syms if prev.get(s) and (snap.get(s) or {}).get("latestTrade") and snap[s]["latestTrade"]["p"] >= 5 and (snap[s]["latestTrade"]["p"]/prev[s]-1)*100 >= 1.5]
bars = V.barras_1m(pre, V.apertura_utc(hoy))
out = []
for s in pre:
    b = bars.get(s, [])
    if len(b) < 8: continue  # antes 25 (no daba nada hasta las 08:55)
    px = snap[s]["latestTrade"]["p"]
    pv=cum=0; vw=[]
    for x in b:
        pv += (x.get("vw") or x["c"])*x["v"]; cum += x["v"]; vw.append(pv/cum)
    l5 = [min(x["l"] for x in b[i:i+5]) for i in range(0, len(b) - len(b) % 5 or len(b), 5)]
    last5 = [x["l"] for x in b[-5:]]
    hl5m = all(l5[i] < l5[i+1] for i in range(len(l5)-4, len(l5)-1)) if len(l5) >= 4 else False
    hl1m = min(last5[2:]) >= min(last5[:2]) - 0.0005*px
    hod = max(x["h"] for x in b)
    score = (px > vw[-1]) + (vw[-1] > vw[-min(16, len(vw))]) + hl5m + hl1m
    bad = any(k in V.nombre(s).upper() for k in V.BAD)
    out.append((score, s, px, (px/prev[s]-1)*100, vw[-1], (vw[-1]/vw[-min(16, len(vw))]-1)*100, (px/hod-1)*100, hl5m, hl1m, sum(x["v"] for x in b), V.nombre(s)[:28], bad))
out.sort(key=lambda r: (r[0], r[3]), reverse=True)
print("tick  precio  dia%  VWAP  pend15%  vsHOD%  HL5m HL1m volIEX  nombre")
for r in [x for x in out if not x[11]][:15]:
    print(f"{r[1]:<6}{r[2]:>7.2f}{r[3]:>+6.1f}{r[4]:>8.2f}{r[5]:>+7.2f}{r[6]:>+7.2f}  {'si' if r[7] else 'no':<4} {'si' if r[8] else 'no':<4}{r[9]:>8,} {r[10]}{' [ETF]' if r[11] else ''} sc{r[0]}")
