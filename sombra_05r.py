"""Sombra de la salida +0.5R en dias nerviosos (en prueba desde 30/11, pedido de Lean 26/11). Solo analisis.

En dias NERVIOSO la paper de Jarvis vende todo en +0.5R (manage.py, NERV_TP_R). Este script, despues del
cierre, simula con velas 1m SIP como habria terminado cada uno de esos trades con el PLAN NORMAL de manage.py:
  stop inicial, target del plan (2R), breakeven en +1R, lock 50% (pico >= +1R y >= 1% del capital, o pico >= $400),
  stop debajo del ultimo higher low 1m desde +1.5R, salida por tiempo 90 min, cierre 14:45 CT.
Cada cambio de stop rige desde la vela siguiente (manage corre cada 60 s). Si stop y target caen en la misma vela,
cuenta el stop (conservador).

Guarda una fila por trade en sombra_05r.csv: resultado real (+0.5R) vs sombra (plan normal) y la diferencia en $.

Uso:  python -u sombra_05r.py              # trades con salida "Target +0.5R (nervioso)" que falten en el csv
      python -u sombra_05r.py --calibrar   # corre el simulador sobre los trades pasados y lo compara con el real
"""
import argparse
import csv
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from alpaca_common import HERE, headers, load_env, trading_equity, verify_account
from analisis_jarvis import bars_1m, f
from journal import read_rows
from manage import NERV_TP_R, TIME_STOP_MIN, LOCK_USD, LOCK_KEEP, LOCK_MIN_PCT, pivot_higher_low

CT = ZoneInfo("America/Chicago")
OUT = HERE / "sombra_05r.csv"
COLS = ["Fecha", "Ticker", "Setup", "Fill", "Stop", "Target plan", "Acciones", "Hora fill",
        "Real salida", "Real hora", "Real R", "Real $",
        "Sombra salida", "Sombra hora", "Sombra R", "Sombra $", "Sombra motivo", "Diferencia $ (real - sombra)"]


def hora(fecha, s):
    h, m, sec = map(int, s.split()[0].split(":"))
    return datetime.fromisoformat(fecha).replace(hour=h, minute=m, second=sec, tzinfo=CT)


def fill_dt(base, row, bars):
    """filled_at de Alpaca; si no, la primera vela desde la orden que contiene el precio de fill."""
    if row.get("Order ID") and base:
        try:
            r = requests.get(f"{base}/v2/orders/{row['Order ID']}", headers=headers(), timeout=10)
            fa = r.json().get("filled_at") if r.ok else None
            if fa:
                return datetime.fromisoformat(fa.replace("Z", "+00:00")).astimezone(CT)
        except requests.RequestException:
            pass
    te, fill = hora(row["Fecha"], row["Hora orden"]), f(row["Fill entrada"])
    for b in bars:
        if b["dt"] + timedelta(minutes=1) > te and b["l"] <= fill <= b["h"]:
            return max(te, b["dt"])
    return te


def plan_normal(row, bars, t_fill, capital):
    """(precio salida, hora, motivo) con las reglas normales de manage.py."""
    fill, stop0, tgt, qty = f(row["Fill entrada"]), f(row["Stop"]), f(row["Target"]), f(row["Acciones"])
    risk = fill - stop0
    stop, peak = stop0, fill
    start = t_fill.replace(second=0, microsecond=0) + timedelta(minutes=1)
    hechas = [b for b in bars if b["dt"] < start]
    for b in bars:
        if b["dt"] < start:
            continue
        if b["dt"].hour * 60 + b["dt"].minute >= 14 * 60 + 45:
            return hechas[-1]["c"], b["dt"], "Flatten 14:45"
        if b["l"] <= stop:
            return stop, b["dt"], "Stop" if abs(stop - stop0) < 0.005 else f"Stop movido ({stop:.2f})"
        if b["h"] >= tgt:
            return tgt, b["dt"], "Target"
        hechas.append(b)
        peak = max(peak, b["h"])
        peak_r, peak_usd = (peak - fill) / risk, (peak - fill) * qty
        held = b["dt"] + timedelta(minutes=1) - t_fill
        if peak_r < 1 and held >= timedelta(minutes=TIME_STOP_MIN) and b["c"] >= fill:
            return b["c"], b["dt"], f"Tiempo {TIME_STOP_MIN} min"
        cands = []
        if peak_r >= 1:
            cands.append(fill)
        lock_r = peak_r >= 1 and peak_usd >= LOCK_MIN_PCT * capital
        if lock_r or peak_usd >= LOCK_USD:
            lock = fill + peak_usd * LOCK_KEEP / qty
            if b["c"] <= lock:
                return b["c"], b["dt"], "Lock"
            cands.append(lock)
        if peak_r >= 1.5:
            hl = pivot_higher_low(hechas)
            if hl is not None:
                cands.append(hl - 0.01)
        cands = [c for c in cands if stop < c < b["c"]]
        if cands:
            stop = max(cands)
    return (hechas[-1]["c"] if hechas else fill), (hechas[-1]["dt"] if hechas else t_fill), "Fin de datos"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calibrar", action="store_true")
    a = ap.parse_args()
    base = load_env()
    verify_account(base)
    capital = trading_equity(requests.get(f"{base}/v2/account", headers=headers(), timeout=10).json())
    rows = [r for r in read_rows() if f(r.get("Fill entrada")) and r.get("Motivo salida")]

    if a.calibrar:
        print(f"Calibracion del simulador del plan normal (capital {capital:,.0f}) vs resultado real:")
        dif, n_ok = [], 0
        for r in rows:
            if r["Motivo salida"].startswith(("Cierre manual", "Stop manual", "Venta manual")) or "nervioso" in r["Motivo salida"]:
                continue
            bars = bars_1m(r["Ticker"], r["Fecha"])
            px_, t, mot = plan_normal(r, bars, fill_dt(base, r, bars), capital)
            R_sim = (px_ - f(r["Fill entrada"])) / (f(r["Fill entrada"]) - f(r["Stop"]))
            d = R_sim - f(r["Resultado R"])
            dif.append(d)
            n_ok += abs(d) <= 0.25
            print(f"  {r['Fecha']} {r['Ticker']:<6} real {f(r['Resultado R']):+.2f}R [{r['Motivo salida'][:22]:<22}] "
                  f"sim {R_sim:+.2f}R [{mot[:22]:<22}] {'OK' if abs(d) <= 0.25 else 'DIF'}")
        print(f"\n{n_ok}/{len(dif)} dentro de 0.25R | suma real {sum(f(r['Resultado R']) for r in rows if True) :+.2f}R"
              f" | error medio {sum(dif) / len(dif):+.2f}R por trade")
        return

    hechos = set()
    if OUT.exists():
        with OUT.open(encoding="utf-8-sig", newline="") as fh:
            hechos = {(x["Fecha"], x["Ticker"], x["Hora fill"]) for x in csv.DictReader(fh)}
    nuevos = []
    for r in rows:
        if "nervioso" not in r["Motivo salida"]:
            continue
        bars = bars_1m(r["Ticker"], r["Fecha"])
        tf = fill_dt(base, r, bars)
        if (r["Fecha"], r["Ticker"], f"{tf:%H:%M:%S}") in hechos:
            continue
        fill, stop, qty = f(r["Fill entrada"]), f(r["Stop"]), f(r["Acciones"])
        px_, t, mot = plan_normal(r, bars, tf, capital)
        real_usd = (f(r["Precio salida"]) - fill) * qty
        sombra_usd = (px_ - fill) * qty
        nuevos.append({
            "Fecha": r["Fecha"], "Ticker": r["Ticker"], "Setup": r["Setup"], "Fill": f"{fill:.2f}", "Stop": f"{stop:.2f}",
            "Target plan": r["Target"], "Acciones": r["Acciones"], "Hora fill": f"{tf:%H:%M:%S}",
            "Real salida": r["Precio salida"], "Real hora": r["Hora salida"], "Real R": r["Resultado R"],
            "Real $": f"{real_usd:+.2f}", "Sombra salida": f"{px_:.2f}", "Sombra hora": f"{t:%H:%M} CT",
            "Sombra R": f"{(px_ - fill) / (fill - stop):+.2f}", "Sombra $": f"{sombra_usd:+.2f}",
            "Sombra motivo": mot, "Diferencia $ (real - sombra)": f"{real_usd - sombra_usd:+.2f}"})
    if nuevos:
        nuevo_archivo = not OUT.exists()
        with OUT.open("a", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=COLS)
            if nuevo_archivo:
                w.writeheader()
            w.writerows(nuevos)
    for x in nuevos:
        print(f"{x['Fecha']} {x['Ticker']}: real {x['Real R']}R ${x['Real $']} | plan normal {x['Sombra R']}R "
              f"${x['Sombra $']} ({x['Sombra motivo']}) | diferencia ${x['Diferencia $ (real - sombra)']}")
    if OUT.exists():
        with OUT.open(encoding="utf-8-sig", newline="") as fh:
            todo = list(csv.DictReader(fh))
        if todo:
            tr, ts = sum(float(x["Real $"]) for x in todo), sum(float(x["Sombra $"]) for x in todo)
            print(f"\nAcumulado salida +{NERV_TP_R}R: {len(todo)} trades | real ${tr:+,.2f} vs plan normal ${ts:+,.2f} "
                  f"| la regla {'AHORRA' if tr >= ts else 'CUESTA'} ${abs(tr - ts):,.2f}")
    elif not nuevos:
        print("Sin trades con salida +0.5R (nervioso) todavia.")


if __name__ == "__main__":
    main()
