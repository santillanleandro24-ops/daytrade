"""Compara cada dia lo que hizo la sombra (v2 y v3, journal_vivo.csv + senales_vivo.csv) con lo que hizo Ross
(ross_real.csv, cargado a mano desde la transcripcion de su video del dia). SOLO LECTURA.
Mide: acciones en comun, acciones que tomamos y el evito (o al reves), diferencia de hora de entrada y el
historico de coincidencia (para ver si con las reglas v3 nos parecemos mas a el).
Uso: python -u pilares/comparar_ross.py [--fecha AAAA-MM-DD]
"""
import argparse
import csv
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent


def leer(fn):
    p = HERE / fn
    return list(csv.DictReader(p.open(encoding="utf-8"))) if p.exists() else []


def hm(s):
    return datetime.strptime(s[:5], "%H:%M") if s else None


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def modos_vivos(jv, d):
    """v2 y v3 del dia: preferir 'vivo', si no hay usar 'replay'."""
    ms = {r["Modo"] for r in jv if r["Fecha"] == d}
    out = []
    for v in ("", " v3", " v4", " v5", " px1"):
        for base in ("vivo IEX", "replay IEX"):
            if base + v in ms:
                out.append((v.strip() or "v2", base + v))
                break
    for m in ("vivo SIP px1", "replay SIP px1"):   # 09/12: px1 con datos SIP (medir lo que pierde el feed IEX)
        if m in ms:
            out.append(("SIP px1", m))
            break
    return out


def tabla_dolares(d, todo, rd, jv, modos):
    """$ vs $ y R vs R por accion: Ross (de ross_real.csv) contra la sombra v2/v3 (journal_vivo.csv).
    El R de Ross sale de la fila RIESGO del dia (estimado); la sombra arriesga ~$500 por R."""
    rr = next((num(r["Resultado $"]) for r in todo if r["Fecha"] == d and r["Ticker"] == "RIESGO"), None)
    tot = next((num(r["Resultado $"]) for r in todo if r["Fecha"] == d and r["Ticker"] == "TOTAL"), None)
    ross_usd = defaultdict(float)
    ross_has = set()
    for r in rd:
        if r["Accion"] in ("Opero", "Scalps", "Error"):
            ross_has.add(r["Ticker"])
            v = num(r["Resultado $"])
            if v is not None:
                ross_usd[r["Ticker"]] += v
    nos = {}
    for lab, m in modos:
        for r in jv:
            if r["Fecha"] == d and r["Modo"] == m:
                x = nos.setdefault((lab, r["Ticker"]), [0.0, 0.0, 0])
                x[0] += float(r["R"] or 0)
                x[1] += float(r["$"] or 0)
                x[2] += 1
    tick = sorted(ross_has | {t for _, t in nos})
    labs = [lab for lab, _ in modos]

    def rfmt(v):
        return "     -" if v is None else f"{v:+6.2f}"

    def ufmt(v):
        return "      -" if v is None else f"{v:+7,.0f}"

    head = f"  {'Accion':7}| {'Ross $':>7} {'Ross R':>6} " + "".join(f"| {l + ' R':>6} {l + ' $':>7} " for l in labs)
    print("\n$ vs $ y R vs R" + (f" (1R de Ross ~${rr:,.0f} estimado; sombra ~$500 por R)" if rr else
                                  " (sin 1R de Ross estimado para este dia: falta fila RIESGO)"))
    print(head)
    print("  " + "-" * (len(head) - 2))
    sum_r = {l: [0.0, 0.0] for l in labs}
    for t in tick:
        u = ross_usd.get(t) if t in ross_usd else None
        line = f"  {t:7}| {ufmt(u) if t in ross_has else '      -'} {rfmt(u / rr if (u is not None and rr) else None)} "
        for l in labs:
            x = nos.get((l, t))
            if x:
                sum_r[l][0] += x[0]
                sum_r[l][1] += x[1]
                line += f"| {rfmt(x[0])} {ufmt(x[1])} "
            else:
                line += f"| {'-':>6} {'-':>7} "
        print(line)
    tr = tot if tot is not None else sum(ross_usd.values())
    line = f"  {'TOTAL':7}| {ufmt(tr)} {rfmt(tr / rr if rr else None)} "
    for l in labs:
        line += f"| {rfmt(sum_r[l][0])} {ufmt(sum_r[l][1])} "
    print(line)
    if rr:
        print("  A la escala de Ross (nuestro R x $" + f"{rr:,.0f}): "
              + ", ".join(f"{l} ${sum_r[l][0] * rr:+,.0f}" for l in labs) + f" vs Ross ${tr:+,.0f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fecha")
    a = ap.parse_args()
    todo = leer("ross_real.csv")
    ross = [r for r in todo if r["Ticker"] not in ("TOTAL", "RIESGO")]
    jv = leer("journal_vivo.csv")
    sig = leer("senales_vivo.csv")
    fechas = sorted({r["Fecha"] for r in ross})
    hist = []
    for d in fechas:
        rd = [r for r in ross if r["Fecha"] == d]
        opero = {r["Ticker"] for r in rd if r["Accion"] in ("Opero", "Scalps")}
        evito = {r["Ticker"] for r in rd if r["Accion"] == "Evito"}
        h_ross = {}
        for r in rd:
            if r["Accion"] in ("Opero", "Scalps") and r["Hora CT aprox"]:
                h_ross.setdefault(r["Ticker"], hm(r["Hora CT aprox"]))
        senales = {s["Ticker"] for s in sig if s["Fecha"] == d}
        modos = sorted({r["Modo"] for r in jv if r["Fecha"] == d})
        if not a.fecha or a.fecha == d:
            print(f"\n===== {d} =====")
            tabla_dolares(d, todo, rd, jv, modos_vivos(jv, d))
            print(f"Ross opero: {', '.join(sorted(opero)) or '-'} | evito: {', '.join(sorted(evito)) or '-'}")
            print(f"Senales en vivo de la sombra: {', '.join(sorted(senales)) or '-'}")
        for m in modos:
            xs = [r for r in jv if r["Fecha"] == d and r["Modo"] == m]
            nuestros = {r["Ticker"] for r in xs}
            comun = nuestros & opero
            contra = nuestros & evito
            solo_n = nuestros - opero - evito
            solo_r = opero - nuestros
            cov = len(comun) / len(opero) if opero else 0
            prec = len(comun) / len(nuestros) if nuestros else 0
            usd = sum(float(r["$"] or 0) for r in xs)
            R = sum(float(r["R"] or 0) for r in xs)
            hist.append((d, m, cov, prec, len(contra), usd))
            if a.fecha and a.fecha != d:
                continue
            print(f"\n[{m}] {len(xs)} trades {R:+.2f}R ${usd:+,.0f}")
            print(f"  en comun con Ross: {', '.join(sorted(comun)) or '-'} ({cov:.0%} de lo que opero el, "
                  f"{prec:.0%} de lo nuestro)")
            print(f"  tomamos y el EVITO: {', '.join(sorted(contra)) or '-'}")
            print(f"  solo nosotros: {', '.join(sorted(solo_n)) or '-'} | solo Ross: {', '.join(sorted(solo_r)) or '-'}")
            for r in sorted(xs, key=lambda z: z["Hora CT"]):
                t = r["Ticker"]
                dif = ""
                if t in h_ross:
                    mins = (hm(r["Hora CT"]) - h_ross[t]).total_seconds() / 60
                    dif = f" | vs Ross {mins:+.0f} min"
                print(f"    {r['Hora CT'][:8]} {t:6} entrada {r['Entrada']:>7} -> {r['Motivo salida']:22} "
                      f"{float(r['R']):+.2f}R ${float(r['$']):+,.0f}{dif}")
    if len(fechas) > 1 or not a.fecha:
        print("\n===== HISTORICO (cobertura = % de las acciones de Ross que tambien tomamos; "
              "precision = % de las nuestras que el tambien opero) =====")
        by = defaultdict(list)
        for d, m, cov, prec, contra, usd in hist:
            by[m].append((d, cov, prec, contra, usd))
        for m, xs in by.items():
            print(f"{m}: " + " | ".join(f"{d[5:]} cob {c:.0%} prec {p:.0%} contra {k} ${u:+,.0f}"
                                       for d, c, p, k, u in xs))


if __name__ == "__main__":
    main()
