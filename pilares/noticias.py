"""Noticias de small caps desde los RSS publicos de PR Newswire y Business Wire (03/12/2026, pedido de Lean).
SOLO LECTURA. El feed de noticias de Alpaca casi no cubre small caps (dijo "No" en EZGO, QXL y GIXI, que tenian
noticia). GlobeNewswire bloquea la lectura automatica de su RSS (403): NO se usa (no saltear ese bloqueo).

- sondear(): baja los dos RSS y agrega los items nuevos a data/pilares/noticias/AAAA-MM-DD.csv
  (Hora ET de publicacion, Ticker, Fuente, Titular). Los tickers salen del texto "(Nasdaq: XXX)" / "(NYSE: XXX)".
  Los RSS solo traen los ultimos ~20-90 items: hay que sondear cada pocos minutos (vivo.py lo hace cada 2 min).
- noticia(sym, desde, hasta): ("Si", "HH:MM ET fuente: titular") si hubo noticia del ticker en ese rango.
Uso suelto: python -u pilares/noticias.py [TICKER ...]   (sondea una vez y muestra lo guardado hoy)
"""
import csv
import re
import sys
import xml.etree.ElementTree as ET_XML
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HERE = Path(__file__).resolve().parent
DIR = HERE.parent / "data" / "pilares" / "noticias"
ET = ZoneInfo("America/New_York")
FEEDS = {
    "PR Newswire": "https://www.prnewswire.com/rss/news-releases-list.rss",
    "Business Wire": "https://feed.businesswire.com/rss/home/?rss=G1QFDERJXkJeGVtRWA==",
}
UA = {"User-Agent": "openclaw-sombra-noticias/1.0"}
RX = re.compile(r"\((?:NASDAQ|Nasdaq|NYSE American|NYSE|NYSE MKT|OTC[A-Za-z]*|CBOE|Cboe)\s*(?:Capital Market|Global Market)?\s*:\s*"
                r"([A-Z]{1,5}(?:\.[A-Z])?)(?:\s*[,;]\s*[A-Za-z ]+:\s*[A-Z0-9.]+)*\)")
COLS = ["Hora ET", "Ticker", "Fuente", "Titular", "Link"]


def _archivo(d):
    return DIR / f"{d}.csv"


def _leer(d):
    f = _archivo(d)
    return list(csv.DictReader(f.open(encoding="utf-8"))) if f.exists() else []


def sondear():
    """Baja los RSS y guarda los items nuevos con ticker. Devuelve cuantos agrego. Nunca levanta excepcion."""
    nuevos = 0
    for fuente, url in FEEDS.items():
        try:
            r = requests.get(url, headers=UA, timeout=15)
            if r.status_code != 200:
                continue
            root = ET_XML.fromstring(r.content)
        except (requests.RequestException, ET_XML.ParseError):
            continue
        for it in root.iter("item"):
            tit = (it.findtext("title") or "").strip()
            desc = re.sub(r"<[^>]+>", " ", it.findtext("description") or "")
            link = (it.findtext("link") or "").strip()
            try:
                t = parsedate_to_datetime(it.findtext("pubDate")).astimezone(ET)
            except (TypeError, ValueError):
                continue
            syms = sorted(set(RX.findall(tit + " " + desc)))
            if not syms:
                continue
            d = t.date().isoformat()
            ya = {(x["Ticker"], x["Link"]) for x in _leer(d)}
            filas = [{"Hora ET": t.strftime("%H:%M:%S"), "Ticker": s, "Fuente": fuente, "Titular": tit[:200],
                      "Link": link} for s in syms if (s, link) not in ya]
            if filas:
                DIR.mkdir(parents=True, exist_ok=True)
                f = _archivo(d)
                nuevo = not f.exists()
                with f.open("a", newline="", encoding="utf-8") as fh:
                    w = csv.DictWriter(fh, COLS)
                    if nuevo:
                        w.writeheader()
                    w.writerows(filas)
                nuevos += len(filas)
    return nuevos


def noticia(sym, desde, hasta):
    """desde/hasta: datetime con zona. Busca en los archivos de los dias del rango."""
    d0, d1 = desde.astimezone(ET).date(), hasta.astimezone(ET).date()
    hits = []
    for f in sorted(DIR.glob("*.csv")) if DIR.exists() else []:
        if not (d0.isoformat() <= f.stem <= d1.isoformat()):
            continue
        for x in _leer(f.stem):
            if x["Ticker"] != sym:
                continue
            t = datetime.fromisoformat(f"{f.stem}T{x['Hora ET']}").replace(tzinfo=ET)
            if desde <= t <= hasta:
                hits.append((t, x))
    if not hits:
        return "No", ""
    t, x = hits[-1]
    return "Si", f"{t.strftime('%H:%M')} ET {x['Fuente']}: {x['Titular']}"[:160]


if __name__ == "__main__":
    n = sondear()
    hoy = datetime.now(timezone.utc).astimezone(ET).date().isoformat()
    filas = _leer(hoy)
    print(f"{n} items nuevos; {len(filas)} guardados hoy ({hoy})")
    for x in filas:
        if len(sys.argv) == 1 or x["Ticker"] in sys.argv[1:]:
            print(f"  {x['Hora ET']} {x['Ticker']:6} {x['Fuente']:13} {x['Titular'][:90]}")
