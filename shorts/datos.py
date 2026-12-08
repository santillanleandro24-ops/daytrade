"""Datos para la busqueda de SHORTS en mercado nervioso (pedido de Lean 02/12/2026). SOLO LECTURA, cachea en data/shorts.
1) acciones(): diarias split-ajustadas del universo (datos_sip, incluye deslistadas) 2018-01 -> 2026-11, une con
   data/qull/diarias_full.pkl (2023-06 en adelante). Formato {sym: [(fecha, o, h, l, c, v), ...]}.
2) etfs(): diarias ajustadas (dividendos incluidos) 2016 -> 2026-11 de indices, sectores y bonos.
3) intradia(sym): velas 5m RTH (9:30-16:00 ET) 2018-01 -> 2026-11 de QQQ, SPY, IWM -> {fecha: DataFrame-like listas}.
Uso: python -u shorts/datos.py   (baja todo; ~10-15 min)
"""
import pickle
import sys
from pathlib import Path

D = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(D / "aziz"))
sys.path.insert(0, str(D / "qull"))
import datos_sip as DS  # noqa: E402

C = D / "data" / "shorts"
C.mkdir(parents=True, exist_ok=True)
ETFS = ["SPY", "QQQ", "IWM", "DIA", "XLK", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLB", "XLU", "SMH", "XBI",
        "KRE", "XHB", "XRT", "IEF", "TLT", "BIL", "GLD"]
FIN = "2026-12-01"


def _multi(syms, start, end, tf="1Day", adj="split"):
    out = {}
    for i in range(0, len(syms), 200):
        b, tok = syms[i:i + 200], None
        while True:
            p = {"symbols": ",".join(b), "timeframe": tf, "start": start, "end": end, "feed": "sip",
                 "adjustment": adj, "limit": 10000}
            if tok:
                p["page_token"] = tok
            j = DS.get(f"{DS.A.DATA_URL}/v2/stocks/bars", p)
            for s, xs in (j.get("bars") or {}).items():
                out.setdefault(s, []).extend((x["t"][:10], x["o"], x["h"], x["l"], x["c"], x["v"]) for x in xs)
            tok = j.get("next_page_token")
            if not tok:
                break
        if i % 1000 == 0:
            print(f"  {start}..{end} lote {i}/{len(syms)} simbolos con datos {len(out)}", flush=True)
    return out


def acciones():
    f = C / "acciones_2018.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    import datos as Q
    nuevo = Q.full()
    u = DS.universo()
    viejo = {}
    for a, b in (("2018-01-01", "2020-12-31"), ("2021-01-01", "2023-05-31")):
        for s, xs in _multi(u, a, b).items():
            viejo.setdefault(s, []).extend(xs)
    out = {}
    for s in set(nuevo) | set(viejo):
        xs = {x[0]: x for x in viejo.get(s, []) + nuevo.get(s, [])}
        out[s] = [xs[k] for k in sorted(xs)]
    f.write_bytes(pickle.dumps(out))
    print("acciones", len(out), flush=True)
    return out


def etfs():
    f = C / "etfs.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    out = {s: sorted(xs) for s, xs in _multi(ETFS, "2015-01-01", FIN, adj="all").items()}
    f.write_bytes(pickle.dumps(out))
    print("etfs", {s: len(v) for s, v in out.items()}, flush=True)
    return out


def intradia(sym):
    """{fecha ET: [(minuto desde medianoche ET, o, h, l, c, v), ...]} 5m RTH, ajustado por splits."""
    f = C / f"{sym}_5m.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    from datetime import datetime
    out, tok = {}, None
    while True:
        p = {"timeframe": "5Min", "start": "2018-01-01", "end": FIN, "feed": "sip", "adjustment": "all",
             "limit": 10000}
        if tok:
            p["page_token"] = tok
        j = DS.get(f"{DS.A.DATA_URL}/v2/stocks/{sym}/bars", p)
        for x in j.get("bars") or []:
            t = datetime.fromisoformat(x["t"].replace("Z", "+00:00")).astimezone(DS.ET)
            m = t.hour * 60 + t.minute
            if 570 <= m < 960:
                out.setdefault(t.strftime("%Y-%m-%d"), []).append((m, x["o"], x["h"], x["l"], x["c"], x["v"]))
        tok = j.get("next_page_token")
        if not tok:
            break
    f.write_bytes(pickle.dumps(out))
    print(sym, "5m dias", len(out), flush=True)
    return out


if __name__ == "__main__":
    etfs()
    for s in ("QQQ", "SPY", "IWM"):
        intradia(s)
    acciones()
