"""Andrew Aziz - "Stocks in Play" ORB 5 min (Zarattini, Barbon & Aziz 2024, SFI RP 24-98; original 2016-2023,
top 20 neto +1,600%, Sharpe 2.81). Pedido de Lean 02/12/2026. Fuera de muestra 2025-2026. SOLO LECTURA.
Reglas: universo apertura > $5, vol prom 14d >= 1M, ATR14 > $0.50. RVOL = volumen de la vela 9:30-9:35 /
promedio de esa vela en los 14 dias previos; >= 1 (100%); top 20 por RVOL. Direccion = color de la 1ra vela 5m
(doji no). Entrada: orden stop en el maximo (long) / minimo (short) del rango de apertura, desde las 9:35 hasta el
cierre. Stop: 10% del ATR14 desde la entrada. Salida: stop o cierre del dia. Tamano: riesgo 1% ($250 de $25k),
apalancamiento 4x repartido en 20 (nocional max $5k por accion). Costo $0.0035/accion por lado (+ variante 1c slip).
Uso: python -u aziz/bt_sip.py
"""
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import datos_sip as DS  # noqa: E402

CAP, RIESGO, COM = 25000.0, 250.0, 0.0035
PERIODOS = [("2025", "2025-01-01", "2025-12-31"), ("2026 ene-jun", "2026-01-01", "2026-06-30"),
            ("2026 jul-nov", "2026-07-01", "2026-12-31")]


def candidatos(top=20):
    dia = DS.diarias(DS.universo())
    el, atr = DS.elegibles(dia)
    ap = pickle.loads((DS.C / "aperturas.pkl").read_bytes())
    dias = sorted(ap)
    hist = defaultdict(list)  # sym -> volumenes de apertura previos
    out = {}
    for d in dias:
        c = []
        for s in el.get(d, ()):
            x = ap[d].get(s)
            h = hist[s][-14:]
            if x and len(h) >= 10 and x[0] > 5:
                rv = x[4] / (sum(h) / len(h)) if sum(h) else 0
                if rv >= 1 and x[3] != x[0]:
                    c.append((rv, s, x, atr[(s, d)]))
        for s, x in ap[d].items():
            hist[s].append(x[4])
        if d >= "2025-01-01":
            out[d] = sorted(c, reverse=True)[:top]
    return out


def simular(cands, k_atr=0.10, slip=0.0, top=20, peor=False):
    tr = []
    for d, cs in sorted(cands.items()):
        cs = cs[:top]
        m1 = DS.velas_1m(d, [s for _, s, _, _ in cs])
        for rv, s, (o, h, l, c, v), a in cs:
            lado = 1 if c > o else -1
            nivel = h if lado == 1 else l
            bars = [b for b in m1.get(s, []) if b[0] >= 575]
            if not bars:
                continue
            e = None
            for i, (m, bo, bh, bl, bc) in enumerate(bars):
                if e is None:
                    if (bh >= nivel) if lado == 1 else (bl <= nivel):
                        e = (max(nivel, bo) if lado == 1 else min(nivel, bo)) + slip * lado
                        st = e - k_atr * a * lado
                        sh = int(min(RIESGO / (k_atr * a), 4 * CAP / top / e))
                        # misma vela de entrada: optimista = solo si cierra pasado el stop; peor = si el extremo lo toca
                        ext = (bl if lado == 1 else bh) if peor else bc
                        if (ext <= st) if lado == 1 else (ext >= st):
                            px = st - slip * lado
                            break
                    continue
                if (bl <= st) if lado == 1 else (bh >= st):
                    px = (min(st, bo) if lado == 1 else max(st, bo)) - slip * lado
                    break
            else:
                if e is None:
                    continue
                px = bars[-1][4] - slip * lado
            if e is None or sh <= 0:
                continue
            pnl = ((px - e) * lado - 2 * COM) * sh
            tr.append((d, s, lado, pnl, pnl / (k_atr * a * sh), sh * e))
    return tr


def informe(tr, nom):
    print(f"\n--- {nom} ---")
    for p, a, b in PERIODOS:
        x = [t for t in tr if a <= t[0] <= b]
        if not x:
            continue
        r = np.array([t[4] for t in x])
        usd = sum(t[3] for t in x)
        pd_ = defaultdict(float)
        for t in x:
            pd_[t[0]] += t[3]
        dv = np.array(list(pd_.values()))
        sh = dv.mean() / dv.std() * np.sqrt(252) if dv.std() else 0
        print(f"{p:13s} {len(x):5d} tr  win {np.mean(r > 0) * 100:3.0f}%  {r.mean():+.3f}R/trade  ${usd:+10,.0f}  "
              f"({usd / CAP * 100:+.0f}% de $25k)  Sharpe diario {sh:+.2f}")
    mes = defaultdict(float)
    for t in tr:
        mes[t[0][:7]] += t[3]
    print("por mes $:", " ".join(f"{m[2:]}:{v / 1000:+.1f}k" for m, v in sorted(mes.items())))
    lg = [t[4] for t in tr if t[2] == 1]
    sh_ = [t[4] for t in tr if t[2] == -1]
    print(f"long {len(lg)} {np.mean(lg):+.3f}R | short {len(sh_)} {np.mean(sh_):+.3f}R")


if __name__ == "__main__":
    cands = candidatos(20)
    print("dias", len(cands), "candidatos promedio", np.mean([len(v) for v in cands.values()]))
    informe(simular(cands), "PAPER: top 20, stop 10% ATR, salida al cierre, costo $0.0035")
    informe(simular(cands, peor=True), "PAPER pero vela de entrada pesimista (si el extremo toca el stop, stop)")
    informe(simular(cands, slip=0.01), "idem + 1 centavo de slippage por lado")
    informe(simular(cands, k_atr=0.05), "stop 5% ATR")
    informe(simular(cands, k_atr=0.20), "stop 20% ATR")
    informe(simular(cands, top=5), "top 5")
