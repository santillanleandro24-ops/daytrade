"""Busqueda sistematica de patrones LONG en IPOs (se pueden operar en Alpaca). Solo analisis, NO opera.

Regla para no enganarnos: un patron solo "sirve" si da R promedio > 0 en los 3 anos POR SEPARADO
(IPOs de 2024, 2025 y 2026), con al menos MIN_N trades en cada ano. Todo con costos (0.2% ida y vuelta).
Si en la misma vela tocan stop y target, cuenta stop. R = resultado % / riesgo % (distancia al stop).
$ = con capital virtual $25k, riesgo 2% ($500) y nocional <= capital (como Jarvis).

Familias:
  A  ORB del dia 1 (rango de los primeros 30 min desde que empieza a operar), intradia
  B  ORB del dia 2 (primeros 30 min), intradia
  C  Pullback al VWAP del dia 2 (estilo Jarvis), intradia
  D  Comprar al cierre del dia 1 fuerte, vender al dia siguiente (overnight)
  E  Ruptura de base: nuevo maximo desde el IPO despues de una base de 10+ dias (estilo O'Neil), hasta 20 dias
  F  Recupera el precio IPO: estuvo 3+ cierres debajo del precio IPO y vuelve a cerrar arriba, hasta 10 dias
  G  "Vuelve a la etiqueta" (patron 1 de la sombra) y variantes, hasta 10 dias
Uso: python -u patterns.py
"""
import statistics as st

from analyze import load
from short_d1 import bars5

COST = 0.2
MIN_N = 8
YEARS = ("2024", "2025", "2026")


def usd(ret, risk):
    pos = min(500 / (risk / 100), 25_000) if risk > 0 else 25_000
    return pos * ret / 100


def trade(d0, e, stop, exit_px, tag=""):
    risk = (e - stop) / e * 100
    ret = (exit_px - e) / e * 100 - COST
    return {"d0": d0, "ret": ret, "risk": risk, "R": ret / risk if risk > 0 else 0, "usd": usd(ret, risk), "tag": tag}


# ---------- intradia ----------
def with_vwap(bs):
    pv = vol = 0.0
    out = []
    for z in bs:
        tp = (z["h"] + z["l"] + z["c"]) / 3
        pv += tp * z["v"]; vol += z["v"]
        out.append({**z, "vw": pv / vol if vol else z["c"]})
    return out


def run_intraday(bs, k, e, stop, tgt):
    """Desde la vela k (la de entrada) hasta el cierre. Stop primero."""
    for z in bs[k:]:
        if z["l"] <= stop:
            return stop
        if tgt and z["h"] >= tgt:
            return tgt
    return bs[-1]["c"]


def orb(bs, mins=30, rr=2.0, stop_mode="low"):
    n = mins // 5
    if len(bs) < n + 6:
        return None
    orh, orl = max(z["h"] for z in bs[:n]), min(z["l"] for z in bs[:n])
    for k in range(n, len(bs)):
        z = bs[k]
        if z["t"] >= "15:00":
            return None
        if z["h"] > orh:
            e = max(orh + 0.01, z["o"])
            stop = orl if stop_mode == "low" else (orh + orl) / 2
            if e <= stop or (e - stop) / e > 0.15:
                return None
            tgt = e + rr * (e - stop) if rr else None
            return e, stop, run_intraday(bs, k, e, stop, tgt)
    return None


def vwap_pullback(bs, rr=2.0):
    bs = with_vwap(bs)
    hi_above = False
    for k in range(6, len(bs) - 1):
        z, p = bs[k], bs[k - 1]
        if z["t"] >= "15:00":
            return None
        rng = st.mean(x["h"] - x["l"] for x in bs[max(0, k - 12):k])
        if p["c"] > p["vw"] + rng:
            hi_above = True
        touched = min(x["l"] for x in bs[max(0, k - 3):k + 1]) <= z["vw"] + 0.15 * rng
        if hi_above and touched and z["c"] > z["vw"] and z["c"] > z["o"] and z["c"] > p["h"]:
            e = z["c"]
            stop = min(x["l"] for x in bs[max(0, k - 3):k + 1]) - 0.01
            if e <= stop or (e - stop) / e > 0.15:
                return None
            return e, stop, run_intraday(bs, k + 1, e, stop, e + rr * (e - stop))
    return None


# ---------- diario ----------
def run_daily(b, i, e, stop, tgt, hold, entry_day_checks=True):
    """Desde el dia i (entrada) hasta i+hold-1. Stop primero; si abre debajo del stop, sale en la apertura."""
    for j in range(i, min(i + hold, len(b))):
        if j > i and b[j]["o"] <= stop:
            return b[j]["o"]
        if (entry_day_checks or j > i) and b[j]["l"] <= stop:
            return stop
        if tgt and (entry_day_checks or j > i) and b[j]["h"] >= tgt:
            return tgt
    return b[min(i + hold, len(b)) - 1]["c"]


def fam_A(data, B):
    out = {}
    for mins in (15, 30):
        for rr in (2.0, None):
            for name, cond in (("todos", lambda x: True),
                               ("abrio <= +30% del precio IPO", lambda x: x["b"][0]["o"] <= x["px"] * 1.3)):
                T = []
                for s, x in data.items():
                    bs = sorted(B[s][x["b"][0]["d"]], key=lambda z: z["t"])
                    if not cond(x):
                        continue
                    r = orb(bs, mins, rr)
                    if r:
                        T.append(trade(x["d0"], *r))
                out[f"A ORB dia 1 {mins}m, {'2R' if rr else 'al cierre'}, {name}"] = T
    return out


def fam_B(data, B):
    out = {}
    for mins in (15, 30):
        for rr in (2.0, None):
            for name, cond in (("todos", lambda x: True),
                               ("dia 1 cerro arriba del IPO", lambda x: x["b"][0]["c"] > x["px"]),
                               ("dia 1 cerro en tercio alto", lambda x: x["b"][0]["c"] >= x["b"][0]["l"] + 2 / 3 * (x["b"][0]["h"] - x["b"][0]["l"])),
                               ("dia 2 abre arriba del cierre d1", lambda x: x["b"][1]["o"] > x["b"][0]["c"])):
                T = []
                for s, x in data.items():
                    if not cond(x):
                        continue
                    bs = sorted(B[s][x["b"][1]["d"]], key=lambda z: z["t"])
                    r = orb(bs, mins, rr)
                    if r:
                        T.append(trade(x["d0"], *r))
                out[f"B ORB dia 2 {mins}m, {'2R' if rr else 'al cierre'}, {name}"] = T
    return out


def fam_C(data, B):
    out = {}
    for name, cond in (("todos", lambda x: True), ("dia 1 cerro arriba del IPO", lambda x: x["b"][0]["c"] > x["px"])):
        T = []
        for s, x in data.items():
            if not cond(x):
                continue
            bs = sorted(B[s][x["b"][1]["d"]], key=lambda z: z["t"])
            r = vwap_pullback(bs)
            if r:
                T.append(trade(x["d0"], *r))
        out[f"C pullback VWAP dia 2, 2R, {name}"] = T
    return out


def fam_D(data):
    out = {}
    for name, cond in (("cerro en el 10% alto del rango y verde", lambda d: d["c"] >= d["h"] - 0.1 * (d["h"] - d["l"]) and d["c"] > d["o"]),
                       ("cerro en tercio alto", lambda d: d["c"] >= d["l"] + 2 / 3 * (d["h"] - d["l"])),
                       ("cerro en tercio bajo", lambda d: d["c"] <= d["l"] + 1 / 3 * (d["h"] - d["l"]))):
        for ex in ("apertura d2", "cierre d2"):
            T = []
            for x in data.values():
                d1, d2 = x["b"][0], x["b"][1]
                if d1["h"] <= d1["l"] or not cond(d1):
                    continue
                stop = d1["l"]
                e = d1["c"]
                if ex == "apertura d2" or d2["o"] <= stop:
                    xp = d2["o"]                      # vende en la apertura (o abre debajo del stop)
                else:
                    xp = stop if d2["l"] <= stop else d2["c"]
                T.append(trade(x["d0"], e, stop, xp))
            out[f"D compra cierre d1 ({name}), vende {ex}"] = T
    return out


def fam_E(data):
    out = {}
    for base_days, max_depth in ((10, 0.25), (10, 0.35), (15, 0.30)):
        for stop_pct, tgt_pct in ((8, 20), (8, None), (10, 25)):
            T = []
            for x in data.values():
                b = x["b"]
                for i in range(base_days + 1, min(90, len(b) - 1)):
                    prior_hi = max(z["h"] for z in b[:i])
                    base = b[i - base_days:i]
                    bh, bl = max(z["h"] for z in base), min(z["l"] for z in base)
                    if bh < prior_hi * 0.97 or (bh - bl) / bh > max_depth:
                        continue                      # la base tiene que estar pegada al maximo y ser angosta
                    if b[i]["h"] > prior_hi:
                        e = max(prior_hi + 0.01, b[i]["o"])
                        stop = e * (1 - stop_pct / 100)
                        tgt = e * (1 + tgt_pct / 100) if tgt_pct else None
                        T.append(trade(x["d0"], e, stop, run_daily(b, i, e, stop, tgt, 20)))
                        break
            out[f"E ruptura de base {base_days}d prof<={int(max_depth * 100)}%, stop {stop_pct}%, "
                f"{'target ' + str(tgt_pct) + '%' if tgt_pct else 'cierre dia 20'}"] = T
    return out


def fam_F(data):
    out = {}
    for stop_mode in ("minimo de la base", "10%"):
        for tgt_pct in (10, 20):
            T = []
            for x in data.values():
                b, px = x["b"], x["px"]
                below = 0
                for i in range(1, min(120, len(b) - 1)):
                    if b[i]["c"] < px:
                        below += 1
                        continue
                    if below >= 3 and b[i]["c"] > px:
                        e = b[i + 1]["o"]
                        lo = min(z["l"] for z in b[max(0, i - below):i + 1])
                        stop = lo - 0.01 if stop_mode != "10%" else e * 0.9
                        if e <= stop or (e - stop) / e > 0.25:
                            break
                        T.append(trade(x["d0"], e, stop, run_daily(b, i + 1, e, stop, e * (1 + tgt_pct / 100), 10)))
                        break
                    below = 0
            out[f"F recupera el precio IPO (3+ cierres abajo), stop {stop_mode}, target {tgt_pct}%"] = T
    return out


def fam_G(data):
    out = {}
    for name, need_close_above in (("toca la etiqueta", False), ("toca y CIERRA arriba (compra al cierre)", True)):
        for tgt_pct, stop_pct in ((10, 15), (10, 10), (15, 15), (8, 12)):
            T = []
            for x in data.values():
                b, px = x["b"], x["px"]
                if b[0]["c"] <= px:
                    continue
                for k in range(1, min(30, len(b))):
                    if b[k]["l"] <= px:
                        if need_close_above:
                            if b[k]["c"] <= px or k + 1 >= len(b):
                                break
                            e = b[k]["c"]
                            stop, tgt = e * (1 - stop_pct / 100), e * (1 + tgt_pct / 100)
                            T.append(trade(x["d0"], e, stop, run_daily(b, k + 1, e, stop, tgt, 10)))
                        else:
                            e = min(px, b[k]["o"])
                            stop, tgt = e * (1 - stop_pct / 100), e * (1 + tgt_pct / 100)
                            T.append(trade(x["d0"], e, stop, run_daily(b, k, e, stop, tgt, 10)))
                        break
            out[f"G vuelve a la etiqueta ({name}), target {tgt_pct}% stop {stop_pct}%"] = T
    return out


def summarize(name, T):
    cells, ok = [], True
    for y in YEARS:
        sub = [t for t in T if t["d0"][:4] == y]
        if len(sub) < MIN_N:
            ok = False
            cells.append(f"n={len(sub):>3}        -        ")
            continue
        aR = st.mean(t["R"] for t in sub)
        ok &= aR > 0
        cells.append(f"n={len(sub):>3} {sum(t['ret'] > 0 for t in sub) / len(sub) * 100:>3.0f}% {aR:>+5.2f}R "
                     f"${st.mean(t['usd'] for t in sub):>+5.0f}")
    return ok, f"{'**' if ok else '  '} {name:<78} | " + " | ".join(cells)


def main():
    data = load()
    B = bars5()
    data = {s: x for s, x in data.items() if s in B and len(x["b"]) >= 3}
    fams = {}
    for f in (lambda: fam_A(data, B), lambda: fam_B(data, B), lambda: fam_C(data, B),
              lambda: fam_D(data), lambda: fam_E(data), lambda: fam_F(data), lambda: fam_G(data)):
        fams.update(f())
    print(f"IPOs: {len(data)} | celdas por ano de IPO: n, % ganadores, R promedio, $ promedio por trade "
          f"(riesgo $500) | ** = R > 0 en los 3 anos con n >= {MIN_N}\n")
    print(f"   {'patron':<78} | {'2024':^27} | {'2025':^27} | {'2026':^27}")
    winners = []
    for name, T in fams.items():
        ok, line = summarize(name, T)
        print(line)
        if ok:
            winners.append(name)
    print(f"\nPatrones que pasan la regla de los 3 anos: {len(winners)} de {len(fams)} probados")
    for w in winners:
        print("  - " + w)


if __name__ == "__main__":
    main()
