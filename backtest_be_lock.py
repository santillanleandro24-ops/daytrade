"""Backtest: breakeven antes de +1R (A) y lock 50% por plata sin exigir +1R (B).

Para cada trade cerrado del journal, recorre las velas 1m desde el fill hasta la salida real.
Una variante solo puede AGREGAR una salida mas temprana: si su stop se toca antes de la salida
real, el trade sale ahi; si no, queda igual. Las velas donde se activa la regla no cuentan para
la salida (se exige que el low llegue en una vela posterior).

Uso: python backtest_be_lock.py
"""
import csv, os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import requests
from alpaca_common import load_env
from analyze import get_bars

CT = ZoneInfo("America/Chicago")
EXCLUDED = {("2026-11-02", "HMY"), ("2026-11-02", "DAL")}


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def capital_for(fecha):
    return 99000.0 if fecha < "2026-10-28" else 26000.0


def simulate(bars, fill, risk, exit_t, variant, cap, qty, param):
    """Devuelve precio de salida alternativo o None si la variante no cambia nada."""
    peak = fill
    stop = None
    for x in bars:
        if x["t"] >= exit_t:
            break
        if stop is not None and x["l"] <= stop:
            return min(stop, x["o"])
        peak = max(peak, x["h"])
        if variant == "A" and peak >= fill + param * risk:
            stop = fill if stop is None else max(stop, fill)
        if variant == "B" and (peak - fill) * qty >= 0.01 * cap * param:
            lvl = fill + 0.5 * (peak - fill)
            stop = lvl if stop is None else max(stop, lvl)
    return None


def main():
    load_env()
    base = os.environ["APCA_API_BASE_URL"]
    assert "paper" in base
    H = {"APCA-API-KEY-ID": os.environ["APCA_API_KEY_ID"],
         "APCA-API-SECRET-KEY": os.environ["APCA_API_SECRET_KEY"]}
    rows = list(csv.DictReader(open("journal.csv", encoding="utf-8-sig")))
    trades = []
    for r in rows:
        if (r["Fecha"], r["Ticker"]) in EXCLUDED:
            continue
        fill, stop0, out, qty = num(r["Fill entrada"]), num(r["Stop"]), num(r["Precio salida"]), num(r["Acciones"])
        if None in (fill, stop0, out, qty) or not r["Order ID"]:
            continue
        o = requests.get(f"{base}/v2/orders/{r['Order ID']}", headers=H).json()
        fa = o.get("filled_at")
        if not fa:
            continue
        fill_t = datetime.fromisoformat(fa[:19]).replace(tzinfo=timezone.utc)
        hs = r["Hora salida"].replace(" CT", "")
        exit_t = datetime.fromisoformat(f"{r['Fecha']}T{hs}").replace(tzinfo=CT).astimezone(timezone.utc)
        start = fill_t.replace(second=0) + timedelta(minutes=1)  # primera vela completa despues del fill
        bars = get_bars([r["Ticker"]], "1Min", start, exit_t + timedelta(minutes=1)).get(r["Ticker"], [])
        trades.append(dict(f=r["Fecha"], t=r["Ticker"], fill=fill, risk=fill - stop0, out=out,
                           qty=qty, exit_t=exit_t, bars=bars, cap=capital_for(r["Fecha"])))

    variants = [("A", 0.75, "BE a +0.75R"), ("A", 0.5, "BE a +0.5R"),
                ("B", 1.0, "Lock 50% con pico >= 1% capital (sin exigir 1R)"),
                ("B", 1.5, "Lock 50% con pico >= 1.5% capital")]
    real_R = sum((t["out"] - t["fill"]) / t["risk"] for t in trades)
    real_d = sum((t["out"] - t["fill"]) * t["qty"] for t in trades)
    print(f"{len(trades)} trades. Real: {real_R:+.2f}R  ${real_d:+,.0f}\n")
    for v, p, name in variants:
        tot_R = tot_d = 0.0
        changes = []
        for t in trades:
            alt = simulate(t["bars"], t["fill"], t["risk"], t["exit_t"], v, t["cap"], t["qty"], p)
            out = t["out"] if alt is None else alt
            R = (out - t["fill"]) / t["risk"]
            tot_R += R
            tot_d += (out - t["fill"]) * t["qty"]
            if alt is not None and abs(alt - t["out"]) > 1e-9:
                r0 = (t["out"] - t["fill"]) / t["risk"]
                changes.append(f"   {t['f']} {t['t']:5} {r0:+.2f}R -> {R:+.2f}R  "
                               f"(${(t['out'] - t['fill']) * t['qty']:+,.0f} -> ${(out - t['fill']) * t['qty']:+,.0f})"
                               + ("  <-- GANADOR FRENADO" if r0 > 0 and R < r0 else ""))
        print(f"{name}: {tot_R:+.2f}R  ${tot_d:+,.0f}   (vs real {tot_R - real_R:+.2f}R  ${tot_d - real_d:+,.0f})")
        print("\n".join(changes) if changes else "   sin cambios")
        print()


if __name__ == "__main__":
    main()
