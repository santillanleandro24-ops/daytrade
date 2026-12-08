"""Simula con velas 1m los trades "en sombra" de sombra.csv (setups que no se operan, ej. HOD desde 09/11).

Reglas, iguales al bot real (order.py + manage.py):
  - Entrada stop-limit: llena en la primera vela 1m (desde el registro y hasta las 11:30 CT) cuyo high
    toca la ENTRADA; precio de fill = max(entrada, open) y solo si <= LIMIT (si abre arriba del limit, llena
    en el limit cuando el low vuelve a el). Sin cancelaciones a mano: la orden queda viva hasta las 11:30
    aunque el precio pase por debajo del stop antes de llenar (TEVA 03/11 hizo eso y despues gano).
  - Regla 08:55: fill antes de las 08:55 CT -> mitad de las acciones.
  - Gestion por vela 1m (conservador: dentro de una vela, primero el stop, despues el target):
    breakeven en +1R; lock 50% del pico con pico >= +1R y >= 1% del capital, o pico >= $400;
    trailing desde +1.5R al ultimo higher low 1m - 0.01; stop por tiempo a los 90 min sin +1R cuando
    vuelve a la entrada; flatten 14:45 CT.
Escribe el resultado en sombra.csv e imprime el resumen.

Uso: python sombra_eval.py            # simula las filas sin resultado (de dias ya cerrados o de hoy)
     python sombra_eval.py --all      # re-simula todo
"""
import argparse
import csv
import math
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from alpaca_common import load_env
from analyze import get_bars
from manage import (BE_R, FLATTEN_AT, ENTRY_CUTOFF, LOCK_KEEP, LOCK_MIN_PCT, LOCK_MIN_R, LOCK_USD, TIME_STOP_MIN,
                    TRAIL_R, pivot_higher_low)
from order import EARLY_HALF_UNTIL, SHADOW_COLS, SHADOW_FILE
from order import base_minutes as order_base_minutes

CT = ZoneInfo("America/Chicago")


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def ct(d, hhmmss):
    return datetime.fromisoformat(f"{d}T{hhmmss}").replace(tzinfo=CT)


def base_minutes(day, t):
    """Minutos de base al minuto t (misma definicion que la regla HOD_MIN_BASE de order.py)."""
    return order_base_minutes(day, t)[0]


def simulate(r, bars):
    entry, limit, stop0, target = f(r["Entrada plan"]), f(r["Limit"]), f(r["Stop"]), f(r["Target"])
    qty, cap = int(float(r["Acciones"])), f(r["Capital"]) or 25000.0
    risk = entry - stop0
    reg = ct(r["Fecha"], r["Hora registro"])
    cutoff = ct(r["Fecha"], f"{ENTRY_CUTOFF:%H:%M}:00")
    flat = ct(r["Fecha"], f"{FLATTEN_AT:%H:%M}:00")
    day = bars
    bars = [b for b in bars if b["t"].astimezone(CT) >= reg.replace(second=0)]

    # 1) Entrada
    fill = fill_i = None
    for i, b in enumerate(bars):
        t = b["t"].astimezone(CT)
        if t >= cutoff:
            break
        if b["h"] >= entry:
            if b["o"] <= limit:
                fill = max(entry, b["o"])
            elif b["l"] <= limit:
                fill = limit
            else:
                continue
            fill_i = i
            break
    if fill is None:
        return dict(motivo="Sin fill (no toco la entrada antes de las 11:30)", base=base_minutes(day, reg))
    fill_t = bars[fill_i]["t"].astimezone(CT)
    base = base_minutes(day, fill_t)
    if fill_t.time() < EARLY_HALF_UNTIL:
        qty //= 2

    # 2) Gestion
    stop, peak = stop0, bars[fill_i]["h"]
    out = out_t = why = None
    for j in range(fill_i + 1, len(bars)):
        b = bars[j]
        t = b["t"].astimezone(CT)
        if t >= flat:
            out, out_t, why = b["o"], t, "Flatten 14:45"
            break
        if b["l"] <= stop:
            out, out_t = min(stop, b["o"]), t
            why = "Stop" if stop <= stop0 else ("Breakeven" if abs(stop - fill) < 0.005 else "Stop movido (lock/trailing)")
            break
        if b["h"] >= target:
            out, out_t, why = max(target, b["o"]), t, "Target"
            break
        peak = max(peak, b["h"])
        peak_r, peak_usd = (peak - fill) / risk, (peak - fill) * qty
        held = t - fill_t
        if peak_r < BE_R and held >= timedelta(minutes=TIME_STOP_MIN) and b["c"] >= fill:
            out, out_t, why = b["c"], t, f"Tiempo {TIME_STOP_MIN} min"
            break
        cands = []
        if peak_r >= BE_R:
            cands.append(fill)
        lock_r = peak_r >= LOCK_MIN_R and peak_usd >= LOCK_MIN_PCT * cap
        if lock_r or peak_usd >= LOCK_USD:
            cands.append(math.ceil((fill + LOCK_KEEP * (peak - fill)) * 100) / 100)
        if peak_r >= TRAIL_R:
            hl = pivot_higher_low(bars[max(0, fill_i - 10):j + 1])
            if hl is not None:
                cands.append(round(hl - 0.01, 2))
        cands = [c for c in cands if c < b["c"]]
        if cands:
            stop = max(stop, max(cands))
    if out is None:
        b = bars[-1]
        out, out_t, why = b["c"], b["t"].astimezone(CT), "Abierto (ultima vela)"
    return dict(fill=fill, fill_t=fill_t, qty=qty, out=out, out_t=out_t, motivo=why, base=base,
                R=(out - fill) / risk, usd=(out - fill) * qty)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    if not SHADOW_FILE.exists():
        print("No hay trades en sombra todavia.")
        return
    load_env()
    rows = list(csv.DictReader(SHADOW_FILE.open(encoding="utf-8-sig", newline="")))
    now = datetime.now(timezone.utc)
    for r in rows:
        if r.get("Motivo salida") and not a.all and not r["Motivo salida"].startswith("Abierto"):
            continue
        start = ct(r["Fecha"], "08:30:00").astimezone(timezone.utc)
        end = min(now, ct(r["Fecha"], "15:00:00").astimezone(timezone.utc))
        bars = get_bars([r["Ticker"]], "1Min", start, end).get(r["Ticker"], [])
        res = simulate(r, bars)
        r.update({k: "" for k in SHADOW_COLS[13:]})
        r["Motivo salida"] = res["motivo"]
        r["Min base"] = "" if res.get("base") is None else res["base"]
        if "fill" in res:
            r.update({"Fill entrada": f"{res['fill']:.2f}", "Hora fill": f"{res['fill_t']:%H:%M}",
                      "Acciones fill": res["qty"], "Precio salida": f"{res['out']:.2f}",
                      "Hora salida": f"{res['out_t']:%H:%M}", "Resultado R": f"{res['R']:.2f}",
                      "Resultado $": f"{res['usd']:.2f}"})
    with SHADOW_FILE.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=SHADOW_COLS)
        w.writeheader()
        w.writerows(rows)

    filled = [r for r in rows if r["Resultado R"]]
    print(f"Trades en sombra: {len(rows)} registrados, {len(filled)} con fill\n")
    for r in rows:
        res = (f"{float(r['Resultado R']):+.2f}R  ${float(r['Resultado $']):+,.0f}" if r["Resultado R"] else "")
        print(f"  {r['Fecha']} {r['Ticker']:6} {r['Setup']:4} base {str(r['Min base']) if str(r['Min base']) != '' else '-':>3} min  fill {r['Hora fill'] or '-':5} "
              f"{r['Fill entrada'] or '':>8} -> {r['Precio salida'] or '':>8} {r['Hora salida'] or '':5}  "
              f"{res:22} {r['Motivo salida']}" + ("  [FRENO en real]" if r["Frenos"] else ""))
    if filled:
        R = sum(float(r["Resultado R"]) for r in filled)
        usd = sum(float(r["Resultado $"]) for r in filled)
        w = sum(1 for r in filled if float(r["Resultado $"]) > 0)
        print(f"\nTotal sombra: {len(filled)} trades, {w} ganadores, {R:+.2f}R, ${usd:+,.2f}")


if __name__ == "__main__":
    main()
