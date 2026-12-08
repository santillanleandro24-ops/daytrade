"""Sombra vs paper del bot Ross (04/12/2026, pedido de Lean). SOLO LECTURA.
Para cada trade que el bot opero en paper (journal_reddit_ross.csv, Accion = Opero) busca el mismo trade en la
sombra en vivo (journal_vivo.csv, modo "vivo IEX" = v2, misma fecha, accion y hora de senal) y anota lado a lado
entrada, salida, R y $, y la diferencia paper - sombra. Escribe pilares/sombra_vs_paper.csv (se rehace entero).
Lo corre weekly_report.py en cada cierre. Uso: python -u pilares/sombra_vs_paper.py
Si la sombra no tiene ese trade (ej. reinicio), queda "sin sombra" (usar el replay del dia para completarlo).
07/12 (Lean: "sumarle la v5 al paper"): v3/v4/v5 salen de las mismas senales v2, asi que cada trade en paper puede
ser tambien un trade de esas versiones. Columna "Versiones" = que versiones de la sombra tomaron ese mismo trade
(misma fecha, accion y hora de senal; vivo si existe, si no replay) y subtotales del paper por version.
"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "sombra_vs_paper.csv"
COLS = ["Fecha", "Ticker", "Hora senal CT", "Paper entrada", "Sombra entrada", "Paper salida", "Sombra salida",
        "Paper motivo", "Sombra motivo", "Paper R", "Sombra R", "Dif R", "Paper $", "Sombra $", "Dif $", "Fuente sombra", "Versiones"]
VERS = ("v3", "v4", "v5")


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def main():
    def leer(p):
        return list(csv.DictReader(p.open(encoding="utf-8"))) if p.exists() else []
    paper = [r for r in leer(HERE / "journal_reddit_ross.csv") if r.get("Accion") == "Opero"]
    sombra = leer(HERE / "journal_vivo.csv")
    filas = []
    for p in paper:
        cand = [s for s in sombra if s["Fecha"] == p["Fecha"] and s["Ticker"] == p["Ticker"]
                and s["Hora CT"][:8] == p["Hora senal CT"][:8]]
        s = next((x for x in cand if x["Modo"] == "vivo IEX"), None) or next(
            (x for x in cand if x["Modo"] == "replay IEX"), None)
        vers = ["v2"]
        for v in VERS:
            if any(x["Modo"] in (f"vivo IEX {v}", f"replay IEX {v}") for x in cand):
                vers.append(v)
        pr, pu = num(p["R"]), num(p["$"])
        sr, su = (num(s["R"]), num(s["$"])) if s else (None, None)
        filas.append({"Fecha": p["Fecha"], "Ticker": p["Ticker"], "Hora senal CT": p["Hora senal CT"],
                      "Paper entrada": p["Fill"], "Sombra entrada": s["Entrada"] if s else "",
                      "Paper salida": p["Salida"], "Sombra salida": s["Salida"] if s else "",
                      "Paper motivo": p["Motivo salida"], "Sombra motivo": s["Motivo salida"] if s else "",
                      "Paper R": pr, "Sombra R": sr, "Dif R": round(pr - sr, 2) if s and pr is not None else "",
                      "Paper $": pu, "Sombra $": su, "Dif $": round(pu - su, 2) if s and pu is not None else "",
                      "Fuente sombra": s["Modo"] if s else "sin sombra", "Versiones": " ".join(vers)})
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerows(filas)
    con = [x for x in filas if x["Dif R"] != ""]
    print(f"sombra vs paper: {len(filas)} trades en paper, {len(con)} con sombra -> {OUT.name}")
    for x in filas:
        print(f"  {x['Fecha']} {x['Ticker']} {x['Hora senal CT']}: paper {x['Paper R']:+.2f}R ${x['Paper $']:+,.0f}"
              + (f" | sombra {x['Sombra R']:+.2f}R ${x['Sombra $']:+,.0f} | dif {x['Dif R']:+.2f}R ${x['Dif $']:+,.0f}"
                 if x["Dif R"] != "" else " | sin sombra") + f" [{x['Versiones']}]")
    if con:
        print(f"  PROMEDIO dif (paper - sombra): {sum(x['Dif R'] for x in con) / len(con):+.2f}R por trade, "
              f"${sum(x['Dif $'] for x in con):+,.0f} en total")
    for v in ("v2",) + VERS:
        xs = [x for x in filas if v in x["Versiones"].split() and x["Paper R"] is not None]
        print(f"  PAPER {v}: {len(xs)} trades, {sum(x['Paper R'] for x in xs):+.2f}R "
              f"${sum(x['Paper $'] or 0 for x in xs):+,.0f}"
              + ("" if v in ("v2", "v5") else "  (APROX: solo trades que lleno el paper y con salidas v2; "
                 "el resultado real de la version esta en journal_vivo.csv)"))


if __name__ == "__main__":
    main()
