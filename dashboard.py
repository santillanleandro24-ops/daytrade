"""Dashboard HTML del experimento (capital, ganadores/perdedores, promedio diario, % por semana y mes).

Uso: python dashboard.py
Lee journal.csv (sin EXCLUDED_TRADES) y escribe reportes/dashboard.html, autocontenido: se abre con
doble clic y se filtra por semana o mes en el navegador. Correrlo de nuevo para actualizar los numeros.

Capital: arranca en VIRTUAL_CAPITAL ($25.000) el primer dia del journal. Los trades anteriores al
capital virtual (29/10) se dimensionaron sobre el equity real (~$99k): su P&L se escala a $25k
(x VIRTUAL_CAPITAL / REAL_EQUITY_THEN) para que todo el periodo sea comparable.
"""
import csv
import json
from datetime import date, datetime

from alpaca_common import HERE, VIRTUAL_CAPITAL
from journal import read_rows
from order import SHADOW_FILE, SHADOW_FROM, SHADOW_SETUPS
from weekly_report import EXCLUDED_TRADES, enrich

OUT = HERE / "reportes" / "dashboard.html"
ARTIFACT = HERE / "reportes" / "dashboard_artifact.html"  # misma pagina sin esqueleto, para publicar en claude.ai
VIRTUAL_START = date(2026, 10, 29)  # desde aca el P&L del journal ya es sobre $25k
REAL_EQUITY_THEN = 99_226.37        # equity real con el que se operaron los trades previos (fijo)
LIVE_JOURNAL = HERE / "journal_real.csv"
DISCARDS_FILE = HERE / "descartados.csv"
LIVE_FROM = date(2026, 11, 12)       # primer dia con dinero real (cuenta 196985472)
LIVE_START_EQUITY = 26_000.00        # equity real al arrancar
REDDIT_DIR = HERE / "shortgap"       # bot Reddit (shorts gap y caida), cuenta paper PA34IWQOLVVB
REDDIT_CAP = 25_000.00               # capital virtual del bot (CAP_BASE en shortgap/live.py)


def trades():
    rows = [r for r in read_rows() if (r["Fecha"], r["Ticker"]) not in EXCLUDED_TRADES]
    out = []
    for t in sorted(enrich(rows), key=lambda t: (t["Fecha"], t["Hora salida"])):
        scaled = t["fecha"] < VIRTUAL_START
        pnl = t["pnl"] * VIRTUAL_CAPITAL / REAL_EQUITY_THEN if scaled else t["pnl"]
        out.append({"d": t["Fecha"], "tk": t["Ticker"], "setup": t["Setup"], "r": round(t["R"], 2),
                    "pnl": round(pnl, 2), "scaled": scaled, "exit": t["Motivo salida"],
                    "sc": t.get("Puntaje", ""), "cat": t.get("Catalizador", "")})
    return out


def _csv(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def reddit():
    """Bot Reddit: trades cerrados del journal, trades manuales de Lean (aparte) y senales en sombra por gap QQQ."""
    tr = []
    for r in _csv(REDDIT_DIR / "journal_paper.csv"):
        R, usd = _num(r["R"]), _num(r["$"])
        if R is None or usd is None:
            continue  # sin fill o abierto
        tr.append({"d": r["Fecha"], "tk": r["Ticker"], "setup": "SHORT gap", "r": round(R, 2), "pnl": round(usd, 2),
                   "scaled": False, "exit": r["Motivo salida"], "t": r["Hora salida CT"][:5],
                   "sc": r.get("Puntaje", ""), "cat": r.get("Catalizador", ""),
                   "e": f'{_num(r["Precio entrada (venta)"]):.2f} → {_num(r["Precio salida (recompra)"]):.2f}'})
    tr.sort(key=lambda t: (t["d"], t["t"]))
    def mins(a, b):
        try:
            t0 = datetime.strptime(a.strip()[:8], "%H:%M:%S")
            t1 = datetime.strptime(b.split("/")[-1].strip()[:8], "%H:%M:%S")
            return round((t1 - t0).total_seconds() / 60, 1)
        except ValueError:
            return None
    man = [{"d": r["Fecha"], "tk": r["Ticker"], "lado": r["Lado"], "q": r["Acciones"],
            "e": r["Precio entrada"], "x": r["Precio salida"], "pnl": _num(r["Resultado $"]) or 0.0,
            "pct": _num(r["Resultado %"]), "nota": r["Nota"], "te": r["Hora entrada CT"][:5],
            "tx": r["Hora salida CT"].split("/")[-1].strip()[:5], "dur": mins(r["Hora entrada CT"], r["Hora salida CT"]),
            "cat": r.get("Catalizador", ""), "sabia": r.get("Lean conocia el catalizador", ""),
            "como": r.get("Como eligio la accion", "")}
           for r in _csv(REDDIT_DIR / "manuales.csv")]
    sh = [{"d": r["Fecha"], "tk": r["Ticker"], "gap": r.get("Gap QQQ %", ""), "t": r.get("Hora retest ET", ""),
           "r": _num(r.get("R")), "pnl": _num(r.get("$")), "exit": r.get("Motivo salida", "") or "Sin evaluar"}
          for r in _csv(REDDIT_DIR / "sombra_gap.csv")]
    return {"initial": REDDIT_CAP, "trades": tr, "manual": man, "shadow": sh}


PILARES = HERE / "pilares"
ROSS_MODOS = {"vivo IEX": "En vivo v2", "vivo IEX v3": "En vivo v3", "vivo IEX v4": "En vivo v4", "vivo IEX v5": "En vivo v5", "replay IEX": "Replay v2",
              "replay IEX v3": "Replay v3", "replay IEX v4": "Replay v4", "replay IEX v5": "Replay v5", "vivo IEX px1": "En vivo px1 ($1)", "replay IEX px1": "Replay px1 ($1)", "vivo SIP px1": "En vivo px1 SIP ($1)", "replay SIP px1": "Replay px1 SIP ($1)", "copia": "Copia real (Reddit)",
              "bot": "Bot Ross paper (Reddit)"}


def ross():
    """Sombra Ross (pilares/journal_vivo.csv, solo lectura): trades simulados v2/v3 en vivo y replay, las copias
    reales en la cuenta Reddit (manuales.csv con 'COPIA SOMBRA ROSS') y lo que opero Ross (pilares/ross_real.csv)."""
    tr = []
    for r in _csv(PILARES / "journal_vivo.csv"):
        R, usd = _num(r.get("R")), _num(r.get("$"))
        if R is None or usd is None or r["Modo"] not in ROSS_MODOS:
            continue
        tr.append({"d": r["Fecha"], "mode": r["Modo"], "tk": r["Ticker"], "t": r["Hora CT"][:5],
                   "e": _num(r["Entrada"]), "x": _num(r["Salida"]), "exit": r["Motivo salida"], "r": round(R, 2),
                   "pnl": round(usd, 2), "up": r.get("Sube %", ""), "rank": r.get("Ranking", "")})
    for r in _csv(REDDIT_DIR / "manuales.csv"):
        if "COPIA SOMBRA ROSS" in r["Nota"]:
            e, x, q = _num(r["Precio entrada"]), _num(r["Precio salida"]), _num(r["Acciones"])
            tr.append({"d": r["Fecha"], "mode": "copia", "tk": r["Ticker"], "t": r["Hora entrada CT"][:5], "e": e,
                       "x": x, "exit": "Real", "r": None, "pnl": _num(r["Resultado $"]) or 0.0, "up": "", "rank": ""})
    for r in _csv(PILARES / "journal_reddit_ross.csv"):   # bot Ross operando en paper Reddit (desde 04/12)
        if r.get("Accion") != "Opero" or _num(r.get("$")) is None:
            continue
        tr.append({"d": r["Fecha"], "mode": "bot", "tk": r["Ticker"], "t": (r.get("Hora fill CT") or r["Hora senal CT"])[:5],
                   "e": _num(r["Fill"]), "x": _num(r["Salida"]), "exit": r["Motivo salida"], "r": _num(r["R"]),
                   "pnl": _num(r["$"]), "up": r.get("Sube %", ""), "rank": r.get("Ranking", "")})
    tr.sort(key=lambda t: (t["d"], t["t"]))
    real = [{"d": r["Fecha"], "tk": r["Ticker"], "acc": r["Accion"], "t": r.get("Hora CT aprox", ""),
             "pnl": _num(r.get("Resultado $")), "nota": r.get("Nota", "")} for r in _csv(PILARES / "ross_real.csv")]
    return {"trades": tr, "real": real, "modes": ROSS_MODOS}


def shadow():
    """Trades en sombra (setups no operados, ej. HOD desde 09/11) ya simulados por sombra_eval.py."""
    if not SHADOW_FILE.exists():
        return []
    with SHADOW_FILE.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    return [{"d": r["Fecha"], "tk": r["Ticker"], "setup": r["Setup"], "fill_t": r["Hora fill"], "base": r.get("Min base", ""),
             "r": float(r["Resultado R"]) if r["Resultado R"] else None,
             "pnl": float(r["Resultado $"]) if r["Resultado $"] else None,
             "exit": r["Motivo salida"], "freno": r["Frenos"]} for r in rows]


def rows_from(path):
    """Filas de otro journal (journal_real.csv) con el mismo formato que read_rows()."""
    import journal
    old = journal.JOURNAL
    journal.JOURNAL = path
    try:
        return journal.read_rows()
    finally:
        journal.JOURNAL = old


def live_trades():
    out = []
    for t in sorted(enrich(rows_from(LIVE_JOURNAL)), key=lambda t: (t["Fecha"], t["Hora salida"])):
        out.append({"d": t["Fecha"], "tk": t["Ticker"], "setup": t["Setup"], "r": round(t["R"], 2),
                    "pnl": round(t["pnl"], 2), "scaled": False, "exit": t["Motivo salida"]})
    return out


def compare():
    """Señal por señal desde LIVE_FROM: lo que hizo paper y lo que hizo la cuenta real con la misma señal."""
    def side(r):
        if not r:
            return None
        f, s, q = (float(r[k]) if r[k] else None for k in ("Fill entrada", "Precio salida", "Acciones"))
        done = f is not None and s is not None
        return {"fill": f, "exit": s, "qty": int(q) if q else None, "pnl": round((s - f) * q, 2) if done else None,
                "r": float(r["Resultado R"]) if r["Resultado R"] else None, "motivo": r["Motivo salida"]}

    def best(rows):  # si hay varias filas de la misma señal, la que llenó
        return next((r for r in rows if r["Fill entrada"]), rows[0] if rows else None)

    since = LIVE_FROM.isoformat()
    paper = [r for r in read_rows() if r["Fecha"] >= since]
    live = [r for r in rows_from(LIVE_JOURNAL) if r["Fecha"] >= since]
    notes = {}
    if DISCARDS_FILE.exists():
        with DISCARDS_FILE.open(encoding="utf-8-sig", newline="") as fh:
            for d in csv.DictReader(fh):
                if d["Motivo"].startswith("REAL:"):
                    notes.setdefault((d["Fecha"], d["Ticker"]), d["Motivo"][5:].strip())
    keys = list(dict.fromkeys((r["Fecha"], r["Ticker"], r["Setup"]) for r in paper + live))
    out = []
    for k in keys:
        p = best([r for r in paper if (r["Fecha"], r["Ticker"], r["Setup"]) == k])
        lv = best([r for r in live if (r["Fecha"], r["Ticker"], r["Setup"]) == k])
        out.append({"d": k[0], "tk": k[1], "setup": k[2], "t": (p or lv)["Hora orden"][:5], "p": side(p), "l": side(lv),
                    "nota": notes.get(k[:2], "")})
    return sorted(out, key=lambda x: (x["d"], x["t"]))


def main():
    data = {"initial": VIRTUAL_CAPITAL, "trades": trades(), "shadow": shadow(), "shadow_from": SHADOW_FROM.isoformat(),
            "shadow_on": bool(SHADOW_SETUPS),
            "live": {"initial": LIVE_START_EQUITY, "from": LIVE_FROM.isoformat(), "trades": live_trades()},
            "cmp": compare(), "reddit": reddit(), "ross": ross(),
            "generated": datetime.now().strftime("%d/%m/%Y %H:%M")}
    OUT.parent.mkdir(exist_ok=True)
    page = TEMPLATE.replace("__DATA__", json.dumps(data, ensure_ascii=False))
    OUT.write_text(LOCAL_HEAD + page, encoding="utf-8")
    ARTIFACT.write_text(page, encoding="utf-8")
    print(OUT)


# Fragmento sin <html>/<head>/<body>: asi se publica como artifact (claude.ai agrega el esqueleto).
# Para abrirlo local se le antepone LOCAL_HEAD.
LOCAL_HEAD = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">\n'
TEMPLATE = r"""<title>Day trading paper</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>
/* Tablero: resumen en tarjetas arriba, graficos al medio, detalle de trades abajo */
:root{--bg:#f6f7f5;--card:#fff;--ink:#101311;--ink2:#4f5550;--muted:#858b86;--line:rgba(16,19,17,.1);--grid:#e2e5e1;--up:#1a7f37;--down:#c93a3a;--accent:#2a6fc9}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#121513;--card:#1b1f1c;--ink:#eef0ed;--ink2:#c0c5bf;--muted:#878d88;--line:rgba(255,255,255,.1);--grid:#2a2f2b;--up:#3fb950;--down:#e66767;--accent:#5a9be8;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#121513;--card:#1b1f1c;--ink:#eef0ed;--ink2:#c0c5bf;--muted:#878d88;--line:rgba(255,255,255,.1);--grid:#2a2f2b;--up:#3fb950;--down:#e66767;--accent:#5a9be8;color-scheme:dark}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1100px;margin:0 auto;padding-block:24px 48px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
button:focus-visible,select:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
header{display:flex;flex-wrap:wrap;gap:12px;align-items:end;justify-content:space-between;margin-bottom:20px}
h1{font-size:22px;font-weight:500;margin:0}.sub{color:var(--muted);font-size:13px}
.filters{display:flex;gap:8px;flex-wrap:wrap}
select,button{font:inherit;font-size:14px;color:var(--ink);background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px 10px}
button.on{border-color:var(--accent);color:var(--accent)}
#setups button{padding:6px 12px}#setups button:not(.on){color:var(--muted);text-decoration:line-through}
.flt{color:var(--accent)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr));gap:12px;margin-bottom:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;min-width:0}
.lbl{font-size:13px;color:var(--ink2);margin-bottom:6px}.big{font-size:30px;font-weight:500;line-height:1.2}
.row{display:flex;justify-content:space-between;gap:8px;font-size:14px;margin-top:6px;color:var(--ink2)}.row b{color:var(--ink);font-weight:500}
.up{color:var(--up)}.down{color:var(--down)}
.bar{display:flex;height:10px;border-radius:5px;overflow:hidden;margin:12px 0 4px;background:var(--grid);gap:2px}
.bar span{display:block;height:100%}
.charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:12px;margin-bottom:12px}
.chart{position:relative;height:260px;min-width:0}.chart canvas{max-width:100%}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{padding:6px 8px;text-align:left;border-bottom:1px solid var(--line);white-space:nowrap}
th{color:var(--muted);font-weight:500}td.n,th.n{text-align:right}.tbl{overflow-x:auto}
.note{color:var(--muted);font-size:12px;margin-top:12px}
[hidden]{display:none!important}
</style>
<main>
<header><div><h1 id="ttl">Day trading paper</h1><div class="sub" id="sub"></div></div>
<div class="filters" style="margin-left:auto"><select id="acct" aria-label="Cuenta"><option value="paper">Paper</option><option value="live">Real</option><option value="reddit">Reddit (shorts, paper)</option><option value="man">Mis trades manuales (Reddit)</option><option value="ross">Ross (sombra)</option><option value="cmp">Comparar paper vs real</option></select>
<span class="filters" id="flt"><span class="filters" id="setups" role="group" aria-label="Setups incluidos"></span><select id="period" aria-label="Periodo"></select></span></div></header>
<p class="sub flt" id="fltNote" hidden style="margin:-12px 0 16px"></p>

<div id="cmpCard" hidden>
<div class="grid">
 <div class="card"><div class="lbl">Cuenta real</div><div class="big" id="cRealPnl"></div>
  <div class="row"><span>Capital</span><b id="cRealCap"></b></div><div class="row"><span>Trades cerrados</span><b id="cRealN"></b></div></div>
 <div class="card"><div class="lbl">Paper, mismo periodo</div><div class="big" id="cPapPnl"></div>
  <div class="row"><span>Capital virtual</span><b id="cPapCap"></b></div><div class="row"><span>Trades cerrados</span><b id="cPapN"></b></div></div>
 <div class="card"><div class="lbl">Entraron en paper y no en real</div><div class="big" id="cMiss"></div>
  <div class="row"><span>Lo que ganó paper en esas</span><b id="cMissPnl"></b></div></div>
 <div class="card"><div class="lbl">Diferencia en trades tomados en las dos</div><div class="big" id="cSlip"></div>
  <div class="row"><span>Por acción: entrada / salida</span><b id="cSlipES"></b></div></div>
</div>
<div class="card"><div class="lbl">Señal por señal</div><div class="tbl"><table>
<thead><tr><th>Fecha</th><th>Hora</th><th>Ticker</th><th>Setup</th><th class="n">Paper entrada → salida</th><th class="n">Paper P&amp;L</th><th class="n">Real entrada → salida</th><th class="n">Real P&amp;L</th><th class="n">Real − paper por acción</th><th>Qué pasó en real</th></tr></thead>
<tbody id="cRows"></tbody></table></div>
<div class="note">Cada fila es una señal que mandé en paper y preparé para la cuenta real con el botón. "Real − paper por acción" compara lo ganado por acción (salida − entrada) en las dos: positivo es que la real ejecutó mejor. Las cantidades difieren porque paper usa el capital virtual y la real su propio equity.</div></div>
</div>

<div id="manCard" hidden>
<div class="grid">
 <div class="card"><div class="lbl">Ganancia total de mis trades</div><div class="big" id="mPnl"></div>
  <div class="row"><span>Trades</span><b id="mN"></b></div><div class="row"><span>Promedio por trade</span><b id="mAvg"></b></div></div>
 <div class="card"><div class="lbl">Ganadores</div><div class="big" id="mWin"></div>
  <div class="bar" id="mBar"></div><div class="row"><span>Mejor</span><b id="mBest"></b></div><div class="row"><span>Peor</span><b id="mWorst"></b></div></div>
 <div class="card"><div class="lbl">Rendimiento promedio</div><div class="big" id="mPct"></div>
  <div class="row"><span>Duración promedio</span><b id="mDur"></b></div><div class="row"><span>Capital promedio por trade</span><b id="mCap"></b></div></div>
 <div class="card"><div class="lbl">Yo vs el bot, mismos días</div><div class="big" id="mVs"></div>
  <div class="row"><span>Mis trades</span><b id="mMine"></b></div><div class="row"><span>Bot Reddit esos días</span><b id="mBot"></b></div></div>
</div>
<div class="charts">
 <div class="card"><div class="lbl">Ganancia acumulada de mis trades</div><div class="chart"><canvas id="manChart" role="img" aria-label="Ganancia acumulada de los trades manuales"></canvas></div></div>
 <div class="card"><div class="lbl">Resultado por trade</div><div class="chart"><canvas id="manBars" role="img" aria-label="Ganancia o pérdida de cada trade manual"></canvas></div></div>
</div>
<div class="card"><div class="lbl">Mis trades</div><div class="tbl"><table>
<thead><tr><th>Fecha</th><th>Ticker</th><th>Lado</th><th class="n">Acciones</th><th class="n">Entrada</th><th class="n">Salida</th><th class="n">Duración</th><th class="n">%</th><th class="n">P&amp;L</th><th>Catalizador</th><th>¿Lo sabía?</th><th>Cómo la elegí</th></tr></thead>
<tbody id="mRows"></tbody></table></div>
<div class="note">Trades que hice a mano en la cuenta paper de Reddit (PA34IWQOLVVB), anotados en shortgap/manuales.csv. No suman al capital del bot. Horas en CT.</div></div>
</div>

<div id="rossCard" hidden>
<div class="filters" id="rsModes" role="group" aria-label="Versiones incluidas" style="margin-bottom:12px"></div>
<div class="grid" id="rsCards"></div>
<div class="charts">
 <div class="card"><div class="lbl">Ganancia acumulada por versión</div><div class="chart"><canvas id="rsChart" role="img" aria-label="Ganancia acumulada de la sombra Ross por versión"></canvas></div>
  <div class="row" id="rsLegend" style="justify-content:flex-start;gap:16px;flex-wrap:wrap;font-size:12px"></div></div>
 <div class="card"><div class="lbl">Ganancia por día</div><div class="chart"><canvas id="rsDays" role="img" aria-label="Ganancia o pérdida por día de cada versión"></canvas></div></div>
</div>
<div class="card" style="margin-bottom:12px"><div class="lbl">Nosotros vs lo que operó Ross</div><div class="tbl"><table>
<thead><tr><th>Fecha</th><th>Ross operó</th><th>Ross evitó</th><th class="n">Ross $ día</th><th>Versión</th><th>En común</th><th>Tomamos y él evitó</th><th class="n">Nuestro $</th></tr></thead>
<tbody id="rsCmp"></tbody></table></div>
<div class="note">Lo de Ross sale de la transcripción de su video de cada día (pilares/ross_real.csv), cargado a mano; los días sin video no tienen comparación.</div></div>
<div class="card"><div class="lbl">Trades de la sombra</div><div class="tbl"><table>
<thead><tr><th>Fecha</th><th>Versión</th><th>Hora CT</th><th>Ticker</th><th class="n">Sube</th><th class="n">Entrada → salida</th><th>Salida</th><th class="n">R</th><th class="n">P&amp;L</th><th>Ross</th></tr></thead>
<tbody id="rsRows"></tbody></table></div>
<div class="note">Sombra de solo lectura que imita a Ross Cameron (small caps con catalizador, micro-pullback en velas de 10 s). Riesgo $500 por trade (1R), una posición a la vez, corte tras 3 pérdidas. v2: vende en el spike, bailout a los 2 min, tope 10 min. v3 (desde 01/12): solo la primera entrada por acción, sin rechazos previos, resistencia diaria a ≥10% y corte cuando el día pasa de verde a rojo. "Replay" = el mismo día recalculado después con datos completos. "Copia real" = trades que copiamos en la cuenta paper de Reddit (riesgo $400). "Bot Ross paper" = el bot operando solo en la cuenta paper de Reddit (v2 sin re-entradas, riesgo $500; prueba del 04/12). Horas en CT.</div></div>
</div>

<div id="mainView">

<div class="grid">
 <div class="card"><div class="lbl">Capital</div><div class="big" id="cap"></div>
  <div class="row"><span>Inicio del periodo</span><b id="capStart"></b></div>
  <div class="row"><span>Ganancia / pérdida</span><b id="pnl"></b></div></div>
 <div class="card"><div class="lbl">Trades</div><div class="big" id="nTrades"></div>
  <div class="bar" id="wlBar"></div>
  <div class="row"><span class="up">Ganadores <b id="nWin"></b></span><span class="down">Perdedores <b id="nLoss"></b></span></div></div>
 <div class="card"><div class="lbl">Ganancia diaria promedio</div><div class="big" id="daily"></div>
  <div class="row"><span>Días operados</span><b id="days"></b></div>
  <div class="row"><span>R total / promedio por trade</span><b id="rtot"></b></div></div>
 <div class="card"><div class="lbl">Rendimiento del periodo</div><div class="big" id="pct"></div>
  <div class="row"><span>Mejor trade en R</span><b id="best"></b></div>
  <div class="row"><span>Peor trade en R</span><b id="worst"></b></div></div>
</div>

<div class="grid">
 <div class="card"><div class="lbl">Mejor día</div><div class="big" id="bdV"></div><div class="row"><span id="bdD"></span><b id="bdR"></b></div></div>
 <div class="card"><div class="lbl">Peor día</div><div class="big" id="wdV"></div><div class="row"><span id="wdD"></span><b id="wdR"></b></div></div>
 <div class="card"><div class="lbl">Mejor trade</div><div class="big" id="btV"></div><div class="row"><span id="btD"></span><b id="btR"></b></div></div>
 <div class="card"><div class="lbl">Peor trade</div><div class="big" id="wtV"></div><div class="row"><span id="wtD"></span><b id="wtR"></b></div></div>
</div>

<div class="charts">
 <div class="card"><div class="lbl">Capital acumulado</div><div class="chart"><canvas id="eqChart" role="img" aria-label="Evolución del capital trade a trade"></canvas></div></div>
 <div class="card"><div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
  <div class="lbl" style="margin:0">% ganado por <span id="byLbl">semana</span></div>
  <div class="filters"><button id="byW" class="on">Semana</button><button id="byM">Mes</button></div></div>
  <div class="chart"><canvas id="pctChart" role="img" aria-label="Porcentaje ganado por semana o por mes"></canvas></div></div>
</div>

<div class="card" style="margin-bottom:12px"><div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
  <div class="lbl" style="margin:0">Ganancia por día · <span id="dayLbl"></span></div>
  <div class="filters"><button id="dayW" class="on">Semana</button><button id="dayM">Mes</button></div></div>
  <div class="chart"><canvas id="dayChart" role="img" aria-label="Ganancia o pérdida de cada día hábil"></canvas></div>
  <div class="note">Días hábiles (lunes a viernes). Un día sin trades figura en $0. Sigue el periodo y el filtro de setups elegidos arriba; con "Todo desde el inicio" muestra la última semana o el último mes.</div></div>

<div class="card"><div class="lbl">Trades del periodo</div><div class="tbl"><table>
<thead><tr><th>Fecha</th><th>Ticker</th><th>Setup</th><th class="n">R</th><th class="n">P&amp;L</th><th class="xc">Puntaje</th><th class="xc">Catalizador</th><th class="xr n">Entrada → salida</th><th>Salida</th></tr></thead>
<tbody id="rows"></tbody></table></div>
<div class="note" id="note"></div></div>

<div class="card" id="rdCard" style="margin-top:12px" hidden><div class="lbl">Reddit: lo que no es del bot</div>
<div class="grid" style="margin:12px 0 0">
 <div><div class="lbl">Trades manuales de Lean en la cuenta</div><div class="big" id="rdMan"></div><div class="row"><span>No suman al capital del bot</span><b id="rdManN"></b></div></div>
 <div><div class="lbl">Cuenta completa (bot + manuales)</div><div class="big" id="rdAll"></div><div class="row"><span>Bot del periodo</span><b id="rdBot"></b></div></div>
 <div><div class="lbl">Sombra por gap QQQ &gt; 1,5%</div><div class="big" id="rdSh"></div><div class="row"><span>Señales registradas</span><b id="rdShN"></b></div></div>
</div>
<div class="tbl" style="margin-top:12px"><table>
<thead><tr><th>Fecha</th><th>Tipo</th><th>Ticker</th><th>Detalle</th><th class="n">R</th><th class="n">P&amp;L</th><th>Nota</th></tr></thead>
<tbody id="rdRows"></tbody></table></div>
<div class="note">Desde el 23/11: si QQQ abre con gap mayor a 1,5% el bot no opera y anota las señales en sombra (shortgap/sombra_gap.csv). Los trades manuales en la cuenta Reddit van en shortgap/manuales.csv y se restan del capital virtual del bot ($25.000 + P&amp;L del bot).</div></div>

<div class="card" id="shCard" style="margin-top:12px"><div class="lbl">En sombra: señales no operadas, resultado simulado</div>
<div class="sub" id="shSub"></div>
<div class="grid" style="margin:12px 0 0">
 <div><div class="lbl">Resultado simulado</div><div class="big" id="shPnl"></div><div class="row"><span>R total</span><b id="shR"></b></div></div>
 <div><div class="lbl">Señales con fill</div><div class="big" id="shN"></div><div class="row"><span class="up">Ganadores <b id="shW"></b></span><span class="down">Perdedores <b id="shL"></b></span></div></div>
 <div><div class="lbl">Si se hubieran operado: real + sombra</div><div class="big" id="shTot"></div><div class="row"><span>Real del periodo (todos los setups operados)</span><b id="shReal"></b></div></div>
</div>
<div class="tbl" style="margin-top:12px"><table>
<thead><tr><th>Fecha</th><th>Ticker</th><th>Setup</th><th>Fill</th><th class="n">Base</th><th class="n">R</th><th class="n">P&amp;L</th><th>Salida</th></tr></thead>
<tbody id="shRows"></tbody></table></div>
<div class="note">Incluye las señales que Lean pasó y pidió anotar en sombra (ej. RKLB y SOFI 23/11). Desde el lunes 09/11 los HOD no se operan. Cada señal HOD se registra con el tamaño que habría tenido y se simula con velas de 1 minuto y las reglas actuales del bot (entrada stop-limit hasta las 11:30, mitad antes de 08:55, breakeven, lock, trailing, stop por tiempo, flatten 14:45). No suman al capital ni a los trades de arriba; sigue el filtro de periodo. Base: minutos desde que se hizo el máximo que se rompe (hasta el 06/11 los HOD ganadores tuvieron 16–35 min de base y 4 de 5 perdedores, 0–8 min).</div></div>

<div class="card" style="margin-top:12px"><div class="lbl">Forecast reinvirtiendo la ganancia cada día</div>
<div class="sub" id="fcRate"></div>
<div class="row" style="justify-content:flex-start;gap:16px;flex-wrap:wrap;font-size:12px;margin-top:10px">
 <span style="display:flex;align-items:center;gap:6px"><span style="width:10px;height:10px;border-radius:2px;background:var(--accent)"></span>Ritmo actual</span>
 <span style="display:flex;align-items:center;gap:6px"><span style="width:10px;height:10px;border-radius:2px;background:var(--accent);opacity:.4"></span>Mitad del ritmo (escenario realista)</span></div>
<div class="charts" style="margin:8px 0 0">
 <div><div class="lbl">Arrancando con $25.000</div><div class="chart"><canvas id="fc25" role="img" aria-label="Forecast de capital a 1, 3 y 6 meses arrancando con 25.000 dólares"></canvas></div></div>
 <div><div class="lbl">Arrancando con $50.000</div><div class="chart"><canvas id="fc50" role="img" aria-label="Forecast de capital a 1, 3 y 6 meses arrancando con 50.000 dólares"></canvas></div></div>
</div>
<div class="tbl" style="margin-top:12px"><table>
<thead><tr><th>Capital inicial</th><th>Escenario</th><th class="n">1 mes</th><th class="n">3 meses</th><th class="n">6 meses</th></tr></thead>
<tbody id="fcRows"></tbody></table></div>
<div class="note">Proyección: supone que el rendimiento diario de todo el historial se repite cada día hábil (21 por mes), con la ganancia reinvertida. Con pocos trades es una estimación muy inestable. Por encima de ~$150–200k la liquidez de acciones de $10–15 empieza a empeorar los fills y el crecimiento compuesto deja de escalar igual.</div></div>
</div>
</main>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js"></script>
<script>
const D=__DATA__;
const MES=['enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre'];
const css=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const money=v=>(v<0?'-':v>0?'+':'')+'$'+Math.abs(v).toLocaleString('es-AR',{maximumFractionDigits:0});
const usd=v=>'$'+v.toLocaleString('es-AR',{minimumFractionDigits:2,maximumFractionDigits:2});
const pct=v=>(v>0?'+':'')+v.toFixed(2)+'%';
const dmy=s=>s.slice(8,10)+'/'+s.slice(5,7);
const monday=s=>{const d=new Date(s+'T12:00:00');d.setDate(d.getDate()-((d.getDay()+6)%7));return d.toISOString().slice(0,10)};
const friday=m=>{const d=new Date(m+'T12:00:00');d.setDate(d.getDate()+4);return d.toISOString().slice(0,10)};
/* Cuenta elegida: paper (capital virtual), real (equity real desde D.live.from) o comparacion */
[D.trades,D.live.trades,D.reddit.trades].forEach(A=>A.forEach(t=>{t.w=monday(t.d);t.m=t.d.slice(0,7)}));
let ACCT='paper';try{const a=localStorage.getItem('dtAcct');if(['paper','live','cmp','reddit','man','ross'].includes(a))ACCT=a}catch(e){}
let INIT=D.initial,ALL=D.trades,weeks=[],months=[],SETUPS=[],on=new Set(),fcN=1;
const SNAME={'N/D':'Sin setup'};
let S=[],cum=D.initial;
function build(){let c=INIT;S=ALL.filter(t=>on.has(t.setup));S.forEach(t=>{t.before=c;c+=t.pnl;t.after=c});cum=c}
const stEl=document.getElementById('setups');
/* Filtro por setup: recalcula el capital como si solo se hubieran operado los setups activos */
function drawSetups(){stEl.innerHTML=SETUPS.map(s=>{const n=ALL.filter(t=>t.setup===s).length;return `<button data-s="${s}" class="${on.has(s)?'on':''}" aria-pressed="${on.has(s)}">${SNAME[s]||s} <span style="opacity:.7">${n}</span></button>`}).join('')}
stEl.onclick=e=>{const b=e.target.closest('button');if(!b)return;const s=b.dataset.s;if(on.has(s)){if(on.size===1)return;on.delete(s)}else on.add(s);
 try{localStorage.setItem('dtSetups',JSON.stringify([...on]))}catch(e){}drawSetups();build();render();fcUpdate()};
const wName=w=>'Semana '+dmy(w)+' – '+dmy(friday(w)),mName=m=>MES[+m.slice(5,7)-1]+' '+m.slice(0,4);
const sel=document.getElementById('period');
function initAcct(){
 const live=ACCT==='live',rd=ACCT==='reddit';INIT=rd?D.reddit.initial:live?D.live.initial:D.initial;ALL=rd?D.reddit.trades:live?D.live.trades:D.trades;
 weeks=[...new Set(ALL.map(t=>t.w))];months=[...new Set(ALL.map(t=>t.m))];
 SETUPS=['VWAP','HOD','ORB','N/D'].filter(s=>ALL.some(t=>t.setup===s)).concat([...new Set(ALL.map(t=>t.setup))].filter(s=>!['VWAP','HOD','ORB','N/D'].includes(s)));
 on=new Set(SETUPS);
 try{const s=JSON.parse(localStorage.getItem('dtSetups')||'null');if(Array.isArray(s)){const v=s.filter(x=>SETUPS.includes(x));if(v.length)on=new Set(v)}}catch(e){}
 const prev=sel.value;
 sel.innerHTML='<option value="all">Todo desde el inicio</option><optgroup label="Por semana">'+weeks.slice().reverse().map(w=>`<option value="w:${w}">${wName(w)}</option>`).join('')+'</optgroup><optgroup label="Por mes">'+months.slice().reverse().map(m=>`<option value="m:${m}">${mName(m)}</option>`).join('')+'</optgroup>';
 let s=prev;try{s=prev||localStorage.getItem('dtPeriod')}catch(e){}
 if(s&&[...sel.options].some(o=>o.value===s))sel.value=s;
 fcN=ALL.length?wdays(ALL[0].d,ALL[ALL.length-1].d):1;
}
let by='w',eq,pc;
function pick(){const v=sel.value;if(v==='all')return S;const[k,x]=v.split(':');return S.filter(t=>(k==='w'?t.w:t.m)===x)}
function startOf(){const v=sel.value;if(v==='all')return INIT;const[k,x]=v.split(':');const p=S.filter(t=>(k==='w'?t.w:t.m)<x);return p.length?p[p.length-1].after:INIT}
function setTxt(id,txt,cls){const e=document.getElementById(id);e.textContent=txt;e.classList.remove('up','down');if(cls)e.classList.add(cls)}
function render(){
 const T=pick(),start=T.length?T[0].before:startOf(),pnl=T.reduce((a,t)=>a+t.pnl,0),end=start+pnl;
 const BE_R=0.05,W=T.filter(t=>t.r>=BE_R),L=T.filter(t=>t.r<=-BE_R),nBE=T.length-W.length-L.length,days=new Set(T.map(t=>t.d)).size,R=T.reduce((a,t)=>a+t.r,0);
 const sgn=v=>v>0?'up':v<0?'down':'';
 const off=SETUPS.filter(s=>!on.has(s));
 document.getElementById('sub').innerHTML=(sel.value==='all'&&ALL.length?'Desde el '+dmy(ALL[0].d)+' · ':'')+(ACCT==='live'?'Cuenta real · equity inicial ':ACCT==='reddit'?'Bot Reddit (shorts gap y caída) · paper PA34IWQOLVVB · capital virtual ':'Jarvis (longs) · inversión inicial ')+usd(INIT)+' · actualizado '+D.generated;
 const fn=document.getElementById('fltNote');fn.hidden=!off.length;
 fn.textContent=off.length?'Simulación sin '+off.map(s=>SNAME[s]||s).join(', ')+': el capital se recalcula como si esos trades no se hubieran hecho.':'';
 setTxt('cap',usd(end));setTxt('capStart',usd(start));setTxt('pnl',money(pnl),sgn(pnl));
 setTxt('nTrades',T.length);setTxt('nWin',W.length+' ('+(T.length?Math.round(W.length/T.length*100):0)+'%)');setTxt('nLoss',L.length+' ('+(T.length?Math.round(L.length/T.length*100):0)+'%)'+(nBE?' · '+nBE+(nBE===1?' empate':' empates'):''));
 document.getElementById('wlBar').innerHTML=T.length?`<span style="width:${W.length/T.length*100}%;background:var(--up)"></span><span style="width:${nBE/T.length*100}%;background:var(--muted)"></span><span style="width:${L.length/T.length*100}%;background:var(--down)"></span>`:'';
 const dly=days?pnl/days:0;setTxt('daily',money(dly),sgn(dly));setTxt('days',days);
 setTxt('rtot',(R>0?'+':'')+R.toFixed(2)+'R / '+(T.length?(R/T.length>0?'+':'')+(R/T.length).toFixed(2)+'R':'–'));
 setTxt('pct',pct(start?pnl/start*100:0),sgn(pnl));
 const b=T.reduce((a,t)=>!a||t.r>a.r?t:a,null),w=T.reduce((a,t)=>!a||t.r<a.r?t:a,null);
 setTxt('best',b?b.tk+' '+dmy(b.d)+' ('+(b.r>0?'+':'')+b.r.toFixed(2)+'R)':'–');setTxt('worst',w?w.tk+' '+dmy(w.d)+' ('+(w.r>0?'+':'')+w.r.toFixed(2)+'R)':'–');
 const R2=v=>(v>0?'+':'')+v.toFixed(2)+'R';
 const dm=new Map();T.forEach(t=>{const x=dm.get(t.d)||{d:t.d,pnl:0,r:0,n:0};x.pnl+=t.pnl;x.r+=t.r;x.n++;dm.set(t.d,x)});
 const DY=[...dm.values()],ext=(A,f)=>A.reduce((a,x)=>!a||f(x,a)?x:a,null);
 const bd=ext(DY,(x,a)=>x.pnl>a.pnl),wd=ext(DY,(x,a)=>x.pnl<a.pnl),bt=ext(T,(x,a)=>x.pnl>a.pnl),wt=ext(T,(x,a)=>x.pnl<a.pnl);
 const fill=(p,o,lbl)=>{if(!o){setTxt(p+'V','–');setTxt(p+'D','Sin trades');setTxt(p+'R','');return}
  setTxt(p+'V',money(o.pnl)+(o.scaled?'*':''),sgn(o.pnl));setTxt(p+'D',lbl(o));setTxt(p+'R',R2(o.r),sgn(o.r))};
 fill('bd',bd,o=>dmy(o.d)+' · '+o.n+(o.n===1?' trade':' trades'));fill('wd',wd,o=>dmy(o.d)+' · '+o.n+(o.n===1?' trade':' trades'));
 fill('bt',bt,o=>o.tk+' '+dmy(o.d)+' · '+o.setup);fill('wt',wt,o=>o.tk+' '+dmy(o.d)+' · '+o.setup);
 document.getElementById('rows').innerHTML=T.slice().reverse().map(t=>`<tr><td>${dmy(t.d)}</td><td>${t.tk}</td><td>${t.setup}</td><td class="n ${sgn(t.r)}">${t.r>0?'+':''}${t.r.toFixed(2)}</td><td class="n ${sgn(t.pnl)}">${money(t.pnl)}${t.scaled?'*':''}</td><td class="xc">${t.sc||'–'}</td><td class="xc" style="white-space:normal;min-width:160px">${t.cat||'–'}</td><td class="xr n">${t.e||''}${t.t?' · '+t.t:''}</td><td>${t.exit}</td></tr>`).join('');
 const rdv=ACCT==='reddit';document.querySelectorAll('.xr').forEach(e=>e.hidden=!rdv);
 document.getElementById('note').textContent=T.some(t=>t.scaled)?'* Trades anteriores al 29/10: se operaron sobre el equity real (~$99k) y su P&L está escalado a $25.000 para que sea comparable.':'';
 renderShadow(pnl,sgn);renderReddit(pnl,sgn);
 charts(T);try{localStorage.setItem('dtPeriod',sel.value)}catch(e){}
}
/* HOD en sombra: no operados desde shadow_from; resultado simulado por sombra_eval.py */
function renderShadow(realPnl,sgn){
 const card=document.getElementById('shCard');card.hidden=ACCT!=='paper'||(!D.shadow_on&&!(D.shadow||[]).length);if(card.hidden)return;
 const v=sel.value,[k,x]=v.split(':');
 const SH=(D.shadow||[]).map(t=>({...t,w:monday(t.d),m:t.d.slice(0,7)})).filter(t=>v==='all'||(k==='w'?t.w:t.m)===x);
 const F=SH.filter(t=>t.r!==null),pnl=F.reduce((a,t)=>a+t.pnl,0),R=F.reduce((a,t)=>a+t.r,0),W=F.filter(t=>t.pnl>0).length;
 setTxt('shSub',SH.length?SH.length+(SH.length===1?' señal registrada':' señales registradas')+' en el periodo':'Todavía no hay señales en sombra en este periodo.');
 setTxt('shPnl',F.length?money(pnl):'–',sgn(pnl));setTxt('shR',F.length?(R>0?'+':'')+R.toFixed(2)+'R':'–',sgn(R));
 setTxt('shN',SH.length?F.length+' de '+SH.length:'0');setTxt('shW',W);setTxt('shL',F.length-W);
 setTxt('shTot',money(realPnl+pnl),sgn(realPnl+pnl));setTxt('shReal',money(realPnl),sgn(realPnl));
 document.getElementById('shRows').innerHTML=SH.slice().reverse().map(t=>`<tr><td>${dmy(t.d)}</td><td>${t.tk}</td><td>${t.setup}</td><td>${t.fill_t||'–'}</td><td class="n">${t.base!==''&&t.base!=null?t.base+' min':'–'}</td><td class="n ${t.r===null?'':sgn(t.r)}">${t.r===null?'–':(t.r>0?'+':'')+t.r.toFixed(2)}</td><td class="n ${t.pnl===null?'':sgn(t.pnl)}">${t.pnl===null?'–':money(t.pnl)}</td><td>${t.exit}${t.freno?' · en real lo frenaba: '+t.freno:''}</td></tr>`).join('');
}
/* Reddit: manuales de Lean (aparte del bot) y senales en sombra por gap QQQ */
function renderReddit(botPnl,sgn){
 const card=document.getElementById('rdCard');card.hidden=ACCT!=='reddit';if(card.hidden)return;
 const v=sel.value,[k,x]=v.split(':'),inP=t=>v==='all'||(k==='w'?monday(t.d):t.d.slice(0,7))===x;
 const M=D.reddit.manual.filter(inP),SH=D.reddit.shadow.filter(inP),F=SH.filter(t=>t.pnl!=null);
 const mp=M.reduce((a,t)=>a+t.pnl,0),sp=F.reduce((a,t)=>a+t.pnl,0);
 setTxt('rdMan',M.length?money(mp):'–',sgn(mp));setTxt('rdManN',M.length+(M.length===1?' trade':' trades'));
 setTxt('rdAll',money(botPnl+mp),sgn(botPnl+mp));setTxt('rdBot',money(botPnl),sgn(botPnl));
 setTxt('rdSh',F.length?money(sp):SH.length?'Sin evaluar':'–',F.length?sgn(sp):'');setTxt('rdShN',SH.length+(F.length?' · '+F.length+' simuladas':''));
 const rowsM=M.map(t=>({d:t.d,h:`<td>Manual</td><td>${t.tk}</td><td>${t.lado} ${t.q} · ${t.e} → ${t.x}</td><td class="n">–</td><td class="n ${sgn(t.pnl)}">${money(t.pnl)}</td><td style="white-space:normal;min-width:240px">${t.nota}</td>`}));
 const rowsS=SH.map(t=>({d:t.d,h:`<td>Sombra gap</td><td>${t.tk}</td><td>Retest ${t.t} ET · gap QQQ ${t.gap}%</td><td class="n ${t.r==null?'':sgn(t.r)}">${t.r==null?'–':(t.r>0?'+':'')+t.r.toFixed(2)}</td><td class="n ${t.pnl==null?'':sgn(t.pnl)}">${t.pnl==null?'–':money(t.pnl)}</td><td>${t.exit}</td>`}));
 const all=rowsM.concat(rowsS).sort((a,b)=>b.d.localeCompare(a.d));
 document.getElementById('rdRows').innerHTML=all.length?all.map(r=>`<tr><td>${dmy(r.d)}</td>${r.h}</tr>`).join(''):'<tr><td colspan="7" class="sub">Nada en el periodo</td></tr>';
}
function charts(T){
 const ink=css('--ink2'),mut=css('--muted'),grid=css('--grid'),acc=css('--accent'),up=css('--up'),dn=css('--down');
 const base={responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{x:{grid:{display:false},ticks:{color:mut,autoSkip:true,maxRotation:0}},y:{grid:{color:grid},border:{display:false},ticks:{color:mut}}}};
 const pts=[{x:'Inicio',y:T.length?T[0].before:startOf()}].concat(T.map(t=>({x:t.tk+' '+dmy(t.d),y:+t.after.toFixed(2)})));
 eq&&eq.destroy();eq=new Chart(document.getElementById('eqChart'),{type:'line',data:{labels:pts.map(p=>p.x),datasets:[{data:pts.map(p=>p.y),borderColor:acc,backgroundColor:acc+'1a',fill:true,borderWidth:2,pointRadius:3,pointBackgroundColor:acc,tension:0}]},
  options:{...base,interaction:{mode:'index',intersect:false},plugins:{legend:{display:false},tooltip:{callbacks:{label:i=>usd(i.raw)}}},scales:{...base.scales,y:{...base.scales.y,ticks:{color:mut,callback:v=>'$'+v.toLocaleString('es-AR')}}}}});
 const keys=by==='w'?weeks:months,cur=sel.value==='all'?null:sel.value.split(':');
 const vals=keys.map(k=>{const g=S.filter(t=>(by==='w'?t.w:t.m)===k);return g.length?g.reduce((a,t)=>a+t.pnl,0)/g[0].before*100:0});
 const hi=k=>!cur||(cur[0]===by&&cur[1]===k)||(cur[0]!==by&&ALL.some(t=>(by==='w'?t.w:t.m)===k&&(cur[0]==='w'?t.w:t.m)===cur[1]));
 pc&&pc.destroy();pc=new Chart(document.getElementById('pctChart'),{type:'bar',data:{labels:keys.map(k=>by==='w'?dmy(k)+'–'+dmy(friday(k)):mName(k)),datasets:[{data:vals.map(v=>+v.toFixed(2)),backgroundColor:keys.map((k,i)=>(vals[i]>=0?up:dn)+(hi(k)?'':'55')),borderRadius:4,maxBarThickness:36}]},
  options:{...base,plugins:{legend:{display:false},tooltip:{callbacks:{label:i=>pct(i.raw)}}},scales:{...base.scales,y:{...base.scales.y,ticks:{color:mut,callback:v=>v+'%'}}}}});
 dayChart();
}
/* Ganancia por dia: dias habiles de la semana o del mes de referencia; sin trades = $0 */
let dayBy='w',dc;
const DIAS=['Dom','Lun','Mar','Mié','Jue','Vie','Sáb'];
const iso=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
function dayChart(){
 const mut=css('--muted'),grid=css('--grid'),up=css('--up'),dn=css('--down');
 const v=sel.value,last=ALL[ALL.length-1]||{w:monday(iso(new Date())),m:iso(new Date()).slice(0,7)};
 let ref;  /* semana (lunes) o mes (yyyy-mm) a mostrar */
 if(v==='all')ref=dayBy==='w'?last.w:last.m;
 else{const[k,x]=v.split(':');ref=dayBy==='w'?(k==='w'?x:(S.filter(t=>t.m===x).pop()||{w:monday(x+'-01')}).w):(k==='m'?x:friday(x).slice(0,7))}
 const days=[],today=iso(new Date());
 if(dayBy==='w'){const d=new Date(ref+'T12:00:00');for(let i=0;i<5;i++){days.push(iso(d));d.setDate(d.getDate()+1)}}
 else{const d=new Date(ref+'-01T12:00:00');while(iso(d).slice(0,7)===ref){const k=d.getDay();if(k&&k<6&&iso(d)<=today)days.push(iso(d));d.setDate(d.getDate()+1)}}
 const agg=days.map(day=>{const g=S.filter(t=>t.d===day);return{day,n:g.length,pnl:g.reduce((a,t)=>a+t.pnl,0),tk:g.map(t=>t.tk).join(', ')}});
 document.getElementById('dayLbl').textContent=dayBy==='w'?wName(ref):mName(ref);
 dc&&dc.destroy();dc=new Chart(document.getElementById('dayChart'),{type:'bar',
  data:{labels:agg.map(a=>{const d=new Date(a.day+'T12:00:00');return DIAS[d.getDay()]+' '+dmy(a.day)}),
   datasets:[{data:agg.map(a=>+a.pnl.toFixed(2)),backgroundColor:agg.map(a=>a.pnl>0?up:a.pnl<0?dn:grid),borderRadius:4,maxBarThickness:48,minBarLength:3}]},
  options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false},tooltip:{callbacks:{
    label:i=>money(agg[i.dataIndex].pnl),
    afterLabel:i=>{const a=agg[i.dataIndex];return a.n?a.n+(a.n===1?' trade: ':' trades: ')+a.tk:'Sin trades'}}}},
   scales:{x:{grid:{display:false},ticks:{color:mut,autoSkip:true,maxRotation:0}},y:{grid:{color:grid},border:{display:false},ticks:{color:mut,callback:v=>money(v)}}}}});
}
const dW=document.getElementById('dayW'),dM=document.getElementById('dayM');
dW.onclick=()=>{dayBy='w';dW.className='on';dM.className='';dayChart()};
dM.onclick=()=>{dayBy='m';dM.className='on';dW.className='';dayChart()};
const wdays=(a,b)=>{let n=0;const d=new Date(a+'T12:00:00'),e=new Date(b+'T12:00:00');for(;d<=e;d.setDate(d.getDate()+1)){const k=d.getDay();if(k&&k<6)n++}return n};
const FCH=[['1 mes',21],['3 meses',63],['6 meses',126]];
let fcLr=0;
const fcVal=(c,lr,days)=>c*Math.exp(lr*days);
function fcUpdate(){
 fcLr=Math.log(cum/INIT)/fcN;
 document.getElementById('fcRate').textContent=`Ritmo actual: ${pct((cum/INIT-1)*100)} en ${fcN} días hábiles = ${((Math.exp(fcLr)-1)*100).toFixed(2)}% por día. Mitad del ritmo: ${((Math.exp(fcLr/2)-1)*100).toFixed(2)}% por día.`;
 document.getElementById('fcRows').innerHTML=[25000,50000].flatMap(c=>[['Ritmo actual',fcLr],['Mitad del ritmo',fcLr/2]].map(([n,lr])=>`<tr><td>${usd(c)}</td><td>${n}</td>${FCH.map(([,d])=>{const v=fcVal(c,lr,d);return `<td class="n">${usd(Math.round(v))} <span class="${v>=c?'up':'down'}">(${money(v-c)})</span></td>`}).join('')}</tr>`)).join('');
 fcDraw();
}
let fcc={};
function fcDraw(){
 const mut=css('--muted'),grid=css('--grid'),acc=css('--accent');
 [['fc25',25000],['fc50',50000]].forEach(([id,c])=>{
  fcc[id]&&fcc[id].destroy();
  fcc[id]=new Chart(document.getElementById(id),{type:'bar',data:{labels:FCH.map(h=>h[0]),datasets:[
   {label:'Ritmo actual',data:FCH.map(([,d])=>Math.round(fcVal(c,fcLr,d))),backgroundColor:acc,borderRadius:4,maxBarThickness:28},
   {label:'Mitad del ritmo',data:FCH.map(([,d])=>Math.round(fcVal(c,fcLr/2,d))),backgroundColor:acc+'66',borderRadius:4,maxBarThickness:28}]},
   options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false},tooltip:{callbacks:{label:i=>i.dataset.label+': '+usd(i.raw)+' ('+money(i.raw-c)+')'}}},
    scales:{x:{grid:{display:false},ticks:{color:mut}},y:{beginAtZero:true,grid:{color:grid},border:{display:false},ticks:{color:mut,callback:v=>'$'+(v/1000).toLocaleString('es-AR')+'k'}}}}});
 });
}
const bw=document.getElementById('byW'),bm=document.getElementById('byM');
bw.onclick=()=>{by='w';bw.className='on';bm.className='';document.getElementById('byLbl').textContent='semana';charts(pick())};
bm.onclick=()=>{by='m';bm.className='on';bw.className='';document.getElementById('byLbl').textContent='mes';charts(pick())};
/* Comparacion paper vs real, señal por señal (D.cmp) */
function renderCmp(){
 const sgn=v=>v>0?'up':v<0?'down':'',px=v=>v==null?'–':v.toFixed(2);
 const C=D.cmp,L=D.live.trades,P=D.trades.filter(t=>t.d>=D.live.from);
 const lp=L.reduce((a,t)=>a+t.pnl,0),pp=P.reduce((a,t)=>a+t.pnl,0),pStart=D.trades.filter(t=>t.d<D.live.from).reduce((a,t)=>a+t.pnl,D.initial);
 document.getElementById('sub').textContent='Desde el '+dmy(D.live.from)+' · misma señal en paper y en la cuenta real · actualizado '+D.generated;
 setTxt('cRealPnl',money(lp),sgn(lp));setTxt('cRealCap',usd(D.live.initial+lp));setTxt('cRealN',L.length);
 setTxt('cPapPnl',money(pp),sgn(pp));setTxt('cPapCap',usd(pStart+pp));setTxt('cPapN',P.length);
 const miss=C.filter(c=>c.p&&c.p.pnl!=null&&!(c.l&&c.l.pnl!=null)),mp=miss.reduce((a,c)=>a+c.p.pnl,0);
 setTxt('cMiss',miss.length+(miss.length===1?' señal':' señales'));setTxt('cMissPnl',money(mp),sgn(mp));
 const both=C.filter(c=>c.p&&c.l&&c.p.pnl!=null&&c.l.pnl!=null);
 const dE=both.reduce((a,c)=>a+(c.l.fill-c.p.fill),0)/(both.length||1),dX=both.reduce((a,c)=>a+(c.l.exit-c.p.exit),0)/(both.length||1),net=dX-dE;
 setTxt('cSlip',both.length?(net>=0?'+':'-')+'$'+Math.abs(net).toFixed(3)+' por acción':'–',both.length?sgn(net):'');
 setTxt('cSlipES',both.length?(dE>=0?'+':'')+dE.toFixed(3)+' / '+(dX>=0?'+':'')+dX.toFixed(3):'–');
 const what=c=>c.l&&c.l.pnl!=null?'Entró · '+c.l.motivo:c.l?(c.l.motivo||'Sin fill')+(c.nota?' · '+c.nota:''):(c.nota||'No se preparó');
 document.getElementById('cRows').innerHTML=C.slice().reverse().map(c=>{
  const pr=c.p&&c.p.fill!=null?px(c.p.fill)+' → '+px(c.p.exit):(c.p?'Sin fill':'–'),lr=c.l&&c.l.fill!=null?px(c.l.fill)+' → '+px(c.l.exit):'–';
  const d=c.p&&c.l&&c.p.pnl!=null&&c.l.pnl!=null?(c.l.exit-c.l.fill)-(c.p.exit-c.p.fill):null;
  return `<tr><td>${dmy(c.d)}</td><td>${c.t}</td><td>${c.tk}</td><td>${c.setup}</td><td class="n">${pr}</td><td class="n ${c.p&&c.p.pnl!=null?sgn(c.p.pnl):''}">${c.p&&c.p.pnl!=null?money(c.p.pnl):'–'}</td><td class="n">${lr}</td><td class="n ${c.l&&c.l.pnl!=null?sgn(c.l.pnl):''}">${c.l&&c.l.pnl!=null?money(c.l.pnl):'–'}</td><td class="n ${d==null?'':sgn(d)}">${d==null?'–':(d>=0?'+':'-')+'$'+Math.abs(d).toFixed(3)}</td><td style="white-space:normal;min-width:240px">${what(c)}</td></tr>`}).join('');
}
/* Mis trades manuales en la cuenta Reddit (D.reddit.manual) */
let mc,mb;
function renderMan(){
 const sgn=v=>v>0?'up':v<0?'down':'';
 const M=D.reddit.manual.slice().sort((a,b)=>(a.d+a.te).localeCompare(b.d+b.te));
 document.getElementById('sub').textContent='Cuenta paper Reddit PA34IWQOLVVB · trades hechos a mano · actualizado '+D.generated;
 const tot=M.reduce((a,t)=>a+t.pnl,0),W=M.filter(t=>t.pnl>0),L=M.filter(t=>t.pnl<0),n=M.length;
 setTxt('mPnl',money(tot),sgn(tot));setTxt('mN',n);setTxt('mAvg',n?money(tot/n):'–',sgn(tot));
 setTxt('mWin',n?W.length+' de '+n+' ('+Math.round(W.length/n*100)+'%)':'–');
 document.getElementById('mBar').innerHTML=n?`<span style="width:${W.length/n*100}%;background:var(--up)"></span><span style="width:${(n-W.length-L.length)/n*100}%;background:var(--muted)"></span><span style="width:${L.length/n*100}%;background:var(--down)"></span>`:'';
 const ext=f=>M.reduce((a,t)=>!a||f(t,a)?t:a,null),b=ext((t,a)=>t.pnl>a.pnl),w=ext((t,a)=>t.pnl<a.pnl);
 setTxt('mBest',b?b.tk+' '+dmy(b.d)+' '+money(b.pnl):'–',b?sgn(b.pnl):'');setTxt('mWorst',w?w.tk+' '+dmy(w.d)+' '+money(w.pnl):'–',w?sgn(w.pnl):'');
 const P=M.filter(t=>t.pct!=null),ap=P.length?P.reduce((a,t)=>a+t.pct,0)/P.length:0;setTxt('mPct',P.length?pct(ap):'–',sgn(ap));
 const Dd=M.filter(t=>t.dur!=null);setTxt('mDur',Dd.length?(Dd.reduce((a,t)=>a+t.dur,0)/Dd.length).toFixed(1)+' min':'–');
 setTxt('mCap',n?usd(M.reduce((a,t)=>a+t.q*t.e,0)/n):'–');
 const days=new Set(M.map(t=>t.d)),bot=D.reddit.trades.filter(t=>days.has(t.d)).reduce((a,t)=>a+t.pnl,0);
 setTxt('mVs',money(tot-bot),sgn(tot-bot));setTxt('mMine',money(tot),sgn(tot));setTxt('mBot',money(bot),sgn(bot));
 document.getElementById('mRows').innerHTML=M.slice().reverse().map(t=>`<tr><td>${dmy(t.d)}</td><td>${t.tk}</td><td>${t.lado}</td><td class="n">${t.q}</td><td class="n">${(+t.e).toFixed(2)} · ${t.te}</td><td class="n">${(+t.x).toFixed(2)} · ${t.tx}</td><td class="n">${t.dur!=null?t.dur+' min':'–'}</td><td class="n ${sgn(t.pct)}">${t.pct!=null?pct(t.pct):'–'}</td><td class="n ${sgn(t.pnl)}">${money(t.pnl)}</td><td style="white-space:normal;min-width:220px">${t.cat||'–'}</td><td>${t.sabia==='Si'?'Sí':t.sabia||'–'}</td><td style="white-space:normal;min-width:220px">${t.como||'–'}</td></tr>`).join('')||'<tr><td colspan="12" class="sub">Todavía no hay trades manuales</td></tr>';
 const mut=css('--muted'),grid=css('--grid'),acc=css('--accent'),up=css('--up'),dn=css('--down');
 let c=0;const pts=[{x:'Inicio',y:0}].concat(M.map(t=>({x:t.tk+' '+dmy(t.d),y:+(c+=t.pnl).toFixed(2)})));
 const sc={x:{grid:{display:false},ticks:{color:mut,autoSkip:true,maxRotation:0}},y:{grid:{color:grid},border:{display:false},ticks:{color:mut,callback:v=>money(v)}}};
 mc&&mc.destroy();mc=new Chart(document.getElementById('manChart'),{type:'line',data:{labels:pts.map(p=>p.x),datasets:[{data:pts.map(p=>p.y),borderColor:acc,backgroundColor:acc+'1a',fill:true,borderWidth:2,pointRadius:3,pointBackgroundColor:acc,tension:0}]},
  options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false},tooltip:{callbacks:{label:i=>money(i.raw)}}},scales:sc}});
 mb&&mb.destroy();mb=new Chart(document.getElementById('manBars'),{type:'bar',data:{labels:M.map(t=>t.tk+' '+dmy(t.d)),datasets:[{data:M.map(t=>+t.pnl.toFixed(2)),backgroundColor:M.map(t=>t.pnl>=0?up:dn),borderRadius:4,maxBarThickness:48}]},
  options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false},tooltip:{callbacks:{label:i=>money(i.raw),afterLabel:i=>{const t=M[i.dataIndex];return t.lado+' '+t.q+' acc · '+t.te+' → '+t.tx}}}},scales:sc}});
}
/* Sombra Ross (D.ross): versiones v2/v3 en vivo y replay, copias reales y comparacion con lo que opero Ross */
let rc,rd,RSON=null;
function renderRoss(){
 const sgn=v=>v>0?'up':v<0?'down':'',R=D.ross,MN=R.modes;
 const present=Object.keys(MN).filter(m=>R.trades.some(t=>t.mode===m));
 if(!RSON){RSON=new Set(present.filter(m=>m!=='replay IEX'));try{const s=JSON.parse(localStorage.getItem('dtRoss')||'null');if(Array.isArray(s)){const v=s.filter(x=>present.includes(x));if(v.length)RSON=new Set(v)}}catch(e){}}
 document.getElementById('sub').textContent='Sombra Ross Cameron (solo lectura) · riesgo $500 por trade · actualizado '+D.generated;
 const mEl=document.getElementById('rsModes');
 mEl.innerHTML=present.map(m=>{const n=R.trades.filter(t=>t.mode===m).length;return `<button data-m="${m}" class="${RSON.has(m)?'on':''}" aria-pressed="${RSON.has(m)}">${MN[m]} <span style="opacity:.7">${n}</span></button>`}).join('');
 mEl.onclick=e=>{const b=e.target.closest('button');if(!b)return;const m=b.dataset.m;if(RSON.has(m)){if(RSON.size===1)return;RSON.delete(m)}else RSON.add(m);try{localStorage.setItem('dtRoss',JSON.stringify([...RSON]))}catch(e){}renderRoss()};
 const ON=present.filter(m=>RSON.has(m)),T=R.trades.filter(t=>RSON.has(t.mode));
 const pal=[css('--accent'),css('--up'),css('--ink2'),css('--down'),css('--muted')],col=m=>pal[present.indexOf(m)%pal.length];
 document.getElementById('rsCards').innerHTML=ON.map(m=>{const X=R.trades.filter(t=>t.mode===m),p=X.reduce((a,t)=>a+t.pnl,0),rr=X.filter(t=>t.r!=null).reduce((a,t)=>a+t.r,0),w=X.filter(t=>t.pnl>0).length,days=new Set(X.map(t=>t.d)).size;
  return `<div class="card"><div class="lbl"><span style="display:inline-block;width:10px;height:10px;border-radius:2px;background:${col(m)};margin-right:6px"></span>${MN[m]}</div><div class="big ${sgn(p)}">${money(p)}</div><div class="row"><span>Trades · días</span><b>${X.length} · ${days}</b></div><div class="row"><span>Ganadores</span><b>${X.length?w+' ('+Math.round(w/X.length*100)+'%)':'–'}</b></div><div class="row"><span>R total / por trade</span><b>${m==='copia'?'–':(rr>0?'+':'')+rr.toFixed(2)+'R / '+(X.length?(rr/X.length>0?'+':'')+(rr/X.length).toFixed(2)+'R':'–')}</b></div></div>`}).join('');
 const days=[...new Set(T.map(t=>t.d))].sort(),mut=css('--muted'),grid=css('--grid');
 const sc={x:{grid:{display:false},ticks:{color:mut,autoSkip:true,maxRotation:0}},y:{grid:{color:grid},border:{display:false},ticks:{color:mut,callback:v=>money(v)}}};
 const ds=ON.map(m=>{let c=0;return{label:MN[m],data:days.map(d=>+(c+=R.trades.filter(t=>t.mode===m&&t.d===d).reduce((a,t)=>a+t.pnl,0)).toFixed(2)),borderColor:col(m),backgroundColor:col(m),borderWidth:2,pointRadius:3,tension:0}});
 if(window.Chart){rc&&rc.destroy();rc=new Chart(document.getElementById('rsChart'),{type:'line',data:{labels:days.map(dmy),datasets:ds},options:{responsive:true,maintainAspectRatio:false,interaction:{mode:'index',intersect:false},plugins:{legend:{display:false},tooltip:{callbacks:{label:i=>i.dataset.label+': '+money(i.raw)}}},scales:sc}})}
 document.getElementById('rsLegend').innerHTML=ON.map(m=>`<span style="display:flex;align-items:center;gap:6px"><span style="width:10px;height:10px;border-radius:2px;background:${col(m)}"></span>${MN[m]}</span>`).join('');
 const dd=ON.map(m=>({label:MN[m],data:days.map(d=>+R.trades.filter(t=>t.mode===m&&t.d===d).reduce((a,t)=>a+t.pnl,0).toFixed(2)),backgroundColor:col(m),borderRadius:3,maxBarThickness:28}));
 if(window.Chart){rd&&rd.destroy();rd=new Chart(document.getElementById('rsDays'),{type:'bar',data:{labels:days.map(dmy),datasets:dd},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false},tooltip:{callbacks:{label:i=>i.dataset.label+': '+money(i.raw)}}},scales:sc}})}
 const RR=R.real.filter(x=>x.tk!=='TOTAL'),rdays=[...new Set(RR.map(x=>x.d))].sort().reverse();
 const rossOf=(d,tk)=>{const x=RR.filter(y=>y.d===d&&y.tk===tk);return x.some(y=>y.acc==='Opero'||y.acc==='Scalps')?'Operó':x.some(y=>y.acc==='Evito')?'Evitó':''};
 document.getElementById('rsCmp').innerHTML=rdays.flatMap(d=>{const op=[...new Set(RR.filter(x=>x.d===d&&(x.acc==='Opero'||x.acc==='Scalps')).map(x=>x.tk))],ev=[...new Set(RR.filter(x=>x.d===d&&x.acc==='Evito').map(x=>x.tk))];
  const tot=R.real.find(x=>x.d===d&&x.tk==='TOTAL'),ms=ON.filter(m=>R.trades.some(t=>t.mode===m&&t.d===d));
  return (ms.length?ms:[null]).map((m,i)=>{const X=m?R.trades.filter(t=>t.mode===m&&t.d===d):[],tk=[...new Set(X.map(t=>t.tk))],p=X.reduce((a,t)=>a+t.pnl,0);
   return `<tr><td>${i?'':dmy(d)}</td><td>${i?'':op.join(', ')||'–'}</td><td>${i?'':ev.join(', ')||'–'}</td><td class="n ${tot&&tot.pnl!=null&&!i?sgn(tot.pnl):''}">${!i&&tot&&tot.pnl!=null?money(tot.pnl):''}</td><td>${m?MN[m]:'–'}</td><td>${m?tk.filter(x=>op.includes(x)).join(', ')||'–':'–'}</td><td class="${m&&tk.some(x=>ev.includes(x))?'down':''}">${m?tk.filter(x=>ev.includes(x)).join(', ')||'–':'–'}</td><td class="n ${m?sgn(p):''}">${m?money(p):'–'}</td></tr>`})}).join('')||'<tr><td colspan="8" class="sub">Todavía no hay días de Ross cargados</td></tr>';
 const px=v=>v==null?'–':(+v).toFixed(2);
 document.getElementById('rsRows').innerHTML=T.slice().reverse().map(t=>{const ro=rossOf(t.d,t.tk);return `<tr><td>${dmy(t.d)}</td><td>${MN[t.mode]}</td><td>${t.t}</td><td>${t.tk}</td><td class="n">${t.up?'+'+t.up+'%':'–'}</td><td class="n">${px(t.e)} → ${px(t.x)}</td><td>${t.exit}</td><td class="n ${t.r==null?'':sgn(t.r)}">${t.r==null?'–':(t.r>0?'+':'')+t.r.toFixed(2)}</td><td class="n ${sgn(t.pnl)}">${money(t.pnl)}</td><td class="${ro==='Operó'?'up':ro==='Evitó'?'down':''}">${ro||'–'}</td></tr>`}).join('')||'<tr><td colspan="10" class="sub">Sin trades</td></tr>';
}
const acEl=document.getElementById('acct');acEl.value=ACCT;
function applyAcct(){
 const cmp=ACCT==='cmp',man=ACCT==='man',ro=ACCT==='ross';document.getElementById('mainView').hidden=cmp||man||ro;document.getElementById('cmpCard').hidden=!cmp;
 document.getElementById('manCard').hidden=!man;document.getElementById('rossCard').hidden=!ro;document.getElementById('flt').hidden=cmp||man||ro;document.getElementById('fltNote').hidden=true;
 document.getElementById('ttl').textContent=cmp?'Paper vs real':ACCT==='live'?'Day trading real':ACCT==='reddit'?'Reddit (shorts) paper':man?'Mis trades manuales':ro?'Ross (sombra)':'Jarvis paper';
 if(cmp){renderCmp();return}
 if(man){renderMan();return}
 if(ro){renderRoss();return}
 initAcct();drawSetups();build();render();fcUpdate();
}
acEl.onchange=()=>{ACCT=acEl.value;try{localStorage.setItem('dtAcct',ACCT)}catch(e){}sel.value='';applyAcct()};
sel.onchange=render;applyAcct();
const reTheme=()=>{if(ACCT==='man')renderMan();else if(ACCT==='ross')renderRoss();else if(ACCT!=='cmp'){charts(pick());fcDraw()}};
matchMedia('(prefers-color-scheme: dark)').addEventListener('change',reTheme);
new MutationObserver(reTheme).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
</script>"""

if __name__ == "__main__":
    main()
