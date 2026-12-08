"""Scanner EN SOMBRA v2 "lo mas parecido a Ross" (30/11/2026). SOLO LECTURA: no manda ordenes.
Diferencias con shadow.py (v1, pullback en velas 1m):
  1. LIDERES: solo opera si la accion esta entre las 3 que mas suben en ese momento (entre las que cumplen los
     pilares: +10%, $2-$20, RVOL >= 5, < 40M acciones en circulacion SEC).
  2. VELAS DE 10 SEGUNDOS armadas con los trades SIP (Ross entra en micro-pullbacks dentro del minuto).
     Solo se bajan trades alrededor de los minutos en que una lider hace nuevo maximo del dia (empuje) en 1m.
  3. RVOL "en vivo": volumen acumulado hasta la vela 10s anterior; el premarket normal se toma como 2% del dia
     (en v1 5%: subestimaba el RVOL temprano de las small caps).
Entrada (velas 10s, 07:00-11:00 ET): una vela 10s hace nuevo maximo del dia (empuje); despues 1-6 velas 10s sin
  nuevo maximo con al menos una roja (micro-pullback); compra cuando una vela supera el maximo de la vela anterior
  (+0.01, +$0.02 deslizamiento; si abre > 3% arriba del gatillo no persigue). Precio arriba del VWAP y MACD 1m > 0.
  Stop = minimo del pullback - 0.01, pero como maximo 10% debajo de la entrada (Ross en HCAI: 4.98 -> 4.50).
Salida principal "vende en el spike" (velas 10s):
  - stop; al llegar a +1R el stop pasa a breakeven y vende cuando una vela 10s CIERRA debajo del minimo de la
    anterior (se acabo el empuje);
  - "breakout or bailout": si a los 2 min no llego a +0.5R, vende;
  - tope 10 min.
  Alternativas anotadas: target fijo 2R/stop ("Alt 2R") y maximo a favor ("MFE R").
Cuenta: 1 posicion a la vez, hasta 3 trades por accion, 3 perdidas seguidas = fin del dia. Tamano igual que v1
  ($25k, riesgo 2% = $500, nocional <= $25k y <= 10% del volumen del ultimo minuto).
Uso: python -u pilares/ross_v2.py [--desde AAAA-MM-DD] [--hasta AAAA-MM-DD]  -> pilares/journal_v2.csv
"""
import argparse
import bisect
import csv
import pickle
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import shadow as V1
from alpaca_common import DATA_URL, headers, load_env

HERE = Path(__file__).resolve().parent
T10 = V1.CACHE / "t10"
JOURNAL = HERE / "journal_v2.csv"
ET = V1.ET
TOP_N, PM_FRAC, MAX_RISK, MIN_RISK = 3, 0.02, 0.10, 0.02
PB_MAX, BAIL_BARS, BAIL_R, CAP_BARS, WIN_AFTER = 6, 12, 0.5, 60, 12
SLIP, CHASE = 0.02, 0.03
BAIL_SECS = 120
STOP_MODE = "pb10s"  # --stop: pb10s (original) | vela1m | fijo10
BAD_COND = set("BW4PZUCNRGHQM79")
COLS = ["Fecha", "Ticker", "Hora ET", "Hora CT", "Sube %", "Ranking", "RVOL", "Velas pullback", "Entrada", "Stop",
        "Riesgo/acc", "Acciones", "Salida", "Hora salida ET", "Motivo salida", "R", "$", "Alt 2R", "Alt 2R $", "MFE R",
        "Acciones circ", "Noticia", "Titular", "Trade del dia"]


def frac(t):
    m = (t.hour - 4) * 60 + t.minute + t.second / 60
    if m < 330:
        return max(0.002, PM_FRAC * m / 330)
    return PM_FRAC + (1 - PM_FRAC) * min(m - 330, 390) / 390


def tparse(s):
    return datetime.fromisoformat(s[:19] + "+00:00").astimezone(ET)


def minute_states(b1, pc, avg):
    """Estado al CIERRE de cada minuto 1m: {HH:MM: (close, cumvol, pv, hod, macd, up, rvol)}, y lista ordenada."""
    st, cv, pv, hod, e12, e26 = {}, 0.0, 0.0, 0.0, None, None
    for x in b1:
        t = tparse(x[0])
        cv += x[5]
        pv += x[6] * x[5]
        hod = max(hod, x[2])
        e12 = x[4] if e12 is None else e12 + (x[4] - e12) * 2 / 13
        e26 = x[4] if e26 is None else e26 + (x[4] - e26) * 2 / 27
        end = t + timedelta(minutes=1)
        st[t.strftime("%H:%M")] = (x[4], cv, pv, hod, e12 - e26, x[4] / pc - 1, cv / (avg * frac(end)), x[2], x[3])
    return st


def ok_pillars(close, up, rvol):
    return up >= V1.MIN_UP and V1.PX_MIN <= close <= V1.PX_MAX and rvol >= V1.MIN_RVOL


def leaders_by_minute(states):
    """{HH:MM: [(up, sym), ...] ordenado desc} de las que cumplen pilares al cierre de ese minuto (arrastrando el
    ultimo estado si no hubo vela)."""
    mins = [f"{h:02d}:{m:02d}" for h in range(4, 12) for m in range(60)]
    last, out = {}, {}
    for mm in mins:
        for s, st in states.items():
            if mm in st:
                last[s] = st[mm]
        out[mm] = sorted(((v[5], s) for s, v in last.items() if ok_pillars(v[0], v[5], v[6])), reverse=True)
    return out


def windows(sym, st, lead):
    """Minutos a bajar en 10s: minutos 07:00-10:59 en que la accion es top-3 y la vela 1m hace nuevo maximo del dia."""
    w, prev_hod = [], 0.0
    for mm in sorted(st):
        v = st[mm]
        if "07:00" <= mm < V1.WIN_END and v[7] > prev_hod and prev_hod > 0:
            top = [s for _, s in lead[mm][:TOP_N]]
            pm = (datetime.strptime(mm, "%H:%M") - timedelta(minutes=1)).strftime("%H:%M")
            topp = [s for _, s in lead.get(pm, [])[:TOP_N]]
            if sym in top or sym in topp:
                a = datetime.strptime(mm, "%H:%M")
                w.append((a.strftime("%H:%M"), (a + timedelta(minutes=WIN_AFTER)).strftime("%H:%M")))
        prev_hod = max(prev_hod, v[7])
    merged = []
    for a, b in w:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def bars10(sym, d, wins):
    """Velas 10s desde trades SIP para las ventanas (HH:MM ET). Cache por accion-dia."""
    T10.mkdir(parents=True, exist_ok=True)
    f = T10 / f"{d}_{sym}.pkl"
    cache = pickle.loads(f.read_bytes()) if f.exists() else {"w": [], "b": {}}
    nuevas = [w for w in wins if w not in cache["w"]]
    for a, b in nuevas:
        st = datetime.fromisoformat(f"{d}T{a}").replace(tzinfo=ET).astimezone(timezone.utc)
        en = datetime.fromisoformat(f"{d}T{b}").replace(tzinfo=ET).astimezone(timezone.utc)
        tok = None
        while True:
            p = {"start": st.strftime("%Y-%m-%dT%H:%M:%SZ"), "end": en.strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "feed": "sip", "limit": 10000}
            if tok:
                p["page_token"] = tok
            j = V1.get(f"{DATA_URL}/v2/stocks/{sym}/trades", p)
            for x in j.get("trades") or []:
                if BAD_COND & set(x.get("c") or []):
                    continue
                k = x["t"][:18] + "0"   # 2026-11-30T13:28:1 + 0 -> segundo redondeado a 10
                px, sz = x["p"], x["s"]
                y = cache["b"].get(k)
                if y is None:
                    cache["b"][k] = [px, px, px, px, sz, px * sz]
                else:
                    y[1], y[2], y[3] = max(y[1], px), min(y[2], px), px
                    y[4] += sz
                    y[5] += px * sz
            tok = j.get("next_page_token")
            if not tok:
                break
        cache["w"].append((a, b))
    if nuevas:
        f.write_bytes(pickle.dumps(cache))
    out = []
    for k in sorted(cache["b"]):
        t = tparse(k[:19].replace("T", "T"))
        mm = t.strftime("%H:%M")
        if any(a <= mm < b for a, b in wins):
            out.append((t, *cache["b"][k]))
    return out


def sim(sym, d, st, b10, pc, avg, lead):
    if len(b10) < 3:
        return []
    mins = sorted(st)
    out, k, n = [], 1, len(b10)

    def hod_before(c):
        """Maximo del dia antes de la vela 10s c: minutos 1m cerrados antes de su minuto + velas 10s previas de
        su mismo minuto."""
        mc = b10[c][0].strftime("%H:%M")
        j = bisect.bisect_left(mins, mc)
        hb = st[mins[j - 1]][3] if j else 0.0
        z = c - 1
        while z >= 0 and b10[z][0].strftime("%H:%M") == mc:
            hb = max(hb, b10[z][2])
            z -= 1
        return hb

    while k < n and len(out) < V1.MAX_PER_SYM:
        t = b10[k][0]
        mm = t.strftime("%H:%M")
        if mm >= V1.WIN_END:
            break
        if mm < "07:00":
            k += 1
            continue
        # estado hasta la vela k-1: minutos 1m cerrados antes de este minuto + velas 10s de este minuto
        i0 = bisect.bisect_left(mins, mm)
        if i0 == 0:
            k += 1
            continue
        s0 = st[mins[i0 - 1]]
        cv, pv, hod = s0[1], s0[2], s0[3]
        q = k - 1
        while q >= 0 and b10[q][0].strftime("%H:%M") == mm:
            q -= 1
        for z in range(q + 1, k):
            cv += b10[z][5]
            pv += b10[z][6]
        # maximo del dia antes de cada vela 10s del tramo (incluye minutos previos y velas 10s previas del minuto)
        price = b10[k - 1][4]
        up = price / pc - 1
        rvol = cv / (avg * frac(t))
        vwap = pv / cv if cv else price
        pm = (t - timedelta(minutes=1)).strftime("%H:%M")
        others = [u for u, s in lead.get(pm, []) if s != sym]
        rank = 1 + sum(u > up for u in others)
        if not (ok_pillars(price, up, rvol) and price > vwap and s0[4] > 0 and rank <= TOP_N):
            k += 1
            continue
        # empuje: vela p (en las ultimas PB_MAX+1) que hizo nuevo maximo del dia; despues pullback hasta k-1
        p = None
        for back in range(1, PB_MAX + 2):
            c = k - 1 - back
            if c < 0 or (b10[k - 1][0] - b10[c][0]).total_seconds() > 120:
                break
            if b10[c][2] > hod_before(c):
                p = c
                break
        if p is None:
            k += 1
            continue
        pb = b10[p + 1:k]
        if not pb or max(x[2] for x in pb) > b10[p][2] or not any(x[4] < x[1] for x in pb):
            k += 1
            continue
        trig = round(b10[k - 1][2] + 0.01, 4)
        o, h = b10[k][1], b10[k][2]
        if h < trig or o > trig * (1 + CHASE):
            k += 1
            continue
        fill = max(trig, o) + SLIP
        pb_stop = round(min(x[3] for x in pb) - 0.01, 4)
        if STOP_MODE == "vela1m":   # minimo de la vela 1m anterior y de lo que va del minuto
            raw = round(min([s0[8]] + [b10[z][3] for z in range(q + 1, k)]) - 0.01, 4)
        elif STOP_MODE == "fijo10":  # perdida maxima fija 10% (el "max loss realista" de Ross)
            raw = 0.0
        else:                        # minimo del micro-pullback 10s
            raw = pb_stop
        stop = max(min(raw, pb_stop), round(fill * (1 - MAX_RISK), 4))
        r = fill - stop
        if r < MIN_RISK:
            k += 1
            continue
        vol60 = sum(x[5] for x in b10[max(0, k - 6):k])
        sh = int(min(V1.CAP * V1.RISK / r, V1.CAP / fill, vol60 * V1.LIQ))
        # salida principal
        cur, armed, bailed, peak, ex, why, m = stop, False, False, b10[k][2], None, None, k
        c0 = b10[k][4]
        if c0 <= stop:
            ex, why = c0 - SLIP, "Stop"
        m = k + 1
        while ex is None and m < n:
            _, o2, h2, l2, c2 = b10[m][:5]
            if (b10[m][0] - b10[m - 1][0]).total_seconds() > 300:  # salto de ventana: sale al ultimo precio
                ex, why, m = b10[m - 1][4] - SLIP, "Fin ventana", m - 1
                break
            if l2 <= cur:
                ex, why = min(cur, o2) - SLIP, ("Breakeven" if armed else "Stop")
                break
            peak = max(peak, h2)
            if not armed and peak >= fill + r:
                armed, cur = True, max(cur, fill)
            if armed and c2 < b10[m - 1][3]:
                ex, why = c2 - SLIP, "Spike: pierde minimo 10s"
                break
            secs = (b10[m][0] - t).total_seconds()
            if BAIL_SECS and not bailed and secs >= BAIL_SECS:
                bailed = True
                if not armed and peak < fill + BAIL_R * r:
                    ex, why = c2 - SLIP, f"Bailout {BAIL_SECS // 60} min"
                    break
            if secs >= CAP_BARS * 10:
                ex, why = c2 - SLIP, "Tiempo 10 min"
                break
            m += 1
        if ex is None:
            m = n - 1
            ex, why = b10[m][4] - SLIP, "Fin datos"
        # alternativa 2R fija
        a2 = None
        for z in range(k + 1, min(n, k + 1 + CAP_BARS)):
            if b10[z][3] <= stop:
                a2 = min(stop, b10[z][1]) - SLIP
                break
            if b10[z][2] >= fill + 2 * r:
                a2 = max(fill + 2 * r, b10[z][1])
                break
        if a2 is None:
            a2 = b10[min(n - 1, k + CAP_BARS)][4] - SLIP
        mfe = (max(x[2] for x in b10[k:min(n, k + CAP_BARS + 1)]) - fill) / r
        out.append({"Fecha": d, "Ticker": sym, "Hora ET": t.strftime("%H:%M:%S"),
                    "Hora CT": (t - timedelta(hours=1)).strftime("%H:%M:%S"), "Sube %": round(up * 100, 1),
                    "Ranking": rank, "RVOL": round(rvol, 1), "Velas pullback": len(pb), "Entrada": round(fill, 4),
                    "Stop": stop, "Riesgo/acc": round(r, 4), "Acciones": sh, "Salida": round(ex, 4),
                    "Hora salida ET": b10[m][0].strftime("%H:%M:%S"), "Motivo salida": why,
                    "R": round((ex - fill) / r, 2), "$": round(sh * (ex - fill), 2),
                    "Alt 2R": round((a2 - fill) / r, 2), "Alt 2R $": round(sh * (a2 - fill), 2),
                    "MFE R": round(mfe, 2), "_t_in": t, "_t_out": b10[m][0]})
        k = m + 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde")
    ap.add_argument("--hasta")
    ap.add_argument("--stop", default="pb10s", choices=["pb10s", "vela1m", "fijo10"])
    ap.add_argument("--bail", type=int, default=120, help="segundos del bailout (0 = sin bailout)")
    ap.add_argument("--max-shares", type=float, default=None,
                    help="tope de acciones en circulacion SEC (default V1.MAX_SHARES = 40M; 0 = sin tope)")
    ap.add_argument("--out", help="journal alternativo (para correr tramos en paralelo sin pisarse)")
    ap.add_argument("--brutos", help="pickle con TODOS los trades simulados antes del filtro de 1 posicion "
                                    "(04/12: prueba de 2 posiciones a la vez)")
    a = ap.parse_args()
    global JOURNAL, STOP_MODE, BAIL_SECS
    STOP_MODE, BAIL_SECS = a.stop, a.bail
    if a.out:
        JOURNAL = HERE / a.out
    if a.max_shares is not None:
        V1.MAX_SHARES = a.max_shares if a.max_shares > 0 else float("inf")
    base = load_env()
    V1.H = headers()
    end_ok = datetime.now(timezone.utc) - timedelta(minutes=16)
    V1.END_OK = end_ok.strftime("%Y-%m-%dT%H:%M:%SZ")
    dias = [x["date"] for x in V1.get(base + "/v2/calendar", {"start": "2023-06-01", "end": end_ok.date().isoformat()})]
    hasta = a.hasta or dias[-1]
    if datetime.fromisoformat(f"{hasta}T{V1.FETCH_END}").replace(tzinfo=ET) > end_ok:
        hasta = dias[-2]
    desde = a.desde or hasta
    rango = [d for d in dias if desde <= d <= hasta]
    V1.log(f"v2 rango {rango[0]} a {rango[-1]} ({len(rango)} dias)")
    syms = V1.universe(base)
    spl = V1.splits((datetime.fromisoformat(desde) - timedelta(days=5)).date().isoformat(), hasta)
    cand = V1.candidatos(syms, desde, hasta, spl)
    sec = V1.sec_shares(sorted({s for c in cand.values() for s in c}))
    trades, nwin = [], 0
    for n, d in enumerate(rango, 1):
        c = {s: v for s, v in cand.get(d, {}).items()
             if (V1.shares_at(sec.get(s, []), d) or 0) < V1.MAX_SHARES}
        if not c:
            continue
        b1 = V1.m1_day(d, sorted(c))
        states = {s: minute_states(b1[s], *c[s]) for s in c}
        lead = leaders_by_minute(states)
        for s in c:
            w = windows(s, states[s], lead)
            if not w:
                continue
            nwin += len(w)
            trades += sim(s, d, states[s], bars10(s, d, w), *c[s], lead)
        if n % 5 == 0 or n == len(rango):
            V1.log(f"v2 {n}/{len(rango)} dias, {nwin} ventanas 10s, {len(trades)} trades brutos")
    if a.brutos:
        keep = ("Fecha", "Ticker", "Hora CT", "Sube %", "Entrada", "R", "$", "_t_in", "_t_out")
        (HERE / a.brutos).write_bytes(pickle.dumps([{k: x.get(k) for k in keep} for x in trades]))
        V1.log(f"{len(trades)} trades brutos -> {a.brutos}")
    rows, byday = [], defaultdict(list)
    for x in trades:
        f = V1.shares_at(sec.get(x["Ticker"], []), x["Fecha"])
        x["Acciones circ"] = f if f is not None else "?"
        byday[x["Fecha"]].append(x)
    for d in sorted(byday):
        libre, perd, k = None, 0, 0
        for x in sorted(byday[d], key=lambda z: z["_t_in"]):
            if perd >= 3 or (libre and x["_t_in"] <= libre):
                continue
            k += 1
            x["Trade del dia"] = k
            x["Noticia"], x["Titular"] = V1.news(x["Ticker"], dias[dias.index(d) - 1], x["_t_in"])
            libre = x["_t_out"]
            perd = perd + 1 if x["R"] < 0 else 0
            rows.append({c: x.get(c, "") for c in COLS})
    old = []
    if JOURNAL.exists():
        old = [r for r in csv.DictReader(JOURNAL.open(encoding="utf-8")) if not (desde <= r["Fecha"] <= hasta)]
    allr = sorted(old + rows, key=lambda r: (r["Fecha"], r["Hora ET"]))
    with JOURNAL.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerows(allr)
    V1.log(f"{len(rows)} trades en el rango -> {JOURNAL.name} ({len(allr)} filas)")
    if len(rango) <= 3:
        for r in rows:
            print(r["Fecha"], r["Ticker"], r["Hora CT"], "CT", f"#{r['Ranking']}", f"+{r['Sube %']}%", "entrada",
                  r["Entrada"], "stop", r["Stop"], "->", r["Motivo salida"], r["Salida"], r["R"], "R",
                  f"${float(r['$']):+,.0f}", "| alt 2R", r["Alt 2R"], "| MFE", r["MFE R"])
    V1.resumen([dict(r, **{"Alt 1R $": r["Alt 2R $"]}) for r in allr])
    print("(en la tabla, la columna 'Alt 1R $' muestra el Alt 2R $ de la v2)")


if __name__ == "__main__":
    main()
