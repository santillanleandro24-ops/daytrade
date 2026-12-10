"""Entradas nuevas sacadas de 21 recaps de Ross (18/08-21/09/2026). 10/12/2026, pedido de Lean. SOLO LECTURA.

Usa el cache de velas 1m SIP de la v2 (data/pilares/m1 2024-26 y m1_2023 para fuera de muestra) y la salida de la
segunda pierna (segunda_pierna.salir: mitad en +2R, mitad con stop a BE en +1R y trailing bajo 2 minimos de 1m,
bailout 10 min si no llega a +0.5R, tiempo 60 min / 11:30 ET). $500 por R, nocional <= $25k, slip $0.02.
Reglas del bot por dia: 1 posicion a la vez, 3 perdidas seguidas = fin del dia, 1 entrada por accion por dia.

Setups FIJADOS ANTES de correr:
  RETEST  (GRML 6.55 el 21/09, JUNS 8.75 el 21/08, SXTC 5.50 el 18/08): un maximo del dia L que estuvo vigente
          >= 5 velas se rompe (maximo >= L*1.03); despues una vela retestea L desde arriba (minimo entre L*0.97 y
          L*1.02); entrada cuando una vela posterior supera el maximo de la vela anterior, cierre sobre VWAP, sin que
          haya cerrado debajo de L*0.97. Stop = min(minimo del retest, L*0.97) - 0.01. Accion arriba >= 30% vs cierre
          previo. 07:00-11:00 ET.
  PMH7    (SGLY 7:00, PFSA 7:01, DAIC 7:0x): ruptura del maximo premarket (04:00-06:59 ET) entre 07:00 y 07:30 ET,
          con la accion >= +20% en ese momento y volumen de la vela >= 2x el promedio de las 10 anteriores.
          Stop = minimo de las 5 velas previas - 0.01 (riesgo 1%-12%).
Filtros de dia/accion (como ross_videos_bt / segunda_pierna_bt):
  TODAS     sin filtro
  CALIENTE  corredores (+100%) en las 5 sesiones previas en el tercio superior 2024-26 (umbral 31; Ross: 6to pilar)
  CAL       reverse split <= 30d o corredora (+50%) en las 10 sesiones previas (lista caliente de la segunda pierna)
Uso: python -u pilares/ross_entradas_bt.py [2023]
"""
import pickle
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import segunda_pierna as SP  # noqa: E402
import segunda_pierna_bt as SPB  # noqa: E402
from alpaca_common import headers, load_env  # noqa: E402

ET = SP.ET
CACHE = HERE.parent / "data" / "pilares"
RIESGO, CAP = 500.0, 25000.0
SLIP = 0.02
UMBRAL_CAL = 31
SP.CFG.update({"bail": 10, "stop": "P", "maxr": 0.70, "maxrisk": 0.15, "slip_in": SLIP, "slip_out": SLIP})


def vwap(b):
    out, cpv, cv = [], 0.0, 0.0
    for x in b:
        cpv += (x[2] + x[3] + x[4]) / 3 * x[5]
        cv += x[5]
        out.append(cpv / cv if cv else x[4])
    return out


def trade(b, i, fill, stop, setup):
    r = fill - stop
    if not (0.01 * fill <= r <= 0.15 * fill):
        return None
    res = SP.salir(b, i, fill, stop)
    if not res:
        return None
    pxA, pxB, j, why = res
    sh = int(min(RIESGO / r, CAP / fill))
    px = (pxA + pxB) / 2
    return {"t": b[i][0], "fill": fill, "stop": stop, "R": (px - fill) / r, "$": sh * (px - fill),
            "out": b[j][0], "why": why, "setup": setup}


def retest(b, pc):
    vw = vwap(b)
    H, iH = 0.0, -1
    L = None          # nivel roto candidato
    roto = armado = False
    lo_rt = None
    iRoto = -1
    for i, (t, o, h, l, c, v) in enumerate(b):
        hm = t.strftime("%H:%M")
        if L is not None and roto and armado and i > 0 and "07:00" <= hm < "11:00" and h >= b[i - 1][2] + 0.01 \
                and c >= vw[i] and b[i - 1][2] + 0.01 >= pc * 1.3:
            trig = b[i - 1][2] + 0.01
            if o <= trig * 1.03:
                fill = max(trig, o) + SLIP
                tr = trade(b, i, fill, round(min(lo_rt, L * 0.97) - 0.01, 4), "RETEST")
                if tr:
                    return [tr]
        if L is not None and roto:
            if c < L * 0.97:
                L, roto, armado = None, False, False
            elif L * 0.97 <= l <= L * 1.02 and i > iRoto:
                armado = True
                lo_rt = l if lo_rt is None else min(lo_rt, l)
        if h > H:
            if iH >= 0 and i - iH >= 5 and h >= H * 1.03 and not roto:
                L, roto, armado, lo_rt, iRoto = H, True, False, None, i
            H, iH = h, i
    return []


def pmh7(b, pc):
    pm = [x for x in b if x[0].strftime("%H:%M") < "07:00"]
    if len(pm) < 10:
        return []
    pmh = max(x[2] for x in pm)
    for i, (t, o, h, l, c, v) in enumerate(b):
        hm = t.strftime("%H:%M")
        if hm < "07:00":
            continue
        if hm >= "07:30":
            break
        trig = pmh + 0.01
        if h >= trig and i >= 10:
            vm = sum(x[5] for x in b[i - 10:i]) / 10
            if trig >= pc * 1.2 and v >= 2 * vm and o <= trig * 1.03:
                fill = max(trig, o) + SLIP
                stop = round(min(x[3] for x in b[i - 5:i]) - 0.01, 4)
                tr = trade(b, i, fill, stop, "PMH7")
                return [tr] if tr else []
            return []  # la primera ruptura no califico: no se persigue
    return []


def elegir(trs):
    sel, libre, perd, vistos = [], None, 0, set()
    for x in sorted(trs, key=lambda z: z["t"]):
        if x["sym"] in vistos or (libre is not None and x["t"] < libre):
            continue
        if perd >= 3:
            break
        sel.append(x)
        vistos.add(x["sym"])
        libre = x["out"]
        perd = perd + 1 if x["R"] < 0 else 0
    return sel


def per(d):
    y, m = d[:4], int(d[5:7])
    return f"{y}{'a' if m <= 6 else 'b'}"


def main():
    load_env()
    SP.H = headers()
    oos = "2023" in sys.argv[1:]
    M1 = CACHE / ("m1_2023" if oos else "m1")
    dly = pickle.loads((CACHE / ("daily_sp2023.pkl" if oos else "daily_sp.pkl")).read_bytes())
    dly_all = pickle.loads((CACHE / "daily_sp.pkl").read_bytes())
    for s, v in dly_all.items():
        dly.setdefault(s, v)
    # indice de calor: corredores +100% por fecha
    corr = defaultdict(int)
    for s, bs in dly.items():
        bs = sorted(bs)
        for k in range(1, len(bs)):
            if bs[k - 1][4] and bs[k][2] >= 2 * bs[k - 1][4]:
                corr[bs[k][0]] += 1
    fechas = sorted(corr)
    calor = {f: sum(corr[x] for x in fechas[max(0, i - 5):i]) for i, f in enumerate(fechas)}
    spl = SPB.splits_todos()
    dias = sorted(f.stem for f in M1.glob("*.pkl"))
    print(f"dias {len(dias)} ({dias[0]} -> {dias[-1]})", flush=True)
    res = {s: {f: defaultdict(list) for f in ("TODAS", "CALIENTE", "CAL")} for s in ("RETEST", "PMH7")}
    for n_d, d in enumerate(dias):
        m1 = pickle.loads((M1 / f"{d}.pkl").read_bytes())
        dia = {s: defaultdict(list) for s in res}
        dd = date.fromisoformat(d)
        for s, raw in m1.items():
            hb = sorted(x for x in dly.get(s, []) if x[0] < d)
            if len(hb) < 2 or not raw:
                continue
            pc = hb[-1][4]
            if not pc or not (1.5 <= pc <= 20):
                continue
            ex = spl.get(s, [])
            exd = {e for e, _ in ex}
            rs30 = any(k == "reverse_splits" and (dd - timedelta(days=30)).isoformat() <= e <= d for e, k in ex)
            run = any(hb[k][2] >= 1.5 * hb[k - 1][4] and hb[k][0] not in exd for k in range(max(1, len(hb) - 10), len(hb)))
            b = [(datetime.fromisoformat(x[0].replace("Z", "+00:00")).astimezone(ET), x[1], x[2], x[3], x[4], x[5])
                 for x in raw]
            b = [x for x in b if "04:00" <= x[0].strftime("%H:%M") <= "11:30"]
            for nom, fn in (("RETEST", retest), ("PMH7", pmh7)):
                for tr in fn(b, pc):
                    tr["sym"], tr["d"] = s, d
                    dia[nom]["TODAS"].append(tr)
                    if calor.get(d, 0) > UMBRAL_CAL:
                        dia[nom]["CALIENTE"].append(tr)
                    if rs30 or run:
                        dia[nom]["CAL"].append(tr)
        for nom in res:
            for f in res[nom]:
                res[nom][f][per(d)] += elegir(dia[nom][f])
        if n_d % 100 == 0:
            print(f"  {d} ({n_d + 1}/{len(dias)})", flush=True)
    pers = sorted({per(d) for d in dias})
    print("\nReglas del bot (1 posicion, 3 perdidas = fin, 1 entrada por accion), $500/R, slip 2c:")
    print(f"{'Setup/filtro':16} | " + " | ".join(f"{p:>22}" for p in pers) + " | TOTAL")
    for nom in res:
        for f in res[nom]:
            cel = []
            for p in pers:
                xs = res[nom][f][p]
                cel.append(f"{len(xs):4} {sum(x['R'] for x in xs) / len(xs) if xs else 0:+.3f}R ${sum(x['$'] for x in xs):>+7,.0f}")
            xs = [x for p in pers for x in res[nom][f][p]]
            tot = (f"{len(xs)} {sum(x['R'] for x in xs) / len(xs) if xs else 0:+.3f}R ${sum(x['$'] for x in xs):+,.0f} "
                   f"{sum(x['R'] > 0 for x in xs) / max(1, len(xs)):.0%}g")
            print(f"{nom + ' ' + f:16} | " + " | ".join(f"{c:>22}" for c in cel) + " | " + tot)
    out = CACHE / f"ross_entradas_bt{'_2023' if oos else ''}.pkl"
    pickle.dump({n: {f: dict(v) for f, v in res[n].items()} for n in res}, out.open("wb"))


if __name__ == "__main__":
    main()
