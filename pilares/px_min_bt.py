"""Backtest v2 con precio minimo distinto (09/12/2026, pedido de Lean tras MOBX $1.41-1.91). SOLO LECTURA del bot:
no edita shadow.py ni ross_v2.py; cambia V1.PX_MIN en memoria y corre ross_v2.main() con las reglas del paper.
Uso: python -u pilares/px_min_bt.py --px 1.0 --desde 2025-01-02 --hasta 2025-12-31 --per 2025
Salida: jv2_<per>_px1.csv y brutos_px1_<per>.pkl (comparar con brutos_v2_<per>.pkl usando px_min_eval.py).
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shadow as V1  # noqa: E402
import ross_v2 as R2  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--px", type=float, default=1.0)
ap.add_argument("--desde", required=True)
ap.add_argument("--hasta", required=True)
ap.add_argument("--per", required=True)
a = ap.parse_args()
V1.PX_MIN = a.px
tag = f"px{a.px:g}".replace(".", "_")
sys.argv = ["ross_v2.py", "--desde", a.desde, "--hasta", a.hasta, "--stop", "fijo10", "--bail", "120",
            "--out", f"jv2_{a.per}_{tag}.csv", "--brutos", f"brutos_{tag}_{a.per}.pkl"]
V1.log(f"PX_MIN = {V1.PX_MIN} ({tag}) periodo {a.per}")
R2.main()
