"""L1 de shorts/PLAN.md: reversion de liquidez (Nagel 2012) - compra de perdedores semanales en semanas NERVIOSO. SOLO LECTURA."""
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bt_acciones as BA  # noqa: E402
import comun as K  # noqa: E402

if __name__ == "__main__":
    u = BA.U()
    out = []
    R = K.reg()
    for n in (20, 10):
        tr = []
        for a in BA.viernes(u):
            if a < "2018-02-01":
                continue
            for _, s, i in BA.ranking(u, a, lambda v, i: v["c"][i] / v["c"][i - 5] - 1, n):
                v = u.S[s]
                j = min(i + 5, len(v["c"]) - 1)
                if j <= i:
                    continue
                r = v["c"][j] / v["c"][i] - 1 - 0.001
                d0, d1 = v["d"][i], v["d"][j]
                ex = r - (u.q[d1] / u.q[d0] - 1) if d0 in u.q and d1 in u.q else None
                tr.append((d0, s, r, j - i, ex))
        K.resumen(tr, f"L1 LONG {n} peores 5d, 1 semana", out)
        sem = defaultdict(list)
        for t in tr:
            if R.get(t[0]) == "NERVIOSO":
                sem[t[0]].append(t[2])
        w = sorted((np.mean(x), d) for d, x in sem.items())
        out.append(f"   semanas NERVIOSO: {len(w)}, peores: " + ", ".join(f"{d} {m * 100:+.1f}%" for m, d in w[:5])
                   + " | mejores: " + ", ".join(f"{d} {m * 100:+.1f}%" for m, d in w[-5:]))
        x = np.array([m for m, _ in w])
        med = np.median(x) * 100 if len(x) else 0
        out.append(f"   mediana semanal {med:+.2f}%, semanas positivas {np.mean(x > 0) * 100:.0f}%, "
                   f"sin las 5 mejores semanas: {np.mean(sorted(x)[:-5]) * 100:+.2f}%")
        print(out[-2], "\n", out[-1], flush=True)
    (K.D / "reportes" / "shorts_l1.txt").write_text("\n".join(out), encoding="utf-8")
