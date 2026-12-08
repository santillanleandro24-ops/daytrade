"""Ross v3 (01/12/2026): datos del scanner de Ross + sus patrones de NO comprar / VENDER, probados sobre los
trades de la v2 (fijo10, bailout 2 min: jv2_2025_fijo10, jv2_2026a_fijo10, jv2_2026b_fijo10). SOLO LECTURA.

Datos nuevos por trade (todo con informacion ANTERIOR a la entrada, sin mirar el futuro):
  RVOL 5m %     volumen de las ultimas 5 velas 1m / (promedio diario 50d * 5/390) * 100 (columna de su scanner)
  Acel 5m       volumen de las ultimas 5 velas 1m / promedio de 5 min de los 30 min previos (la "oleada")
  Momo previo   dias del ultimo anio con maximo >= +50% sobre el cierre anterior ("Former Momo Stock")
  Resist diaria % hasta el maximo diario previo mas cercano por encima (desde el ultimo split); vacio = cielo libre
  SMA200        precio vs media de 200 dias (Ross mira la linea magenta como objetivo)
  Noticia 2h    titular en las 2 h previas (el "fueguito" del scanner)
  Extranjera    domicilio fuera de EE.UU. segun la SEC (Ross destaca "US company"); Sector SIC
  Rechazos      veces que en los 60 min previos el precio llego a +-1.5% de la entrada y cayo >= 3% ("fool me once")
  Caida 60m     mayor caida desde un maximo en los 60 min previos ("vendedores pesados")
  Ext VWAP %, Velas verdes seguidas, Pierna (trade nro. del dia en esa accion)
Salidas alternativas (velas 10s del cache, mismo stop, bailout 2 min y tope 10 min):
  base (spike de la v2), medio dolar (target en el siguiente $x.00/$x.50 >= +0.5R), nuevo minimo 1m
  ("first candle to make a new low"), mecha superior 1m (topping tail), base + medio dolar.
Ojo: los filtros se aplican sobre los trades que la v2 tomo; no se simula que un cupo liberado tome otro trade.
Uso: python -u pilares/ross_v3_filtros.py [--sin-noticias]  -> pilares/jv3_features.csv + resumen
"""
import argparse
import bisect
import csv
import json
import math
import pickle
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import requests

import shadow as V1
from alpaca_common import DATA_URL, headers, load_env

HERE = V1.HERE
ET = V1.ET
CACHE = V1.CACHE
JOURNALS = {"2025": "jv2_2025_fijo10.csv", "2026 ene-jun": "jv2_2026a_fijo10.csv",
            "2026 jul-nov": "jv2_2026b_fijo10.csv"}
OUT = HERE / "jv3_features.csv"
SLIP, BAIL_SECS, BAIL_R, CAP_SECS = 0.02, 120, 0.5, 600


def t_et(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")[:25]).astimezone(ET)


# ---------- datos diarios, splits, SEC, noticias (con cache) ----------
def diarios(syms):
    f = CACHE / "daily_v3.pkl"
    have = pickle.loads(f.read_bytes()) if f.exists() else {}
    falta = [s for s in syms if s not in have]
    for i in range(0, len(falta), 200):
        b = V1.bars(falta[i:i + 200], "1Day", "2023-12-01T00:00:00Z", V1.END_OK)
        for s in falta[i:i + 200]:
            have[s] = [(x["t"][:10], x["o"], x["h"], x["l"], x["c"], x["v"]) for x in b.get(s, [])]
        V1.log(f"diarios {min(i + 200, len(falta))}/{len(falta)}")
    if falta:
        f.write_bytes(pickle.dumps(have))
    return have


def sec_info(syms):
    """{sym: (extranjera Si/No/?, sector SIC)} desde data.sec.gov/submissions (cache 30 dias)."""
    d = CACHE / "sec"
    cik = {v["ticker"]: v["cik_str"] for v in json.loads((d / "company_tickers.json").read_text()).values()}
    out = {}
    for n, s in enumerate(syms, 1):
        c = cik.get(s)
        if not c:
            out[s] = ("?", "")
            continue
        f = d / f"sub_{c}.json"
        if not f.exists() or time.time() - f.stat().st_mtime > 30 * 86400:
            time.sleep(0.15)
            r = requests.get(f"https://data.sec.gov/submissions/CIK{c:010d}.json", headers=V1.SEC_UA, timeout=60)
            j = r.json() if r.status_code == 200 else {}
            keep = {"sicDescription": j.get("sicDescription", ""),
                    "addresses": j.get("addresses", {}), "stateOfIncorporation": j.get("stateOfIncorporation", "")}
            f.write_text(json.dumps(keep))
        j = json.loads(f.read_text())
        bus = (j.get("addresses") or {}).get("business") or {}
        fl = bus.get("isForeignLocation")
        out[s] = ("Si" if fl == 1 else "No" if fl == 0 else "?", (j.get("sicDescription") or "")[:40])
        if n % 100 == 0:
            V1.log(f"SEC submissions {n}/{len(syms)}")
    return out


def noticias_2h(trades):
    f = CACHE / "news2h_v3.json"
    have = json.loads(f.read_text()) if f.exists() else {}
    n0 = len(have)
    for n, x in enumerate(trades, 1):
        key = f"{x['Ticker']}|{x['_t'].isoformat()}"
        if key in have:
            continue
        st = (x["_t"] - timedelta(hours=2)).astimezone(timezone.utc)
        j = V1.get(DATA_URL + "/v1beta1/news", {"symbols": x["Ticker"], "start": st.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                "end": x["_t"].astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                "limit": 3})
        nw = j.get("news") or []
        have[key] = nw[0]["headline"][:100] if nw else ""
        if (len(have) - n0) % 200 == 0:
            f.write_text(json.dumps(have))
            V1.log(f"noticias 2h {n}/{len(trades)}")
    f.write_text(json.dumps(have))
    return have


# ---------- features ----------
def feats_diarias(x, dd, spl):
    d, px = x["Fecha"], float(x["Entrada"])
    h = [b for b in dd if b[0] < d]
    if len(h) < 21:
        return {}
    avg50 = sum(b[5] for b in h[-50:]) / len(h[-50:])
    sp = spl.get(x["Ticker"], set())
    momo = [h[k][0] for k in range(max(1, len(h) - 250), len(h))
            if h[k][0] not in sp and h[k - 1][4] > 0 and h[k][2] / h[k - 1][4] >= 1.5]
    ult_split = max([s for s in sp if s <= d], default="")
    hs = [b for b in h[-250:] if b[0] >= ult_split]
    arriba = [(b[2] - px) / px for b in hs if b[2] > px * 1.005]
    sma = sum(b[4] for b in hs[-200:]) / 200 if len(hs) >= 200 else None
    ema9 = None
    for b in hs[-60:]:
        ema9 = b[4] if ema9 is None else ema9 + (b[4] - ema9) * 0.2
    return {"_avg50": avg50, "Momo previo": len(momo),
            "Diario sobre EMA9": "" if ema9 is None else ("Si" if px > ema9 else "No"),
            "Resist diaria %": round(min(arriba) * 100, 1) if arriba else "",
            "SMA200": "" if sma is None else ("debajo" if px < sma else "arriba"),
            "Dist SMA200 %": "" if sma is None else round((sma - px) / px * 100, 1)}


def feats_1m(x, b1, avg50):
    t = x["_t"]
    m0 = t.replace(second=0, microsecond=0)
    bs = [(t_et(b[0]), *b[1:]) for b in b1]
    prev = [b for b in bs if b[0] < m0]
    if len(prev) < 6:
        return {}
    v5 = sum(b[5] for b in prev[-5:])
    p30 = [b for b in prev if m0 - timedelta(minutes=35) <= b[0] < m0 - timedelta(minutes=5)]
    base30 = sum(b[5] for b in p30) / 6 if p30 else 0
    px = float(x["Entrada"])
    last60 = [b for b in prev if b[0] >= m0 - timedelta(minutes=60)]
    # rechazos: picos a +-1.5% de la entrada seguidos de caida >= 3% en las 5 velas siguientes
    rech, k = 0, 0
    while k < len(last60):
        b = last60[k]
        if abs(b[2] - px) / px <= 0.015:
            nxt = last60[k + 1:k + 6]
            if nxt and min(y[3] for y in nxt) <= b[2] * 0.97:
                rech += 1
                k += 5
        k += 1
    caida, mx = 0.0, 0.0
    for b in last60:
        mx = max(mx, b[2])
        caida = max(caida, (mx - b[3]) / mx if mx else 0)
    cv = sum(b[5] for b in prev)
    vwap = sum(b[6] * b[5] for b in prev) / cv if cv else px
    verdes = 0
    for b in reversed(prev):
        if b[4] > b[1]:
            verdes += 1
        else:
            break
    # Ross: la ruptura justo DEBAJO de un medio/entero dolar es falsa ruptura probable (4.95 vs 5.00)
    nivel_arriba = math.floor(px * 2) / 2 + 0.5
    nivel_abajo = math.floor(px * 2) / 2
    # Ross: "red flag" = vela 5m del maximo del dia roja tipo doji con volumen alto
    b5 = defaultdict(lambda: [None, 0, 1e9, 0, 0])
    for b in prev:
        k5 = b[0].replace(minute=b[0].minute - b[0].minute % 5)
        q = b5[k5]
        q[0] = b[1] if q[0] is None else q[0]
        q[1], q[2], q[3], q[4] = max(q[1], b[2]), min(q[2], b[3]), b[4], q[4] + b[5]
    doji = "No"
    if b5:
        kh = max(b5, key=lambda z: b5[z][1])
        o, h, lo, c, v = b5[kh]
        vols = [y[4] for z, y in b5.items() if z != kh]
        if c < o and h > lo and abs(c - o) <= 0.3 * (h - lo) and vols and v >= sum(vols) / len(vols):
            doji = "Si"
    return {"Hasta medio $ %": round((nivel_arriba - px) / px * 100, 2),
            "Sobre medio $ %": round((px - nivel_abajo) / px * 100, 2), "Doji roja HOD 5m": doji,
            "RVOL 5m %": round(v5 / (avg50 * 5 / 390) * 100) if avg50 else "",
            "Acel 5m": round(v5 / base30, 1) if base30 else "",
            "Vol 5m": int(v5), "Rechazos": rech, "Caida 60m %": round(caida * 100, 1),
            "Ext VWAP %": round((px - vwap) / vwap * 100, 1), "Velas verdes": verdes}


# ---------- salidas alternativas sobre velas 10s ----------
def velas10(d, sym):
    f = V1.CACHE / "t10" / f"{d}_{sym}.pkl"
    if not f.exists():
        return []
    c = pickle.loads(f.read_bytes())
    return [(datetime.fromisoformat(k[:19] + "+00:00").astimezone(ET), *c["b"][k][:5]) for k in sorted(c["b"])]


def salida(b, k, fill, stop, modo):
    r = fill - stop
    cur, armed, bailed, peak, t0 = stop, False, False, b[k][2], b[k][0]
    tgt = math.ceil((fill + 0.5 * r) * 2) / 2
    if b[k][4] <= stop:
        return b[k][4] - SLIP, "Stop", k
    mins = {}  # minuto -> [o,h,l,c,v] de velas 10s
    for z in range(k + 1):
        mm = b[z][0].replace(second=0)
        if mm not in mins:
            mins[mm] = [b[z][1], b[z][2], b[z][3], b[z][4], b[z][5]]
        else:
            q = mins[mm]
            q[1], q[2], q[3], q[4] = max(q[1], b[z][2]), min(q[2], b[z][3]), b[z][4], q[4] + b[z][5]
    m = k + 1
    while m < len(b):
        t2, o2, h2, l2, c2, v2 = b[m][:6]
        if (t2 - b[m - 1][0]).total_seconds() > 300:
            return b[m - 1][4] - SLIP, "Fin ventana", m - 1
        mm = t2.replace(second=0)
        nuevo_min = mm not in mins
        if nuevo_min:
            prevm = max(mins)
            pc = mins[prevm]
            if prevm >= t0.replace(second=0):
                # Ross: rompio un medio/entero dolar y volvio a cerrar debajo -> "no aguanta", vender
                nivel = math.floor(peak * 2) / 2
                if "nivel" in modo and nivel > fill and peak >= nivel + 0.01 and pc[3] < nivel:
                    return o2 - SLIP, "Perdio medio dolar", m
                # Ross: vela 1m roja con mas volumen que la anterior -> salir
                antes = [x for x in mins if x < prevm]
                if "roja_vol" in modo and pc[3] < pc[0] and antes and pc[4] > mins[max(antes)][4]:
                    return o2 - SLIP, "Vela roja con volumen", m
                # Ross: topping tail (mecha superior larga en el maximo)
                if "mecha" in modo and pc[1] > pc[2]:
                    rango, cuerpo_top = pc[1] - pc[2], max(pc[0], pc[3])
                    if (pc[1] - cuerpo_top) >= 0.6 * rango and pc[1] >= peak - 1e-9:
                        return o2 - SLIP, "Mecha superior 1m", m
            mins[mm] = [o2, h2, l2, c2, v2]
        else:
            q = mins[mm]
        if l2 <= cur:
            return min(cur, o2) - SLIP, ("Breakeven" if armed else "Stop"), m
        if "medio" in modo and h2 >= tgt:
            return max(tgt, o2), "Medio dolar", m
        if "minimo1m" in modo:
            prevs = [x for x in mins if x < mm]
            if prevs:
                low_prev = mins[max(prevs)][2]
                if l2 < low_prev and max(prevs) >= t0.replace(second=0) - timedelta(minutes=1):
                    return min(low_prev - 0.01, o2) - SLIP, "Nuevo minimo 1m", m
        if not nuevo_min:
            q[1], q[2], q[3], q[4] = max(q[1], h2), min(q[2], l2), c2, q[4] + v2
        peak = max(peak, h2)
        if not armed and peak >= fill + r:
            armed, cur = True, max(cur, fill)
        if modo.startswith("base") and armed and c2 < b[m - 1][3]:
            return c2 - SLIP, "Spike", m
        secs = (t2 - t0).total_seconds()
        if not bailed and secs >= BAIL_SECS:
            bailed = True
            if not armed and peak < fill + BAIL_R * r:
                return c2 - SLIP, "Bailout", m
        if secs >= CAP_SECS:
            return c2 - SLIP, "Tiempo 10 min", m
        m += 1
    return b[-1][4] - SLIP, "Fin datos", len(b) - 1


MODOS = ["base", "medio", "minimo1m", "mecha", "base+medio", "base+nivel", "base+roja_vol", "base+mecha",
         "base+minimo1m"]


# ---------- evaluacion ----------
def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def linea(nombre, rows, keep, col="$"):
    out = []
    for per in JOURNALS:
        xs = [r for r in rows if r["Periodo"] == per]
        kk = [r for r in xs if keep(r)]
        bl = [r for r in xs if not keep(r)]
        g = sum(fnum(r[col]) for r in bl if fnum(r[col]) > 0)
        p = sum(fnum(r[col]) for r in bl if fnum(r[col]) < 0)
        rk = [fnum(r["R"] if col == "$" else r[col.replace(" $", " R")]) for r in kk]
        out.append(f"{per}: n={len(kk):4} R={sum(rk) / len(rk) if rk else 0:+.3f} ${sum(fnum(r[col]) for r in kk):+8,.0f}"
                   f" (frena G ${g:,.0f} / P ${p:,.0f})")
    print(f"{nombre:34} | " + " | ".join(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-noticias", action="store_true")
    a = ap.parse_args()
    base = load_env()
    V1.H = headers()
    V1.END_OK = (datetime.now(timezone.utc) - timedelta(minutes=16)).strftime("%Y-%m-%dT%H:%M:%SZ")
    trades = []
    for per, fn in JOURNALS.items():
        for r in csv.DictReader((HERE / fn).open(encoding="utf-8")):
            r["Periodo"] = per
            r["_t"] = datetime.fromisoformat(f"{r['Fecha']}T{r['Hora ET']}").replace(tzinfo=ET)
            trades.append(r)
    V1.log(f"{len(trades)} trades v2")
    syms = sorted({x["Ticker"] for x in trades})
    dd = diarios(syms)
    spl = V1.splits("2023-12-01", trades[-1]["Fecha"])
    sec = sec_info(syms)
    nw = {} if a.sin_noticias else noticias_2h(trades)
    pierna = defaultdict(int)
    m1cache, rows = {}, []
    for n, x in enumerate(sorted(trades, key=lambda z: z["_t"]), 1):
        f = feats_diarias(x, dd.get(x["Ticker"], []), spl)
        if x["Fecha"] not in m1cache:
            m1cache.clear()
            p = V1.M1 / f"{x['Fecha']}.pkl"
            m1cache[x["Fecha"]] = pickle.loads(p.read_bytes()) if p.exists() else {}
        f.update(feats_1m(x, m1cache[x["Fecha"]].get(x["Ticker"], []), f.get("_avg50", 0)))
        pierna[(x["Fecha"], x["Ticker"])] += 1
        f["Pierna"] = pierna[(x["Fecha"], x["Ticker"])]
        f["Extranjera"], f["Sector"] = sec.get(x["Ticker"], ("?", ""))
        f["Noticia 2h"] = "" if a.sin_noticias else ("Si" if nw.get(f"{x['Ticker']}|{x['_t'].isoformat()}") else "No")
        b = velas10(x["Fecha"], x["Ticker"])
        k = next((i for i, y in enumerate(b) if y[0] == x["_t"]), None)
        fill, stop, sh = float(x["Entrada"]), float(x["Stop"]), float(x["Acciones"])
        for modo in MODOS:
            if k is None:
                f[f"{modo} R"], f[f"{modo} $"] = "", ""
                continue
            ex, _, _ = salida(b, k, fill, stop, modo)
            f[f"{modo} R"] = round((ex - fill) / (fill - stop), 2)
            f[f"{modo} $"] = round(sh * (ex - fill), 2)
        x.update(f)
        rows.append(x)
        if n % 300 == 0:
            V1.log(f"features {n}/{len(trades)}")
    cols = ["Periodo"] + [c for c in rows[0] if not c.startswith("_") and c != "Periodo"]
    cols += [c for c in {k for r in rows for k in r} if c not in cols and not c.startswith("_")]
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    V1.log(f"-> {OUT.name}")

    ok = [r for r in rows if r.get("base R") not in ("", None)]
    rep = sum(abs(fnum(r["base R"]) - fnum(r["R"])) <= 0.05 for r in ok)
    print(f"\nChequeo: la salida 'base' reproduce el R del journal v2 en {rep}/{len(ok)} trades")
    print("\n=== FILTROS DE ENTRADA (salida v2 original) ===")
    T = lambda r: True  # noqa: E731
    linea("v2 sin filtro", rows, T)
    for th in (1000, 3000, 5000, 10000):
        linea(f"RVOL 5m >= {th}%", rows, lambda r, th=th: (fnum(r.get("RVOL 5m %")) or 0) >= th)
    for th in (2, 3, 5):
        linea(f"Acel 5m >= {th}x", rows, lambda r, th=th: (fnum(r.get("Acel 5m")) or 0) >= th)
    linea("Momo previo (>=1 dia +50%)", rows, lambda r: (fnum(r.get("Momo previo")) or 0) >= 1)
    linea("Sin momo previo", rows, lambda r: (fnum(r.get("Momo previo")) or 0) == 0)
    linea("Resist diaria >= 10% o libre", rows,
          lambda r: r.get("Resist diaria %") == "" or (fnum(r.get("Resist diaria %")) or 0) >= 10)
    linea("Resist diaria >= 20% o libre", rows,
          lambda r: r.get("Resist diaria %") == "" or (fnum(r.get("Resist diaria %")) or 0) >= 20)
    linea("Debajo SMA200 (tiene objetivo)", rows, lambda r: r.get("SMA200") == "debajo")
    if not a.sin_noticias:
        linea("Noticia 2h", rows, lambda r: r.get("Noticia 2h") == "Si")
    linea("Noticia desde ayer 16:00 (v2)", rows, lambda r: r.get("Noticia") == "Si")
    linea("Solo EE.UU. (no extranjera)", rows, lambda r: r.get("Extranjera") == "No")
    linea("Rechazos <= 1", rows, lambda r: (fnum(r.get("Rechazos")) or 0) <= 1)
    linea("Rechazos == 0", rows, lambda r: (fnum(r.get("Rechazos")) or 0) == 0)
    linea("Caida 60m < 15%", rows, lambda r: (fnum(r.get("Caida 60m %")) or 0) < 15)
    linea("Caida 60m < 25%", rows, lambda r: (fnum(r.get("Caida 60m %")) or 0) < 25)
    linea("Primera pierna del dia", rows, lambda r: r.get("Pierna") == 1)
    linea("Ext VWAP < 10%", rows, lambda r: (fnum(r.get("Ext VWAP %")) or 0) < 10)
    linea("Velas verdes <= 3", rows, lambda r: (fnum(r.get("Velas verdes")) or 0) <= 3)
    linea("Sube <= 100%", rows, lambda r: fnum(r["Sube %"]) <= 100)
    linea("Ranking 1", rows, lambda r: r["Ranking"] == "1")
    linea("Antes de la apertura (ET < 09:30)", rows, lambda r: r["Hora ET"] < "09:30")
    linea("Desde la apertura (ET >= 09:30)", rows, lambda r: r["Hora ET"] >= "09:30")
    print("\n--- reglas de Ross de los videos (no comprar) ---")
    linea("No justo debajo de medio $ (>=1%)", rows, lambda r: (fnum(r.get("Hasta medio $ %")) or 0) >= 1)
    linea("Justo arriba de medio $ (<=2%)", rows, lambda r: (fnum(r.get("Sobre medio $ %")) or 99) <= 2)
    linea("Sin doji roja en HOD 5m", rows, lambda r: r.get("Doji roja HOD 5m") != "Si")
    linea("Diario sobre EMA9", rows, lambda r: r.get("Diario sobre EMA9") == "Si")
    linea("Velas verdes <= 2", rows, lambda r: (fnum(r.get("Velas verdes")) or 0) <= 2)
    print("\n=== SALIDAS (todos los trades v2) ===")
    for modo in MODOS:
        linea(f"salida {modo}", ok, T, col=f"{modo} $")
    for r in ok:
        r["mitad $"] = round(0.5 * fnum(r["medio $"]) + 0.5 * fnum(r["base $"]), 2)
        r["mitad R"] = round(0.5 * fnum(r["medio R"]) + 0.5 * fnum(r["base R"]), 2)
    linea("salida mitad en medio $ + resto base", ok, T, col="mitad $")
    print("\n=== REGLAS DEL DIA de Ross (sobre salida base) ===")
    for nombre, regla in (("sin regla", None), ("verde a rojo -> fin del dia", "v2r"),
                          ("devuelve mitad tras +$1000 -> fin", "mitad")):
        def keep_dia(per, regla=regla):
            ids = set()
            byd = defaultdict(list)
            for r in ok:
                if r["Periodo"] == per:
                    byd[r["Fecha"]].append(r)
            for d, xs in byd.items():
                cum, pk = 0.0, 0.0
                for r in sorted(xs, key=lambda z: z["_t"]):
                    if regla == "v2r" and pk > 0 and cum <= 0:
                        break
                    if regla == "mitad" and pk >= 1000 and cum <= pk / 2:
                        break
                    ids.add(id(r))
                    cum += fnum(r["base $"])
                    pk = max(pk, cum)
            return ids
        sets = {per: keep_dia(per) for per in JOURNALS}
        linea(f"dia: {nombre}", ok, lambda r, sets=sets: id(r) in sets[r["Periodo"]], col="base $")


if __name__ == "__main__":
    main()
