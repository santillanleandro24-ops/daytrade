"""Validacion a fondo del ORB del dia 2 de los IPOs (solo analisis, NO opera).

Setup base: dia 2 del IPO. Rango de apertura = primeros N minutos (velas 5m). Compra cuando el precio supera el
maximo del rango (stop-limit en ORH + 0.01; si la vela abre arriba, llena en la apertura), antes de las 15:00 ET.
Stop = minimo del rango (o la mitad). Target = k x riesgo, o vende al cierre. Riesgo maximo 15% del precio.
Costos: 0.2% ida y vuelta + SLIP extra en la entrada y en la salida por stop (ejecucion peor que el precio).
Uso: python -u orb2.py
"""
import statistics as st

from analyze import load
from short_d1 import bars5

YEARS = ("2024", "2025", "2026")


def orb_trade(bs, mins=30, rr=2.0, stop_mode="low", slip=0.0, max_risk=0.15):
    n = mins // 5
    if len(bs) < n + 6:
        return None
    orh, orl = max(z["h"] for z in bs[:n]), min(z["l"] for z in bs[:n])
    for k in range(n, len(bs)):
        z = bs[k]
        if z["t"] >= "15:00":
            return None
        if z["h"] > orh:
            e0 = max(orh + 0.01, z["o"])
            stop = orl if stop_mode == "low" else (orh + orl) / 2
            if e0 <= stop or (e0 - stop) / e0 > max_risk:
                return None
            e = e0 * (1 + slip / 100)
            tgt = e0 + rr * (e0 - stop) if rr else None
            xp, why = bs[-1]["c"], "cierre"
            for w in bs[k:]:
                if w["l"] <= stop:
                    xp, why = stop * (1 - slip / 100), "stop"
                    break
                if tgt and w["h"] >= tgt:
                    xp, why = tgt, "target"
                    break
            risk = (e - stop) / e * 100
            ret = (xp - e) / e * 100 - 0.2
            pos = min(500 / (risk / 100), 25_000)
            return {"R": ret / risk, "ret": ret, "risk": risk, "usd": pos * ret / 100, "why": why, "t": z["t"], "xp": xp,
                    "e": e0, "stop": stop, "tgt": tgt}
    return None


def collect(data, B, day=1, cond=lambda x: True, **kw):
    T = []
    for s, x in data.items():
        if len(x["b"]) <= day or not cond(x):
            continue
        bs = sorted(B[s].get(x["b"][day]["d"], []), key=lambda z: z["t"])
        r = orb_trade(bs, **kw)
        if r:
            T.append({**r, "sym": s, "d0": x["d0"], "px": x["px"], "x": x})
    return T


def line(name, T, extra=False):
    cells = []
    for y in YEARS:
        sub = [t for t in T if t["d0"][:4] == y]
        if not sub:
            cells.append(f"{'n=  0':<33}")
            continue
        Rs = sorted(t["R"] for t in sub)
        top3 = sum(Rs[-3:])
        cells.append(f"n={len(sub):>3} {sum(t['ret'] > 0 for t in sub) / len(sub) * 100:>3.0f}% {st.mean(Rs):>+5.2f}R "
                     f"${st.mean(t['usd'] for t in sub):>+4.0f}" +
                     (f" sinTop3 {(sum(Rs) - top3) / max(1, len(Rs) - 3):+.2f}R" if extra else ""))
    print(f"  {name:<52} | " + " | ".join(cells))


def main():
    data = load()
    B = bars5()
    data = {s: x for s, x in data.items() if s in B and len(x["b"]) >= 3}
    above = lambda x: x["b"][0]["c"] > x["px"]
    print("Celdas por ano de IPO: n, % ganadores, R promedio, $ promedio por trade (riesgo $500)\n")
    print("1) Base y concentracion (sinTop3 = R promedio sacando los 3 mejores trades del ano)")
    line("ORB d2 30m, stop min, 2R, todos", collect(data, B), True)
    line("ORB d2 30m, stop min, 2R, d1 cerro > IPO", collect(data, B, cond=above), True)
    print("\n2) Sensibilidad (d1 cerro > IPO)")
    for mins in (15, 30, 45, 60):
        for rr in (1.5, 2.0, 3.0, None):
            line(f"rango {mins}m, stop min, {'%.1fR' % rr if rr else 'al cierre'}", collect(data, B, cond=above, mins=mins, rr=rr))
    for mins in (15, 30):
        line(f"rango {mins}m, stop MITAD del rango, 2R", collect(data, B, cond=above, mins=mins, stop_mode="mid"))
    print("\n3) Ejecucion peor (slippage extra en entrada y stop), 30m 2R, d1 cerro > IPO")
    for slip in (0.25, 0.5, 1.0):
        line(f"slippage {slip}% por lado", collect(data, B, cond=above, slip=slip))
    print("\n4) Segmentos (30m, 2R, todos los IPOs)")
    segs = [("precio IPO < $8", lambda x: x["px"] < 8), ("precio IPO >= $8", lambda x: x["px"] >= 8),
            ("d1 cerro <= IPO", lambda x: x["b"][0]["c"] <= x["px"]),
            ("d1 cerro 0-30% sobre IPO", lambda x: x["px"] < x["b"][0]["c"] <= x["px"] * 1.3),
            ("d1 cerro >30% sobre IPO", lambda x: x["b"][0]["c"] > x["px"] * 1.3),
            ("d2 abre arriba del cierre d1", lambda x: x["b"][1]["o"] > x["b"][0]["c"]),
            ("d2 abre debajo del cierre d1", lambda x: x["b"][1]["o"] <= x["b"][0]["c"]),
            ("$vol d1 >= $50M", lambda x: x["b"][0]["c"] * x["b"][0]["v"] >= 50e6),
            ("$vol d1 < $50M", lambda x: x["b"][0]["c"] * x["b"][0]["v"] < 50e6)]
    for name, f in segs:
        line(name, collect(data, B, cond=f))
    T = collect(data, B, cond=above)
    print("\n5) Hora de la ruptura y ancho del rango (30m, 2R, d1 cerro > IPO)")
    line("rompe antes de las 11:00 ET", [t for t in T if t["t"] < "11:00"])
    line("rompe 11:00 ET o despues", [t for t in T if t["t"] >= "11:00"])
    line("riesgo (ancho del rango) < 5%", [t for t in T if t["risk"] < 5])
    line("riesgo 5-10%", [t for t in T if 5 <= t["risk"] < 10])
    line("riesgo 10-15%", [t for t in T if t["risk"] >= 10])
    print("\n6) Salidas (30m, 2R, d1 cerro > IPO): " + ", ".join(
        f"{w} {sum(t['why'] == w for t in T)} ({st.mean([t['R'] for t in T if t['why'] == w] or [0]):+.2f}R)"
        for w in ("target", "stop", "cierre")))
    print("\n7) Trades 2026 (30m, 2R, d1 cerro > IPO)")
    for t in sorted((t for t in T if t["d0"] >= "2026"), key=lambda t: t["d0"]):
        print(f"   {t['sym']:<5} IPO {t['d0']} ${t['px']:<6.2f} | rompe {t['t']} ET @ {t['e']:.2f} stop {t['stop']:.2f} "
              f"({t['risk']:.1f}%) | {t['why']:<7} {t['R']:+.2f}R ${t['usd']:+.0f}")


if __name__ == "__main__":
    main()
