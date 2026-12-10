"""Filtro "mercado frio" de Ross (6to pilar) sobre los bots de small caps. 10/12/2026, pedido de Lean. SOLO LECTURA.

Definicion FIJADA ANTES de mirar resultados por bot (data/pilares/calor.pkl, pilares/calor_smallcaps.py):
  calor5(d) = corredoras +100% entre las candidatas del escaner en las 5 sesiones previas a d.
  FRIO(d)   = calor5(d) < 0.8 x mediana de calor5 en las 60 sesiones previas (relativo: "se enfrio vs el ultimo
              trimestre", como lo describe Ross; transferible entre anos aunque el nivel cambie).
  Los dias sin 60 sesiones previas (enero-marzo 2023) cuentan como NO frios.
Ese dia el bot no opera. Se informa: todos / sin dias frios / solo dias frios, por periodo, y los ganadores >= +1R
que el filtro sacaria (regla no-filtrar-ganadores).
Bots: segunda pierna TODO (CAL y TODAS; 2024-26 de segunda_pierna_bt.pkl, 2023 re-simulado sobre m1_2023),
v2 con reglas paper (brutos), v5 (v5_eval).
Uso: python -u pilares/calor_bt.py
"""
import csv
import pickle
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import ross_v3_filtros as V3  # noqa: E402
import segunda_pierna as SP  # noqa: E402
import segunda_pierna_bt as SPB  # noqa: E402
import shadow as V1  # noqa: E402
import v5_eval as V5  # noqa: E402
from alpaca_common import headers, load_env  # noqa: E402

CACHE = HERE.parent / "data" / "pilares"
ET = SP.ET


def frio_dias():
    cal = pickle.loads((CACHE / "calor.pkl").read_bytes())
    f = sorted(cal)
    out = {}
    for i, d in enumerate(f):
        if i < 65:
            out[d] = False
            continue
        med = statistics.median(cal[x][1] for x in f[i - 60:i])
        out[d] = cal[d][1] < 0.8 * med
    return out


def per(d):
    y, m = d[:4], int(d[5:7])
    return f"{y}{'a' if m <= 6 else 'b'}" if y != "2025" else "2025"


def sp_2023():
    """Segunda pierna TODO sobre 2023, igual que segunda_pierna_bt (CAL y TODAS)."""
    load_env()
    SP.H = headers()
    SP.CFG.update(SPB.VAR["TODO"])
    dly = pickle.loads((CACHE / "daily_sp2023.pkl").read_bytes())
    spl = SPB.splits_todos()
    out = {"CAL": [], "TODAS": []}
    for fpk in sorted((CACHE / "m1_2023").glob("*.pkl")):
        d = fpk.stem
        m1 = pickle.loads(fpk.read_bytes())
        dia = {"CAL": [], "TODAS": []}
        dd = date.fromisoformat(d)
        for s, raw in m1.items():
            hb = [x for x in dly.get(s, []) if x[0] < d]
            if len(hb) < 2 or not raw:
                continue
            pc = hb[-1][4]
            ex = spl.get(s, [])
            rs30 = any(k == "reverse_splits" and (dd - timedelta(days=30)).isoformat() <= e <= d for e, k in ex)
            exd = {e for e, _ in ex}
            run = any(hb[k][2] >= 1.5 * hb[k - 1][4] and hb[k][0] not in exd for k in range(max(1, len(hb) - 10), len(hb)))
            b = [(datetime.fromisoformat(x[0].replace("Z", "+00:00")).astimezone(ET), x[1], x[2], x[3], x[4], x[5])
                 for x in raw]
            b = [x for x in b if "04:00" <= x[0].strftime("%H:%M") <= "11:30"]
            for tr in SP.simular(b, pc):
                tr["sym"], tr["d"] = s, d
                dia["TODAS"].append(tr)
                if rs30 or run:
                    dia["CAL"].append(tr)
        for k in dia:
            out[k] += SPB.elegir(dia[k])
    return out


def v5_trades():
    out = []
    m1 = {}
    for fn in V5.DEF:
        if not (HERE / fn).exists():
            continue
        rows = sorted(csv.DictReader((HERE / fn).open(encoding="utf-8")), key=lambda r: (r["Fecha"], r["Hora ET"]))
        seen = set()
        for r in rows:
            k = (r["Fecha"], r["Ticker"])
            if k in seen:
                continue
            seen.add(k)
            if r["Fecha"] not in m1:
                m1.clear()
                p = V1.M1 / f"{r['Fecha']}.pkl"
                m1[r["Fecha"]] = pickle.loads(p.read_bytes()) if p.exists() else {}
            x = dict(r)
            x["_t"] = datetime.fromisoformat(f"{r['Fecha']}T{r['Hora ET']}").replace(tzinfo=V3.ET)
            try:
                f = V3.feats_1m(x, m1[r["Fecha"]].get(r["Ticker"], []), 1)
            except (ZeroDivisionError, ValueError, KeyError):
                f = {}
            if V5.cumple(float(r["Sube %"]), f.get("Caida 60m %")):
                out.append({"d": r["Fecha"], "sym": r["Ticker"], "R": float(r["R"]), "$": float(r["$"])})
    return out


def v2_trades():
    out = []
    for p in ("2024a", "2024b", "2025", "2026a", "2026b"):
        xs = pickle.loads((HERE / f"brutos_v2_{p}.pkl").read_bytes())
        dia, perd, libre, vistos = None, 0, None, set()
        for x in sorted(xs, key=lambda z: z["_t_in"]):
            if x["Fecha"] != dia:
                dia, perd, libre = x["Fecha"], 0, None
            if (x["Fecha"], x["Ticker"]) in vistos or perd >= 3 or (libre is not None and x["_t_in"] < libre):
                continue
            vistos.add((x["Fecha"], x["Ticker"]))
            libre = x["_t_out"]
            perd = perd + 1 if x["R"] < 0 else 0
            out.append({"d": x["Fecha"], "sym": x["Ticker"], "R": x["R"], "$": x["$"]})
    return out


def tabla(nombre, xs, frio):
    pers = sorted({per(x["d"]) for x in xs})
    print(f"\n{nombre}")
    print(f"{'':10} | " + " | ".join(f"{p:>20}" for p in pers) + " | TOTAL")

    def cel(ys):
        return f"{len(ys):4} {sum(y['R'] for y in ys) / len(ys) if ys else 0:+.3f}R ${sum(y['$'] for y in ys):>+7,.0f}"

    for et, cond in (("todos", lambda x: True), ("SIN FRIO", lambda x: not frio.get(x["d"], False)),
                     ("solo frio", lambda x: frio.get(x["d"], False))):
        ys = [x for x in xs if cond(x)]
        pos = sum(1 for p in pers if sum(y["$"] for y in ys if per(y["d"]) == p) > 0)
        print(f"{et:10} | " + " | ".join(f"{cel([y for y in ys if per(y['d']) == p]):>20}" for p in pers)
              + f" | {cel(ys)} {pos}/{len(pers)} periodos +")
    big = [x for x in xs if frio.get(x["d"], False) and x["R"] >= 1]
    print(f"  ganadores >= +1R en dias frios (se perderian): {len(big)}, ${sum(x['$'] for x in big):+,.0f}")


def main():
    frio = frio_dias()
    for y in ("2023", "2024", "2025", "2026"):
        ds = [d for d in frio if d.startswith(y)]
        print(f"{y}: {sum(frio[d] for d in ds)} dias frios de {len(ds)}")
    spbt = pickle.loads((CACHE / "segunda_pierna_bt.pkl").read_bytes())
    s23 = sp_2023()
    for filt in ("TODAS", "CAL"):
        xs = [x for p, v in spbt["TODO"][filt].items() for x in v] + s23[filt]
        tabla(f"Segunda pierna TODO {filt} (2023 = fuera de muestra)", xs, frio)
    tabla("v5 (primera entrada + sacudida/+100%)", v5_trades(), frio)
    tabla("v2 con reglas paper", v2_trades(), frio)


if __name__ == "__main__":
    main()
