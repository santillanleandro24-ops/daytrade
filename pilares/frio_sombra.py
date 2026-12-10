"""SOMBRA del filtro "mercado frio" sobre la segunda pierna en paper (sp-). SOLO LECTURA: no manda ordenes, no toca
ejecutor_sp.py / segunda_pierna_bot.py ni ningun otro bot. Pedido de Lean 10/12/2026: "dale, pone el filtro de frio
en sombra".

Regla en sombra (la del backtest calor_bt.py, 6to pilar de Ross):
  corredoras(d) = acciones con cierre previo <= $18.5, maximo >= max($2, +10%), volumen >= 1.5x promedio 50d (el mismo
                  prefiltro del cache m1) y maximo del dia >= 2x el cierre previo; los dias de split no cuentan.
  calor5(d)     = suma de corredoras de las 5 sesiones PREVIAS (solo se sabe lo de antes de operar ese dia).
  FRIO(d)       = calor5(d) < 0.8 x mediana de calor5 de las 60 sesiones previas.
  Si hoy es FRIO, el bot con el filtro NO operaria (la sombra cuenta esos trades aparte).
Backtest 2023-2026: sin filtro 589 tr +0.105R +$30.8k; sin dias frios 443 tr +0.158R +$35.0k (corta 17 ganadores
  >= +1R, $15.9k). Por la regla de no filtrar ganadores queda en SOMBRA hasta que Lean decida.

Datos: hasta el 02/12/2026 los conteos del backtest (data/pilares/calor.pkl); los dias nuevos (hasta AYER) con el
mismo metodo: prefiltro diario de shadow.candidatos + velas 1m SIP 04:00-12:00 ET (data/pilares/calor_vivo.pkl).
Escribe pilares/frio_sombra.csv (una fila por dia desde el 10/12/2026 con el calor y los trades sp- del dia) e
imprime el acumulado del paper sp- con y sin filtro.
Uso: python -u pilares/frio_sombra.py            (cualquier hora; el dato de hoy usa solo dias previos)
     python -u pilares/frio_sombra.py --validar  (compara con data/pilares/calor.pkl del backtest)
"""
import argparse
import csv
import pickle
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import shadow as SH  # noqa: E402  (solo helpers de datos: universe, splits, bars)
from alpaca_common import headers, load_env  # noqa: E402

ET = ZoneInfo("America/New_York")
CACHE = HERE.parent / "data" / "pilares"
OUT = HERE / "frio_sombra.csv"
JOURNAL_SP = HERE / "journal_reddit_sp.csv"
DESDE_SOMBRA = "2026-12-10"
COLS = ["Fecha", "Corredoras previas 5d", "Mediana 60", "Umbral", "Frio", "Trades sp", "R sp", "$ sp",
        "R sp con filtro", "$ sp con filtro"]


def contar_dias(dias):
    """Corredoras de cada dia con el MISMO universo del cache m1 del backtest 2024-26 (ross_v2 + px_min_bt 09/12):
    prefiltro diario de shadow.candidatos con precio minimo $1, acciones en circulacion SEC < 40M (o sin dato), y
    maximo de las velas 1m SIP 04:00-12:00 ET >= 2x el cierre previo. NO escribe en el cache m1."""
    if not dias:
        return {}
    base = load_env()
    syms = SH.universe(base)
    spl = SH.splits((date.fromisoformat(dias[0]) - timedelta(days=5)).isoformat(), dias[-1])
    px0, SH.PX_MIN = SH.PX_MIN, 1.0
    try:
        cand = SH.candidatos(syms, dias[0], dias[-1], spl)
    finally:
        SH.PX_MIN = px0
    sec = SH.sec_shares(sorted({s for c in cand.values() for s in c}))
    out = {}
    for d in dias:
        c = {s: v for s, v in cand.get(d, {}).items() if (SH.shares_at(sec.get(s, []), d) or 0) < SH.MAX_SHARES}
        st = datetime.fromisoformat(f"{d}T04:00").replace(tzinfo=ET).isoformat()
        en = datetime.fromisoformat(f"{d}T12:00").replace(tzinfo=ET).isoformat()
        hi = defaultdict(float)
        cs = sorted(c)
        for i in range(0, len(cs), 100):
            for s, b in SH.bars(cs[i:i + 100], "1Min", st, en).items():
                hi[s] = max([hi[s]] + [x["h"] for x in b])
        out[d] = sum(1 for s, (pc, _) in c.items() if hi.get(s, 0) >= 2 * pc)
        SH.log(f"{d}: {len(c)} candidatas, {out[d]} corredoras")
    return out


def corredoras(dias_cal):
    """{fecha: n corredoras} hasta ayer: dias del backtest desde calor.pkl, dias nuevos calculados y guardados en
    data/pilares/calor_vivo.pkl."""
    bt = {d: v[0] for d, v in pickle.loads((CACHE / "calor.pkl").read_bytes()).items()}
    fv = CACHE / "calor_vivo.pkl"
    viv = pickle.loads(fv.read_bytes()) if fv.exists() else {}
    falta = [d for d in dias_cal if d > max(bt) and d not in viv]
    if falta:
        viv.update(contar_dias(falta))
        fv.write_bytes(pickle.dumps(viv))
    return {**bt, **{d: n for d, n in viv.items() if d > max(bt)}}


def calor(corr, dias):
    """{fecha: (calor5, mediana60, frio)} para cada dia de `dias` que tenga historia suficiente."""
    f = sorted(corr)
    todos = sorted(set(f) | set(dias))
    c5 = {}
    for d in todos:
        prev = [x for x in f if x < d][-5:]
        if len(prev) == 5:
            c5[d] = sum(corr[x] for x in prev)
    fc = sorted(c5)
    out = {}
    for d in dias:
        hist = [x for x in fc if x < d][-60:]
        if d in c5 and len(hist) == 60:
            med = statistics.median(c5[x] for x in hist)
            out[d] = (c5[d], med, c5[d] < 0.8 * med)
    return out


def trades_sp():
    out = defaultdict(list)
    if JOURNAL_SP.exists():
        for r in csv.DictReader(JOURNAL_SP.open(encoding="utf-8")):
            if r.get("Accion") == "Opero" and r.get("R") not in (None, ""):
                try:
                    out[r["Fecha"]].append((float(r["R"]), float(r["$"] or 0)))
                except ValueError:
                    pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--validar", action="store_true")
    a = ap.parse_args()
    base = load_env()
    SH.H = headers()
    SH.END_OK = (datetime.now(ZoneInfo("UTC")) - timedelta(minutes=16)).strftime("%Y-%m-%dT%H:%M:%SZ")
    hoy = datetime.now(ET).date().isoformat()
    cal = [x["date"] for x in SH.get(base + "/v2/calendar", {"start": "2025-06-01",
                                                             "end": (date.today() + timedelta(days=10)).isoformat()})]
    pasados = [d for d in cal if d < hoy]
    if a.validar:
        # recalcula con el camino en vivo los ultimos 10 dias del backtest y compara (no guarda nada)
        bt = pickle.loads((CACHE / "calor.pkl").read_bytes())
        ult = sorted(bt)[-10:]
        mio = contar_dias(ult)
        igual = sum(1 for d in ult if mio[d] == bt[d][0])
        for d in ult:
            SH.log(f"{d}: vivo {mio[d]} | backtest {bt[d][0]}")
        SH.log(f"VALIDACION: {igual}/{len(ult)} dias con el mismo conteo")
        return
    corr = corredoras(pasados)
    dias = [d for d in cal if DESDE_SOMBRA <= d <= hoy]
    corr_hoy = dict(corr)
    if hoy in cal:
        corr_hoy[hoy] = 0   # marcador: el calor de hoy usa solo las 5 sesiones previas
    cc = calor(corr_hoy, dias)
    tr = trades_sp()
    rows = []
    for d in dias:
        if d not in cc:
            continue
        c5, med, frio = cc[d]
        t = tr.get(d, [])
        R, D = sum(x[0] for x in t), sum(x[1] for x in t)
        rows.append({"Fecha": d, "Corredoras previas 5d": c5, "Mediana 60": f"{med:g}", "Umbral": f"{0.8 * med:.1f}",
                     "Frio": "Si" if frio else "No", "Trades sp": len(t), "R sp": f"{R:+.2f}", "$ sp": f"{D:+.0f}",
                     "R sp con filtro": f"{0 if frio else R:+.2f}", "$ sp con filtro": f"{0 if frio else D:+.0f}"})
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(f"{r['Fecha']}: calor5 {r['Corredoras previas 5d']} (umbral {r['Umbral']}) -> "
              f"{'FRIO: con el filtro no se opera' if r['Frio'] == 'Si' else 'normal: se opera'} | "
              f"sp {r['Trades sp']} tr {r['R sp']}R ${r['$ sp']}")
    n = sum(int(r["Trades sp"]) for r in rows)
    nf = sum(int(r["Trades sp"]) for r in rows if r["Frio"] == "No")
    R = sum(float(r["R sp"]) for r in rows)
    D = sum(float(r["$ sp"]) for r in rows)
    Rf = sum(float(r["R sp con filtro"]) for r in rows)
    Df = sum(float(r["$ sp con filtro"]) for r in rows)
    print(f"ACUMULADO desde {DESDE_SOMBRA}: paper sp {n} tr {R:+.2f}R ${D:+,.0f} | con filtro frio {nf} tr "
          f"{Rf:+.2f}R ${Df:+,.0f} | dias frios {sum(r['Frio'] == 'Si' for r in rows)}/{len(rows)}")


if __name__ == "__main__":
    main()
