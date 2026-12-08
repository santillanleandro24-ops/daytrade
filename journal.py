"""Lectura/escritura de journal.csv y descartados.csv (compartido por order.py y manage.py).

Con --live usa journal_real.csv y descartados_real.csv (paper y real nunca se mezclan).
"""
import csv

from alpaca_common import HERE, LIVE

JOURNAL = HERE / ("journal_real.csv" if LIVE else "journal.csv")
DISCARDS = HERE / ("descartados_real.csv" if LIVE else "descartados.csv")
# Columnas del brief diario + las que usa manage.py (Order ID, Hora salida, Resultado R).
COLS = ["Fecha", "Ticker", "Setup", "Hora señal", "Hora orden", "Entrada plan", "Fill entrada", "Stop", "Target",
        "Acciones", "Precio salida", "Hora salida", "Resultado R", "Extendido", "Alerta fake BO", "Aprobado",
        "Motivo selección", "Motivo salida", "Salida según plan", "Sombra VWAP", "Order ID", "Puntaje", "Catalizador"]
# Desde 23/11: Puntaje 1-100 y Catalizador ("No" o "tipo: detalle", ej. "CEO: vuelve el CEO de NVDA"). Se mide a los 60 trades.
DISCARD_COLS = ["Fecha", "Hora", "Ticker", "Motivo"]
LEGACY = {"Fill": "Fill entrada"}


def read_rows():
    if not JOURNAL.exists():
        return []
    with JOURNAL.open(newline="", encoding="utf-8-sig") as fh:
        rows = []
        for r in csv.DictReader(fh):
            for old, new in LEGACY.items():
                if old in r and not r.get(new):
                    r[new] = r[old]
            rows.append({c: r.get(c) or "" for c in COLS})
        return rows


def write_rows(rows):
    with JOURNAL.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)


def append_row(row):
    rows = read_rows()
    rows.append({c: row.get(c, "") for c in COLS})
    write_rows(rows)


def append_discard(fecha, hora, ticker, motivo):
    new = not DISCARDS.exists()
    with DISCARDS.open("a", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=DISCARD_COLS)
        if new:
            w.writeheader()
        w.writerow({"Fecha": fecha, "Hora": hora, "Ticker": ticker, "Motivo": motivo})
