"""Controles de robustez del combo "segunda pierna" variante TODO (08/12/2026, Lean: "hacé los controles de robustez.
Si funciona quiero que creemos un bot"). SOLO LECTURA: no envia ordenes ni toca los bots.

Referencia: TODO = bailout 10 min, stop debajo del nivel del 70% de la pierna, retroceso <= 70%, riesgo <= 15%.
Partes:
  A  vecindario de parametros + deslizamiento + concentracion, sobre el cache m1 2024-01 -> 2026-12
     (bail 5/15, retroceso 65%/75%, riesgo max 12%/20%; deslizamiento entrada/salida $0.03/$0.05 y $0.05/$0.08;
      sin los 5 y 10 mejores trades)
  B  re-simulacion con velas de 10 s (trades SIP) de los trades elegidos por TODO TODAS: fill real dentro del
     minuto y orden real de stop / target / trailing
  C  fuera de muestra 2023 (nunca mirado): mismo prefiltro que el cache (shadow.candidatos), velas 1m en
     data/pilares/m1_2023 (separado del cache de la v2)
Uso: python -u pilares/segunda_pierna_rob.py A|B|C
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
import segunda_pierna_bt as BT  # noqa: E402
from alpaca_common import DATA_URL, headers, load_env  # noqa: E402

ET = SP.ET
CACHE = BT.CACHE
TODO = {"bail": 10, "stop": "62", "maxr": 0.70, "maxrisk": 0.15, "slip_in": 0.01, "slip_out": 0.02}
PERS = ["2023a", "2023b", "2024a", "2024b", "2025", "2026a", "2026b"]


def per(d):
    y, m = d[:4], int(d[5:7])
    return f"{y}{'a' if m <= 6 else 'b'}" if y in ("2023", "2024", "2026") else y


def correr(m1, dly, spl, cfgs, dias):
    """{nombre: {filtro: {periodo: [trades]}}} con reglas del bot."""
    res = {k: {f: defaultdict(list) for f in ("CAL", "TODAS")} for k in cfgs}
    for d in dias:
        pv = {k: defaultdict(list) for k in cfgs}
        dd = date.fromisoformat(d)
        for s, raw in m1[d].items():
            hb = [x for x in dly.get(s, []) if x[0] < d]
            if len(hb) < 2 or not raw:
                continue
            pc = hb[-1][4]
            ex = spl.get(s, [])
            rs30 = any(k == "reverse_splits" and (dd - timedelta(days=30)).isoformat() <= e <= d for e, k in ex)
            exd = {e for e, _ in ex}
            run = any(hb[k][2] >= 1.5 * hb[k - 1][4] and hb[k][0] not in exd for k in range(max(1, len(hb) - 10), len(hb)))
            b = [(datetime.fromisoformat(x[0].replace("Z", "+00:00")).astimezone(ET), *x[1:6]) for x in raw]
            b = [x for x in b if "04:00" <= x[0].strftime("%H:%M") <= "11:30"]
            for k, cfg in cfgs.items():
                SP.CFG.update(TODO)
                SP.CFG.update(cfg)
                for tr in SP.simular(b, pc):
                    tr["sym"], tr["d"] = s, d
                    pv[k]["TODAS"].append(tr)
                    if rs30 or run:
                        pv[k]["CAL"].append(tr)
        for k in cfgs:
            for f in ("CAL", "TODAS"):
                res[k][f][per(d)] += BT.elegir(pv[k][f])
    return res


def tabla(res, pers, titulo):
    print(f"\n{titulo}")
    print(f"{'Variante':16} | " + " | ".join(f"{p:>20}" for p in pers) + f" | {'TOTAL':>27} | +periodos")
    for k, fr in res.items():
        for f, rp in fr.items():
            cel, pos = [], 0
            for p in pers:
                xs = rp.get(p, [])
                if xs:
                    m = sum(x["R"] for x in xs) / len(xs)
                    pos += m > 0
                    cel.append(f"{len(xs):3} {m:+.3f}R ${sum(x['$'] for x in xs):>+7,.0f}")
                else:
                    cel.append("-")
            xs = [x for p in pers for x in rp.get(p, [])]
            tot = (f"{len(xs):4} {sum(x['R'] for x in xs) / len(xs):+.3f}R ${sum(x['$'] for x in xs):>+8,.0f}"
                   if xs else "-")
            print(f"{k + ' ' + f:16} | " + " | ".join(f"{c:>20}" for c in cel) + f" | {tot:>27} | "
                  f"{pos}/{sum(1 for p in pers if rp.get(p))}")


def base_cache():
    dias = sorted(f.stem for f in BT.M1.glob("*.pkl"))
    m1 = {d: pickle.loads((BT.M1 / f"{d}.pkl").read_bytes()) for d in dias}
    syms = sorted({s for d in dias for s in m1[d]})
    return dias, m1, BT.diarias(syms), BT.splits_todos()


def parte_a():
    dias, m1, dly, spl = base_cache()
    cfgs = {"TODO": {}, "bail5": {"bail": 5}, "bail15": {"bail": 15}, "retr65": {"maxr": 0.65},
            "retr75": {"maxr": 0.75}, "riesgo12": {"maxrisk": 0.12}, "riesgo20": {"maxrisk": 0.20},
            "slip3/5": {"slip_in": 0.03, "slip_out": 0.05}, "slip5/8": {"slip_in": 0.05, "slip_out": 0.08}}
    res = correr(m1, dly, spl, cfgs, dias)
    pers = PERS[2:]
    tabla(res, pers, "A) Vecindario y deslizamiento (cache 2024-01 -> 2026-12, reglas del bot, $500/R)")
    print("\nConcentracion (TODO): sin los mejores trades")
    for f in ("CAL", "TODAS"):
        xs = sorted([x for p in pers for x in res["TODO"][f].get(p, [])], key=lambda z: -z["R"])
        for n in (0, 5, 10):
            ys = xs[n:]
            print(f"  {f:5} sin top {n:2}: {len(ys)} tr {sum(y['R'] for y in ys) / len(ys):+.3f}R ${sum(y['$'] for y in ys):+,.0f}")
        print(f"  {f:5} top 10: " + ", ".join(f"{x['d']} {x['sym']} {x['R']:+.1f}R" for x in xs[:10]))
    pickle.dump({f: dict(res["TODO"][f]) for f in ("CAL", "TODAS")}, (CACHE / "segunda_pierna_todo.pkl").open("wb"))


def parte_b():
    import ross_v2 as R2
    import shadow as V1
    load_env()
    V1.H = headers()
    todo = pickle.loads((CACHE / "segunda_pierna_todo.pkl").read_bytes())
    trs = sorted({(x["d"], x["sym"], x["t"]): x for f in ("CAL", "TODAS") for p in todo[f] for x in todo[f][p]}.values(),
                 key=lambda z: z["t"])
    print(f"B) re-simulacion 10s de {len(trs)} trades (TODO CAL + TODAS)", flush=True)
    out = {}
    for n, x in enumerate(trs):
        d, s = x["d"], x["sym"]
        raw = pickle.loads((BT.M1 / f"{d}.pkl").read_bytes())[s]
        b = [(datetime.fromisoformat(y[0].replace("Z", "+00:00")).astimezone(ET), *y[1:6]) for y in raw]
        i = next((k for k, y in enumerate(b) if y[0] == x["t"]), None)
        if i is None or i < 1:
            continue
        trig = b[i - 1][2] + 0.01
        a = x["t"].strftime("%H:%M")
        z = (x["out"] + timedelta(minutes=3)).strftime("%H:%M")
        try:
            b10 = R2.bars10(s, d, [(a, z)])
        except SystemExit:
            continue
        k = next((m for m, y in enumerate(b10) if y[0] >= x["t"] and y[0] < x["t"] + timedelta(minutes=1) and y[2] >= trig), None)
        if k is None:
            out[(d, s, x["t"])] = None
            continue
        fill = max(trig, b10[k][1]) + 0.01
        stop, r = x["stop"], None
        r = fill - stop
        if r <= 0:
            out[(d, s, x["t"])] = None
            continue
        sh = int(min(SP.RIESGO / r, SP.CAP / fill))
        lows = {y[0]: y[3] for y in b}
        tgt, A, B, stB, peak = fill + 2 * r, None, None, stop, b10[k][2]
        res = None
        for m in range(k + 1, len(b10)):
            t, o, h, l, c = b10[m][:5]
            mins = (t - b10[k][0]).total_seconds() / 60
            if A is None and l <= stop:
                A = min(stop, o) - 0.02
            if B is None and l <= stB:
                B = min(stB, o) - 0.02
            if A is None and h >= tgt:
                A = max(tgt, o)
            peak = max(peak, h)
            if B is None and peak >= fill + r:
                m0 = t.replace(second=0)
                l1, l2 = lows.get(m0 - timedelta(minutes=1)), lows.get(m0 - timedelta(minutes=2))
                tr_ = min(l1, l2) - 0.01 if l1 and l2 and m0 - timedelta(minutes=2) > x["t"] else fill
                stB = max(stB, fill, tr_)
            if mins >= 10 and peak < fill + 0.5 * r and (A is None or B is None):
                A = A if A is not None else c - 0.02
                B = B if B is not None else c - 0.02
            if (A is not None and B is not None) or mins >= 60 or t.strftime("%H:%M") >= "11:30":
                A = A if A is not None else c - 0.02
                B = B if B is not None else c - 0.02
                px = (A + B) / 2
                res = ((px - fill) / r, sh * (px - fill))
                break
        out[(d, s, x["t"])] = res
        if n % 50 == 0:
            print(f"  {n}/{len(trs)}", flush=True)
    for f in ("CAL", "TODAS"):
        print(f"\n{f}: periodo | 1m (trades) | 10s mismos trades | sin fill en 10s")
        tot1 = tot10 = 0.0
        n1 = n10 = 0
        for p in PERS[2:]:
            xs = todo[f].get(p, [])
            ok = [(x, out.get((x["d"], x["sym"], x["t"]))) for x in xs]
            v = [(x, y) for x, y in ok if y]
            sinf = sum(1 for x, y in ok if (x["d"], x["sym"], x["t"]) in out and y is None)
            r1 = sum(x["R"] for x, _ in v)
            r10 = sum(y[0] for _, y in v)
            u10 = sum(y[1] for _, y in v)
            tot1 += r1
            tot10 += r10
            n1 += len(v)
            print(f"  {p:5} | {r1 / max(len(v), 1):+.3f}R ({len(v)}) | {r10 / max(len(v), 1):+.3f}R ${u10:+,.0f} | {sinf}")
        print(f"  TOTAL | {tot1 / max(n1, 1):+.3f}R | {tot10 / max(n1, 1):+.3f}R")


def parte_c():
    import shadow as V1
    base = load_env()
    V1.H = headers()
    SP.H = V1.H
    V1.END_OK = (datetime.now(timezone.utc) - timedelta(minutes=16)).strftime("%Y-%m-%dT%H:%M:%SZ")
    V1.M1 = CACHE / "m1_2023"
    desde, hasta = "2023-01-03", "2023-12-29"
    cal = V1.get(base + "/v2/calendar", {"start": desde, "end": hasta})
    dias = [x["date"] for x in cal]
    syms = V1.universe(base)
    V1.log(f"2023: {len(dias)} dias, universo {len(syms)}")
    spl0 = V1.splits("2022-12-28", hasta)
    cand = V1.candidatos(syms, desde, hasta, spl0)
    m1 = {}
    for n, d in enumerate(dias):
        c = cand.get(d, {})
        if c:
            got = V1.m1_day(d, sorted(c))
            m1[d] = {s: v for s, v in got.items() if v}
        if n % 25 == 0:
            V1.log(f"m1 2023 {d} ({n + 1}/{len(dias)}) {len(c)} candidatas")
    syms_c = sorted({s for d in m1 for s in m1[d]})
    f = CACHE / "daily_sp2023.pkl"
    dly = pickle.loads(f.read_bytes()) if f.exists() else {}
    falta = [s for s in syms_c if s not in dly]
    if falta:
        b = SP.bars(falta, "1Day", "2022-11-01", "2024-01-31T23:59:00Z")
        for s in falta:
            dly[s] = [(x["t"][:10], x["o"], x["h"], x["l"], x["c"]) for x in b.get(s, [])]
        f.write_bytes(pickle.dumps(dly))
    spl = defaultdict(list)
    d0 = date(2022, 11, 1)
    while d0 <= date(2024, 1, 31):
        e = min(d0 + timedelta(days=60), date(2024, 1, 31))
        tok = None
        while True:
            p = {"types": "reverse_split,forward_split", "start": d0.isoformat(), "end": e.isoformat(), "limit": 1000}
            if tok:
                p["page_token"] = tok
            j = SP.get(DATA_URL + "/v1/corporate-actions", p)
            for k, lst in (j.get("corporate_actions") or {}).items():
                for x in lst:
                    spl[x["symbol"]].append((x["ex_date"], k))
            tok = j.get("next_page_token")
            if not tok:
                break
        d0 = e + timedelta(days=1)
    dd = sorted(m1)
    res = correr(m1, dly, spl, {"TODO": {}, "BASE": {"bail": 3, "stop": "P", "maxr": 0.62, "maxrisk": 0.12}}, dd)
    tabla(res, PERS[:2], f"C) FUERA DE MUESTRA 2023 ({len(dd)} dias con candidatas, reglas del bot, $500/R)")


if __name__ == "__main__":
    load_env()
    SP.H = headers()
    {"A": parte_a, "B": parte_b, "C": parte_c}[sys.argv[1]]()
