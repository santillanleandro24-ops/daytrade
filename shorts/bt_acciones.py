"""S14-S21 de shorts/PLAN.md: shorts en acciones (diarias 2018-2026, incluye deslistadas). SOLO LECTURA.
Universo por dia: cierre >= $5 y $vol promedio 20d >= $20M (con datos hasta el dia de senal). Entrada al cierre.
Resultado en % (ganancia del short) neto de 0.10% ida y vuelta + prestamo 3% anual. exQQQ = ganancia del short menos
la ganancia de shortear QQQ en la misma ventana (lo que queda despues de cubrir el mercado).
Si la accion deja de cotizar antes de la salida se usa el ultimo cierre disponible.
Uso: python -u shorts/bt_acciones.py [S14 S15 ...] -> reportes/shorts_acciones.txt"""
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comun as K  # noqa: E402
import datos as DT  # noqa: E402

COSTO, PREST = 0.001, 0.03
_ETB = None


def etb():
    global _ETB
    if _ETB is None:
        f = DT.C / "etb.pkl"
        if f.exists():
            _ETB = pickle.loads(f.read_bytes())
        else:
            import os
            base = os.environ[DT.DS.A.BASE_URL_VAR].rstrip("/")
            a = DT.DS.get(base + "/v2/assets", {"asset_class": "us_equity", "status": "all"})
            _ETB = {x["symbol"]: bool(x.get("easy_to_borrow")) for x in a}
            f.write_bytes(pickle.dumps(_ETB))
    return _ETB


class U:
    """arrays por accion + indicadores basicos; QQQ alineado por fecha."""

    def __init__(self):
        A = DT.acciones()
        E = DT.etfs()
        qd, *_, qc, _ = K.arr(E["QQQ"])
        self.q = dict(zip(qd, qc))
        self.S = {}
        for s, xs in A.items():
            if len(xs) < 80:
                continue
            d, o, h, l, c, v = K.arr(xs)
            dv = K.sma(c * v, 20)
            v20 = K.sma(v, 20)
            v20p = np.r_[np.nan, v20[:-1]]  # promedio de los 20 dias PREVIOS
            self.S[s] = dict(d=d, o=o, h=h, l=l, c=c, v=v, dv=dv, v20p=v20p)
        fechas = sorted({x for v in self.S.values() for x in v["d"]})
        self.fechas = [f for f in fechas if f in self.q]
        print("universo cargado", len(self.S), "acciones", len(self.fechas), "dias", flush=True)

    def liq(self, s, i):
        v = self.S[s]
        return v["c"][i] >= 5 and v["dv"][i] >= 2e7

    def trade(self, s, i, j, tag=""):
        """short al cierre i, cubre al cierre j (recortado al ultimo dato)."""
        v = self.S[s]
        j = min(j, len(v["c"]) - 1)
        if j <= i:
            return None
        e, x = v["c"][i], v["c"][j]
        r = (e - x) / e - COSTO - PREST * (j - i) / 252
        d0, d1 = v["d"][i], v["d"][j]
        ex = None
        if d0 in self.q and d1 in self.q:
            ex = r - (self.q[d0] - self.q[d1]) / self.q[d0]
        return (d0, s, r, j - i, ex)

    def trade_stop(self, s, i, dias, nivel):
        """short al cierre i; stop si un cierre supera nivel; si no, sale al cierre i+dias."""
        v = self.S[s]
        fin = min(i + dias, len(v["c"]) - 1)
        for j in range(i + 1, fin + 1):
            if v["c"][j] > nivel:
                return self.trade(s, i, j)
        return self.trade(s, i, fin)


def reporte(u, tr, nombre, out):
    K.resumen(tr, nombre, out)
    e = etb()
    sub = [t for t in tr if e.get(t[1])]
    K.resumen(sub, "   -> solo ETB hoy", out)


def s14(u, out):
    ev = []
    for s, v in u.S.items():
        o, h, l, c, vol = v["o"], v["h"], v["l"], v["c"], v["v"]
        cp, dvp = np.r_[np.nan, c[:-1]], np.r_[np.nan, v["dv"][:-1]]
        m = (cp >= 5) & (dvp >= 2e7) & (o / cp - 1 <= -0.05) & (vol >= 3 * v["v20p"])
        for i in np.nonzero(m)[0]:
            if 21 <= i < len(c) - 1 and v["d"][i] >= "2018-02-01":
                ev.append((s, i, (c[i] - l[i]) / max(h[i] - l[i], 1e-9) <= 0.3))
    for dias in (5, 10, 20):
        reporte(u, [t for t in (u.trade(s, i, i + dias) for s, i, _ in ev) if t], f"S14 gap <= -5% vol 3x, {dias} dias", out)
    reporte(u, [t for t in (u.trade(s, i, i + 10) for s, i, db in ev if db) if t], "S14 gap abajo + cierre debil, 10 dias", out)


def viernes(u):
    f = u.fechas
    return [f[i] for i in range(len(f) - 1) if np.datetime64(f[i + 1]) - np.datetime64(f[i]) > np.timedelta64(1, "D")]


def idx(u):
    if not hasattr(u, "_ix"):
        u._ix = {s: {x: k for k, x in enumerate(v["d"])} for s, v in u.S.items()}
    return u._ix


def ranking(u, fecha, clave, n, peor=True):
    ix = idx(u)
    rows = []
    for s, v in u.S.items():
        i = ix[s].get(fecha)
        if i is None or i < 130 or not u.liq(s, i):
            continue
        k = clave(v, i)
        if k is not None and k == k:
            rows.append((k, s, i))
    rows.sort(reverse=not peor)
    return rows[:n] if len(rows) >= 200 else []


def s15(u, out):
    vs = viernes(u)
    for n in (20, 10):
        tr = []
        for a in vs:
            if a < "2018-02-01":
                continue
            for _, s, i in ranking(u, a, lambda v, i: v["c"][i] / v["c"][i - 5] - 1, n):
                t = u.trade(s, i, i + 5)
                if t:
                    tr.append(t)
        reporte(u, tr, f"S15 {n} peores 5d, 1 semana", out)


def s16(u, out):
    f = u.fechas
    fm = [f[i] for i in range(len(f) - 1) if f[i][:7] != f[i + 1][:7]]
    tr = []
    for a in fm:
        if a < "2018-07-01":
            continue
        for _, s, i in ranking(u, a, lambda v, i: v["c"][i - 5] / v["c"][i - 126] - 1, 20):
            t = u.trade(s, i, i + 21)
            if t:
                tr.append(t)
    reporte(u, tr, "S16 20 peores momentum 6m (salteando 5d), 1 mes", out)


def s17(u, out):
    qd = sorted(u.q)
    qr = {qd[k]: u.q[qd[k]] / u.q[qd[k - 1]] - 1 for k in range(1, len(qd))}

    def beta(v, i):
        if i < 61:
            return None
        rs = v["c"][i - 59:i + 1] / v["c"][i - 60:i] - 1
        rq = np.array([qr.get(x, np.nan) for x in v["d"][i - 59:i + 1]])
        m = ~np.isnan(rq)
        if m.sum() < 50 or rq[m].var() == 0:
            return None
        return np.cov(rs[m], rq[m])[0, 1] / rq[m].var()
    tr = []
    for a in viernes(u):
        if a < "2018-04-01":
            continue
        for _, s, i in ranking(u, a, beta, 20, peor=False):
            t = u.trade(s, i, i + 5)
            if t:
                tr.append(t)
    reporte(u, tr, "S17 20 de beta mas alta (60d vs QQQ), 1 semana", out)


def s18(u, out):
    ev = []
    for s, v in u.S.items():
        o, h, c = v["o"], v["h"], v["c"]
        cp, dvp = np.r_[np.nan, c[:-1]], np.r_[np.nan, v["dv"][:-1]]
        base = pd.Series(c).rolling(5).min().shift(2).values  # min de c[i-6..i-2]
        m = (cp >= 5) & (dvp >= 2e7) & (cp / base - 1 >= 0.5) & (c < o) & (c < cp)
        for i in np.nonzero(m)[0]:
            if 25 <= i < len(c) - 1 and v["d"][i] >= "2018-02-01":
                ev.append((s, i, h[i - 5:i + 1].max()))
    for dias in (5, 10):
        reporte(u, [t for t in (u.trade_stop(s, i, dias, nv) for s, i, nv in ev) if t],
                f"S18 parabolico +50% en 5d, primer dia rojo, stop cierre > max corrida, {dias} dias", out)


def s19(u, out):
    for look in (20, 250):
        ev = []
        for s, v in u.S.items():
            o, h, l, c, vol = v["o"], v["h"], v["l"], v["c"], v["v"]
            nvs = pd.Series(h).rolling(look).max().shift(1).values
            m = (c >= 5) & (v["dv"] >= 2e7) & (h > nvs) & (c < nvs) & (c < o) & \
                ((c - l) / np.maximum(h - l, 1e-9) <= 0.3) & (vol >= 1.5 * v["v20p"])
            for i in np.nonzero(m)[0]:
                if look + 1 <= i < len(c) - 1 and v["d"][i] >= "2018-02-01":
                    ev.append((s, i, h[i]))
        reporte(u, [t for t in (u.trade_stop(s, i, 5, nv) for s, i, nv in ev) if t],
                f"S19 ruptura fallida maximo {look}d, stop cierre > maximo, 5 dias", out)


def s20(u, out):
    qd = sorted(u.q)
    qr = {qd[k]: u.q[qd[k]] / u.q[qd[k - 1]] - 1 for k in range(1, len(qd))}
    ev = []
    for s, v in u.S.items():
        c, vol = v["c"], v["v"]
        cp = np.r_[np.nan, c[:-1]]
        m = (c >= 5) & (v["dv"] >= 2e7) & (c / cp - 1 <= -0.02) & (vol >= 1.5 * v["v20p"])
        for i in np.nonzero(m)[0]:
            if 21 <= i < len(c) - 1 and v["d"][i] >= "2018-02-01" and qr.get(v["d"][i], 0) >= 0.01:
                ev.append((s, i))
    reporte(u, [t for t in (u.trade(s, i, i + 5) for s, i in ev) if t], "S20 debil (<= -2%) en dia fuerte de QQQ (>= +1%), 5 dias", out)


def s21(u, out):
    ev = []
    for s, v in u.S.items():
        o, c, vol = v["o"], v["c"], v["v"]
        cp, dvp = np.r_[np.nan, c[:-1]], np.r_[np.nan, v["dv"][:-1]]
        m = (cp >= 5) & (dvp >= 2e7) & (o / cp - 1 >= 0.05) & (c < o) & (c < cp) & (vol >= 3 * v["v20p"])
        for i in np.nonzero(m)[0]:
            if 21 <= i < len(c) - 1 and v["d"][i] >= "2018-02-01":
                ev.append((s, i))
    for dias in (5, 10):
        reporte(u, [t for t in (u.trade(s, i, i + dias) for s, i in ev) if t], f"S21 gap and crap diario, {dias} dias", out)


if __name__ == "__main__":
    pedidas = sys.argv[1:] or ["S14", "S15", "S16", "S17", "S18", "S19", "S20", "S21"]
    u = U()
    etb()
    out = []
    for nombre in pedidas:
        out.append(f"\n=== {nombre} ===")
        print(f"\n=== {nombre} ===", flush=True)
        globals()[nombre.lower()](u, out)
        (K.D / "reportes" / "shorts_acciones.txt").write_text("\n".join(out), encoding="utf-8")
