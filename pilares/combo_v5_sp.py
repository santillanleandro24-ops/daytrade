"""Linea combinada "v5 + segunda pierna" (08/12/2026, Lean: "agrega la linea combinada al reporte"). SOLO LECTURA.

Suma, por dia y acumulado desde DESDE (16/11/2026), los trades de las dos sombras ($500 por R cada bot, cada uno con
sus propias reglas de cuenta):
  v5               pilares/journal_vivo.csv, Modo "vivo IEX v5" (si no hay, "replay IEX v5"). Para los dias sin filas
                   v5 (antes del 01/12) aplica la regla v5 a las filas v2 del dia ("vivo IEX" / "replay IEX"), igual
                   que vivo.v5_dia (1ra entrada por accion + caida >= 30% en 60 min o suba >= 100%).
  segunda pierna   pilares/journal_sp.csv, Modo "sombra IEX" (si no hay, "replay SIP").
Uso: python -u pilares/combo_v5_sp.py [--fecha AAAA-MM-DD] [--desde AAAA-MM-DD]
  Sin --fecha: hoy (hora NY). Imprime la linea del dia, el acumulado y la tabla por dia.
"""
import argparse
import csv
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import shadow as V1  # noqa: E402

DESDE = "2026-11-16"
V5_DESDE = "2026-12-01"      # desde aca journal_vivo tiene filas v5 (antes se calcula con la regla sobre las v2)
JV, JSP = HERE / "journal_vivo.csv", HERE / "journal_sp.csv"


def leer(p):
    return list(csv.DictReader(p.open(encoding="utf-8"))) if p.exists() else []


def v5_desde_v2(d, xs):
    """Regla v5 sobre filas v2 de un dia (necesita velas SIP 1m: solo para dias pasados)."""
    import ross_v3_filtros as V3
    import v5_eval as V5
    if not V1.H:
        from alpaca_common import headers, load_env
        load_env()
        V1.H = headers()
    out, vistas = [], set()
    for x in sorted(xs, key=lambda r: r["Hora ET"]):
        if x["Ticker"] in vistas:
            continue
        vistas.add(x["Ticker"])
        y = dict(x)
        y["_t"] = datetime.fromisoformat(f"{d}T{x['Hora ET']}").replace(tzinfo=V1.ET)
        fin = y["_t"].astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            sip = V1.bars([x["Ticker"]], "1Min", f"{d}T08:00:00Z", fin).get(x["Ticker"], [])
            s1 = [(z["t"], z["o"], z["h"], z["l"], z["c"], z["v"], z.get("vw") or z["c"]) for z in sip]
            caida = V3.feats_1m(y, s1, 1).get("Caida 60m %")
        except (ZeroDivisionError, ValueError, KeyError, SystemExit):
            caida = None
        if V5.cumple(float(x["Sube %"]), caida):
            out.append(x)
    return out


def por_dia(desde, hasta):
    jv, jsp = leer(JV), leer(JSP)
    dias = sorted({r["Fecha"] for r in jv + jsp if desde <= r["Fecha"] <= hasta})
    res = {}
    for d in dias:
        if d >= V5_DESDE:   # la sombra ya calcula la v5 (0 filas = la v5 no opero ese dia)
            v5 = [r for r in jv if r["Fecha"] == d and r["Modo"] == "vivo IEX v5"] or \
                 [r for r in jv if r["Fecha"] == d and r["Modo"] == "replay IEX v5"]
        else:
            v2 = [r for r in jv if r["Fecha"] == d and r["Modo"] == "vivo IEX"] or \
                 [r for r in jv if r["Fecha"] == d and r["Modo"] == "replay IEX"]
            v5 = v5_desde_v2(d, v2) if v2 else []
        sp = [r for r in jsp if r["Fecha"] == d and r["Modo"] == "sombra IEX"] or \
             [r for r in jsp if r["Fecha"] == d and r["Modo"] == "replay SIP"]
        sp = [r for r in sp if r["Ticker"] != "(sin trades)"]   # fila marcadora: el bot corrio y no opero
        sp_ok = any(r["Fecha"] == d for r in jsp)
        res[d] = {"v5": v5, "sp": sp, "sp_ok": sp_ok}
    return res


def suma(xs):
    return len(xs), sum(float(r["R"]) for r in xs), sum(float(r["$"]) for r in xs)


def txt(n, R, u):
    return f"{n} tr {R:+.2f}R ${u:+,.0f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fecha")
    ap.add_argument("--desde", default=DESDE)
    a = ap.parse_args()
    hoy = a.fecha or datetime.now(V1.ET).date().isoformat()
    res = por_dia(a.desde, hoy)
    acc = defaultdict(lambda: [0, 0.0, 0.0])
    print(f"{'Fecha':10} | {'v5':>22} | {'segunda pierna':>22} | {'juntas':>22}")
    for d, x in res.items():
        a5, asp = suma(x["v5"]), suma(x["sp"])
        j = (a5[0] + asp[0], a5[1] + asp[1], a5[2] + asp[2])
        for k, v in (("v5", a5), ("sp", asp), ("j", j)):
            for i in range(3):
                acc[k][i] += v[i]
        print(f"{d:10} | {txt(*a5):>22} | {(txt(*asp) if x['sp_ok'] else 'pendiente'):>22} | {txt(*j):>22}")
    x = res.get(hoy)
    if x:
        a5, asp = suma(x["v5"]), suma(x["sp"])
        hoy_sp = txt(*asp) if x["sp_ok"] else "pendiente (cierra ~10:50 CT)"
        print(f"\nv5 + segunda pierna HOY {hoy}: v5 {txt(*a5)} | segunda pierna {hoy_sp} | juntas "
              f"{txt(a5[0] + asp[0], a5[1] + asp[1], a5[2] + asp[2])}")
    print(f"v5 + segunda pierna ACUMULADO desde {a.desde}: v5 {txt(*acc['v5'])} | segunda pierna {txt(*acc['sp'])} | "
          f"juntas {txt(*acc['j'])}")


if __name__ == "__main__":
    main()
