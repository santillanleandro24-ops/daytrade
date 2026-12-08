"""SOMBRA Qullamaggie (breakout swing) - pedido de Lean 02/12/2026. SOLO LECTURA: no envia ordenes, no toca cuentas.
Correr despues del cierre (rutina de cierre): python -u qull/sombra.py
Por cada dia de mercado nuevo (desde el ultimo procesado):
 1. setups al cierre previo (reglas de bt_breakout.py): top 2% por suba 21/63/126d en los ultimos 30 dias, precio >= $3,
    $vol 20d >= $5M, ADR >= 3.5%, rango 3d <= 1.5 ADR (base) / <= 1.0 ADR (selectiva), minimos crecientes,
    cierre > SMA20 subiendo, >= 75% del maximo de 63d. Nivel = maximo de 10 dias.
 2. ruptura ese dia con velas 1m: compra en max(nivel, maximo de los primeros 5 min) desde 9:35 ET; stop = minimo del
    dia; riesgo <= 1 ADR. El mismo dia sale si pierde el minimo.
 3. gestion diaria: a los 3 dias vende 1/3 si gana y stop a BE; el resto sale con el primer cierre < SMA20.
Variantes en el journal: "selectiva" = rango 3d <= 1.0 ADR + momentum market (QQQ SMA10>SMA20, ambas subiendo, al
cierre previo); "base" = todo lo demas que cumple las reglas base. $ = R x $250 (1% de $25k).
Guarda: qull/journal_sombra.csv (un trade por fila, se actualiza), qull/estado_sombra.json, qull/watchlist.csv
(setups para el proximo dia).
"""
import csv
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "aziz"))
sys.path.insert(0, str(HERE.parent))
import datos_sip as DS  # noqa: E402

CT = ZoneInfo("America/Chicago")
J = HERE / "journal_sombra.csv"
EST = HERE / "estado_sombra.json"
WL = HERE / "watchlist.csv"
RIESGO, W = 250.0, 10
CAMPOS = ["Fecha", "Ticker", "Variante", "Mercado", "Regimen", "Nivel", "Hora ET", "Entrada", "Stop", "Riesgo/acc",
          "ADR $", "Rango3d/ADR", "Estado", "Parcial", "Fecha salida", "Salida", "Motivo", "R", "$"]


def log(*a):
    print(datetime.now(CT).strftime("%H:%M:%S"), *a, flush=True)


def sma(x, n):
    c = np.cumsum(np.insert(x, 0, 0.0))
    out = np.full(len(x), np.nan)
    out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


def universo_activo():
    import os
    base = os.environ[DS.A.BASE_URL_VAR].rstrip("/")
    a = DS.get(base + "/v2/assets", {"asset_class": "us_equity", "status": "active"})
    return sorted({x["symbol"] for x in a if x["exchange"] in DS.EXCH and re.fullmatch(r"[A-Z]{1,5}", x["symbol"])
                   and not DS.BAD.search(x.get("name") or "")})


def diarias(syms, desde, hasta):
    out = {}
    end = min(datetime.now(CT) - timedelta(minutes=16),
              datetime.fromisoformat(hasta + "T23:59").replace(tzinfo=CT)).isoformat()
    for i in range(0, len(syms), 200):
        tok = None
        while True:
            p = {"symbols": ",".join(syms[i:i + 200]), "timeframe": "1Day", "start": desde, "end": end,
                 "feed": "sip", "adjustment": "split", "limit": 10000}
            if tok:
                p["page_token"] = tok
            j = DS.get(f"{DS.A.DATA_URL}/v2/stocks/bars", p)
            for s, xs in (j.get("bars") or {}).items():
                out.setdefault(s, []).extend((x["t"][:10], x["o"], x["h"], x["l"], x["c"], x["v"]) for x in xs)
            tok = j.get("next_page_token")
            if not tok:
                break
    return out


def preparar(dd):
    S = {}
    for s, xs in dd.items():
        if len(xs) < 140:
            continue
        d = [x[0] for x in xs]
        o, h, l, c, v = (np.array([x[i] for x in xs], dtype=float) for i in range(1, 6))
        S[s] = dict(d=d, i={x: k for k, x in enumerate(d)}, o=o, h=h, l=l, c=c, s20=sma(c, 20),
                    adr=sma(h / np.maximum(l, 1e-9) - 1, 20), dv=sma(c * v, 20))
        for n in (21, 63, 126):
            r = c / np.roll(c, n) - 1
            r[:n] = np.nan
            S[s][f"r{n}"] = r
    return S


def tops(S, fechas):
    out = {}
    for f in fechas:
        rows = []
        for s, v in S.items():
            k = v["i"].get(f)
            if k is not None and v["c"][k] >= 3 and v["dv"][k] >= 5e6:
                rows.append((s, v["r21"][k], v["r63"][k], v["r126"][k]))
        top = set()
        for j in (1, 2, 3):
            xs = sorted(((r[j], r[0]) for r in rows if r[j] == r[j]), reverse=True)
            if len(xs) >= 100:
                top |= {s for _, s in xs[:max(1, len(xs) // 50)]}
        out[f] = top
    return out


def setup(v, p):
    """reglas base al cierre del indice p; devuelve (nivel, adr$, rango3d/ADR) o None"""
    c, h, l = v["c"], v["h"], v["l"]
    adr = v["adr"][p]
    if p < 130 or not (c[p] >= 3 and v["dv"][p] >= 5e6 and adr >= 0.035):
        return None
    t3 = (h[p - 2:p + 1].max() - l[p - 2:p + 1].min()) / c[p] / adr
    if t3 > 1.5 or l[p - 4:p + 1].min() < l[p - 9:p - 4].min():
        return None
    if not (c[p] > v["s20"][p] and v["s20"][p] > v["s20"][p - 5]) or c[p] < 0.75 * h[p - 62:p + 1].max():
        return None
    return h[p - W + 1:p + 1].max(), adr * c[p], t3


def entrada(b, lvl, adr_usd):
    pre = [x for x in b if x[0] < 575]
    if not pre:
        return None
    trig, lod = max(lvl, max(x[2] for x in pre)), min(x[3] for x in pre)
    for k, (m, bo, bh, bl, bc) in enumerate(b):
        if m < 575:
            continue
        lod = min(lod, bl)
        if bh >= trig:
            fill = max(trig, bo) + 0.01
            if fill - lod > adr_usd or fill <= lod:
                return None
            out = next((min(lod, x[1]) for x in b[k + 1:] if x[3] <= lod), None)
            return fill, lod, out, f"{m // 60:02d}:{m % 60:02d}"
    return None


def regimenes():
    try:
        import regimen as R
        bars = R.qqq_daily()
        c = np.array([b["c"] for b in bars]); h = np.array([b["h"] for b in bars]); l = np.array([b["l"] for b in bars])
        X = np.column_stack([np.diff(np.log(c)) * 100, np.log(np.log(h[1:] / l[1:]) * 100)])
        rng = np.random.default_rng(7)
        mu, var, A, pi, _ = max((R.fit(X, rng) for _ in range(5)), key=lambda r: r[4])
        o = np.argsort(mu[:, 1]); mu, var, A, pi = mu[o], var[o], A[np.ix_(o, o)], pi[o]
        lb = R.logpdf(X, mu, var)
        alpha, _ = R.forward(np.exp(lb - lb.max(1, keepdims=True)), pi, A)
        return {bars[j]["t"][:10]: R.NAMES[int((alpha[j - 2] @ A).argmax())] for j in range(2, len(bars))}
    except Exception as e:  # noqa: BLE001
        log("regimen no disponible:", e)
        return {}


def main():
    filas = list(csv.DictReader(J.open(encoding="utf-8"))) if J.exists() else []
    est = json.loads(EST.read_text()) if EST.exists() else {"ultimo": "2026-12-01", "abiertas": {}}
    hoy = date.today().isoformat()
    desde = (date.today() - timedelta(days=260)).isoformat()
    log("universo activo...")
    syms = universo_activo()
    log(f"{len(syms)} acciones; bajando diarias desde {desde} (+QQQ)")
    dd = diarias(syms + ["QQQ"], desde, hoy)
    q = dd.pop("QQQ")
    S = preparar(dd)
    qd = [x[0] for x in q]
    qc = np.array([x[4] for x in q])
    q10, q20 = sma(qc, 10), sma(qc, 20)
    mm = {qd[k]: bool(q10[k] > q20[k] and q10[k] > q10[k - 1] and q20[k] > q20[k - 1]) for k in range(21, len(qd))}
    nuevos = [d for d in qd if d > est["ultimo"]]
    if not nuevos:
        log("no hay dias nuevos para procesar (ultimo", est["ultimo"], ")")
    fechas = qd[-(31 + len(nuevos) + 1):]
    top = tops(S, fechas)
    reg = regimenes()
    for D in nuevos:
        kq = qd.index(D)
        prev = qd[kq - 1]
        log(f"=== {D}: mercado al cierre previo {'MOMENTUM' if mm.get(prev) else 'no momentum'}, "
            f"regimen HMM {reg.get(D, '?')}")
        # 1) gestionar abiertas con la vela diaria de D
        for key, t in list(est["abiertas"].items()):
            v = S.get(t["Ticker"])
            if not v or D not in v["i"]:
                continue
            j = v["i"][D]
            o, h, l, c = v["o"][j], v["h"][j], v["l"][j], v["c"][j]
            fill, st, R = t["fill"], t["stop"], t["R"]
            t["dias"] += 1
            px, mot = None, None
            if o <= st:
                px, mot = o, "Gap bajo el stop"
            elif l <= st:
                px, mot = st, "Stop" if st < fill else "Breakeven"
            else:
                if t["dias"] == 3 and t["resto"] == 1.0 and c > fill:
                    t["real"] += (1 / 3) * (c - fill) / R
                    t["resto"] = 2 / 3
                    t["stop"] = max(st, fill)
                    t["parcial"] = f"{D} 1/3 a {c:.2f}"
                if t["dias"] >= 3 and c < v["s20"][j]:
                    px, mot = c, "Cierre < SMA20"
            r_act = t["real"] + t["resto"] * ((px if px is not None else c) - fill) / R
            fila = next(f for f in filas if f["_key"] == key) if any(f.get("_key") == key for f in filas) else None
            if fila is None:
                continue
            fila.update({"Parcial": t.get("parcial", ""), "R": f"{r_act:+.2f}", "$": f"{r_act * RIESGO:+.0f}"})
            if px is not None:
                fila.update({"Estado": "cerrado", "Fecha salida": D, "Salida": f"{px:.2f}", "Motivo": mot})
                del est["abiertas"][key]
                log(f"  SALE {t['Ticker']} ({fila['Variante']}) {mot} a {px:.2f} = {r_act:+.2f}R ${r_act * RIESGO:+.0f}")
            else:
                fila["Estado"] = f"abierto (dia {t['dias']}, stop {t['stop']:.2f})"
        # 2) rupturas de D sobre setups al cierre previo
        cands = []
        for s, v in S.items():
            if D not in v["i"] or prev not in v["i"]:
                continue
            p, i = v["i"][prev], v["i"][D]
            fp = fechas.index(prev) if prev in fechas else None
            if fp is None or not any(s in top.get(f, ()) for f in fechas[max(0, fp - 30):fp + 1]):
                continue
            su = setup(v, p)
            if su and v["h"][i] > su[0] and not any(t["Ticker"] == s for t in est["abiertas"].values()):
                cands.append((s, *su))
        m1 = DS.velas_1m(D, [c[0] for c in cands]) if cands else {}
        for s, lvl, adr_usd, t3 in cands:
            e = entrada(m1.get(s, []), lvl, adr_usd)
            if not e:
                continue
            fill, lod, out, hm = e
            R = fill - lod
            var = "selectiva" if (t3 <= 1.0 and mm.get(prev)) else "base"
            key = f"{D}-{s}"
            fila = {"_key": key, "Fecha": D, "Ticker": s, "Variante": var, "Mercado": "momentum" if mm.get(prev) else "no",
                    "Regimen": reg.get(D, ""), "Nivel": f"{lvl:.2f}", "Hora ET": hm, "Entrada": f"{fill:.2f}",
                    "Stop": f"{lod:.2f}", "Riesgo/acc": f"{R:.2f}", "ADR $": f"{adr_usd:.2f}", "Rango3d/ADR": f"{t3:.2f}",
                    "Parcial": "", "Fecha salida": "", "Salida": "", "Motivo": ""}
            if out is not None:
                r = (out - fill) / R
                fila.update({"Estado": "cerrado", "Fecha salida": D, "Salida": f"{out:.2f}", "Motivo": "Stop LOD mismo dia",
                             "R": f"{r:+.2f}", "$": f"{r * RIESGO:+.0f}"})
            else:
                c = S[s]["c"][S[s]["i"][D]]
                r = (c - fill) / R
                fila.update({"Estado": "abierto (dia 0)", "R": f"{r:+.2f}", "$": f"{r * RIESGO:+.0f}"})
                est["abiertas"][key] = {"Ticker": s, "fill": fill, "stop": lod, "R": R, "dias": 0, "resto": 1.0,
                                        "real": 0.0}
            filas.append(fila)
            log(f"  ENTRA {s} ({var}) {hm} ET a {fill:.2f}, stop {lod:.2f} (R {R:.2f}) -> {fila['Estado']} {fila['R']}R")
        est["ultimo"] = D
    # 3) watchlist para el proximo dia (setups al ultimo cierre)
    F = qd[-1]
    wl = []
    fp = len(fechas) - 1
    for s, v in S.items():
        if F not in v["i"] or not any(s in top.get(f, ()) for f in fechas[max(0, fp - 30):]):
            continue
        su = setup(v, v["i"][F])
        if su:
            wl.append({"Datos al": F, "Ticker": s, "Nivel (max 10d)": f"{su[0]:.2f}", "Cierre": f"{v['c'][v['i'][F]]:.2f}",
                       "Dist %": f"{(su[0] / v['c'][v['i'][F]] - 1) * 100:.1f}", "ADR $": f"{su[1]:.2f}",
                       "Rango3d/ADR": f"{su[2]:.2f}",
                       "Variante si rompe": "selectiva" if su[2] <= 1.0 and mm.get(F) else "base"})
    wl.sort(key=lambda x: float(x["Dist %"]))
    with WL.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(wl[0].keys()) if wl else ["Datos al"])
        w.writeheader()
        w.writerows(wl)
    with J.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CAMPOS + ["_key"])
        w.writeheader()
        w.writerows(filas)
    EST.write_text(json.dumps(est, indent=1))
    ab = [f for f in filas if f["Estado"].startswith("abierto")]
    log(f"RESUMEN: {len(filas)} trades en el journal, {len(ab)} abiertos; mercado al cierre {F}: "
        f"{'MOMENTUM' if mm.get(F) else 'no momentum'}")
    for f in ab:
        log(f"  abierto {f['Ticker']} ({f['Variante']}) desde {f['Fecha']} {f['R']}R ${f['$']}")
    log(f"watchlist para el proximo dia: {len(wl)} setups (selectiva: "
        f"{sum(x['Variante si rompe'] == 'selectiva' for x in wl)}) -> {WL.name}")
    for x in wl[:12]:
        log(f"  {x['Ticker']:5s} nivel {x['Nivel (max 10d)']} (cierre {x['Cierre']}, {x['Dist %']}%) {x['Variante si rompe']}")


if __name__ == "__main__":
    main()
