"""Revision de los 60 trades de Jarvis (08/12/2026, pedido de Lean: "hacela ahora, vemos todas las conclusiones").
SOLO LECTURA: no manda ordenes ni cambia reglas. Junta:
  journal.csv (sin EXCLUDED_TRADES; $ como el dashboard: escalado a $25k antes del 28/10), journal_real.csv,
  reportes/analisis_patrones.csv (hora, base, volumen de la vela, racimo), reportes/analisis_jarvis.csv (regimen, MFE),
  sombra_05r.csv, descartados.csv ("Sombra 09:00" simuladas con el plan normal de manage.py).
Uso: python -u revision_60.py   -> imprime todo (se copia al informe reportes/revision_60_trades_<fecha>.md)
"""
import csv
import random
import re
from collections import defaultdict
from datetime import datetime, timedelta

import requests

import dashboard as DB
from alpaca_common import HERE, load_env
from analisis_jarvis import bars_1m
from journal import read_rows
from sombra_05r import plan_normal

REP = HERE / "reportes"
CORTE_30 = "2026-11-11"   # revision de 30 trades (incluye el 11/11)


def fnum(x):
    try:
        return float(str(x).split()[0].replace("$", "").replace(",", "").replace("+", ""))
    except (TypeError, ValueError, IndexError):
        return None


def rd(path):
    return list(csv.DictReader(path.open(encoding="utf-8-sig"))) if path.exists() else []


def st(ts):
    if not ts:
        return "-"
    n, R, u = len(ts), sum(t["r"] for t in ts), sum(t["pnl"] for t in ts)
    w = sum(t["r"] > 0 for t in ts)
    gw = sum(t["pnl"] for t in ts if t["pnl"] > 0)
    gl = -sum(t["pnl"] for t in ts if t["pnl"] < 0)
    pf = f"{gw / gl:.2f}" if gl else "inf"
    return f"{n:3} tr | {w / n:4.0%} gan | {R:+6.2f}R ({R / n:+.2f}R/tr) | ${u:+8,.0f} | PF {pf}"


def tabla(titulo, grupos):
    print(f"\n## {titulo}")
    for k, ts in grupos:
        print(f"  {k:28} {st(ts)}")


def dd(pnls, base=25_000.0):
    eq, pk, m = base, base, 0.0
    for p in pnls:
        eq += p
        pk = max(pk, eq)
        m = max(m, (pk - eq) / pk)
    return m


def main():
    base = load_env()
    T = DB.trades()   # dicts d, tk, setup, r, pnl, exit, sc, cat
    J = {(r["Fecha"], r["Ticker"], fnum(r["Resultado R"])): r for r in read_rows()}
    for t in T:
        t["row"] = J.get((t["d"], t["tk"], t["r"])) or next((r for (d, k, _), r in J.items()
                                                           if d == t["d"] and k == t["tk"]), {})
    pat = {(r["Fecha"], r["Ticker"]): r for r in rd(REP / "analisis_patrones.csv") if r.get("Origen") == "Jarvis"}
    aj = {(r["Fecha"], r["Ticker"]): r for r in rd(REP / "analisis_jarvis.csv")}
    n = len(T)
    print(f"# Revision Jarvis: {n} trades cerrados ({T[0]['d']} -> {T[-1]['d']})")

    # 1. general
    dias = defaultdict(float)
    for t in T:
        dias[t["d"]] += t["pnl"]
    racha = mx = 0
    for t in T:
        racha = racha + 1 if t["r"] <= 0 else 0
        mx = max(mx, racha)
    cap = 25_000 + sum(t["pnl"] for t in T)
    print(f"\n## General\n  {st(T)}")
    print(f"  capital $25,000 -> ${cap:,.0f} ({cap / 25_000 - 1:+.1%}); dias {len(dias)}: "
          f"{sum(v > 0 for v in dias.values())} positivos / {sum(v < 0 for v in dias.values())} negativos; "
          f"max drawdown {dd([t['pnl'] for t in T]):.1%}; peor racha {mx} perdedores seguidos")
    peor = sorted(dias.items(), key=lambda z: z[1])[:3]
    print("  peores dias: " + ", ".join(f"{d} ${v:+,.0f}" for d, v in peor))
    riesgo = [t["pnl"] / t["r"] for t in T if abs(t["r"]) >= 0.3]
    riesgo.sort()
    rmed = riesgo[len(riesgo) // 2]
    print(f"  $ por R efectivo (mediana, trades con |R|>=0.3): ${rmed:,.0f} (teorico 2% = ~$500-$550)")
    random.seed(7)
    rs = [t["r"] for t in T]
    us = [t["pnl"] for t in T]
    medias = sorted(sum(random.choice(rs) for _ in rs) / len(rs) for _ in range(5000))
    print(f"  R promedio {sum(rs) / n:+.3f}; intervalo 90% (bootstrap) {medias[250]:+.3f} a {medias[4750]:+.3f}; "
          f"P(R promedio <= 0) = {sum(m <= 0 for m in medias) / 5000:.0%}")
    sims = []
    for _ in range(5000):
        seq = [random.choice(us) for _ in range(60)]
        sims.append((sum(seq), dd(seq)))
    tot = sorted(s[0] for s in sims)
    dds = sorted(s[1] for s in sims)
    print(f"  proximos 60 trades (re-muestreo): total mediana ${tot[2500]:+,.0f} (5%: ${tot[250]:+,.0f} / 95%: "
          f"${tot[4750]:+,.0f}); max drawdown mediana {dds[2500]:.1%}, peor 5% {dds[4750]:.1%}; "
          f"P(perder en 60) {sum(x < 0 for x in tot) / 5000:.0%}")

    # 2. por periodo
    tabla("Por periodo", [("Hasta 11/11 (revision 30)", [t for t in T if t["d"] <= CORTE_30]),
                          ("12/11 -> 30/11", [t for t in T if CORTE_30 < t["d"] <= "2026-11-30"]),
                          ("Diciembre", [t for t in T if t["d"] >= "2026-12-01"]),
                          ("Ultimos 20 trades", T[-20:])])
    # 3. setup
    tabla("Por setup", [(s, [t for t in T if t["setup"] == s]) for s in ("VWAP", "HOD", "ORB")] +
          [(f"{s} desde 12/11", [t for t in T if t["setup"] == s and t["d"] > CORTE_30]) for s in ("VWAP", "HOD", "ORB")])

    # 4. hora / base / volumen / racimo (analisis_patrones)
    def g(t, k):
        return fnum(pat.get((t["d"], t["tk"]), {}).get(k))
    con = [t for t in T if (t["d"], t["tk"]) in pat]
    print(f"\n(analisis_patrones: {len(con)} de {n} trades con datos de velas)")
    hm = lambda t: 8 * 60 + 30 + (g(t, "Min desde apertura") or 0)  # noqa: E731
    tabla("Por hora de entrada (CT)", [
        ("08:30-08:55", [t for t in con if hm(t) < 8 * 60 + 55]),
        ("08:55-09:30", [t for t in con if 8 * 60 + 55 <= hm(t) < 9 * 60 + 30]),
        ("09:30 o despues", [t for t in con if hm(t) >= 9 * 60 + 30]),
        ("08:30-09:00 desde 02/12", [t for t in con if hm(t) < 9 * 60 and t["d"] >= "2026-12-02"]),
        ("09:00+ desde 02/12", [t for t in con if hm(t) >= 9 * 60 and t["d"] >= "2026-12-02"])])
    tabla("Base desde el HOD", [("< 15 min", [t for t in con if (g(t, "Base min") or 0) < 15]),
                                ("15 min o mas", [t for t in con if (g(t, "Base min") or 0) >= 15])])
    tabla("Volumen de la vela de entrada", [("< 1x", [t for t in con if (g(t, "Vol vela x") or 0) < 1]),
                                            (">= 1x", [t for t in con if (g(t, "Vol vela x") or 0) >= 1])])
    tabla("Racimo (otra entrada +-5 min)", [("En racimo", [t for t in con if (g(t, "Racimo") or 0) >= 2]),
                                            ("Sola", [t for t in con if (g(t, "Racimo") or 0) < 2])])
    tabla("QQQ al entrar", [("QQQ debajo del VWAP", [t for t in con if pat[(t["d"], t["tk"])]["QQQ vs VWAP"].startswith(("Deb", "deb", "-"))]),
                            ("QQQ arriba del VWAP", [t for t in con if not pat[(t["d"], t["tk"])]["QQQ vs VWAP"].startswith(("Deb", "deb", "-"))])])

    # 5. regimen / MFE
    reg = defaultdict(list)
    for t in T:
        reg[aj.get((t["d"], t["tk"]), {}).get("Regimen") or "?"].append(t)
    tabla("Por regimen HMM del dia", sorted(reg.items()))
    mfe = [(t, fnum(aj.get((t["d"], t["tk"]), {}).get("MFE R"))) for t in T]
    perd = [(t, m) for t, m in mfe if t["r"] < 0 and m is not None]
    print(f"  perdedores que llegaron a +0.5R antes de perder: {sum(m >= 0.5 for _, m in perd)} de {len(perd)}; "
          f"a +1R: {sum(m >= 1 for _, m in perd)}")

    # 6. plan vs manual
    plan = [t for t in T if t["row"].get("Salida según plan") == "Sí"]
    man = [t for t in T if t["row"].get("Salida según plan") == "No"]
    tabla("Salida segun plan vs manual", [("Segun plan", plan), ("Manual", man),
                                          ("Sin dato", [t for t in T if t not in plan and t not in man])])
    print("  Manuales vs lo que habria dado el plan (velas 1m SIP, simulador de sombra_05r):")
    dif_tot = 0.0
    for t in man:
        r = t["row"]
        try:
            b = bars_1m(r["Ticker"], r["Fecha"])
            fill = fnum(r["Fill entrada"])
            ho = datetime.fromisoformat(r["Fecha"] + "T" + r["Hora orden"].split()[0]).replace(tzinfo=b[0]["dt"].tzinfo)
            tf = next((x["dt"] for x in b if x["dt"] + timedelta(minutes=1) > ho and x["l"] <= fill <= x["h"]), ho)
            px, _, mot = plan_normal(r, b, tf, 25_000)
            rp = (px - fill) / (fill - fnum(r["Stop"]))
            up = (px - fill) * fnum(r["Acciones"]) * (t["pnl"] / ((fnum(r["Precio salida"]) - fill) * fnum(r["Acciones"]))
                                                      if fnum(r["Precio salida"]) != fill else 1)
            dif_tot += t["pnl"] - up
            print(f"    {t['d']} {t['tk']:5} manual {t['r']:+.2f}R ${t['pnl']:+,.0f} | plan {rp:+.2f}R ${up:+,.0f} ({mot})"
                  f" | {r['Motivo salida'][:40]}")
        except (requests.RequestException, IndexError, ValueError, TypeError, StopIteration) as e:
            print(f"    {t['d']} {t['tk']}: sin simulacion ({type(e).__name__})")
    print(f"    las salidas manuales {'ganaron' if dif_tot >= 0 else 'perdieron'} ${abs(dif_tot):,.0f} vs el plan")

    # 7. puntaje / catalizador
    def pun(t):
        x = fnum(t["row"].get("Puntaje"))
        if x is None:
            m = re.search(r"Puntaje (\d+)", t["row"].get("Motivo selección", ""))
            x = float(m.group(1)) if m else None
        return x
    cp = [t for t in T if pun(t) is not None]
    tabla(f"Puntaje ({len(cp)} trades con puntaje)", [("< 60", [t for t in cp if pun(t) < 60]),
                                                       ("60-69", [t for t in cp if 60 <= pun(t) < 70]),
                                                       ("70 o mas", [t for t in cp if pun(t) >= 70])])
    cat = lambda t: (t["row"].get("Catalizador") or "").lower()  # noqa: E731
    fuerte = [t for t in T if cat(t) and re.search(r"upgrade|earnings|resultado|guidance|fda|contrato|s&p|adquisi|acuerdo|fuerte", cat(t))]
    sin = [t for t in T if cat(t) and t not in fuerte]
    tabla("Catalizador (desde que se anota)", [("Con catalizador fuerte", fuerte), ("Sin catalizador / debil", sin),
                                                ("Sin anotar", [t for t in T if not cat(t)])])

    # 8. sombras
    sv = [(t, t["row"].get("Sombra VWAP", "")) for t in T]
    act = [(t, s) for t, s in sv if "@" in s]
    print(f"\n## Sombra VWAP (salir al perder el VWAP): se activo en {len(act)} trades")
    dsum = 0.0
    for t, s in act:
        rv = fnum(re.search(r"\(([-+]?\d+\.\d+)R\)", s).group(1))
        dsum += (rv - t["r"]) * (t["pnl"] / t["r"] if t["r"] else 0)
        print(f"    {t['d']} {t['tk']:5} real {t['r']:+.2f}R ${t['pnl']:+,.0f} | saliendo en el VWAP {rv:+.2f}R")
    print(f"    la regla habria {'sumado' if dsum >= 0 else 'restado'} ~${abs(dsum):,.0f}")
    s05 = rd(HERE / "sombra_05r.csv")
    if s05:
        print(f"\n## Sombra +0.5R en dias NERVIOSO: {len(s05)} trades, real ${sum(fnum(x['Real $']) for x in s05):+,.0f} vs "
              f"plan normal ${sum(fnum(x['Sombra $']) for x in s05):+,.0f}")
        for x in s05:
            print(f"    {x['Fecha']} {x['Ticker']:5} real {x['Real R']}R ${x['Real $']} | plan {x['Sombra R']}R ${x['Sombra $']} ({x['Sombra motivo']})")

    # 9. regla 09:00 (descartes "Sombra 09:00" simulados)
    print("\n## Senales no enviadas (regla 09:00 y, desde el 09/12, Sombra P4 < 70): simulacion con el plan normal")
    tot9, res9 = 0.0, []
    for r in rd(HERE / "descartados.csv"):
        txt = " ".join(v if isinstance(v, str) else " ".join(map(str, v or [])) for v in r.values())
        if "Sombra 09:00" not in txt and "Sombra P4" not in txt:
            continue
        m = re.search(r"entrada (?:stop-limit |limit )?(\d+\.?\d*).*?stop (\d+\.?\d*).*?target (\d+\.?\d*)", txt)
        fecha = r.get("Fecha")
        tk = r.get("Ticker") or ""
        hs = (r.get("Hora") or "").split()[0] if r.get("Hora") else ""
        if not m or not fecha:
            print(f"    {fecha} {tk}: sin plan legible")
            continue
        ent, stp, tgt = map(float, m.groups())
        try:
            b = bars_1m(tk, fecha)
        except requests.RequestException:
            print(f"    {fecha} {tk}: sin velas")
            continue
        t0 = datetime.fromisoformat(f"{fecha}T{hs}").replace(tzinfo=b[0]["dt"].tzinfo) if b else None
        x = next((y for y in b if y["dt"] >= t0 and y["h"] >= ent), None) if b else None
        if x is None:
            res9.append((fecha, tk, None, 0.0))
            print(f"    {fecha} {tk:5} {hs} no lleno (nunca toco {ent})")
            continue
        fill = max(ent, x["o"])
        qty = int(min(500 / (fill - stp), 25_000 / fill)) if fill > stp else 0
        if not qty:
            continue
        row = {"Fill entrada": fill, "Stop": stp, "Target": tgt, "Acciones": qty}
        px, ts, mot = plan_normal(row, b, x["dt"], 25_000)
        R = (px - fill) / (fill - stp)
        tot9 += (px - fill) * qty
        res9.append((fecha, tk, R, (px - fill) * qty))
        print(f"    {fecha} {tk:5} senal {hs} fill {fill:.2f} {x['dt']:%H:%M} -> {px:.2f} {ts:%H:%M} ({mot}) "
              f"{R:+.2f}R ${(px - fill) * qty:+,.0f}")
    ll = [z for z in res9 if z[2] is not None]
    if ll:
        print(f"    TOTAL bloqueado por la regla: {len(ll)} trades (de {len(res9)} senales), "
              f"{sum(z[2] for z in ll):+.2f}R ${tot9:+,.0f}; ganadores {sum(z[2] > 0 for z in ll)}")

    # 10. paper vs real
    reales = [r for r in rd(HERE / "journal_real.csv") if fnum(r.get("Resultado R")) is not None]
    if reales:
        ur = sum((fnum(r["Precio salida"]) - fnum(r["Fill entrada"])) * fnum(r["Acciones"]) for r in reales)
        print(f"\n## Cuenta real: {len(reales)} trades, {sum(fnum(r['Resultado R']) for r in reales):+.2f}R, ${ur:+,.2f}")
        for r in reales:
            p = next((t for t in T if t["d"] == r["Fecha"] and t["tk"] == r["Ticker"]), None)
            print(f"    {r['Fecha']} {r['Ticker']:5} real {r['Resultado R']}R ${(fnum(r['Precio salida']) - fnum(r['Fill entrada'])) * fnum(r['Acciones']):+,.0f}"
                  + (f" | paper {p['r']:+.2f}R ${p['pnl']:+,.0f}" if p else " | sin paper"))
    # 11. motivo de salida
    mot = defaultdict(list)
    for t in T:
        k = t["exit"].split("(")[0].split(":")[0].strip()[:24]
        mot[k].append(t)
    tabla("Por motivo de salida", sorted(mot.items(), key=lambda z: -len(z[1])))


if __name__ == "__main__":
    main()
