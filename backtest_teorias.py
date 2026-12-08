"""Backtest de 5 teorias + "vender todo en +0.5R" en dias nerviosos (26/11, pedido de Lean). Solo analisis.

Base: los 48 trades reales de journal.csv + reportes/analisis_jarvis.csv (regimen, vol vela entrada, hora).
Velas 1m SIP. La simulacion arranca en la vela SIGUIENTE a la de entrada (no mira dentro de la vela del fill)
y si en una misma vela se tocan stop y objetivo, cuenta el stop (conservador).

Teorias:
  1. Breakeven antes (+0.5/+0.6/+0.7/+0.8R): solo puede adelantar la salida (metodo de backtest_be_lock.py).
  2. Filtro de volumen: no entrar si la vela de entrada tiene < 1x el volumen promedio de las 10 anteriores.
  3. VWAP antes de las 09:00 CT con media posicion.
  4. Cortar el dia con 2 perdidas (no entrar despues de cerrar la 2da perdida del dia).
  5a. Target 2.5R en vez de 2R (aprox: despues del 2R el stop queda en +1R = lock 50%).
  5b. Vender la mitad en +1R y dejar correr la otra mitad con lock 50% del pico hasta 14:45.
Extra: salida fija en +X R (X = 0.3/0.5/0.7) con el stop original, sin target, por regimen.
Uso: python -u backtest_teorias.py
"""
import csv
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

from analisis_jarvis import bars_1m, f
from alpaca_common import HERE, load_env

CT = ZoneInfo("America/Chicago")


def hora(fecha, s, default="14:45:00"):
    s = (s or default).split()[0]
    h, m, sec = map(int, s.split(":"))
    return datetime.fromisoformat(fecha).replace(hour=h, minute=m, second=sec, tzinfo=CT)


def cargar():
    with open(HERE / "journal.csv", encoding="utf-8-sig", newline="") as fh:
        J = [r for r in csv.DictReader(fh) if f(r.get("Fill entrada"))]
    with open(HERE / "reportes" / "analisis_jarvis.csv", encoding="utf-8-sig", newline="") as fh:
        A = list(csv.DictReader(fh))
    T = []
    cache = {}
    for r, a in zip(J, A):
        assert r["Ticker"] == a["Ticker"] and r["Fecha"] == a["Fecha"]
        fecha = r["Fecha"]
        if (r["Ticker"], fecha) not in cache:
            cache[(r["Ticker"], fecha)] = bars_1m(r["Ticker"], fecha)
        fill, stop = f(r["Fill entrada"]), f(r["Stop"])
        te, tx = hora(fecha, r["Hora orden"]), hora(fecha, r["Hora salida"])
        b = cache[(r["Ticker"], fecha)]
        # La hora de la orden no es la del fill (HOD/ORB stop-limit llenan despues): el fill es la primera
        # vela desde la orden cuyo rango incluye el precio de fill. La simulacion arranca en la vela siguiente.
        desde = te.replace(second=0)
        for x in b:
            if x["dt"] >= desde and x["l"] <= fill <= x["h"]:
                desde = x["dt"] + timedelta(minutes=1)
                break
        else:
            desde += timedelta(minutes=1)
        T.append({
            "fecha": fecha, "sym": r["Ticker"], "setup": r["Setup"], "fill": fill, "stop": stop, "risk": fill - stop,
            "R": f(r["Resultado R"]), "usd_r": (fill - stop) * f(r["Acciones"]), "te": te, "tx": tx,
            "reg": a["Regimen"], "vol": f(a["Vol vela entrada x"]), "min": int(a["Min desde apertura"]),
            "despues": [x for x in b if x["dt"] >= desde and x["dt"].hour * 60 + x["dt"].minute < 14 * 60 + 45],
        })
    return T


def usd(t, R):
    return R * t["usd_r"]


# ---------- teorias ----------
def be_antes(t, X):
    """Si el pico llega a +X R antes de la salida real y despues el low toca el fill -> sale en 0R."""
    armado = False
    for b in t["despues"]:
        if b["dt"] >= t["tx"]:
            break
        if armado and b["l"] <= t["fill"]:
            return 0.0 if t["R"] < 0 or b["dt"] < t["tx"] else t["R"]
        if (b["h"] - t["fill"]) / t["risk"] >= X:
            armado = True
    return t["R"]


def target_25(t):
    if not t["R"] or t["R"] < 1.9:
        return t["R"]
    pico = t["fill"] + 2 * t["risk"]
    for b in t["despues"]:
        if b["dt"] < t["tx"]:
            continue
        piso = t["fill"] + 0.5 * (pico - t["fill"])
        if b["l"] <= piso:
            return round((piso - t["fill"]) / t["risk"], 2)
        if b["h"] >= t["fill"] + 2.5 * t["risk"]:
            return 2.5
        pico = max(pico, b["h"])
    return round((t["despues"][-1]["c"] - t["fill"]) / t["risk"], 2) if t["despues"] else t["R"]


def runner(t):
    """Mitad en +1R; la otra mitad: stop original -> BE en +1R -> lock 50% del pico, sin target, hasta 14:45."""
    stop, pico, medio, res = t["stop"], t["fill"], False, None
    for b in t["despues"]:
        if b["l"] <= stop:
            res = (stop - t["fill"]) / t["risk"]
            break
        pico = max(pico, b["h"])
        if (pico - t["fill"]) / t["risk"] >= 1:
            medio = True
            stop = max(stop, t["fill"] + 0.5 * (pico - t["fill"]))
    if res is None:
        res = (t["despues"][-1]["c"] - t["fill"]) / t["risk"] if t["despues"] else t["R"]
    return round(0.5 * 1 + 0.5 * res, 2) if medio else round(res, 2)


def salida_fija(t, X):
    """Stop original, vende TODO en +X R, sin target; si no toca ninguno, cierra 14:45."""
    obj = t["fill"] + X * t["risk"]
    for b in t["despues"]:
        if b["l"] <= t["stop"]:
            return -1.0
        if b["h"] >= obj:
            return X
    return round((t["despues"][-1]["c"] - t["fill"]) / t["risk"], 2) if t["despues"] else t["R"]


def resumen(nombre, T, nuevos):
    """nuevos = lista de R (None = trade no se hace)."""
    real_R = sum(t["R"] for t in T); real_usd = sum(usd(t, t["R"]) for t in T)
    hechos = [(t, n) for t, n in zip(T, nuevos) if n is not None]
    nR = sum(n for _, n in hechos); nusd = sum(usd(t, n) for t, n in hechos)
    gan_perdidos = [f"{t['sym']} {t['fecha'][5:]} {t['R']:+.2f}->{'fuera' if n is None else f'{n:+.2f}'}"
                    for t, n in zip(T, nuevos) if t["R"] > 0 and (n is None or n < t["R"] - 0.01)]
    perd_salvados = sum(1 for t, n in zip(T, nuevos) if t["R"] < 0 and (n is None or n > t["R"] + 0.01))
    print(f"\n{nombre}")
    print(f"   real {real_R:+.2f}R ${real_usd:+,.0f}  ->  {nR:+.2f}R ${nusd:+,.0f}   (dif {nR - real_R:+.2f}R ${nusd - real_usd:+,.0f})"
          f"  | trades {len(hechos)}/{len(T)} | perdedores mejorados {perd_salvados}")
    print(f"   ganadores que empeoran o se pierden ({len(gan_perdidos)}): {', '.join(gan_perdidos) or 'ninguno'}")


def main():
    load_env()
    T = cargar()
    print(f"{len(T)} trades | real {sum(t['R'] for t in T):+.2f}R ${sum(usd(t, t['R']) for t in T):+,.0f}"
          " ($ = R x riesgo real de cada trade)")
    print("\n================ TEORIAS ================")
    for X in (0.5, 0.6, 0.7, 0.8):
        resumen(f"1. Breakeven en +{X}R", T, [be_antes(t, X) for t in T])
    resumen("2. Filtro vol vela entrada >= 1x", T, [None if (t["vol"] is not None and t["vol"] < 1) else t["R"] for t in T])
    resumen("3. VWAP antes de 09:00 con media posicion", T,
            [t["R"] / 2 if t["setup"] == "VWAP" and t["min"] < 30 else t["R"] for t in T])
    # 4. dos perdidas en el dia
    nuevos, perd, cierre2 = [], defaultdict(list), {}
    for t in sorted(T, key=lambda x: x["te"]):
        c = cierre2.get(t["fecha"])
        if c and t["te"] > c:
            nuevos.append((t, None)); continue
        nuevos.append((t, t["R"]))
        if t["R"] < 0:
            perd[t["fecha"]].append(t["tx"])
            if len(perd[t["fecha"]]) == 2:
                cierre2[t["fecha"]] = max(perd[t["fecha"]])
    orden = {id(t): n for t, n in nuevos}
    resumen("4. Cortar el dia con 2 perdidas", T, [orden[id(t)] for t in T])
    resumen("5a. Target 2.5R (aprox)", T, [target_25(t) for t in T])
    resumen("5b. Mitad en +1R + resto con lock 50% hasta 14:45", T, [runner(t) for t in T])

    print("\n================ DIAS NERVIOSOS ================")
    for reg in ("NERVIOSO", "NORMAL", "CALMO"):
        g = [t for t in T if t["reg"] == reg]
        Rs = [t["R"] for t in g]
        print(f"  {reg:<9} {len(g):>2} trades  ganadores {sum(r > 0 for r in Rs):>2}  perdedores {sum(r < 0 for r in Rs):>2}"
              f"  R {sum(Rs):+.2f}  ${sum(usd(t, t['R']) for t in g):+,.0f}")
    perd_total = sum(1 for t in T if t["R"] < 0)
    print(f"  Perdedores en dias NERVIOSO: {sum(1 for t in T if t['R'] < 0 and t['reg'] == 'NERVIOSO')} de {perd_total}")

    print("\n================ COMPRAR Y VENDER TODO EN +X R (stop original, sin target) ================")
    for reg in ("NERVIOSO", "NO nervioso", "TODOS"):
        g = [t for t in T if (reg == "TODOS") or (reg == "NERVIOSO") == (t["reg"] == "NERVIOSO")]
        linea = [f"real {sum(t['R'] for t in g):+.2f}R ${sum(usd(t, t['R']) for t in g):+,.0f}"]
        for X in (0.3, 0.5, 0.7):
            Rs = [salida_fija(t, X) for t in g]
            linea.append(f"+{X}R: {sum(Rs):+.2f}R ${sum(usd(t, r) for t, r in zip(g, Rs)):+,.0f} "
                         f"({sum(r > 0 for r in Rs)}/{len(g)} gan)")
        print(f"  {reg:<12} n={len(g):>2} | " + " | ".join(linea))
    print("\n  Detalle NERVIOSO, salida en +0.5R:")
    print(f"   {'fecha':<6} {'ticker':<6} {'setup':<5} {'real R':>7} {'real $':>8} | {'+0.5R':>6} {'$':>7} | cambio")
    acum_r = acum_n = 0.0
    for t in [t for t in T if t["reg"] == "NERVIOSO"]:
        n = salida_fija(t, 0.5)
        acum_r += t["R"]; acum_n += n
        cambio = "perdedor -> GANA" if t["R"] < 0 < n else ("ganador -> PIERDE" if t["R"] > 0 > n else
                 ("gana menos" if 0 < n < t["R"] else ("gana mas" if n > t["R"] > 0 else ("sigue perdiendo" if n < 0 else ""))))
        print(f"   {t['fecha'][5:]:<6} {t['sym']:<6} {t['setup']:<5} {t['R']:>+7.2f} {usd(t, t['R']):>+8,.0f} | {n:>+6.2f} "
              f"{usd(t, n):>+7,.0f} | {cambio}   (acum real {acum_r:+.2f} vs {acum_n:+.2f})")


if __name__ == "__main__":
    main()
