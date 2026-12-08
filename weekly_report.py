"""Resumen semanal del journal en Markdown.

Uso: python weekly_report.py [--fecha YYYY-MM-DD]
Toma la semana (lunes a viernes) que contiene --fecha (default: hoy) y escribe
reportes/resumen_semana_<lunes>.md con: totales, por dia, por setup, por motivo de salida,
plan vs. manual, sombra VWAP, descartados, detalle de trades y acumulado desde el inicio.
"""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import date, timedelta

from alpaca_common import HERE, VIRTUAL_CAPITAL
from journal import DISCARDS, read_rows

OUT_DIR = HERE / "reportes"
DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie"]
EXCLUDED_TRADES = {("2026-11-02", "HMY"), ("2026-11-02", "DAL")}  # cerradas por cambio de logica, no cuentan


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def enrich(rows):
    out = []
    for r in rows:
        fill, sal, qty, rr = num(r["Fill entrada"]), num(r["Precio salida"]), num(r["Acciones"]), num(r["Resultado R"])
        if fill is None or sal is None or qty is None or rr is None:
            continue  # trade abierto o incompleto
        out.append({**r, "pnl": (sal - fill) * qty, "R": rr, "fecha": date.fromisoformat(r["Fecha"]),
                    "plan": r["Salida según plan"] == "Sí"})
    return out


def stats(trades):
    if not trades:
        return None
    wins = [t["R"] for t in trades if t["R"] > 0]
    losses = [t["R"] for t in trades if t["R"] <= 0]
    return {
        "n": len(trades), "wins": len(wins), "wr": len(wins) / len(trades) * 100,
        "R": sum(t["R"] for t in trades), "avgR": sum(t["R"] for t in trades) / len(trades),
        "avgW": sum(wins) / len(wins) if wins else 0.0, "avgL": sum(losses) / len(losses) if losses else 0.0,
        "pnl": sum(t["pnl"] for t in trades),
        "best": max(trades, key=lambda t: t["R"]), "worst": min(trades, key=lambda t: t["R"]),
    }


def stats_table(groups):
    lines = ["| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |", "|---|---|---|---|---|---|"]
    for name, ts in groups:
        s = stats(ts)
        if s:
            lines.append(f"| {name} | {s['n']} | {s['wins']} ({s['wr']:.0f}%) | {s['R']:+.2f}R | {s['avgR']:+.2f}R | "
                         f"{s['pnl']:+,.0f} |")
    return lines


def read_discards(mon, fri):
    if not DISCARDS.exists():
        return []
    with DISCARDS.open(newline="", encoding="utf-8-sig") as fh:
        return [r for r in csv.DictReader(fh) if mon <= date.fromisoformat(r["Fecha"]) <= fri]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fecha", default=date.today().isoformat())
    a = ap.parse_args()
    d = date.fromisoformat(a.fecha)
    mon = d - timedelta(days=d.weekday())
    fri = mon + timedelta(days=4)

    all_trades = enrich([r for r in read_rows() if (r["Fecha"], r["Ticker"]) not in EXCLUDED_TRADES])
    week = [t for t in all_trades if mon <= t["fecha"] <= fri]
    s = stats(week)

    L = [f"# Resumen semanal — {mon:%d/%m} al {fri:%d/%m/%Y}", ""]
    L.append(f"Cuenta paper PA3YVWVSEVR7. Generado desde `journal.csv` por `weekly_report.py`.")
    if VIRTUAL_CAPITAL is not None:
        L.append(f"Desde el 29/10 los trades se dimensionan sobre un capital virtual de ${VIRTUAL_CAPITAL:,.0f}; "
                 "antes, sobre el equity real (~$95k). **Los P&L en dólares no son comparables entre esos períodos; "
                 "el R sí.**")
    L.append("")

    if not s:
        L.append("Sin trades cerrados en la semana.")
    else:
        L += ["## Totales", "",
              "| | |", "|---|---|",
              f"| Trades | {s['n']} |",
              f"| Ganadores | {s['wins']} ({s['wr']:.0f}%) |",
              f"| R total | **{s['R']:+.2f}R** |",
              f"| R promedio por trade (expectativa) | **{s['avgR']:+.2f}R** |",
              f"| R promedio ganadores / perdedores | {s['avgW']:+.2f}R / {s['avgL']:+.2f}R |",
              f"| P&L | {s['pnl']:+,.0f} USD |",
              f"| Mejor trade | {s['best']['Ticker']} {s['best']['Fecha']} ({s['best']['R']:+.2f}R) |",
              f"| Peor trade | {s['worst']['Ticker']} {s['worst']['Fecha']} ({s['worst']['R']:+.2f}R) |", ""]

        L += ["## Por día", "", "| Día | Trades | R | P&L $ |", "|---|---|---|---|"]
        by_day = defaultdict(list)
        for t in week:
            by_day[t["fecha"]].append(t)
        for i in range(5):
            dd = mon + timedelta(days=i)
            ts = by_day.get(dd, [])
            names = ", ".join(t["Ticker"] for t in ts) or "—"
            L.append(f"| {DIAS[i]} {dd:%d/%m} | {names} | {sum(t['R'] for t in ts):+.2f}R | "
                     f"{sum(t['pnl'] for t in ts):+,.0f} |")
        L.append("")

        L += ["## Por setup", ""] + stats_table(
            [(k, [t for t in week if t["Setup"] == k]) for k in sorted({t["Setup"] for t in week})]) + [""]
        L += ["## Sistema vs. salidas manuales", ""] + stats_table(
            [("Según plan", [t for t in week if t["plan"]]), ("Manual", [t for t in week if not t["plan"]])]) + [""]

        reasons = Counter(t["Motivo salida"].split(" (")[0] for t in week)
        L += ["## Motivos de salida", "", "| Motivo | Trades |", "|---|---|"]
        L += [f"| {k} | {v} |" for k, v in reasons.most_common()] + [""]

        shadow = [t for t in week if t["Sombra VWAP"] and not t["Sombra VWAP"].startswith(("N/D", "No se"))]
        L += ["## Sombra VWAP (salida por VWAP apagada)", ""]
        if shadow:
            L.append("Trades donde la regla se habría disparado (comparar con el R real):")
            L += [f"- {t['Ticker']} {t['Fecha']}: sombra {t['Sombra VWAP']} vs. real {t['R']:+.2f}R" for t in shadow]
        else:
            n = sum(1 for t in week if t["Sombra VWAP"].startswith("No se"))
            L.append(f"No se activó en ningún trade medido ({n} trades con registro).")
        L.append("")

        L += ["## Trades", "",
              "| Fecha | Ticker | Setup | Fill | Salida | Acc. | R | P&L $ | Motivo salida | Plan |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for t in sorted(week, key=lambda t: (t["Fecha"], t["Hora orden"])):
            L.append(f"| {t['Fecha']} | {t['Ticker']} | {t['Setup']} | {t['Fill entrada']} | {t['Precio salida']} | "
                     f"{t['Acciones']} | {t['R']:+.2f} | {t['pnl']:+,.0f} | {t['Motivo salida']} | "
                     f"{'Sí' if t['plan'] else 'No'} |")
        L.append("")

    excl = [t for t in enrich([r for r in read_rows() if (r["Fecha"], r["Ticker"]) in EXCLUDED_TRADES])
            if mon <= t["fecha"] <= fri]
    if excl:
        L += ["## Excluidos (no cuentan)", "",
              "Cerrados a mano por un cambio de lógica a mitad del día; quedan fuera de totales y acumulado.", ""]
        L += [f"- {t['Ticker']} {t['Fecha']}: {t['R']:+.2f}R ({t['pnl']:+,.0f} USD) — {t['Motivo salida']}" for t in excl]
        L.append("")

    disc = read_discards(mon, fri)
    L += ["## Descartados", ""]
    if disc:
        motivos = Counter()
        for r in disc:
            m = r["Motivo"].lower()
            key = ("Spread" if "spread" in m else "Extendido" if "extendido" in m else
                   "Debajo de VWAP" if "debajo" in m or "perdi" in m or "invalidado" in m else
                   "Sin tendencia / rango" if "rango" in m or "tendencia" in m else
                   "Market cap / precio" if "market cap" in m or "precio" in m else "Otros")
            motivos[key] += 1
        L.append(f"{len(disc)} candidatos descartados en la semana.")
        L += ["", "| Motivo | Cantidad |", "|---|---|"] + [f"| {k} | {v} |" for k, v in motivos.most_common()]
    else:
        L.append("Sin descartados registrados.")
    L.append("")

    tot = stats(all_trades)
    if tot:
        first = min(t["fecha"] for t in all_trades)
        L += [f"## Acumulado desde el inicio ({first:%d/%m})", ""] + stats_table(
            [("Todos", all_trades), ("Según plan", [t for t in all_trades if t["plan"]]),
             ("Manual", [t for t in all_trades if not t["plan"]])])
        L += ["", f"Muestra: {tot['n']} trades. Con menos de 20–30 trades el R promedio todavía no es una estimación "
                  "confiable.", ""]

    OUT_DIR.mkdir(exist_ok=True)
    out = OUT_DIR / f"resumen_semana_{mon.isoformat()}.md"
    out.write_text("\n".join(L), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
    try:  # 04/12 (Lean): bot Ross, cada trade en paper al lado del mismo trade en la sombra
        import sys
        sys.path.insert(0, str(HERE / "pilares"))
        import sombra_vs_paper
        sombra_vs_paper.main()
    except Exception as e:
        print(f"AVISO: sombra_vs_paper fallo: {e}")
    import dashboard  # tambien actualiza reportes/dashboard.html
    dashboard.main()
    try:  # backup diario a Google Drive (sin .env); un fallo no frena el reporte
        import backup_drive
        backup_drive.main()
    except Exception as e:
        print(f"AVISO: backup a Drive fallo: {e}")
