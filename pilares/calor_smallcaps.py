"""Indice de "calor" de small caps (6to pilar de Ross, 10/12/2026). SOLO LECTURA.
Por dia: cuantas candidatas del cache m1 (mismo escaner todos los anos) tuvieron maximo >= 2x el cierre previo
(corredoras +100%). calor(d) = suma de las 5 sesiones PREVIAS (lo que se sabe antes de operar ese dia).
Guarda data/pilares/calor.pkl = {fecha: (corredoras_dia, calor5)}.
Uso: python -u pilares/calor_smallcaps.py
"""
import pickle
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent / "data" / "pilares"


def main():
    dly = pickle.loads((CACHE / "daily_sp.pkl").read_bytes())
    d23 = pickle.loads((CACHE / "daily_sp2023.pkl").read_bytes())
    for s, v in d23.items():
        dly[s] = sorted(set(dly.get(s, [])) | set(v))
    pcs = {s: {b[i][0]: b[i - 1][4] for i in range(1, len(sorted(v))) for b in [sorted(v)]} for s, v in dly.items()}
    dias = sorted([("m1_2023", f.stem) for f in (CACHE / "m1_2023").glob("*.pkl")] +
                  [("m1", f.stem) for f in (CACHE / "m1").glob("*.pkl")], key=lambda z: z[1])
    corr = {}
    for carp, d in dias:
        m = pickle.loads((CACHE / carp / f"{d}.pkl").read_bytes())
        n = 0
        for s, bars in m.items():
            pc = pcs.get(s, {}).get(d)
            if pc and bars and max(x[2] for x in bars) >= 2 * pc:
                n += 1
        corr[d] = n
    f = sorted(corr)
    out = {d: (corr[d], sum(corr[x] for x in f[max(0, i - 5):i])) for i, d in enumerate(f)}
    pickle.dump(out, (CACHE / "calor.pkl").open("wb"))
    for y in ("2023", "2024", "2025", "2026"):
        v = sorted(c for d, (_, c) in out.items() if d.startswith(y) and d >= "2023-01-10")
        if v:
            print(f"{y}: dias {len(v)} calor5 p33 {v[len(v)//3]} p50 {v[len(v)//2]} p67 {v[2*len(v)//3]} max {v[-1]}")
    v = sorted(c for d, (_, c) in out.items() if "2024" <= d[:4] <= "2026")
    print(f"2024-26 tercios: {v[len(v)//3]} / {v[2*len(v)//3]}")


if __name__ == "__main__":
    main()
