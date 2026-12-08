"""Calcula el puntaje short (puntaje.py) de las filas de journal_paper.csv que no lo tienen. Solo lee datos de mercado.

Uso: python puntuar_journal.py            (agrega Puntaje / Detalle puntaje / Catalizador al final de cada fila)
     python puntuar_journal.py --dry-run  (solo muestra)
El catalizador queda en 0 "No verificado"; si se verifica uno, editar la fila y sumar los puntos a mano.
"""
import csv
import sys
from datetime import datetime, timedelta

import live as L
import puntaje as P

NEW = ["Puntaje", "Detalle puntaje", "Catalizador"]


def main():
    L.JC.load_env()
    with L.JOURNAL.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    cols = list(rows[0].keys())
    cols += [c for c in NEW if c not in cols]
    cache = {}
    for r in rows:
        if r.get("Puntaje"):
            continue
        day, sym = r["Fecha"], r["Ticker"]
        t_et = (datetime.strptime(r["Hora senal CT"], "%H:%M") + timedelta(hours=1)).strftime("%H:%M")
        fin = (datetime.strptime(t_et, "%H:%M") + timedelta(minutes=5)).strftime("%H:%M")
        if (day, fin) not in cache:
            cache[(day, fin)] = L.bars5(day, fin)
        if day not in cache:
            cache[day] = L.prev_closes(day)
        bs, pc = cache[(day, fin)], cache[day]
        b = bs.get(sym, [])
        i = next((j for j, x in enumerate(b) if x["t"] == t_et), None)
        if i is None:
            print(f"{day} {sym}: no encontre la vela {t_et} ET")
            continue
        p, det = P.score(b, bs["QQQ"], i, pc[sym], float(r["Gatillo venta"]), float(r["Target"]))
        r.update({"Puntaje": p, "Detalle puntaje": det, "Catalizador": r.get("Catalizador") or "No verificado (0)"})
        print(f"{day} {sym:<5} retest {r['Hora senal CT']} CT | {p:>3} ({P.banda(p)}) | R {r['R'] or '-':>6} | $ {r['$'] or '-':>8}\n      {det}")
    if "--dry-run" in sys.argv:
        return
    with L.JOURNAL.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"journal actualizado: {L.JOURNAL}")


if __name__ == "__main__":
    main()
