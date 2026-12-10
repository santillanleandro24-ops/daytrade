"""Ideas de 21 recaps de Ross (18/08-21/09/2026) probadas sobre la v2 (10/12/2026, pedido de Lean). SOLO LECTURA.

Parte de los trades brutos de la v2 (brutos_v2_<per>.pkl) con las reglas del bot en paper: sin re-entradas,
1 posicion a la vez, corte tras 3 perdidas seguidas, $500/R. Variantes FIJADAS ANTES de mirar resultados:

  BASE        como el bot hoy
  CALIENTE    solo dias "calientes": corredores (max diario >= +100% vs cierre previo) en las 5 sesiones previas
              en el tercio superior de todos los dias 2024-26 (Ross: "6to pilar = sentimiento; en frio bajo tamano
              o me quedo afuera; se nota en las acciones que suben 100-150%")
  NO_FRIO     saca solo el tercio inferior (dias frios)
  FRESCA      saca acciones que ya hicieron >= +50% (max vs cierre previo) en alguna de las 3 sesiones previas
              (Ross pierde en dia 3 de continuacion / backside: TN 11/09, AEHL 03/09, WETO, FTFT)
  REDONDO     solo entradas que rompen un numero redondo: entrada entre 0 y +2% sobre un entero o medio dolar
              (sus entradas: ruptura de 3, 6, 7, 8, 7.50, 4.80->5 ...)
  SIETE       solo entradas 07:00-07:20 ET (SGLY 7:00, PFSA 7:01, DAIC 7:0x: la apertura de los brokers)
  CAL+FRESCA  CALIENTE y FRESCA
  NOFRIO+FRESCA
Los filtros se aplican antes de elegir: una senal filtrada deja libre el lugar para otra.
Uso: python -u pilares/ross_videos_bt.py
"""
import pickle
import sys
from bisect import bisect_left
from collections import defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data" / "pilares"
PERS = ("2024a", "2024b", "2025", "2026a", "2026b")
RIESGO = 500.0


def cargar_diario():
    d = pickle.loads((DATA / "daily_sp.pkl").read_bytes())
    return {s: sorted(v) for s, v in d.items() if v}


def indice_calor(diario):
    """{fecha: corredores +100% ese dia} y {(sym, fecha): max % vs cierre previo}."""
    corr = defaultdict(int)
    suba = {}
    for s, b in diario.items():
        for i in range(1, len(b)):
            pc = b[i - 1][4]
            if pc and pc > 0:
                g = b[i][2] / pc - 1
                suba[(s, b[i][0])] = g
                if g >= 1.0:
                    corr[b[i][0]] += 1
    return corr, suba


def main():
    diario = cargar_diario()
    corr, suba = indice_calor(diario)
    fechas = sorted({f for b in diario.values() for f, *_ in b})
    # corredores en las 5 sesiones previas (lo que se sabe a la manana)
    previo5 = {}
    for i, f in enumerate(fechas):
        if i >= 5:
            previo5[f] = sum(corr.get(x, 0) for x in fechas[i - 5:i])
    vals = sorted(v for f, v in previo5.items() if "2024-01-01" <= f <= "2026-12-31")
    t1, t2 = vals[len(vals) // 3], vals[2 * len(vals) // 3]
    print(f"Corredores +100% en 5 sesiones previas: tercios {t1} / {t2} (min {vals[0]}, max {vals[-1]}, dias {len(vals)})")

    def prev_runs(sym, f):
        b = diario.get(sym)
        if not b:
            return None
        ks = [x[0] for x in b]
        i = bisect_left(ks, f)
        prev = ks[max(0, i - 3):i]
        return max((suba.get((sym, x), 0) for x in prev), default=0)

    def redondo(px):
        base = int(px * 2) / 2  # medio dolar inmediatamente debajo
        return 0 <= (px - base) / base <= 0.02 if base > 0 else False

    def hora(x):
        return x["_t_in"].hour * 60 + x["_t_in"].minute

    filtros = {
        "BASE": lambda x: True,
        "CALIENTE": lambda x: previo5.get(x["Fecha"], 0) > t2,
        "NO_FRIO": lambda x: previo5.get(x["Fecha"], 0) > t1,
        "FRESCA": lambda x: (prev_runs(x["Ticker"], x["Fecha"]) or 0) < 0.5,
        "REDONDO": lambda x: redondo(x["Entrada"]),
        "SIETE": lambda x: 7 * 60 <= hora(x) < 7 * 60 + 20,
        "CAL+FRESCA": lambda x: previo5.get(x["Fecha"], 0) > t2 and (prev_runs(x["Ticker"], x["Fecha"]) or 0) < 0.5,
        "NOFRIO+FRESCA": lambda x: previo5.get(x["Fecha"], 0) > t1 and (prev_runs(x["Ticker"], x["Fecha"]) or 0) < 0.5,
    }

    def elegir(trades, filtro):
        out, perd, libre, vistos, dia = [], 0, None, set(), None
        for x in sorted(trades, key=lambda z: z["_t_in"]):
            if x["Fecha"] != dia:
                dia, perd, libre = x["Fecha"], 0, None
            if (x["Fecha"], x["Ticker"]) in vistos or not filtro(x):
                continue
            if libre is not None and x["_t_in"] < libre:
                continue
            if perd >= 3:
                continue
            out.append(x)
            vistos.add((x["Fecha"], x["Ticker"]))
            libre = x["_t_out"]
            perd = perd + 1 if x["R"] < 0 else 0
        return out

    datos = {p: pickle.loads((HERE / f"brutos_v2_{p}.pkl").read_bytes()) for p in PERS}
    base_sel = {p: elegir(datos[p], filtros["BASE"]) for p in PERS}
    base_win = {(x["Fecha"], x["Ticker"]) for p in PERS for x in base_sel[p] if x["R"] >= 1}
    print(f"{'Variante':15s} " + " ".join(f"{p:>17s}" for p in PERS) + "   TOTAL                 pos  gan>=1R perdidos")
    for nom, fl in filtros.items():
        cols, tot_n, tot_r, tot_d, pos = [], 0, 0.0, 0.0, 0
        sel_all = set()
        for p in PERS:
            s = base_sel[p] if nom == "BASE" else elegir(datos[p], fl)
            n = len(s)
            r = sum(x["R"] for x in s)
            dl = sum(x["R"] * RIESGO for x in s)
            cols.append(f"{n:4d} {r / n if n else 0:+.3f} {dl / 1000:+6.1f}k")
            tot_n += n
            tot_r += r
            tot_d += dl
            pos += dl > 0
            sel_all |= {(x["Fecha"], x["Ticker"]) for x in s}
        perdidos = len(base_win - sel_all)
        print(f"{nom:15s} " + " ".join(cols) + f"   {tot_n:5d} {tot_r / tot_n if tot_n else 0:+.3f} {tot_d / 1000:+7.1f}k  {pos}/5  {perdidos:4d}")


if __name__ == "__main__":
    main()
