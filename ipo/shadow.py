"""Scanner EN SOMBRA de IPOs (solo lectura: NO manda ordenes, ni paper ni real). Correr 1 vez por dia, despues del cierre.

Patron 1 "vuelve a la etiqueta" (LONG, se puede operar en Alpaca):
  el dia 1 cerro arriba del precio IPO y entre el dia 2 y el 30 el precio toca el precio IPO.
  Compra en min(precio IPO, apertura de ese dia), target +10%, stop -15%, max 10 dias (sale al cierre del dia 10).
  Si en el mismo dia tocan stop y target, cuenta stop (igual que el backtest analyze2.py).
Patron 2 "subio demasiado el dia 1" (SHORT, hoy NO se puede en Alpaca: IPOs nuevos shortable=False):
  el dia 1 sube +50% desde su apertura. Short en apertura*1.5, stop +30%. Se anotan dos salidas:
  recompra al cierre del dia 1 (columnas principales) y al cierre del dia 2 (columnas "Salida alt ...";
  si el dia 2 abre arriba del stop, sale en la apertura).
  Con velas diarias alcanza: el maximo del dia 1 siempre ocurre despues de cruzar el gatillo.

Patron 3 "short dia 2" (SHORT, solo en un broker que preste IPOs nuevos, ej. IBKR; Alpaca no):
  el dia 1 CERRO >= +50% sobre su apertura. Short en la apertura del dia 2, stop +40%. Salidas: cierre del dia 2
  (columnas principales) y cierre del dia 3 (columnas "Salida alt ...").
  Backtest (short_d2.py): 2024-25 n=13, 62% gan, +5.1%/trade; 2026 sin casos para verificar.

Patron 4 "ruptura del dia 2" (LONG, se puede en Alpaca; en sombra desde el 23/11/2026):
  el dia 1 cerro arriba del precio IPO. Dia 2: rango = primeros 30 min (velas 5m SIP). Compra al superar el maximo
  del rango (ORH + 0.01, o la apertura de la vela si abre arriba), solo antes de las 11:30 CT. Stop = minimo del
  rango; si el riesgo es > 10% se anota "Descartado". Target 2R; si no toca ninguno, sale al cierre del dia 2.
  Backtest (orb2.py, entrada antes 11:30 CT, riesgo <= 10%): 2024 n=32 +0.46R $+237 | 2025 n=43 +0.28R $+157 |
  2026 n=24 +0.26R $+127 por trade. Correr despues de las 15:15 CT (SIP tiene 15 min de demora).

Tamano (solo para medir en $): capital virtual $25,000, riesgo 2% ($500), nocional <= capital.
Solo cuenta senales desde START (el inicio de la sombra). Recalcula todo desde las velas en cada corrida
(no depende de haber corrido todos los dias) y reescribe journal_sombra.csv, conservando la columna Shortable.
Lista de IPOs: ipos.csv (sym,date,price). stockanalysis.com bloquea scripts: se actualiza a mano/agente,
o con --add SYM,YYYY-MM-DD,PRECIO.
Uso: python -u shadow.py [--add SYM,YYYY-MM-DD,PRECIO]
"""
import csv
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent))
from alpaca_common import DATA_URL, headers, load_env  # noqa: E402

START = "2026-11-20"
PAPER_URL = "https://paper-api.alpaca.markets"      # solo GET /v2/assets (si se puede shortear)
CAP, RISK = 25_000.0, 0.02
P1_TGT, P1_STOP, P1_HOLD, P1_MAXDAY = 0.10, 0.15, 10, 30
P2_TRIG, P2_STOP = 0.50, 0.30
P4_MINS, P4_RR, P4_MAXRISK, P4_CUTOFF = 30, 2.0, 0.10, "12:30"   # 12:30 ET = 11:30 CT (corte de Jarvis)
ET = ZoneInfo("America/New_York")
JOURNAL = HERE / "journal_sombra.csv"
COLS = ["Patron", "Ticker", "Fecha IPO", "Precio IPO", "Fecha senal", "Dia del IPO", "Lado", "Entrada", "Stop",
        "Target", "Acciones", "Riesgo $", "Estado", "Fecha salida", "Precio salida", "Motivo salida", "%", "$",
        "Salida alt precio", "Salida alt %", "Salida alt $", "Shortable Alpaca", "Hora ET", "Nota"]


def add_ipo(arg):
    s, d, p = arg.split(",")
    date.fromisoformat(d), float(p)
    rows = list(csv.DictReader((HERE / "ipos.csv").open()))
    if any(r["sym"] == s.upper() for r in rows):
        print(f"{s.upper()} ya estaba en ipos.csv")
        return
    with (HERE / "ipos.csv").open("a", newline="") as fh:
        csv.writer(fh).writerow([s.upper(), d, f"{float(p):.2f}"])
    print(f"Agregado {s.upper()} {d} ${float(p):.2f}")


def daily(syms, start):
    end = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    out = {}
    for i in range(0, len(syms), 100):
        tok = None
        while True:
            p = {"symbols": ",".join(syms[i:i + 100]), "timeframe": "1Day", "start": start, "end": end,
                 "feed": "sip", "adjustment": "all", "limit": 10000}
            if tok:
                p["page_token"] = tok
            r = requests.get(f"{DATA_URL}/v2/stocks/bars", headers=headers(), params=p, timeout=30)
            r.raise_for_status()
            j = r.json()
            for s, bars in (j.get("bars") or {}).items():
                out.setdefault(s, []).extend({"d": b["t"][:10], "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"]}
                                             for b in bars)
            tok = j.get("next_page_token")
            if not tok:
                break
    return {s: sorted(b, key=lambda x: x["d"]) for s, b in out.items()}


def shortable(sym):
    try:
        a = requests.get(f"{PAPER_URL}/v2/assets/{sym}", headers=headers(), timeout=10).json()
        return "Si" if a.get("shortable") and a.get("easy_to_borrow") else "No"
    except Exception:
        return "?"


def shares(e, risk_per_share):
    return int(min(CAP * RISK / risk_per_share, CAP / e))


def patron1(sym, ipo_d, px, b):
    if b[0]["c"] <= px:
        return None
    for k in range(1, min(P1_MAXDAY, len(b))):
        if b[k]["l"] <= px:
            if b[k]["d"] < START:
                return None                       # la senal fue antes de la sombra: no cuenta
            e = min(px, b[k]["o"])
            stp, tgt = round(e * (1 - P1_STOP), 2), round(e * (1 + P1_TGT), 2)
            n = shares(e, e - stp)
            row = {"Patron": "1 vuelve a la etiqueta", "Ticker": sym, "Fecha IPO": ipo_d, "Precio IPO": px,
                   "Fecha senal": b[k]["d"], "Dia del IPO": k + 1, "Lado": "LONG", "Entrada": round(e, 2),
                   "Stop": stp, "Target": tgt, "Acciones": n, "Riesgo $": round(n * (e - stp), 2)}
            for j in range(k, min(k + P1_HOLD, len(b))):
                if b[j]["l"] <= stp:
                    return {**row, **close(b[j]["d"], stp, "Stop", e, n, 1)}
                if b[j]["h"] >= tgt:
                    return {**row, **close(b[j]["d"], tgt, "Target", e, n, 1)}
            if len(b) >= k + P1_HOLD:
                j = k + P1_HOLD - 1
                return {**row, **close(b[j]["d"], b[j]["c"], "Tiempo 10 dias", e, n, 1)}
            return {**row, "Estado": "Abierto", "Nota": f"ultimo cierre {b[-1]['c']:.2f} ({(b[-1]['c'] / e - 1) * 100:+.1f}%)"}
    return None


def patron2(sym, ipo_d, px, b):
    d1 = b[0]
    if d1["d"] < START or d1["h"] < d1["o"] * (1 + P2_TRIG):
        return None
    e = d1["o"] * (1 + P2_TRIG)
    stp = round(e * (1 + P2_STOP), 2)
    n = shares(e, stp - e)
    row = {"Patron": "2 subio +50% el dia 1", "Ticker": sym, "Fecha IPO": ipo_d, "Precio IPO": px,
           "Fecha senal": d1["d"], "Dia del IPO": 1, "Lado": "SHORT", "Entrada": round(e, 2), "Stop": stp,
           "Target": "", "Acciones": n, "Riesgo $": round(n * (stp - e), 2)}
    if d1["h"] >= stp:
        out = close(d1["d"], stp, "Stop dia 1", e, n, -1)
        return {**row, **out, "Salida alt precio": stp, "Salida alt %": out["%"], "Salida alt $": out["$"]}
    row.update(close(d1["d"], d1["c"], "Cierre dia 1", e, n, -1))
    if len(b) < 2:
        return {**row, "Estado": "Abierto", "Nota": "falta el dia 2"}
    d2 = b[1]
    x2 = d2["o"] if d2["o"] >= stp else (stp if d2["h"] >= stp else d2["c"])
    c2 = close(d2["d"], x2, "", e, n, -1)
    return {**row, "Salida alt precio": round(x2, 2), "Salida alt %": c2["%"], "Salida alt $": c2["$"]}


def patron3(sym, ipo_d, px, b):
    """Patron 3 (para IBKR, si hay acciones para prestar): el dia 1 CERRO >= +50% sobre su apertura.
    Short en la apertura del dia 2, stop +40%. Salidas: cierre del dia 2 y cierre del dia 3."""
    if len(b) < 2 or b[1]["d"] < START or b[0]["c"] < b[0]["o"] * 1.5:
        return None
    e = b[1]["o"]
    stp = round(e * 1.4, 2)
    n = shares(e, stp - e)
    row = {"Patron": "3 short dia 2 (IBKR)", "Ticker": sym, "Fecha IPO": ipo_d, "Precio IPO": px,
           "Fecha senal": b[1]["d"], "Dia del IPO": 2, "Lado": "SHORT", "Entrada": round(e, 2), "Stop": stp,
           "Target": "", "Acciones": n, "Riesgo $": round(n * (stp - e), 2), "Nota": "verificar prestamo en IBKR"}
    if b[1]["h"] >= stp:
        out = close(b[1]["d"], stp, "Stop dia 2", e, n, -1)
        return {**row, **out, "Salida alt precio": stp, "Salida alt %": out["%"], "Salida alt $": out["$"]}
    row.update(close(b[1]["d"], b[1]["c"], "Cierre dia 2", e, n, -1))
    if len(b) < 3:
        return {**row, "Estado": "Abierto", "Nota": "falta el dia 3"}
    d3 = b[2]
    x3 = d3["o"] if d3["o"] >= stp else (stp if d3["h"] >= stp else d3["c"])
    c3 = close(d3["d"], x3, "", e, n, -1)       # "Salida alt" = cierre del dia 3
    return {**row, "Salida alt precio": round(x3, 2), "Salida alt %": c3["%"], "Salida alt $": c3["$"]}


def bars5_day(sym, d):
    """Velas de 5 min (SIP, horario regular) de un dia, en hora ET."""
    p = {"timeframe": "5Min", "start": d, "end": (date.fromisoformat(d) + timedelta(days=1)).isoformat(),
         "feed": "sip", "adjustment": "all", "limit": 10000}
    r = requests.get(f"{DATA_URL}/v2/stocks/{sym}/bars", headers=headers(), params=p, timeout=20)
    r.raise_for_status()
    out = []
    for z in r.json().get("bars") or []:
        t = datetime.fromisoformat(z["t"].replace("Z", "+00:00")).astimezone(ET)
        if "09:30" <= t.strftime("%H:%M") < "16:00" and t.strftime("%Y-%m-%d") == d:
            out.append({"t": t.strftime("%H:%M"), "o": z["o"], "h": z["h"], "l": z["l"], "c": z["c"]})
    return sorted(out, key=lambda z: z["t"])


def patron4(sym, ipo_d, px, b):
    """Patron 4 "ruptura del dia 2" (LONG, se puede en Alpaca): el dia 1 cerro arriba del precio IPO.
    Dia 2: rango = primeros 30 min. Compra al superar el maximo del rango (antes de 11:30 CT), stop = minimo
    del rango, riesgo <= 10%, target 2R; si no toca ninguno, sale al cierre."""
    if len(b) < 2 or b[1]["d"] < START or b[0]["c"] <= px:
        return None
    d = b[1]["d"]
    bs = bars5_day(sym, d)
    n0 = P4_MINS // 5
    if len(bs) < n0 + 1:
        return None
    orh, orl = max(z["h"] for z in bs[:n0]), min(z["l"] for z in bs[:n0])
    base = {"Patron": "4 ruptura dia 2", "Ticker": sym, "Fecha IPO": ipo_d, "Precio IPO": px, "Fecha senal": d,
            "Dia del IPO": 2, "Lado": "LONG"}
    for k in range(n0, len(bs)):
        z = bs[k]
        if z["t"] >= P4_CUTOFF:
            return None
        if z["h"] > orh:
            e = max(orh + 0.01, z["o"])
            risk = (e - orl) / e
            if risk > P4_MAXRISK:
                return {**base, "Hora ET": z["t"], "Entrada": round(e, 2), "Stop": round(orl, 2), "Estado": "Descartado",
                        "Nota": f"rango muy ancho: riesgo {risk * 100:.1f}% (> {P4_MAXRISK * 100:.0f}%)"}
            tgt = e + P4_RR * (e - orl)
            n = shares(e, e - orl)
            row = {**base, "Hora ET": z["t"], "Entrada": round(e, 2), "Stop": round(orl, 2), "Target": round(tgt, 2),
                   "Acciones": n, "Riesgo $": round(n * (e - orl), 2)}
            for w in bs[k:]:
                if w["l"] <= orl:
                    return {**row, **close(d, orl, f"Stop {w['t']} ET", e, n, 1)}
                if w["h"] >= tgt:
                    return {**row, **close(d, tgt, f"Target {w['t']} ET", e, n, 1)}
            if bs[-1]["t"] < "15:55":
                return {**row, "Estado": "Abierto", "Nota": f"dia 2 sin terminar (ultima vela {bs[-1]['t']} ET)"}
            return {**row, **close(d, bs[-1]["c"], "Cierre dia 2", e, n, 1)}
    return None


def close(d, x, why, e, n, side):
    pct = (x / e - 1) * 100 * side
    return {"Estado": "Cerrado", "Fecha salida": d, "Precio salida": round(x, 2), "Motivo salida": why,
            "%": round(pct, 2), "$": round(n * (x - e) * side, 2)}


def main():
    if "--add" in sys.argv:
        add_ipo(sys.argv[sys.argv.index("--add") + 1])
    load_env()
    today = date.today()
    ipos = [r for r in csv.DictReader((HERE / "ipos.csv").open())
            if date.fromisoformat(r["date"]) >= today - timedelta(days=60)]
    if not ipos:
        print("No hay IPOs de los ultimos 60 dias en ipos.csv (actualizar la lista).")
        return
    bars = daily([r["sym"] for r in ipos], min(r["date"] for r in ipos))
    old = {(r["Patron"], r["Ticker"]): r for r in csv.DictReader(JOURNAL.open(encoding="utf-8"))} if JOURNAL.exists() else {}
    rows, watch, watch4 = [], [], []
    for r in ipos:
        b = [x for x in bars.get(r["sym"], []) if x["d"] >= r["date"]]
        if not b or (date.fromisoformat(b[0]["d"]) - date.fromisoformat(r["date"])).days > 5:
            continue
        px = float(r["price"])
        if len(b) == 1 and b[0]["c"] > px:
            watch4.append(f"{r['sym']} (IPO ${px:.2f}, cerro el dia 1 en {b[0]['c']:.2f}, {(b[0]['c'] / px - 1) * 100:+.0f}%)")
        for f in (patron1, patron2, patron3, patron4):
            t = f(r["sym"], r["date"], px, b)
            if t:
                prev = old.get((t["Patron"], t["Ticker"]), {})
                t["Shortable Alpaca"] = prev.get("Shortable Alpaca") or shortable(r["sym"])
                rows.append(t)
        if b[0]["c"] > px and 2 <= len(b) <= P1_MAXDAY and min(x["l"] for x in b[1:]) > px:
            watch.append(f"{r['sym']} (IPO ${px:.2f}, ultimo {b[-1]['c']:.2f}, {(b[-1]['c'] / px - 1) * 100:+.0f}%, dia {len(b)})")
    rows.sort(key=lambda t: (t["Fecha senal"], t["Ticker"]))
    with JOURNAL.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows({c: t.get(c, "") for c in COLS} for t in rows)
    print(f"SOMBRA IPOs (sin ordenes) | senales desde {START} | IPOs ultimos 60 dias: {len(ipos)}")
    for t in rows:
        res = f"{t.get('%', '')}% ${t.get('$', '')}" if t.get("Estado") == "Cerrado" else t.get("Nota", "")
        d2 = f" | salida alt: {t['Salida alt %']}% ${t['Salida alt $']}" if t.get("Salida alt %") != "" and "Salida alt %" in t else ""
        print(f"  {t['Fecha senal']} {t['Patron']:<24} {t['Ticker']:<5} {t['Lado']:<5} entrada {t['Entrada']} "
              f"stop {t['Stop']} {t['Estado']} {t.get('Motivo salida', '')} {res}{d2} | shortable {t['Shortable Alpaca']}")
    if not rows:
        print("  Sin senales todavia.")
    print(f"Candidatos patron 1 (cerraron el dia 1 arriba del IPO y todavia no volvieron): {len(watch)}")
    for x in watch:
        print("   " + x)
    print(f"Patron 4 el proximo dia (dia 1 cerro arriba del IPO, manana es su dia 2): {len(watch4)}")
    for x in watch4:
        print("   " + x)
    print(f"Journal: {JOURNAL.name}")


if __name__ == "__main__":
    main()
