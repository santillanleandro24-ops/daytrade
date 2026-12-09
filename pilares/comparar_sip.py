"""Sombra Ross: datos IEX (lo que vio el bot) vs SIP (todas las bolsas) por version y dia. SOLO LECTURA. 09/12/2026.
IEX: "replay IEX..." (replay_iex.py, mismo codigo que el SIP). SIP: "replay SIP..." (replay_sip.py).
"v2 sin re" = v2 solo con la 1ra entrada por accion (como el paper; aproximado: no recalcula la posicion ocupada).
Paper = journal_reddit_ross.csv (Accion = Opero).
Uso: python -u pilares/comparar_sip.py --desde 2026-11-16 --hasta 2026-12-09
"""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERS = ["", " v3", " v4", " v5", " px1"]
NOM = {"": "v2", " v3": "v3", " v4": "v4", " v5": "v5", " px1": "px1 ($1)"}


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="2026-11-16")
    ap.add_argument("--hasta", default="2026-12-09")
    a = ap.parse_args()
    jv = [r for r in csv.DictReader((HERE / "journal_vivo.csv").open(encoding="utf-8"))
          if a.desde <= r["Fecha"] <= a.hasta]
    por = defaultdict(list)
    for r in jv:
        por[(r["Fecha"], r["Modo"])].append(r)
    dias = sorted({r["Fecha"] for r in jv if r["Modo"].startswith("replay SIP")})
    modos = {r["Modo"] for r in jv}

    def iex(d, v):
        return por.get((d, "replay IEX" + v), [])

    def sinre(rows):
        vis, out = set(), []
        for r in sorted(rows, key=lambda z: z["Hora ET"]):
            if r["Ticker"] not in vis:
                vis.add(r["Ticker"])
                out.append(r)
        return out

    tot = defaultdict(lambda: [0, 0.0, 0.0])
    print(f"Dias con replay SIP: {len(dias)} ({dias[0] if dias else '-'} a {dias[-1] if dias else '-'})\n")
    print(f"{'Fecha':10} | " + " | ".join(f"{NOM[v]:>9} IEX  {NOM[v]:>9} SIP" for v in VERS))
    for d in dias:
        cel = []
        for v in VERS:
            i = iex(d, v)
            s = por.get((d, "replay SIP" + v), [])
            ri = sum(f(r["$"]) for r in i) if i is not None else None
            rs = sum(f(r["$"]) for r in s)
            for k, rows in ((f"{NOM[v]} IEX", i), (f"{NOM[v]} SIP", s)):
                if rows is not None:
                    t = tot[k]
                    t[0] += len(rows)
                    t[1] += sum(f(r["R"]) for r in rows)
                    t[2] += sum(f(r["$"]) for r in rows)
            cel.append(f"{('%+7.0f' % ri) if ri is not None else '      -':>13}  {rs:+13.0f}")
        for k, src in (("v2 sin re IEX", iex(d, "")), ("v2 sin re SIP", por.get((d, "replay SIP"), []))):
            if src is not None:
                rows = sinre(src)
                t = tot[k]
                t[0] += len(rows)
                t[1] += sum(f(r["R"]) for r in rows)
                t[2] += sum(f(r["$"]) for r in rows)
        print(f"{d:10} | " + " | ".join(cel))
    print("\nTOTAL del periodo (trades, R, $; sombra $500/R):")
    for v in list(VERS) + ["v2 sin re"]:
        nm = NOM.get(v, v)
        a_, b_ = tot[f"{nm} IEX"], tot[f"{nm} SIP"]
        print(f"  {nm:10} IEX {a_[0]:3} tr {a_[1]:+6.2f}R ${a_[2]:>+8,.0f} | SIP {b_[0]:3} tr {b_[1]:+6.2f}R ${b_[2]:>+8,.0f}"
              f" | dif SIP-IEX ${b_[2] - a_[2]:>+8,.0f}")
    pp = [r for r in csv.DictReader((HERE / "journal_reddit_ross.csv").open(encoding="utf-8"))
          if r["Accion"] == "Opero" and a.desde <= r["Fecha"] <= a.hasta]
    print(f"\nPAPER real (IEX, $2, sin re-entradas, desde 04/12): {len(pp)} tr {sum(f(r['R']) for r in pp):+.2f}R "
          f"${sum(f(r['$']) for r in pp):+,.0f}")
    dp = sorted({r["Fecha"] for r in pp} | {d for d in dias if d >= "2026-12-04"})
    for v, nm in (("", "v2 SIP"),):
        xs = [r for d in dp for r in sinre(por.get((d, "replay SIP" + v), []))]
        print(f"  mismos dias del paper, v2 SIP sin re-entradas: {len(xs)} tr {sum(f(r['R']) for r in xs):+.2f}R "
              f"${sum(f(r['$']) for r in xs):+,.0f}")


if __name__ == "__main__":
    main()
