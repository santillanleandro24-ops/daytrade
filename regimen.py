"""Regimen de mercado del dia (solo informativo, NO cambia ninguna regla del bot).

HMM gaussiano de 3 estados (CALMO / NORMAL / NERVIOSO) entrenado con QQQ diario desde 2018
(retorno diario y log del rango alto-bajo). Con el cierre de ayer da la probabilidad de cada regimen
para hoy. Guarda una fila por dia en regimen_diario.csv para cruzarlo con el journal en la revision
de los 60 trades. Idea del 17/11 (articulo Alpaca Elite-Bot + analisis de dias ganadores/perdedores).

Uso: python -u regimen.py     (correrlo a las 08:00 CT, antes del escaneo)
"""
import csv
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import requests

from alpaca_common import DATA_URL, HERE, headers, load_env

CT = ZoneInfo("America/Chicago")
K = 3
NAMES = ["CALMO", "NORMAL", "NERVIOSO"]
OUT = HERE / "regimen_diario.csv"
# Resultado del analisis 22/10-17/11 (paper, $ escalado como el dashboard), para dar contexto:
HISTORIA = {"CALMO": "2 dias, +$1/trade (pocos datos)",
            "NORMAL": "7 dias, 9 de 10 ganadores, +$276/trade",
            "NERVIOSO": "7 dias, 9 de 19 ganadores, +$54/trade; los 2 peores dias (06/11, 17/11) fueron nerviosos con gap arriba y caida"}


def qqq_daily():
    bars, tok = [], None
    end = (datetime.now(CT) - timedelta(minutes=16)).isoformat()  # SIP: nada de los ultimos 15 min
    while True:
        p = {"timeframe": "1Day", "start": "2018-01-01", "end": end, "feed": "sip", "adjustment": "all", "limit": 10000}
        if tok:
            p["page_token"] = tok
        r = requests.get(f"{DATA_URL}/v2/stocks/QQQ/bars", headers=headers(), params=p, timeout=10)
        r.raise_for_status()
        j = r.json()
        bars += j.get("bars") or []
        tok = j.get("next_page_token")
        if not tok:
            return bars


def logpdf(X, mu, var):
    return -0.5 * (np.log(2 * np.pi * var).sum(1)[None, :] + (((X[:, None, :] - mu[None]) ** 2) / var[None]).sum(2))


def forward(B, pi, A):
    T = len(B)
    alpha, s = np.zeros((T, K)), np.zeros(T)
    a = pi * B[0]; s[0] = a.sum(); alpha[0] = a / s[0]
    for t in range(1, T):
        a = (alpha[t - 1] @ A) * B[t]; s[t] = a.sum(); alpha[t] = a / s[t]
    return alpha, s


def fit(X, rng, iters=200):
    T = len(X)
    mu = X[rng.choice(T, K, replace=False)]; var = np.tile(X.var(0), (K, 1))
    A = np.full((K, K), 0.05 / (K - 1)); np.fill_diagonal(A, 0.95); pi = np.full(K, 1 / K)
    prev = -np.inf
    for _ in range(iters):
        lb = logpdf(X, mu, var); m = lb.max(1, keepdims=True); B = np.exp(lb - m)
        alpha, s = forward(B, pi, A)
        beta = np.zeros((T, K)); beta[-1] = 1
        for t in range(T - 2, -1, -1):
            beta[t] = (A @ (B[t + 1] * beta[t + 1])) / s[t + 1]
        g = alpha * beta; g /= g.sum(1, keepdims=True)
        xi = np.zeros((K, K))
        for t in range(T - 1):
            x = alpha[t][:, None] * A * (B[t + 1] * beta[t + 1])[None]; xi += x / x.sum()
        pi = g[0]; A = xi / xi.sum(1, keepdims=True)
        w = g.sum(0); mu = (g.T @ X) / w[:, None]
        var = np.stack([(g[:, k][:, None] * (X - mu[k]) ** 2).sum(0) / w[k] for k in range(K)]) + 1e-6
        ll = np.log(s).sum() + m.sum()
        if ll - prev < 1e-4:
            break
        prev = ll
    return mu, var, A, pi, ll


def main():
    load_env()
    bars = qqq_daily()
    c = np.array([b["c"] for b in bars]); h = np.array([b["h"] for b in bars]); l = np.array([b["l"] for b in bars])
    ret = np.diff(np.log(c)) * 100
    X = np.column_stack([ret, np.log(np.log(h[1:] / l[1:]) * 100)])
    last_day = bars[-1]["t"][:10]
    rng = np.random.default_rng(7)
    mu, var, A, pi, _ = max((fit(X, rng) for _ in range(5)), key=lambda r: r[4])
    order = np.argsort(mu[:, 1]); mu, var = mu[order], var[order]; A = A[np.ix_(order, order)]; pi = pi[order]
    lb = logpdf(X, mu, var)
    alpha, _ = forward(np.exp(lb - lb.max(1, keepdims=True)), pi, A)
    today = alpha[-1] @ A          # probabilidad para el proximo dia de mercado
    k = int(today.argmax())
    ayer = NAMES[int(alpha[-1].argmax())]

    hoy = datetime.now(CT).date().isoformat()
    post_cierre = last_day == hoy  # ya esta la vela de hoy: el pronostico es para el proximo dia de mercado
    print(f"REGIMEN DE MERCADO (QQQ, modelo HMM, solo informativo)  datos hasta el cierre del {last_day}")
    print(f"  {'Hoy' if post_cierre else 'Ayer'} cerro en:   {ayer}  (QQQ {ret[-1]:+.2f}%, rango {np.log(h[-1] / l[-1]) * 100:.2f}%)")
    print(f"  {'Proximo dia de mercado' if post_cierre else f'Hoy ({hoy})'}:  {NAMES[k]}  "
          + " | ".join(f"{NAMES[i]} {today[i] * 100:.0f}%" for i in range(K)))
    print(f"  Historia del bot en {NAMES[k]}: {HISTORIA[NAMES[k]]}")
    if NAMES[k] == "NERVIOSO":
        print("  Atencion: mirar si QQQ abre con gap arriba y pierde el VWAP antes de las 09:00 (patron gap y caida).")

    if post_cierre:
        print("  (corrido despues del cierre: no se guarda; el registro del dia se hace a las 08:00)")
        return
    rows = []
    if OUT.exists():
        with OUT.open(encoding="utf-8-sig", newline="") as fh:
            rows = [r for r in csv.DictReader(fh) if r["Fecha"] != hoy]
    rows.append({"Fecha": hoy, "Datos hasta": last_day, "Regimen": NAMES[k],
                 **{f"P {n}": f"{today[i]:.2f}" for i, n in enumerate(NAMES)}, "Ayer": ayer})
    with OUT.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[-1].keys()))
        w.writeheader(); w.writerows(rows)
    print(f"  Guardado en {OUT.name}")


if __name__ == "__main__":
    main()
