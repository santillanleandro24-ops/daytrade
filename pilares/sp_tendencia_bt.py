"""Segunda pierna vs tendencia de QQQ (08/12/2026, pregunta de Lean). SOLO LECTURA, no envia ordenes.
Usa los trades de la variante TODO (la del bot: bail 10, stop 70%, retroceso <= 70%, riesgo <= 15%, slip 0.01/0.02)
con reglas del bot, guardados por segunda_pierna_rob.py A en data/pilares/segunda_pierna_todo.pkl, y los separa
segun el cierre de QQQ del dia ANTERIOR vs su promedio de 200 dias.
Uso: python -u pilares/sp_tendencia_bt.py
"""
import pickle
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import v5_tendencia_bt as VT  # noqa: E402
from alpaca_common import load_env  # noqa: E402

PKL = HERE.parent / "data" / "pilares" / "segunda_pierna_todo.pkl"
PERS = ["2024a", "2024b", "2025", "2026a", "2026b"]


def cel(xs):
    if not xs:
        return f"{'-':>40}"
    g = sum(1 for x in xs if x["R"] > 0)
    return (f"{len(xs):4} tr {sum(x['R'] for x in xs) / len(xs):+.3f}R {sum(x['R'] for x in xs):+7.2f}R "
            f"${sum(x['$'] for x in xs):>+8,.0f} {100 * g / len(xs):3.0f}%g")


def main():
    load_env()
    tend = VT.qqq_tendencia()
    data = pickle.loads(PKL.read_bytes())
    for f in ("CAL", "TODAS"):
        print(f"\nTODO {f} ({'la lista caliente, la del bot' if f == 'CAL' else 'sin filtro de lista'})")
        print(f"{'Periodo':8} | {'QQQ ARRIBA del prom 200d':^44} | {'QQQ DEBAJO del prom 200d':^44}")
        tot = {"arriba": [], "debajo": []}
        for p in PERS:
            lados = {"arriba": [], "debajo": []}
            for x in data[f].get(p, []):
                if x["d"] not in tend:
                    print("sin dato QQQ", x["d"])
                    continue
                lados["arriba" if tend[x["d"]] else "debajo"].append(x)
            for k in lados:
                tot[k] += lados[k]
            print(f"{p:8} | {cel(lados['arriba']):>44} | {cel(lados['debajo']):>44}")
        print(f"{'TODO':8} | {cel(tot['arriba']):>44} | {cel(tot['debajo']):>44}")
        big = sorted((x for x in tot["debajo"] if x["R"] >= 1), key=lambda x: -x["R"])
        print(f"  Ganadores >= +1R con QQQ debajo: " +
              (", ".join(f"{x['d']} {x['sym']} {x['R']:+.2f}R ${x['$']:+,.0f}" for x in big) or "ninguno"))


if __name__ == "__main__":
    main()
