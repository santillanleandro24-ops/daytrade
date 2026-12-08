"""Ingenieria inversa de las salidas de Ross. SOLO LECTURA (datos historicos SIP 1m, sin ordenes).

Usa velas de 10 s armadas con trades SIP (ross_v2.bars10, cache en data/pilares).
Para cada trade de ross_real.csv con hora + entrada y (salida o resultado $ + acciones):
  - salida estimada = Salida, o entrada + Resultado $ / Acciones (precio promedio si hizo varios trades)
  - busca en velas 1m SIP cuando el precio paso por esa salida despues de la entrada
  - stop minimo que lo dejaba adentro: debajo del minimo entre la entrada y la salida (MAE)
  - trailing stop: rango de % desde el maximo que NO lo saca antes y SI lo saca en su salida
  - trailing por vela: salir al perder el minimo de la vela 1m anterior (cuando y a que precio)
Uso: python -u pilares/salidas_ross.py [--fecha AAAA-MM-DD] [--max-min 120]
Limitaciones: velas de 10 s; hora y precios de Ross son aproximados
(salen del video); si hizo varios trades en la misma accion, la salida es un promedio.
"""
import argparse
import csv
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import shadow as V1  # noqa: E402
import ross_v2 as R2  # noqa: E402
from alpaca_common import headers, load_env  # noqa: E402

CT = timezone(timedelta(hours=-6))  # diciembre: CST
TOL = 12  # min de tolerancia para la hora de entrada que dice el video


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def ct(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(CT)


def analizar(r, b, max_min):
    ent, d = num(r["Entrada"]), r["Fecha"]
    sal = num(r["Salida"])
    usd, acc = num(r["Resultado $"]), num(r.get("Acciones"))
    origen = "salida del video"
    if sal is None and usd is not None and acc:
        sal = round(ent + usd / acc, 4)
        origen = f"entrada + ${usd:,.0f} / {acc:,.0f} acc (promedio)"
    if sal is None:
        return f"  {r['Ticker']}: sin salida ni acciones -> no se puede calcular"
    t0 = datetime.strptime(f"{d} {r['Hora CT aprox']}", "%Y-%m-%d %H:%M").replace(tzinfo=CT)
    xs = [x for x in b if t0 - timedelta(minutes=TOL) <= x["t"] <= t0 + timedelta(minutes=max_min)]
    if not xs:
        return f"  {r['Ticker']}: sin trades SIP desde {r['Hora CT aprox']} CT"
    out = [f"  {r['Ticker']} {d}: entrada {ent} a las {r['Hora CT aprox']} CT, salida {sal} ({origen})"]
    # momento de entrada: la vela de 10 s mas cercana a la hora del video (+-TOL min) cuyo rango incluye su entrada
    cand = [i for i, x in enumerate(xs) if x["l"] <= ent <= x["h"] and abs((x["t"] - t0).total_seconds()) <= TOL * 60]
    e = min(cand, key=lambda i: abs((xs[i]["t"] - t0).total_seconds())) if cand else None
    if e is None:
        out.append(f"    el precio no paso por la entrada {ent} cerca de las {r['Hora CT aprox']} CT: hora o precio del video no cuadran")
        return "\n".join(out)
    dif = (xs[e]["t"] - t0).total_seconds() / 60
    out.append(f"    entrada ubicada a las {xs[e]['t'].strftime('%H:%M:%S')} CT"
               + (f" (el video dice {r['Hora CT aprox']}: {dif:+.0f} min)" if abs(dif) >= 2 else ""))
    xs = xs[e:]
    # salida: primera vela posterior cuyo rango incluye la salida
    k = next((i for i, x in enumerate(xs) if i > 0 and x["l"] <= sal <= x["h"]), None)
    if k is None:
        hi, lo = max(x["h"] for x in xs), min(x["l"] for x in xs)
        out.append(f"    el precio no paso por {sal} en {max_min} min (rango {lo}-{hi}): hora o precio del video no cuadran")
        return "\n".join(out)
    tramo = xs[:k + 1]
    t_sal = xs[k]["t"].strftime("%H:%M:%S")
    mae = min(x["l"] for x in tramo[1:-1]) if k > 1 else min(ent, xs[k]["l"])
    pico = max(x["h"] for x in tramo)
    R_stop = ent - mae
    mins = (xs[k]["t"] - xs[0]["t"]).total_seconds() / 60
    out.append(f"    salida a las {t_sal} CT ({mins:.1f} min despues). Pico antes de salir {pico} "
               f"(+{(pico / ent - 1) * 100:.1f}%), minimo en el medio {mae} ({(mae / ent - 1) * 100:+.1f}%)")
    if mae < ent:
        out.append(f"    STOP: para no salir antes tenia que estar debajo de {mae} -> al menos "
                   f"{(1 - mae / ent) * 100:.1f}% (${ent - mae:.2f}/acc) bajo la entrada. "
                   f"Con ese stop la salida vale {(sal - ent) / max(R_stop, 0.01):+.1f}R")
    else:
        out.append(f"    STOP: nunca bajo de la entrada antes de salir: cualquier stop debajo de {ent} sirve")
    # trailing %: no debe saltar antes de k; y saltando en k debe dar ~sal
    peak, dd_max = ent, 0.0
    for x in tramo[1:-1]:
        peak = max(peak, x["h"])
        dd_max = max(dd_max, 1 - x["l"] / peak)
    peak = max(peak, xs[k]["h"])
    give = 1 - sal / pico if sal < pico else 0.0
    if sal >= pico * 0.995:
        out.append(f"    TRAILING %: vendio en el pico ({sal} vs maximo {pico}): no es un trailing, es venta en la suba "
                   f"(limit / venta en el spike)")
    elif give > dd_max:
        out.append(f"    TRAILING %: funciona un trailing entre {dd_max * 100:.1f}% y {give * 100:.1f}% desde el maximo "
                   f"(no lo saca antes y lo saca cerca de {sal})")
    else:
        out.append(f"    TRAILING %: ningun % fijo replica: para no salir antes necesitaba > {dd_max * 100:.1f}%, "
                   f"pero salio a {give * 100:.1f}% del maximo -> salida discrecional (cinta / nivel)")
    # trailing por vela 1m (armada desde las de 10 s): salir al perder el minimo de la vela de 1 min anterior
    m1 = {}
    for x in xs:
        key = x["t"].replace(second=0)
        y = m1.setdefault(key, {"t": key, "h": x["h"], "l": x["l"]})
        y["h"], y["l"] = max(y["h"], x["h"]), min(y["l"], x["l"])
    ms = [m1[kk] for kk in sorted(m1)]
    for desde, nombre in ((0.0, "desde la entrada"), (1.0, "desde +1R")):
        if desde and R_stop <= 0:
            continue
        armado = desde == 0
        for i in range(1, len(ms)):
            if ms[i - 1]["h"] >= ent + desde * R_stop:
                armado = True
            if armado and ms[i]["l"] < ms[i - 1]["l"]:
                px = ms[i - 1]["l"]
                out.append(f"    TRAILING VELA 1m {nombre} (perder el minimo de la vela anterior): saldria "
                           f"{ms[i]['t'].strftime('%H:%M')} a ~{px} ({(px - ent) / max(R_stop, 0.01):+.1f}R) "
                           f"vs Ross {sal} a las {t_sal} ({(sal - ent) / max(R_stop, 0.01):+.1f}R)")
                break
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fecha")
    ap.add_argument("--max-min", type=int, default=120)
    a = ap.parse_args()
    load_env()
    V1.H = headers()
    rows = [r for r in csv.DictReader((HERE / "ross_real.csv").open(encoding="utf-8"))
            if r["Accion"] == "Opero" and (not a.fecha or r["Fecha"] == a.fecha)]
    for r in rows:
        if not (r["Hora CT aprox"] and num(r["Entrada"])):
            print(f"  {r['Ticker']} {r['Fecha']}: falta hora o entrada en el video -> no se puede calcular")
            continue
        d = r["Fecha"]
        t0 = datetime.strptime(f"{d} {r['Hora CT aprox']}", "%Y-%m-%d %H:%M").replace(tzinfo=CT)
        a_et = (t0 - timedelta(minutes=TOL + 1)).astimezone(R2.ET).strftime("%H:%M")
        b_et = min(t0 + timedelta(minutes=a.max_min), t0.replace(hour=15, minute=0)).astimezone(R2.ET).strftime("%H:%M")
        raw = R2.bars10(r["Ticker"], d, [(a_et, b_et)])
        b = [{"t": x[0].astimezone(CT), "o": x[1], "h": x[2], "l": x[3], "c": x[4]} for x in raw]
        print(analizar(r, b, a.max_min))


if __name__ == "__main__":
    main()
