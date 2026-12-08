"""Prueba de salidas alternativas para el bot Ross (03/12/2026, pedido de Lean). SOLO LECTURA, sin ordenes.

Toma los trades de un journal de ross_v2 (mismas entradas, mismo stop fijo10) y re-simula la salida con las
velas de 10 s del cache (data/pilares/t10). Asi se comparan salidas sobre exactamente los mismos trades.
(Aproximacion: con otra salida, el bot podria haber tomado o salteado algun trade posterior; se ignora.)

Salidas:
  v2      : la del journal (BE en +1R, vende cuando una vela 10s cierra bajo el minimo de la anterior,
            bailout 2 min si no llego a +0.5R, tope 10 min)
  pico    : "vende en el spike": desde +1R, vende en la primera vela 10s que NO hace nuevo maximo
  pico5   : igual pero se arma en +5% sobre la entrada (no en +1R)
  fadeXX  : idea de Lean: se queda mientras el empuje sigue y vende cuando se pierde volumen Y los maximos bajan:
            volumen de las ultimas 3 velas 10s < XX% del volumen de la vela mas fuerte desde la entrada
            Y la vela hace un maximo mas bajo que el pico. Con bailout 2 min y tope 30 min.
  fade50+1R: fade50 pero solo despues de +1R (antes manda el stop / bailout)
  mitad   : mitad en "pico", mitad en "fade50" (parciales como Ross)
Todas: stop inicial del journal; BE al llegar a +1R; $0.02 de deslizamiento en cada salida.
Uso: python -u pilares/salidas_alt.py jv2_2025_fijo10.csv [jv2_2026a_fijo10.csv ...]
     python -u pilares/salidas_alt.py --ross    (las salidas de cada regla en los trades reales de Ross)
"""
import argparse
import csv
import pickle
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import ross_v2 as R2  # noqa: E402

T10 = R2.T10
SLIP = 0.02
BAIL_S, BAIL_R = 120, 0.5
REGLAS = ["pico", "pico5", "fade50", "fade33", "fade50+1R", "mitad"]


def velas(sym, d):
    f = T10 / f"{d}_{sym}.pkl"
    if not f.exists():
        return []
    b = pickle.loads(f.read_bytes())["b"]
    return [(R2.tparse(k), *b[k][:5]) for k in sorted(b)]   # (t ET, o, h, l, c, v)


def salir(bs, k, fill, stop, regla, tope_s):
    """bs[k] = vela de entrada. Devuelve (precio, indice, motivo)."""
    r = fill - stop
    t0 = bs[k][0]
    cur, armed, peak = stop, False, bs[k][2]
    vmax = bs[k][5]
    arm_pico = fill + (r if regla != "pico5" else fill * 0.05)
    pico_on, bailed = False, False
    for m in range(k + 1, len(bs)):
        t, o, h, l, c, v = bs[m]
        if (t - bs[m - 1][0]).total_seconds() > 300:
            return bs[m - 1][4] - SLIP, m - 1, "Fin ventana"
        if l <= cur:
            return min(cur, o) - SLIP, m, ("Breakeven" if armed else "Stop")
        prev_peak = peak
        peak = max(peak, h)
        if not armed and peak >= fill + r:
            armed, cur = True, max(cur, fill)
        secs = (t - t0).total_seconds()
        if regla in ("pico", "pico5"):
            if not pico_on and peak >= arm_pico:
                pico_on = True
                continue
            if pico_on and h <= prev_peak:
                return c - SLIP, m, "Pico: sin nuevo maximo"
        else:  # fade
            pct = 0.33 if regla == "fade33" else 0.5
            vmax = max(vmax, v)
            ult3 = sum(x[5] for x in bs[max(k, m - 2):m + 1]) / min(3, m - k + 1)
            activo = armed if regla == "fade50+1R" else (peak > fill)
            if activo and h < prev_peak and ult3 < pct * vmax:
                return c - SLIP, m, f"Fade: vol <{int(pct * 100)}% y maximo mas bajo"
        if secs >= BAIL_S and not bailed:
            bailed = True
            if not armed and peak < fill + BAIL_R * r:
                return c - SLIP, m, "Bailout 2 min"
        if secs >= tope_s:
            return c - SLIP, m, f"Tiempo {tope_s // 60} min"
    return bs[-1][4] - SLIP, len(bs) - 1, "Fin datos"


def todas(bs, k, fill, stop):
    out = {}
    for g in ["pico", "pico5", "fade50", "fade33", "fade50+1R"]:
        out[g] = salir(bs, k, fill, stop, g, 600 if g.startswith("pico") else 1800)
    a, b = out["pico"], out["fade50"]
    out["mitad"] = ((a[0] + b[0]) / 2, max(a[1], b[1]), "Mitad pico / mitad fade")
    return out


def ubicar(bs, t_et):
    for i, x in enumerate(bs):
        if x[0] >= t_et:
            return i
    return None


def journals(files):
    res = {g: [] for g in ["v2"] + REGLAS}
    faltan = 0
    for fn in files:
        for row in csv.DictReader((HERE / fn).open(encoding="utf-8")):
            d, s = row["Fecha"], row["Ticker"]
            bs = velas(s, d)
            t_et = datetime.fromisoformat(f"{d}T{row['Hora ET']}").replace(tzinfo=R2.ET)
            k = ubicar(bs, t_et) if bs else None
            if k is None or abs((bs[k][0] - t_et).total_seconds()) > 10:
                faltan += 1
                continue
            fill, stop, sh = float(row["Entrada"]), float(row["Stop"]), float(row["Acciones"])
            r = fill - stop
            per = fn.split("_")[1]
            res["v2"].append((per, float(row["R"]), float(row["$"])))
            for g, (px, _, _) in todas(bs, k, fill, stop).items():
                res[g].append((per, (px - fill) / r, sh * (px - fill)))
    return res, faltan


def ross():
    """Cada regla sobre los trades reales de Ross (entrada ubicada por salidas_ross.py), stop fijo 10%."""
    import salidas_ross as SR
    from alpaca_common import headers, load_env
    import shadow as V1
    load_env()
    V1.H = headers()
    casos = [("PARA", "2026-12-01", "07:50:20", 3.48, 3.83, "07:51:10"),
             ("TRUG", "2026-12-01", "08:10:10", 2.50, 3.80, "08:12:30"),
             ("AIXI", "2026-12-02", "06:18:30", 2.00, 2.1243, "06:18:50")]
    print(f"{'Accion':6} {'Regla':10} {'Salida':>7} {'Hora CT':>8} {'R':>6}   motivo   (Ross: salida / hora / R)")
    for s, d, hct, ent, sal, hsal in casos:
        t_ct = datetime.fromisoformat(f"{d}T{hct}").replace(tzinfo=SR.CT)
        a = (t_ct - timedelta(minutes=2)).astimezone(R2.ET).strftime("%H:%M")
        b = (t_ct + timedelta(minutes=35)).astimezone(R2.ET).strftime("%H:%M")
        bs = [(x[0], *x[1:6]) for x in R2.bars10(s, d, [(a, b)])]
        k = ubicar(bs, t_ct.astimezone(R2.ET))
        stop = round(ent * 0.9, 4)
        r = ent - stop
        print(f"{s:6} {'ROSS':10} {sal:7.3f} {hsal:>8} {(sal - ent) / r:+6.2f}")
        for g, (px, m, why) in todas(bs, k, ent, stop).items():
            hc = bs[m][0].astimezone(SR.CT).strftime("%H:%M:%S")
            print(f"{'':6} {g:10} {px:7.3f} {hc:>8} {(px - ent) / r:+6.2f}   {why}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--ross", action="store_true")
    a = ap.parse_args()
    if a.ross:
        ross()
        return
    res, faltan = journals(a.files)
    pers = sorted({p for p, _, _ in res["v2"]})
    print(f"trades re-simulados: {len(res['v2'])} (sin velas en cache: {faltan})")
    head = f"{'Salida':10} | " + " | ".join(f"{p:>22}" for p in pers) + " | TOTAL"
    print(head)
    print("-" * len(head))
    for g, xs in res.items():
        cel = []
        for p in pers:
            ys = [x for x in xs if x[0] == p]
            cel.append(f"{sum(y[1] for y in ys) / len(ys):+.3f}R ${sum(y[2] for y in ys):>+9,.0f}" if ys else "-")
        tot = f"{sum(y[1] for y in xs) / len(xs):+.3f}R ${sum(y[2] for y in xs):+,.0f}" if xs else "-"
        print(f"{g:10} | " + " | ".join(f"{c:>22}" for c in cel) + f" | {tot}")


if __name__ == "__main__":
    main()
