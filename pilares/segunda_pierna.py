"""Combo "segunda pierna" (08/12/2026, pedido de Lean: ideas 1+2+3 para parecerse a Ross en EZGO). SOLO LECTURA:
no envia ordenes ni toca ross_v2.py / vivo.py / ejecutor_reddit.py ni los otros bots.

Prueba chica primero (dias 01/12 en adelante) para ver si se parece a lo que hace Ross; despues backtest grande.

Idea 3 - LISTA CALIENTE (solo con datos previos a la apertura del dia):
  RS   reverse split con fecha ex en los ultimos 30 dias (incluye hoy)
  RUN  en alguna de las ultimas 10 sesiones hizo maximo >= +50% sobre el cierre previo (corredora reciente)
  Caliente = RS o RUN. (Float < 20M se informa, no filtra.)
Idea 1 - SEGUNDA PIERNA (velas 1m SIP, entradas 07:00-11:00 ET):
  pierna = desde el minimo previo hasta un maximo nuevo; vale si la accion sube >= +50% en el dia y la pierna >= +30%.
  retroceso entre 38% y 62% de la pierna (si pasa el 62% la pierna se anula), >= 3 velas despues del maximo,
  vela con minimo mas alto que el del retroceso y despues una vela que supera el maximo de la anterior (el "curl"),
  con el precio arriba del VWAP (desde las 04:00 ET). Entrada = maximo de la vela anterior + $0.01 (si abre > 3% arriba,
  no se persigue); stop = minimo del retroceso - $0.01; riesgo entre 1% y 12% del precio.
  Una entrada por pierna; despues de salir, hace falta un maximo nuevo (otra pierna) para volver a entrar.
Idea 2 - SALIDA PARTIDA: mitad A con limit en +2R; mitad B a breakeven al llegar a +1R y despues sale si una vela
  pierde el minimo de las 2 velas anteriores (corredora). Las dos: stop inicial; si a las 3 velas no llego a +0.5R sale
  todo (bailout); tope 60 min o 11:30 ET. $0.02 de deslizamiento en salidas a mercado. $500 por R, nocional <= $25k.
Universo: candidatas de la sombra de cada dia (logs/vivo_<fecha>.txt) + acciones que opero Ross ese dia (marcadas,
solo para diagnostico: nuestro scanner no las tenia).
Uso: python -u pilares/segunda_pierna.py [AAAA-MM-DD ...]
"""
import csv
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import shadow as V1  # noqa: E402
from alpaca_common import DATA_URL, headers, load_env  # noqa: E402

ET, CT = ZoneInfo("America/New_York"), ZoneInfo("America/Chicago")
DIAS = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]
RIESGO, CAP, SLIP = 500.0, 25_000.0, 0.02
H = {}
# variantes del backtest (segunda_pierna_bt.py); los valores por defecto = prueba del 08/12
CFG = {"bail": 3, "stop": "P", "maxr": 0.62, "maxrisk": 0.12, "slip_in": 0.01, "slip_out": SLIP}


def get(url, params):
    for _ in range(3):
        r = requests.get(url, headers=H, params=params, timeout=30)
        if r.status_code == 200:
            return r.json()
    return {}


def bars(syms, tf, start, end, adj="raw"):
    out, tok = defaultdict(list), None
    for i in range(0, len(syms), 50):
        tok = None
        while True:
            p = {"symbols": ",".join(syms[i:i + 50]), "timeframe": tf, "start": start, "end": end, "feed": "sip",
                 "limit": 10000, "adjustment": adj}
            if tok:
                p["page_token"] = tok
            j = get(DATA_URL + "/v2/stocks/bars", p)
            for s, bs in (j.get("bars") or {}).items():
                out[s] += bs
            tok = j.get("next_page_token")
            if not tok:
                break
    return out


def splits(start, end):
    """[(symbol, ex_date, factor)] de reverse splits (factor = old/new, 1:5 -> 5)."""
    j = get(DATA_URL + "/v1beta1/corporate-actions", {"types": "reverse_split", "start": start, "end": end,
                                                       "limit": 1000})
    return [(x["symbol"], x["ex_date"], float(x["old_rate"]) / float(x["new_rate"]))
            for x in (j.get("corporate_actions") or {}).get("reverse_splits") or []
            if x.get("old_rate") and x.get("new_rate")]


def candidatas(d):
    f = HERE / "logs" / f"vivo_{d}.txt"
    if not f.exists():
        return set()
    s = set()
    for m in re.finditer(r"candidatas nuevas: ([A-Z0-9.,]+)", f.read_text(encoding="utf-8", errors="ignore")):
        s |= set(m.group(1).strip(",").split(","))
    return s


def ross_del_dia(d):
    out = defaultdict(lambda: {"$": 0.0, "acc": set()})
    for r in csv.DictReader((HERE / "ross_real.csv").open(encoding="utf-8")):
        if r["Fecha"] == d and r["Accion"] in ("Opero", "Scalps", "Evito", "Error"):
            out[r["Ticker"]]["acc"].add(r["Accion"])
            try:
                out[r["Ticker"]]["$"] += float(r["Resultado $"])
            except ValueError:
                pass
    return out


def simular(b, pc):
    """b = velas 1m [(t ET, o, h, l, c, v)] de 04:00 a 11:30 ET. Devuelve lista de trades."""
    trades = []
    cv = cpv = 0.0
    vw = []
    for x in b:
        cpv += (x[2] + x[3] + x[4]) / 3 * x[5]
        cv += x[5]
        vw.append(cpv / cv if cv else x[4])
    Hh, iH, L0, base, P, iP, hl, broken = 0.0, -1, None, float("inf"), None, -1, False, True
    i = 0
    while i < len(b):
        t, o, h, l, c, v = b[i]
        if h > Hh:
            Hh, iH, L0, P, iP, hl = h, i, min(base, l), None, -1, False
            broken = False
            base = min(base, l)
            i += 1
            continue
        base = min(base, l)
        if broken or iH < 0 or pc is None:
            i += 1
            continue
        leg = Hh - L0
        if P is None or l < P:
            P, iP, hl = l, i, False
        retr = (Hh - P) / leg if leg > 0 else 0
        if retr > CFG["maxr"]:
            broken = True
            i += 1
            continue
        ok_leg = Hh >= pc * 1.5 and L0 > 0 and Hh / L0 >= 1.3
        if i > iP and l > P:
            hl = True
        en_hora = "07:00" <= t.strftime("%H:%M") < "11:00"
        if ok_leg and en_hora and retr >= 0.38 and i - iH >= 3 and hl and i > iP + 1 and i - 1 > iP:
            trig = b[i - 1][2] + 0.01
            if h >= trig and o <= trig * 1.03 and c >= vw[i]:
                fill = max(trig, o) + CFG["slip_in"]
                stop = round(P - 0.01 if CFG["stop"] == "P" else Hh - CFG["maxr"] * leg - 0.01, 4)
                r = fill - stop
                if 0.01 * fill <= r <= CFG["maxrisk"] * fill:
                    sh = int(min(RIESGO / r, CAP / fill))
                    res = salir(b, i, fill, stop)
                    if res:
                        pxA, pxB, j, why = res
                        px = (pxA + pxB) / 2
                        trades.append({"t": t, "fill": fill, "stop": stop, "P": P, "H": Hh, "L0": L0,
                                       "retr": retr, "salA": pxA, "salB": pxB, "R": (px - fill) / r,
                                       "$": sh * (px - fill), "sh": sh, "out": b[j][0], "why": why})
                        # otra pierna: hace falta un maximo nuevo; la base arranca en el minimo del retroceso
                        broken, base = True, P
                        i = j + 1
                        continue
        i += 1
    return trades


def salir(b, i, fill, stop):
    r = fill - stop
    tgt = fill + 2 * r
    A = B = None
    whyA = whyB = ""
    stB, peak, t0 = stop, b[i][2], b[i][0]
    if b[i][4] <= stop:
        return stop - CFG["slip_out"], stop - CFG["slip_out"], i, "Stop en la vela de entrada"
    for j in range(i + 1, len(b)):
        t, o, h, l, c, v = b[j]
        mins = (t - t0).total_seconds() / 60
        if A is None and l <= stop:
            A, whyA = min(stop, o) - CFG["slip_out"], "stop"
        if B is None and l <= stB:
            B, whyB = min(stB, o) - CFG["slip_out"], ("stop" if stB < fill else "BE/trail")
        if A is None and h >= tgt:
            A, whyA = max(tgt, o), "+2R"
        peak = max(peak, h)
        if B is None and peak >= fill + r:
            trail = min(b[j - 1][3], b[j - 2][3]) if j - 2 > i else fill
            stB = max(stB, fill, trail - 0.01)
        if CFG["bail"] and mins >= CFG["bail"] and peak < fill + 0.5 * r and (A is None or B is None):
            A = A if A is not None else c - CFG["slip_out"]
            B = B if B is not None else c - CFG["slip_out"]
            return A, B, j, f"Bailout {CFG['bail']} min"
        if A is not None and B is not None:
            return A, B, j, f"A {whyA} / B {whyB}"
        if mins >= 60 or t.strftime("%H:%M") >= "11:30":
            A = A if A is not None else c - CFG["slip_out"]
            B = B if B is not None else c - CFG["slip_out"]
            return A, B, j, "Tiempo"
    j = len(b) - 1
    return (A if A is not None else b[j][4] - CFG["slip_out"]), (B if B is not None else b[j][4] - CFG["slip_out"]), j, "Fin datos"


def main():
    global H
    load_env()
    H = headers()
    dias = sys.argv[1:] or DIAS
    rs = splits((date.fromisoformat(dias[0]) - timedelta(days=31)).isoformat(), dias[-1])
    jv = list(csv.DictReader((HERE / "journal_vivo.csv").open(encoding="utf-8")))
    tot = defaultdict(lambda: [0, 0.0, 0.0])
    for d in dias:
        cand = candidatas(d)
        ross = ross_del_dia(d)
        univ = sorted(cand | {s for s, x in ross.items() if x["acc"] & {"Opero", "Scalps"}})
        dd = date.fromisoformat(d)
        hist = bars(univ, "1Day", (dd - timedelta(days=20)).isoformat(), (dd - timedelta(days=1)).isoformat() + "T23:59:00Z")
        hoy_split = {s: f for s, ex, f in rs if ex == d}
        m1 = bars(univ, "1Min", f"{d}T09:00:00Z", f"{d}T16:30:00Z")
        print(f"\n===== {d}  (candidatas {len(cand)}, universo {len(univ)}) =====")
        filas = []
        for s in univ:
            hb = hist.get(s) or []
            if not hb or not m1.get(s):
                continue
            pc = hb[-1]["c"] * hoy_split.get(s, 1.0)
            rs30 = any(x == s and (dd - timedelta(days=30)).isoformat() <= ex <= d for x, ex, _ in rs)
            spl_days = {ex for x, ex, _ in rs if x == s}
            run = any(hb[k]["h"] >= 1.5 * hb[k - 1]["c"] and hb[k]["t"][:10] not in spl_days
                      for k in range(max(1, len(hb) - 10), len(hb)))
            hot = rs30 or run
            b = [(V1.tparse(x["t"]) if hasattr(V1, "tparse") else datetime.fromisoformat(x["t"][:19] + "+00:00").astimezone(ET),
                  x["o"], x["h"], x["l"], x["c"], x["v"]) for x in m1[s]]
            b = [x for x in b if "04:00" <= x[0].strftime("%H:%M") <= "11:30"]
            for tr in simular(b, pc):
                filas.append((s, hot, rs30, run, s not in cand, tr))
        for s, hot, rs30, run, solo_ross, tr in sorted(filas, key=lambda z: z[5]["t"]):
            tag = ("CALIENTE " + "+".join(k for k, v in (("RS", rs30), ("RUN", run)) if v)) if hot else "fria"
            rr = ross.get(s)
            rtxt = (f"Ross OPERO ${rr['$']:+,.0f}" if rr and rr["acc"] & {"Opero", "Scalps"} else
                    "Ross la EVITO" if rr and "Evito" in rr["acc"] else "Ross no")
            print(f"  {tr['t'].astimezone(CT).strftime('%H:%M')} CT {s:5} {tag:13} pierna {tr['L0']:.2f}->{tr['H']:.2f} "
                  f"retroceso a {tr['P']:.2f} ({tr['retr']:.0%}) | entra {tr['fill']:.2f} stop {tr['stop']:.2f} -> "
                  f"A {tr['salA']:.2f} B {tr['salB']:.2f} ({tr['why']}) {tr['R']:+.2f}R ${tr['$']:+,.0f} | {rtxt}"
                  + (" | [no estaba en nuestro scanner]" if solo_ross else ""))
            for k, cond in (("COMBO (calientes)", hot and not solo_ross), ("Todas (scanner)", not solo_ross)):
                if cond:
                    tot[(d, k)][0] += 1
                    tot[(d, k)][1] += tr["R"]
                    tot[(d, k)][2] += tr["$"]
        ops = {s: x for s, x in ross.items() if x["acc"] & {"Opero", "Scalps"}}
        hechas = {f[0] for f in filas if f[1]}
        print(f"  Ross opero: " + (", ".join(f"{s} ${x['$']:+,.0f}" + (" (no en scanner)" if s not in cand else "")
                                          for s, x in ops.items()) or "sin video") +
              f" | el COMBO tomo de esas: {', '.join(sorted(hechas & set(ops))) or '-'}")
        for modo in ("vivo IEX", "vivo IEX v5"):
            xs = [r for r in jv if r["Fecha"] == d and r["Modo"] == modo] or \
                 [r for r in jv if r["Fecha"] == d and r["Modo"] == modo.replace("vivo", "replay")]
            print(f"  {modo.replace('vivo IEX', 'v2') if modo == 'vivo IEX' else 'v5':3}: {len(xs)} tr "
                  f"{sum(float(r['R']) for r in xs):+.2f}R ${sum(float(r['$']) for r in xs):+,.0f}")
        for k in ("COMBO (calientes)", "Todas (scanner)"):
            n, R, u = tot[(d, k)]
            print(f"  {k}: {n} tr {R:+.2f}R ${u:+,.0f}")
    print("\n===== TOTAL =====")
    for k in ("COMBO (calientes)", "Todas (scanner)"):
        n = sum(tot[(d, k)][0] for d in dias)
        print(f"  {k}: {n} tr {sum(tot[(d, k)][1] for d in dias):+.2f}R ${sum(tot[(d, k)][2] for d in dias):+,.0f}")


if __name__ == "__main__":
    main()
