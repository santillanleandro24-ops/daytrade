"""SHORT espejo de Qullamaggie ("breakdown"), pedido de Lean 02/12/2026: buscar shorts que funcionen con mercado nervioso.
Hipotesis definida ANTES de mirar resultados (variantes fijas, sin optimizar):
 - Candidatas: en algun dia de los ultimos 30 estuvieron en el 2% PEOR del universo por suba de 21, 63 o 126 dias.
 - Liquidez: precio >= $5, $vol 20d >= $5M, ADR >= 3.5%.
 - Base al cierre previo: rango 3d <= 1.5 ADR, maximos decrecientes (max de los ultimos 5 <= max de los 5 anteriores),
   cierre < SMA20 bajando, cierre <= 125% del minimo de 63d.
 - Entrada (1m): short en min(minimo de 10 dias, minimo de los primeros 5 min) desde 9:35 ET. Stop = maximo del dia
   hasta la entrada; riesgo <= 1 ADR. El mismo dia sale si supera ese maximo.
 - Gestion diaria: a los 3 dias cubre 1/3 si gana y stop a BE; el resto cubre con el primer cierre > SMA10 (o SMA20).
 - Filtros de mercado (al cierre PREVIO): ninguno / HMM NERVIOSO / QQQ bajo SMA50 / QQQ debil (SMA10<SMA20, ambas bajando).
Costo 0.1% ida y vuelta, sin costo de prestamo (las dificiles de pedir prestado no se filtran: optimista).
SOLO LECTURA. Uso: python -u qull/bt_breakdown.py
"""
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "aziz"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shortgap"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bt_breakout as QB  # noqa: E402
import datos_sip as DS  # noqa: E402

W, COSTO, RIESGO = 10, 0.001, 250.0
PERIODOS = QB.PERIODOS


def bottoms(S, fechas):
    f = QB.Q.C / "bottoms.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    idx = {s: {x: i for i, x in enumerate(v["d"])} for s, v in S.items()}
    out = defaultdict(set)
    for fch in fechas:
        rows = []
        for s, v in S.items():
            i = idx[s].get(fch)
            if i is None or v["c"][i] < 5 or not v["dv"][i] >= 5e6:
                continue
            rows.append((s, v["r21"][i], v["r63"][i], v["r126"][i]))
        for k in (1, 2, 3):
            xs = sorted((r[k], r[0]) for r in rows if r[k] == r[k])
            if len(xs) >= 100:
                out[fch] |= {s for _, s in xs[:max(1, len(xs) // 50)]}
    f.write_bytes(pickle.dumps(dict(out)))
    return dict(out)


def candidatos(S, fechas, bot):
    fi = {x: i for i, x in enumerate(fechas)}
    win = defaultdict(list)
    for fch, ss in bot.items():
        for s in ss:
            win[s].append(fi[fch])
    out = defaultdict(list)
    for s, v in S.items():
        if s not in win:
            continue
        ws = sorted(win[s])
        c, h, l = v["c"], v["h"], v["l"]
        for i in range(130, len(v["d"])):
            if v["d"][i] < "2025-01-01":
                continue
            p = i - 1
            fp = fi[v["d"][p]]
            if not any(fp - 30 <= t <= fp for t in ws):
                continue
            adr = v["adr"][p]
            if not (c[p] >= 5 and v["dv"][p] >= 5e6 and adr >= 0.035):
                continue
            lvl = l[p - W + 1:p + 1].min()
            if l[i] >= lvl:
                continue
            if (h[p - 2:p + 1].max() - l[p - 2:p + 1].min()) / c[p] > 1.5 * adr:
                continue
            if h[p - 4:p + 1].max() > h[p - 9:p - 4].max():
                continue
            if not (c[p] < v["s20"][p] and v["s20"][p] < v["s20"][p - 5]):
                continue
            if c[p] > 1.25 * l[p - 62:p + 1].min():
                continue
            out[v["d"][i]].append((s, i, lvl, adr * c[p]))
    return out


def entradas(cands):
    f = QB.Q.C / "entradas_short.pkl"
    have = pickle.loads(f.read_bytes()) if f.exists() else {}
    for n, (fch, xs) in enumerate(sorted(cands.items())):
        if fch in have:
            continue
        m1 = DS.velas_1m(fch, sorted({s for s, *_ in xs}))
        res = {}
        for s, i, lvl, adr_usd in xs:
            b = m1.get(s, [])
            pre = [x for x in b if x[0] < 575]
            if not pre:
                continue
            trig, hod = min(lvl, min(x[3] for x in pre)), max(x[2] for x in pre)
            for k, (m, bo, bh, bl, bc) in enumerate(b):
                if m < 575:
                    continue
                hod = max(hod, bh)
                if bl <= trig:
                    fill = min(trig, bo) - 0.01
                    if hod - fill > adr_usd or hod <= fill:
                        break
                    out_px = next((max(hod, x[1]) for x in b[k + 1:] if x[2] >= hod), None)
                    res[s] = (fill, hod, out_px)
                    break
        have[fch] = res
        if n % 50 == 0:
            print("entradas short", fch, len(xs), len(res), flush=True)
            f.write_bytes(pickle.dumps(have))
    f.write_bytes(pickle.dumps(have))
    return have


def gestionar(v, i, fill, stop, trail):
    R = stop - fill
    resto, real, st = 1.0, 0.0, stop
    for j in range(i + 1, len(v["d"])):
        o, h, c = v["o"][j], v["h"][j], v["c"][j]
        if o >= st:
            return real + resto * (fill - o) / R
        if h >= st:
            return real + resto * (fill - st) / R
        if j - i == 3 and resto == 1.0 and c < fill:
            real += (1 / 3) * (fill - c) / R
            resto, st = 2 / 3, min(st, fill)
        if j - i >= 3 and c > v[trail][j]:
            return real + resto * (fill - c) / R
    return real + resto * (fill - v["c"][-1]) / R


def correr(S, cands, ent, ok_dia=None, trail="s10"):
    tr, ocupado = [], {}
    for fch in sorted(cands):
        if ok_dia is not None and not ok_dia(fch):
            continue
        for s, i, lvl, adr_usd in cands[fch]:
            e = ent.get(fch, {}).get(s)
            if not e or ocupado.get(s, "") >= fch:
                continue
            fill, stop, out_px = e
            v = S[s]
            r = (fill - out_px) / (stop - fill) if out_px is not None else gestionar(v, i, fill, stop, trail)
            r -= COSTO * fill / (stop - fill)
            tr.append((fch, s, r))
            ocupado[s] = fch  # aproximado: no re-entra el mismo dia
    return tr


def filtros_mercado():
    import backtest as SG  # shortgap: regimen HMM con info al cierre previo
    reg = SG.regimes()
    import regimen as R
    bars = R.qqq_daily()
    c = np.array([b["c"] for b in bars])
    d = [b["t"][:10] for b in bars]
    s10 = np.convolve(c, np.ones(10) / 10, "full")[:len(c)]
    s20 = np.convolve(c, np.ones(20) / 20, "full")[:len(c)]
    s50 = np.convolve(c, np.ones(50) / 50, "full")[:len(c)]
    baj, deb = {}, {}
    for j in range(52, len(c)):
        p = j - 1
        baj[d[j]] = c[p] < s50[p]
        deb[d[j]] = s10[p] < s20[p] and s10[p] < s10[p - 1] and s20[p] < s20[p - 1]
    return reg, baj, deb


if __name__ == "__main__":
    S, idx, fechas, top = QB.preparar()
    bot = bottoms(S, fechas)
    cands = candidatos(S, fechas, bot)
    print("candidatos short", sum(len(v) for v in cands.values()), flush=True)
    ent = entradas(cands)
    reg, baj, deb = filtros_mercado()
    for trail in ("s10", "s20"):
        for nom, f in (("sin filtro", None), ("HMM NERVIOSO", lambda d: reg.get(d) == "NERVIOSO"),
                       ("HMM no CALMO", lambda d: reg.get(d) in ("NORMAL", "NERVIOSO")),
                       ("QQQ < SMA50", lambda d: baj.get(d, False)), ("QQQ debil 10<20 bajando", lambda d: deb.get(d, False))):
            QB.informe(correr(S, cands, ent, f, trail), f"SHORT breakdown, {nom}, cubre con cierre > {trail.upper()}")
