"""Compara la sombra en vivo (journal_vivo.csv, datos IEX) con el backtest SIP del mismo dia (misma variante:
stop fijo 10% + bailout 2 min). Correr despues de las 15:20 CT (el SIP tiene 15 min de demora).
  python -u pilares/comparar_vivo.py            # todos los dias de journal_vivo.csv
Corre ross_v2.py para los dias que falten (-> jv2_sip_vivo.csv) e imprime, por dia y en total:
trades, R, $ y senales en comun (mismo ticker, entrada a <= 2 min).
"""
import csv
import subprocess
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
JV, SIP = HERE / "journal_vivo.csv", HERE / "jv2_sip_vivo.csv"


def load(p):
    return list(csv.DictReader(p.open(encoding="utf-8"))) if p.exists() else []


def main():
    vivo = load(JV)
    fechas = sorted({r["Fecha"] for r in vivo})
    hechas = {r["Fecha"] for r in load(SIP)}
    for d in fechas:
        if d not in hechas:
            print("corriendo SIP", d, flush=True)
            subprocess.run([sys.executable, "-u", str(HERE / "ross_v2.py"), "--desde", d, "--hasta", d,
                            "--stop", "fijo10", "--bail", "120", "--out", SIP.name], check=True,
                           stdout=subprocess.DEVNULL)
    sip = load(SIP)
    tot = defaultdict(lambda: [0, 0.0, 0.0])
    for d in fechas:
        print(f"\n=== {d}")
        s_rows = [r for r in sip if r["Fecha"] == d]
        for modo in sorted({r["Modo"] for r in vivo if r["Fecha"] == d}):
            v_rows = [r for r in vivo if r["Fecha"] == d and r["Modo"] == modo]
            comunes = 0
            for v in v_rows:
                tv = datetime.strptime(v["Hora ET"], "%H:%M:%S")
                if any(s["Ticker"] == v["Ticker"] and
                       abs((datetime.strptime(s["Hora ET"], "%H:%M:%S") - tv).total_seconds()) <= 120
                       for s in s_rows):
                    comunes += 1
            for nombre, rows in ((modo, v_rows), ("SIP backtest", s_rows)):
                r = sum(float(x["R"]) for x in rows)
                usd = sum(float(x["$"]) for x in rows)
                print(f"  {nombre:<14} {len(rows)} trades  {r:+.2f}R  ${usd:+,.0f}  | " +
                      ", ".join(f"{x['Ticker']} {x['Hora CT'][:5]} {float(x['R']):+.2f}R" for x in rows))
                tot[nombre][0] += len(rows)
                tot[nombre][1] += r
                tot[nombre][2] += usd
            dem = [int(x["Demora s"]) for x in v_rows if x.get("Demora s")]
            print(f"  en comun: {comunes} de {len(v_rows)}" +
                  (f" | demora de deteccion promedio {sum(dem) / len(dem):.0f}s" if dem else ""))
    print("\nTOTAL")
    for k, (n, r, usd) in tot.items():
        print(f"  {k:<14} {n} trades  {r:+.2f}R  ${usd:+,.0f}" + (f"  ({r / n:+.2f}R/trade)" if n else ""))


if __name__ == "__main__":
    main()
