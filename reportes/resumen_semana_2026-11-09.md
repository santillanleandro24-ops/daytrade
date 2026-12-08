# Resumen semanal — 09/11 al 13/11/2026

Cuenta paper PA3YVWVSEVR7. Generado desde `journal.csv` por `weekly_report.py`.
Desde el 29/10 los trades se dimensionan sobre un capital virtual de $25,000; antes, sobre el equity real (~$95k). **Los P&L en dólares no son comparables entre esos períodos; el R sí.**

## Totales

| | |
|---|---|
| Trades | 11 |
| Ganadores | 8 (73%) |
| R total | **+7.05R** |
| R promedio por trade (expectativa) | **+0.64R** |
| R promedio ganadores / perdedores | +1.18R / -0.79R |
| P&L | +2,431 USD |
| Mejor trade | NU 2026-11-13 (+1.98R) |
| Peor trade | CDE 2026-11-09 (-1.25R) |

## Por día

| Día | Trades | R | P&L $ |
|---|---|---|---|
| Lun 09/11 | CNH, DB, CDE, TTD | +2.45R | +621 |
| Mar 10/11 | — | +0.00R | +0 |
| Mié 11/11 | RKLB, SMCI, INTC, OKLO | +1.51R | +495 |
| Jue 12/11 | SMCI, CRWV | +1.11R | +604 |
| Vie 13/11 | NU | +1.98R | +710 |

## Por setup

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| HOD | 7 | 6 (86%) | +5.19R | +0.74R | +2,072 |
| ORB | 1 | 1 (100%) | +1.89R | +1.89R | +409 |
| VWAP | 3 | 1 (33%) | -0.03R | -0.01R | -51 |

## Sistema vs. salidas manuales

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| Según plan | 10 | 8 (80%) | +7.16R | +0.72R | +2,452 |
| Manual | 1 | 0 (0%) | -0.11R | -0.11R | -21 |

## Motivos de salida

| Motivo | Trades |
|---|---|
| Stop movido | 4 |
| Target | 3 |
| Stop | 2 |
| Tiempo 90 min | 1 |
| Stop manual a breakeven 26.48 | 1 |

## Sombra VWAP (salida por VWAP apagada)

No se activó en ningún trade medido (11 trades con registro).

## Trades

| Fecha | Ticker | Setup | Fill | Salida | Acc. | R | P&L $ | Motivo salida | Plan |
|---|---|---|---|---|---|---|---|---|---|
| 2026-11-09 | CNH | ORB | 12.39 | 12.77 | 1077 | +1.89 | +409 | Target | Sí |
| 2026-11-09 | DB | VWAP | 36.29 | 36.45 | 737 | +1.33 | +118 | Stop movido (36.46) | Sí |
| 2026-11-09 | CDE | VWAP | 16.28 | 16.19 | 1643 | -1.25 | -148 | Stop | Sí |
| 2026-11-09 | TTD | HOD | 14.39 | 14.52 | 1859 | +0.48 | +242 | Stop movido (14.51) | Sí |
| 2026-11-11 | RKLB | HOD | 66.98 | 67.93 | 204 | +0.71 | +194 | Tiempo 90 min | Sí |
| 2026-11-11 | SMCI | HOD | 29.82 | 30.45 | 913 | +1.91 | +575 | Target | Sí |
| 2026-11-11 | INTC | HOD | 62.28 | 61.70 | 436 | -1.00 | -253 | Stop | Sí |
| 2026-11-11 | OKLO | VWAP | 26.48 | 26.46 | 1053 | -0.11 | -21 | Stop manual a breakeven 26.48 (pedido del usuario); disparo con precio 26.475, fill 26.46 | No |
| 2026-11-12 | SMCI | HOD | 28.3475 | 28.67 | 980 | +0.64 | +316 | Stop movido (28.68) | Sí |
| 2026-11-12 | CRWV | HOD | 57.3558 | 57.97 | 469 | +0.47 | +288 | Stop movido (57.96) | Sí |
| 2026-11-13 | NU | HOD | 12.751 | 13.07 | 2227 | +1.98 | +710 | Target | Sí |

## Descartados

70 candidatos descartados en la semana.

| Motivo | Cantidad |
|---|---|
| Spread | 24 |
| Otros | 22 |
| Debajo de VWAP | 15 |
| Extendido | 5 |
| Market cap / precio | 3 |
| Sin tendencia / rango | 1 |

## Acumulado desde el inicio (22/10)

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| Todos | 34 | 23 (68%) | +15.85R | +0.47R | +8,401 |
| Según plan | 30 | 20 (67%) | +13.60R | +0.45R | +7,085 |
| Manual | 4 | 3 (75%) | +2.25R | +0.56R | +1,316 |

Muestra: 34 trades. Con menos de 20–30 trades el R promedio todavía no es una estimación confiable.
