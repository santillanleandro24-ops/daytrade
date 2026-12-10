"""Pilares de Ross sobre la segunda pierna TODO (10/12/2026, pedido de Lean). SOLO LECTURA.
Trades: segunda_pierna_bt.pkl (2024-26) + 2023 re-simulado (calor_bt.sp_2023), guardados en
data/pilares/sp_todo_trades.pkl. Filtros FIJADOS ANTES de mirar:
  TOP2    la accion es 1ra o 2da en % de suba (ultimo cierre <= hora de entrada vs cierre previo) entre las
          candidatas del dia en ese minuto (Ross: "las curvas que funcionan son las de los 2 lideres", 20/08)
  TOP5    igual, top 5
  FL20    acciones en circulacion < 20M (SEC, sin dato = pasa)  (pilar 5)
  FL10    < 10M
  SINFRIO calor_bt.frio_dias (6to pilar)
Filtro despues de elegir (no libera lugares): aproximacion conservadora.
Uso: python -u pilares/sp_ross_filtros_bt.py
"""
import pickle
import sys
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import calor_bt as CB  # noqa: E402
import shadow as V1  # noqa: E402

CACHE = HERE.parent / "data" / "pilares"
ET = CB.ET


def trades():
    f = CACHE / "sp_todo_trades.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    spbt = pickle.loads((CACHE / "segunda_pierna_bt.pkl").read_bytes())
    s23 = CB.sp_2023()
    out = {k: [x for v in spbt["TODO"][k].values() for x in v] + s23[k] for k in ("TODAS", "CAL")}
    f.write_bytes(pickle.dumps(out))
    return out


def rangos(xs):
    dly = pickle.loads((CACHE / "daily_sp.pkl").read_bytes())
    d23 = pickle.loads((CACHE / "daily_sp2023.pkl").read_bytes())
    for s, v in d23.items():
        dly[s] = sorted(set(dly.get(s, [])) | set(v))
    porfecha = defaultdict(list)
    for x in xs:
        porfecha[x["d"]].append(x)
    for d, ys in porfecha.items():
        carp = "m1_2023" if d < "2024" else "m1"
        m = pickle.loads((CACHE / carp / f"{d}.pkl").read_bytes())
        series = {}
        for s, raw in m.items():
            hb = [b for b in dly.get(s, []) if b[0] < d]
            if not hb or not raw or not hb[-1][4]:
                continue
            ts = [datetime.fromisoformat(b[0].replace("Z", "+00:00")) for b in raw]
            series[s] = (ts, [b[4] for b in raw], hb[-1][4])
        for x in ys:
            t = x["t"]
            g = {}
            for s, (ts, cs, pc) in series.items():
                k = bisect_right(ts, t) - 1
                if k >= 0:
                    g[s] = cs[k] / pc - 1
            orden = sorted(g, key=lambda s: -g[s])
            x["rank"] = orden.index(x["sym"]) + 1 if x["sym"] in orden else 99


def main():
    tr = trades()
    frio = CB.frio_dias()
    syms = sorted({x["sym"] for k in tr for x in tr[k]})
    sec = V1.sec_shares(syms)
    for k in tr:
        rangos(tr[k])
        for x in tr[k]:
            fl = [a for f_, a in sec.get(x["sym"], []) if f_ < x["d"]]
            x["float"] = fl[-1] if fl else None
    filtros = {
        "todos": lambda x: True,
        "TOP2": lambda x: x["rank"] <= 2,
        "TOP5": lambda x: x["rank"] <= 5,
        "FL20": lambda x: x["float"] is None or x["float"] < 20e6,
        "FL10": lambda x: x["float"] is None or x["float"] < 10e6,
        "SINFRIO": lambda x: not frio.get(x["d"], False),
        "TOP5+SINFRIO": lambda x: x["rank"] <= 5 and not frio.get(x["d"], False),
        "FL20+SINFRIO": lambda x: (x["float"] is None or x["float"] < 20e6) and not frio.get(x["d"], False),
    }
    for k in ("TODAS", "CAL"):
        xs = tr[k]
        pers = sorted({CB.per(x["d"]) for x in xs})
        print(f"\nSegunda pierna TODO {k}  (2023 = fuera de muestra)")
        print(f"{'filtro':13} | " + " | ".join(f"{p:>19}" for p in pers) + " | TOTAL")
        for nom, fl in filtros.items():
            ys = [x for x in xs if fl(x)]
            cel = []
            pos = 0
            for p in pers:
                zs = [y for y in ys if CB.per(y["d"]) == p]
                usd = sum(z["$"] for z in zs)
                pos += usd > 0
                cel.append(f"{len(zs):3} {sum(z['R'] for z in zs) / len(zs) if zs else 0:+.3f} ${usd:>+6,.0f}")
            big = sum(1 for x in xs if x["R"] >= 1 and not fl(x))
            print(f"{nom:13} | " + " | ".join(f"{c:>19}" for c in cel)
                  + f" | {len(ys)} {sum(y['R'] for y in ys) / max(1, len(ys)):+.3f}R ${sum(y['$'] for y in ys):+,.0f} "
                    f"{pos}/{len(pers)}+ pierde {big} gan>=1R")
        r = defaultdict(list)
        for x in xs:
            r[min(x["rank"], 11)].append(x["R"])
        print("  R por ranking: " + ", ".join(f"#{k2 if k2 < 11 else '11+'} {len(v)} {sum(v) / len(v):+.2f}"
                                             for k2, v in sorted(r.items())))


if __name__ == "__main__":
    main()
