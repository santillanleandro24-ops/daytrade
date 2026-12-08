"""Backtest grande del combo "segunda pierna" (08/12/2026, Lean: "corré el backtest grande con esas variantes").
SOLO LECTURA: no envia ordenes ni toca los bots. Usa la logica de segunda_pierna.py (simular / salir) sobre el cache
de velas 1m SIP de la v2 (data/pilares/m1: candidatas diarias 2024-01 -> 2026-12, prefiltro maximo >= max($2,+10%),
cierre previo <= $18.5, volumen >= 1.5x promedio 50d; los dias de split no estan).

Variantes fijadas ANTES de correr (propuestas a Lean el 08/12 despues de la prueba chica):
  BASE   como la prueba chica (bailout 3 min, stop en el minimo del retroceso, retroceso <= 62%)
  B10    bailout 10 min
  NOB    sin bailout
  S62    stop debajo del nivel del 62% de la pierna (riesgo hasta 15%)
  R70    retroceso hasta 70%
  TODO   B10 + S62 + R70 (stop debajo del 70%)
Filtros de "lista caliente": CAL = reverse split 30d o corredora 10 sesiones; CALX = CAL o +50% antes de las 08:00 ET
(07:00 CT) ese dia; TODAS = sin filtro.
Reglas del bot en paper por dia: 1 posicion a la vez, 3 perdidas seguidas = fin. $500 por R, nocional <= $25k.
Referencia (mismos periodos, otras corridas): v2 con reglas paper = salidas_rompe.log; v5 = v5_eval.py.
Uso: python -u pilares/segunda_pierna_bt.py
"""
import pickle
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import segunda_pierna as SP  # noqa: E402
from alpaca_common import DATA_URL, headers, load_env  # noqa: E402

ET = SP.ET
CACHE = HERE.parent / "data" / "pilares"
M1 = CACHE / "m1"
DAILY = CACHE / "daily_sp.pkl"
VAR = {
    "BASE": {"bail": 3, "stop": "P", "maxr": 0.62, "maxrisk": 0.12},
    "B10": {"bail": 10, "stop": "P", "maxr": 0.62, "maxrisk": 0.12},
    "NOB": {"bail": 0, "stop": "P", "maxr": 0.62, "maxrisk": 0.12},
    "S62": {"bail": 3, "stop": "62", "maxr": 0.62, "maxrisk": 0.15},
    "R70": {"bail": 3, "stop": "P", "maxr": 0.70, "maxrisk": 0.12},
    "TODO": {"bail": 10, "stop": "62", "maxr": 0.70, "maxrisk": 0.15},
}
FILTROS = ("CAL", "CALX", "TODAS")


def per(d):
    y, m = d[:4], int(d[5:7])
    return f"{y}{'a' if m <= 6 else 'b'}" if y in ("2024", "2026") else y


def diarias(syms):
    have = pickle.loads(DAILY.read_bytes()) if DAILY.exists() else {}
    falta = [s for s in syms if s not in have]
    if falta:
        end = (datetime.now(timezone.utc) - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
        b = SP.bars(falta, "1Day", "2023-11-01", end)
        for s in falta:
            have[s] = [(x["t"][:10], x["o"], x["h"], x["l"], x["c"]) for x in b.get(s, [])]
        DAILY.write_bytes(pickle.dumps(have))
    return have


def splits_todos():
    """{sym: [(ex_date, tipo)]} de splits 2023-11 -> hoy."""
    out = defaultdict(list)
    d = date(2023, 11, 1)
    while d <= date.today():
        e = min(d + timedelta(days=60), date.today())
        tok = None
        while True:
            p = {"types": "reverse_split,forward_split", "start": d.isoformat(), "end": e.isoformat(), "limit": 1000}
            if tok:
                p["page_token"] = tok
            j = SP.get(DATA_URL + "/v1/corporate-actions", p)
            for k, lst in (j.get("corporate_actions") or {}).items():
                for x in lst:
                    out[x["symbol"]].append((x["ex_date"], k))
            tok = j.get("next_page_token")
            if not tok:
                break
        d = e + timedelta(days=1)
    return out


def elegir(trs):
    sel, libre, perd = [], None, 0
    for x in sorted(trs, key=lambda z: z["t"]):
        if libre is not None and x["t"] < libre:
            continue
        if perd >= 3:
            break
        sel.append(x)
        libre = x["out"]
        perd = perd + 1 if x["R"] < 0 else 0
    return sel


def main():
    load_env()
    SP.H = headers()
    dias = sorted(f.stem for f in M1.glob("*.pkl"))
    m1 = {d: pickle.loads((M1 / f"{d}.pkl").read_bytes()) for d in dias}
    syms = sorted({s for d in dias for s in m1[d]})
    print(f"dias {len(dias)} ({dias[0]} -> {dias[-1]}), simbolos {len(syms)}", flush=True)
    dly = diarias(syms)
    spl = splits_todos()
    print(f"diarias {sum(1 for s in syms if dly.get(s))} simbolos, splits {sum(len(v) for v in spl.values())}", flush=True)
    res = {v: {f: defaultdict(list) for f in FILTROS} for v in VAR}
    crudo = {v: defaultdict(list) for v in VAR}
    for n_d, d in enumerate(dias):
        por_var = {v: defaultdict(list) for v in VAR}
        for s, raw in m1[d].items():
            hb = [x for x in dly.get(s, []) if x[0] < d]
            if len(hb) < 2 or not raw:
                continue
            pc = hb[-1][4]
            ex = spl.get(s, [])
            dd = date.fromisoformat(d)
            rs30 = any(k == "reverse_splits" and (dd - timedelta(days=30)).isoformat() <= e <= d for e, k in ex)
            exd = {e for e, _ in ex}
            run = any(hb[k][2] >= 1.5 * hb[k - 1][4] and hb[k][0] not in exd for k in range(max(1, len(hb) - 10), len(hb)))
            b = [(datetime.fromisoformat(x[0].replace("Z", "+00:00")).astimezone(ET), x[1], x[2], x[3], x[4], x[5])
                 for x in raw]
            b = [x for x in b if "04:00" <= x[0].strftime("%H:%M") <= "11:30"]
            pm50 = any(x[2] >= 1.5 * pc for x in b if x[0].strftime("%H:%M") < "08:00")
            for v, cfg in VAR.items():
                SP.CFG.update(cfg)
                for tr in SP.simular(b, pc):
                    tr["sym"], tr["d"] = s, d
                    crudo[v][per(d)].append(tr)
                    por_var[v]["TODAS"].append(tr)
                    if rs30 or run:
                        por_var[v]["CAL"].append(tr)
                    if rs30 or run or pm50:
                        por_var[v]["CALX"].append(tr)
        for v in VAR:
            for f in FILTROS:
                res[v][f][per(d)] += elegir(por_var[v][f])
        if n_d % 100 == 0:
            print(f"  {d} ({n_d + 1}/{len(dias)})", flush=True)
    pers = ["2024a", "2024b", "2025", "2026a", "2026b"]
    print("\nCon reglas del bot (1 posicion, 3 perdidas = fin), $500 por R:")
    print(f"{'Variante':12} | " + " | ".join(f"{p:>21}" for p in pers) + f" | {'TOTAL':>30}")
    for v in VAR:
        for f in FILTROS:
            cel = []
            for p in pers + ["TOTAL"]:
                xs = [x for q in pers for x in res[v][f][q]] if p == "TOTAL" else res[v][f][p]
                if not xs:
                    cel.append("-")
                    continue
                c = f"{len(xs):4} {sum(x['R'] for x in xs) / len(xs):+.3f}R ${sum(x['$'] for x in xs):>+8,.0f}"
                cel.append(c + (f" {sum(x['R'] > 0 for x in xs) / len(xs):.0%}g" if p == "TOTAL" else ""))
            print(f"{v + ' ' + f:12} | " + " | ".join(f"{c:>21}" for c in cel[:-1]) + f" | {cel[-1]:>30}")
    print("\nDistribucion de R (TODO CALX, con reglas): ", end="")
    xs = [x for q in pers for x in res["TODO"]["CALX"][q]]
    for a, b_ in ((-9, -0.5), (-0.5, 0), (0, 1), (1, 3), (3, 99)):
        ys = [x for x in xs if a <= x["R"] < b_]
        print(f"[{a},{b_}) {len(ys)} ${sum(x['$'] for x in ys):+,.0f} | ", end="")
    print("\nMejores 10 trades (TODO CALX):")
    for x in sorted(xs, key=lambda z: -z["R"])[:10]:
        print(f"  {x['d']} {x['sym']:5} {x['t'].strftime('%H:%M')} ET entra {x['fill']:.2f} stop {x['stop']:.2f} "
              f"-> {x['salA']:.2f}/{x['salB']:.2f} {x['R']:+.2f}R ${x['$']:+,.0f} ({x['why']})")
    pickle.dump({v: {f: dict(res[v][f]) for f in FILTROS} for v in VAR}, (CACHE / "segunda_pierna_bt.pkl").open("wb"))


if __name__ == "__main__":
    main()
