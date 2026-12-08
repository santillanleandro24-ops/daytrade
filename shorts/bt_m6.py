"""M6 de shorts/PLAN.md: M1 consenso + SMA50 < SMA200 del propio ETF. SOLO LECTURA."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bt_etfs as BE  # noqa: E402
import bt_mezclas as BM  # noqa: E402
import comun as K  # noqa: E402
import datos as DT  # noqa: E402


def M6(o, h, l, c):
    sig, sale, tope = BM.M1(o, h, l, c)
    return sig & (K.sma(c, 50) < K.sma(c, 200)), sale, tope


if __name__ == "__main__":
    E = DT.etfs()
    out = []
    BE.s_etf(E, "M6 consenso + SMA50<SMA200, indices", M6, out)
    BE.s_etf(E, "M6 consenso + SMA50<SMA200, 14 ETFs", M6, out, syms=BM.OTROS)
    (K.D / "reportes" / "shorts_m6.txt").write_text("\n".join(out), encoding="utf-8")
