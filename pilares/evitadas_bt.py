"""Backtest de los motivos por los que Ross EVITA o PIERDE (pilares/ross_evitadas.md) como filtros de entrada de la
sombra Ross v2. SOLO LECTURA (no toca bots ni ordenes). 09/12/2026, pedido de Lean.

Base: brutos_v2_<per>.pkl (todos los trades simulados 2024-26) + reglas del paper (elegir: 1ra entrada por accion,
1 posicion, corte 3 perdidas, $500/R). Features con velas 1m del cache (data/pilares/m1), SOLO velas cerradas antes
del minuto de entrada:
  vol      volumen acumulado del dia (desde 04:00 ET) antes de la entrada          -> POCO_VOLUMEN
  tt       topping tails en las ultimas 10 velas (mecha sup >= 50% del rango, rango >= 2%)  -> TOPPING_TAILS
  rojo     vol velas rojas / vol velas verdes en las ultimas 15 velas             -> VOL_ROJO_MAYOR
  ext      suba ya hecha a las 04:00 (apertura 1ra vela vs cierre previo), % del total al entrar -> EXTENDIDA
  etb      easy_to_borrow HOY en Alpaca (no hay historico: sesgado, solo orientativo) -> EASY_BORROW
Reglas de dia: corte tras la 1ra perdida (arranque rojo) y tras 2 perdidas seguidas.
Uso: python -u pilares/evitadas_bt.py
"""
import pickle
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import shadow as V1
from posiciones_eval import PERS, elegir

HERE = Path(__file__).resolve().parent
M1 = V1.CACHE / "m1"
FEAT = HERE / "evitadas_features.pkl"


def features(trades):
    cache = pickle.loads(FEAT.read_bytes()) if FEAT.exists() else {}
    porfecha = defaultdict(list)
    for x in trades:
        k = (x["Fecha"], x["Ticker"], x["_t_in"].isoformat())
        if k not in cache:
            porfecha[x["Fecha"]].append((k, x))
    for d, xs in porfecha.items():
        f = M1 / f"{d}.pkl"
        day = pickle.loads(f.read_bytes()) if f.exists() else {}
        for k, x in xs:
            b = day.get(x["Ticker"], [])
            t_in = x["_t_in"].replace(second=0)
            prev = [y for y in b if datetime.fromisoformat(y[0].replace("Z", "+00:00")) < t_in]
            if not prev:
                cache[k] = None
                continue
            vol = sum(y[5] for y in prev)
            tt = 0
            for y in prev[-10:]:
                o, h, l, c = y[1:5]
                rng = h - l
                if l > 0 and rng / l >= 0.02 and (h - max(o, c)) >= 0.5 * rng:
                    tt += 1
            ult = prev[-15:]
            vr = sum(y[5] for y in ult if y[4] < y[1])
            vv = sum(y[5] for y in ult if y[4] > y[1])
            rojo = vr / vv if vv else 9.9
            pc = x["Entrada"] / (1 + float(x["Sube %"]) / 100)
            sube_total = x["Entrada"] - pc
            ext = (prev[0][1] - pc) / sube_total * 100 if sube_total > 0 else 0
            cache[k] = {"vol": vol, "tt": tt, "rojo": rojo, "ext": ext}
    FEAT.write_bytes(pickle.dumps(cache))
    for x in trades:
        x.update(cache.get((x["Fecha"], x["Ticker"], x["_t_in"].isoformat())) or {})
    return trades


def etb_map():
    f = HERE / "evitadas_etb.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    from ross_v2 import load_env, headers
    base = load_env()
    V1.H = headers()
    a = V1.get(base + "/v2/assets", {"status": "active", "asset_class": "us_equity"})
    m = {x["symbol"]: bool(x.get("easy_to_borrow")) for x in a}
    f.write_bytes(pickle.dumps(m))
    return m


def elegir_corte(trades, corte):
    """Como elegir(1 posicion) pero para el dia tras `corte` perdidas seguidas."""
    out, perd, libre, vistos = [], 0, None, set()
    for x in sorted(trades, key=lambda z: z["_t_in"]):
        if (x["Fecha"], x["Ticker"]) in vistos or perd >= corte or (libre and x["_t_in"] <= libre):
            continue
        out.append(x)
        vistos.add((x["Fecha"], x["Ticker"]))
        libre = x["_t_out"]
        perd = perd + 1 if x["R"] < 0 else 0
    return out


def fmt(xs):
    if not xs:
        return f"{0:4} tr {'-':>7} ${0:>+8,.0f}"
    return f"{len(xs):4} tr {sum(t['R'] for t in xs) / len(xs):+.3f}R ${sum(t['$'] for t in xs):>+8,.0f}"


def main():
    etb = etb_map()
    brutos = {}
    for p in PERS:
        xs = pickle.loads((HERE / f"brutos_v2_{p}.pkl").read_bytes())
        for x in xs:
            x["R"], x["$"], x["Entrada"] = float(x["R"]), float(x["$"]), float(x["Entrada"])
            x["etb"] = etb.get(x["Ticker"])
        brutos[p] = features(xs)
        V1.log(f"{p}: {len(xs)} brutos con features")

    filtros = {
        "base (paper hoy)": lambda x: True,
        "vol >= 500k": lambda x: x.get("vol", 0) >= 5e5,
        "vol >= 1M": lambda x: x.get("vol", 0) >= 1e6,
        "vol >= 2M": lambda x: x.get("vol", 0) >= 2e6,
        "topping tails <= 1": lambda x: x.get("tt", 0) <= 1,
        "topping tails = 0": lambda x: x.get("tt", 0) == 0,
        "rojo/verde <= 1": lambda x: x.get("rojo", 0) <= 1,
        "rojo/verde <= 0.7": lambda x: x.get("rojo", 0) <= 0.7,
        "extendida < 50%": lambda x: x.get("ext", 0) < 50,
        "extendida < 25%": lambda x: x.get("ext", 0) < 25,
        "no easy_to_borrow (hoy)": lambda x: x.get("etb") is not True,
    }
    res = {}
    for nom, fn in filtros.items():
        res[nom] = {}
        for p in PERS:
            byday = defaultdict(list)
            for x in brutos[p]:
                if fn(x):
                    byday[x["Fecha"]].append(x)
            res[nom][p] = [t for d in sorted(byday) for t in elegir(byday[d], 1, False)]
    for corte in (1, 2):
        nom = f"corte tras {corte} perdida{'s' if corte > 1 else ''}"
        res[nom] = {}
        for p in PERS:
            byday = defaultdict(list)
            for x in brutos[p]:
                byday[x["Fecha"]].append(x)
            res[nom][p] = [t for d in sorted(byday) for t in elegir_corte(byday[d], corte)]

    base = res["base (paper hoy)"]
    kb = {p: {(t["Fecha"], t["Ticker"]): t for t in base[p]} for p in PERS}
    print(f"\n{'Filtro':26} | " + " | ".join(f"{p:^24}" for p in PERS) + f" | {'TOTAL':^24} | mejora/5 | ganad.>=1R bloq ($)")
    for nom, r in res.items():
        tot = [t for p in PERS for t in r[p]]
        mej = sum(1 for p in PERS if sum(t["$"] for t in r[p]) > sum(t["$"] for t in base[p]))
        ks = {(t["Fecha"], t["Ticker"]) for t in tot}
        bloq = [t for p in PERS for k, t in kb[p].items() if k not in ks and t["R"] >= 1]
        print(f"{nom:26} | " + " | ".join(fmt(r[p]) for p in PERS) + f" | {fmt(tot)} | {mej}/5"
              f" | {len(bloq)} (${sum(t['$'] for t in bloq):+,.0f})")
    # cuanto pesa cada feature entre ganadores y perdedores de la base
    print("\nPromedios en los trades del paper (base): ganadores >= 1R vs perdedores")
    tb = [t for p in PERS for t in base[p] if "vol" in t]
    for k in ("vol", "tt", "rojo", "ext"):
        g = [t[k] for t in tb if t["R"] >= 1]
        l_ = [t[k] for t in tb if t["R"] < 0]
        print(f"  {k:5} ganadores {sorted(g)[len(g) // 2]:>12,.2f} (mediana)  perdedores {sorted(l_)[len(l_) // 2]:>12,.2f}")
    e = [t for t in tb if t.get("etb") is not None]
    for v in (True, False):
        xs = [t for t in e if t["etb"] is v]
        print(f"  easy_to_borrow={v}: {fmt(xs)}")


if __name__ == "__main__":
    main()
