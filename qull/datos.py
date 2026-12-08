"""Diarias del universo (datos_sip) desde 2023-06 para el backtest de Qullamaggie. SOLO LECTURA.
Une data/aziz/diarias.pkl (2024-11 -> 2026-11) con 2023-06 -> 2024-10 en data/qull/diarias_full.pkl."""
import pickle
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "aziz"))
import datos_sip as DS  # noqa: E402

C = DS.D / "data" / "qull"
C.mkdir(parents=True, exist_ok=True)


def full():
    f = C / "diarias_full.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    u = DS.universo()
    nuevo = DS.diarias(u)
    viejo = {}
    for i in range(0, len(u), 200):
        b, tok = u[i:i + 200], None
        while True:
            p = {"symbols": ",".join(b), "timeframe": "1Day", "start": "2023-06-01", "end": "2024-10-31",
                 "feed": "sip", "adjustment": "split", "limit": 10000}
            if tok:
                p["page_token"] = tok
            j = DS.get(f"{DS.A.DATA_URL}/v2/stocks/bars", p)
            for s, xs in (j.get("bars") or {}).items():
                viejo.setdefault(s, []).extend((x["t"][:10], x["o"], x["h"], x["l"], x["c"], x["v"]) for x in xs)
            tok = j.get("next_page_token")
            if not tok:
                break
        if i % 2000 == 0:
            print("pre", i, len(viejo), flush=True)
    out = {}
    for s in set(nuevo) | set(viejo):
        xs = {x[0]: x for x in viejo.get(s, []) + nuevo.get(s, [])}
        out[s] = [xs[k] for k in sorted(xs)]
    f.write_bytes(pickle.dumps(out))
    print("full", len(out), flush=True)
    return out


if __name__ == "__main__":
    full()
