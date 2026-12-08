"""SOMBRA RSI2 (reversion a la media en indices, Larry Connors) - pedido de Lean 02/12/2026. SOLO LECTURA: no envia
ordenes. Correr despues del cierre (rutina de cierre): python -u reversion/sombra_rsi2.py
Mismas reglas que reversion/bt_rsi2.py (fijadas antes de mirar resultados):
 LONG : cierre > SMA200 y RSI(2) < 10 -> compra al cierre; vende al primer cierre > SMA5.
 SHORT: cierre < SMA200 y RSI(2) > 90 y regimen HMM del dia = NERVIOSO -> corto al cierre; cubre al primer cierre < SMA5.
ETFs: SPY, QQQ, IWM, DIA. $10k por trade. Sin stop (como Connors): se anota el peor momento (MAE) para ver el riesgo.
AGREGADO 03/12 (pedido de Lean): estrategia "M1 consenso" de shorts/PLAN.md (paso la prueba de transferencia):
 SHORT si cierre < SMA200 y 2 de 3 entre {RSI2 > 90, IBS > 0.85 con dia verde, 3 subas seguidas} y regimen NERVIOSO;
 cubre al primer cierre < SMA5 o IBS < 0.2, tope 10 dias. En los 4 indices + 14 ETFs de sectores/industrias.
Guarda reversion/journal_rsi2.csv y reversion/estado_rsi2.json. En la vida real la orden iria unos minutos antes del
cierre (MOC); la sombra usa el precio de cierre.
"""
import csv
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "shortgap"))
import alpaca_common as A  # noqa: E402

CT = ZoneInfo("America/Chicago")
ETFS = ("SPY", "QQQ", "IWM", "DIA")
OTROS = ("XLK", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLB", "XLU", "SMH", "XBI", "KRE", "XHB", "XRT")
NOC = 10000.0
J, EST = HERE / "journal_rsi2.csv", HERE / "estado_rsi2.json"
CAMPOS = ["Estrategia", "Fecha senal", "ETF", "Lado", "Regimen", "RSI2", "SMA200", "Entrada", "Estado", "Fecha salida", "Salida",
          "Dias", "MAE %", "%", "$"]


def log(*a):
    print(datetime.now(CT).strftime("%H:%M:%S"), *a, flush=True)


def diarias(sym, H):
    end = (datetime.now(CT) - timedelta(minutes=16)).isoformat()
    p = {"timeframe": "1Day", "start": "2025-01-01", "end": end, "feed": "sip", "adjustment": "all", "limit": 10000}
    xs = requests.get(f"{A.DATA_URL}/v2/stocks/{sym}/bars", params=p, headers=H, timeout=30).json().get("bars") or []
    return ([x["t"][:10] for x in xs], np.array([x["c"] for x in xs]), np.array([x["h"] for x in xs]),
            np.array([x["l"] for x in xs]))


def rsi2(c):
    d = np.diff(c, prepend=c[0])
    up, dn = np.maximum(d, 0), np.maximum(-d, 0)
    au, ad = np.zeros(len(c)), np.zeros(len(c))
    for i in range(1, len(c)):
        au[i] = (au[i - 1] + up[i]) / 2
        ad[i] = (ad[i - 1] + dn[i]) / 2
    return 100 - 100 / (1 + au / np.maximum(ad, 1e-12))


def sma(c, n):
    return np.array([c[max(0, i - n + 1):i + 1].mean() if i >= n - 1 else np.nan for i in range(len(c))])


def main():
    A.load_env()
    H = A.headers()
    import backtest as SG  # regimen HMM con info hasta el cierre previo (como bt_rsi2)
    reg = SG.regimes()
    filas = list(csv.DictReader(J.open(encoding="utf-8"))) if J.exists() else []
    for f in filas:
        f["Estrategia"] = f.get("Estrategia") or "RSI2"
    est = json.loads(EST.read_text()) if EST.exists() else {"ultimo": "2026-12-01", "abiertas": {}}
    ultimo = est["ultimo"]
    for sym in ETFS:
        d, c, h, l = diarias(sym, H)
        r, s5, s200 = rsi2(c), sma(c, 5), sma(c, 200)
        for i in range(len(d)):
            D = d[i]
            if D <= ultimo:
                continue
            pos = est["abiertas"].get(sym)
            if pos:
                fila = next(f for f in filas if f["ETF"] == sym and f["Fecha senal"] == pos["fecha"]
                            and f.get("Estrategia", "RSI2") == "RSI2")
                lado, e = pos["lado"], pos["entrada"]
                pos["dias"] += 1
                pos["mae"] = min(pos["mae"], ((l[i] if lado == 1 else h[i]) / e - 1) * lado)
                ret = (c[i] / e - 1) * lado
                sale = (lado == 1 and c[i] > s5[i]) or (lado == -1 and c[i] < s5[i])
                fila.update({"Dias": pos["dias"], "MAE %": f"{pos['mae'] * 100:+.2f}", "%": f"{ret * 100:+.2f}",
                             "$": f"{ret * NOC:+.0f}"})
                if sale:
                    fila.update({"Estado": "cerrado", "Fecha salida": D, "Salida": f"{c[i]:.2f}"})
                    del est["abiertas"][sym]
                    log(f"{D} SALE {sym} {'long' if lado == 1 else 'short'} a {c[i]:.2f}: {ret * 100:+.2f}% "
                        f"${ret * NOC:+.0f} en {pos['dias']} dias (peor momento {pos['mae'] * 100:+.2f}%)")
                else:
                    fila["Estado"] = f"abierto (dia {pos['dias']})"
                continue
            lado = 0
            if c[i] > s200[i] and r[i] < 10:
                lado = 1
            elif c[i] < s200[i] and r[i] > 90 and reg.get(D) == "NERVIOSO":
                lado = -1
            if lado:
                est["abiertas"][sym] = {"lado": lado, "fecha": D, "entrada": float(c[i]), "dias": 0, "mae": 0.0}
                filas.append({"Estrategia": "RSI2", "Fecha senal": D, "ETF": sym, "Lado": "LONG" if lado == 1 else "SHORT",
                              "Regimen": reg.get(D, ""), "RSI2": f"{r[i]:.1f}", "SMA200": f"{s200[i]:.2f}",
                              "Entrada": f"{c[i]:.2f}", "Estado": "abierto (dia 0)", "Fecha salida": "", "Salida": "",
                              "Dias": 0, "MAE %": "+0.00", "%": "+0.00", "$": "+0"})
                log(f"{D} SENAL {sym} {'LONG' if lado == 1 else 'SHORT'} al cierre {c[i]:.2f} (RSI2 {r[i]:.1f}, "
                    f"SMA200 {s200[i]:.2f}, regimen {reg.get(D, '?')}) -> ${NOC:,.0f}")
        k = len(d) - 1
        lado_hoy = "sobre" if c[k] > s200[k] else "bajo"
        log(f"{sym}: cierre {d[k]} {c[k]:.2f} | RSI2 {r[k]:.1f} | {lado_hoy} SMA200 ({s200[k]:.2f}) | SMA5 {s5[k]:.2f}"
            + (f" | ABIERTO {est['abiertas'][sym]['lado']:+d} desde {est['abiertas'][sym]['fecha']}" if sym in est["abiertas"] else ""))
        est["ultimo_" + sym] = d[k]
    consenso(H, reg, filas, est, ultimo)
    est["ultimo"] = max(v for k_, v in est.items() if k_.startswith("ultimo_"))
    with J.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CAMPOS)
        w.writeheader()
        w.writerows(filas)
    EST.write_text(json.dumps(est, indent=1))
    cer = [f for f in filas if f["Estado"] == "cerrado"]
    log(f"journal: {len(filas)} trades ({len(cer)} cerrados, ${sum(float(f['$']) for f in cer):+,.0f}); "
        f"abiertos: {', '.join(est['abiertas']) or 'ninguno'}; regimen para hoy {reg.get(max(reg), '?')}")


def consenso(H, reg, filas, est, ultimo):
    """M1 consenso (short, solo NERVIOSO). Posiciones en est['abiertas'] con clave 'M1:SYM'."""
    for sym in ETFS + OTROS:
        d, c, h, l = diarias(sym, H)
        r, s5, s200 = rsi2(c), sma(c, 5), sma(c, 200)
        ibs = (c - l) / np.maximum(h - l, 1e-9)
        k_ = "M1:" + sym
        for i in range(3, len(d)):
            D = d[i]
            if D <= ultimo:
                continue
            pos = est["abiertas"].get(k_)
            if pos:
                fila = next(f for f in filas if f["ETF"] == sym and f["Fecha senal"] == pos["fecha"]
                            and f["Estrategia"] == "M1 consenso")
                e = pos["entrada"]
                pos["dias"] += 1
                pos["mae"] = min(pos["mae"], -(h[i] / e - 1))
                ret = -(c[i] / e - 1)
                fila.update({"Dias": pos["dias"], "MAE %": f"{pos['mae'] * 100:+.2f}", "%": f"{ret * 100:+.2f}",
                             "$": f"{ret * NOC:+.0f}"})
                if c[i] < s5[i] or ibs[i] < 0.2 or pos["dias"] >= 10:
                    fila.update({"Estado": "cerrado", "Fecha salida": D, "Salida": f"{c[i]:.2f}"})
                    del est["abiertas"][k_]
                    log(f"{D} CUBRE M1 {sym} a {c[i]:.2f}: {ret * 100:+.2f}% ${ret * NOC:+.0f} en {pos['dias']} dias")
                else:
                    fila["Estado"] = f"abierto (dia {pos['dias']})"
                continue
            votos = int(r[i] > 90) + int(ibs[i] > 0.85 and c[i] > c[i - 1]) +                 int(c[i] > c[i - 1] > c[i - 2] > c[i - 3])
            if c[i] < s200[i] and votos >= 2 and reg.get(D) == "NERVIOSO":
                est["abiertas"][k_] = {"lado": -1, "fecha": D, "entrada": float(c[i]), "dias": 0, "mae": 0.0}
                filas.append({"Estrategia": "M1 consenso", "Fecha senal": D, "ETF": sym, "Lado": "SHORT",
                              "Regimen": reg.get(D, ""), "RSI2": f"{r[i]:.1f}", "SMA200": f"{s200[i]:.2f}",
                              "Entrada": f"{c[i]:.2f}", "Estado": "abierto (dia 0)", "Fecha salida": "", "Salida": "",
                              "Dias": 0, "MAE %": "+0.00", "%": "+0.00", "$": "+0"})
                log(f"{D} SENAL M1 consenso SHORT {sym} al cierre {c[i]:.2f} ({votos}/3 votos, RSI2 {r[i]:.1f}) -> $10,000")
        k = len(d) - 1
        votos = int(r[k] > 90) + int(ibs[k] > 0.85 and c[k] > c[k - 1]) + int(c[k] > c[k - 1] > c[k - 2] > c[k - 3])
        if c[k] < s200[k] and votos >= 1:
            log(f"M1 vigilar {sym}: bajo SMA200, {votos}/3 votos (RSI2 {r[k]:.1f}, IBS {ibs[k]:.2f})")


if __name__ == "__main__":
    main()
