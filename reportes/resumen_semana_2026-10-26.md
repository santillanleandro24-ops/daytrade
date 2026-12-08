# Resumen semanal — 26/10 al 30/10/2026

Cuenta paper PA3YVWVSEVR7. Generado desde `journal.csv` por `weekly_report.py`.
Desde el 29/10 los trades se dimensionan sobre un capital virtual de $25,000; antes, sobre el equity real (~$95k). **Los P&L en dólares no son comparables entre esos períodos; el R sí.**

## Totales

| | |
|---|---|
| Trades | 7 |
| Ganadores | 6 (86%) |
| R total | **+3.83R** |
| R promedio por trade (expectativa) | **+0.55R** |
| R promedio ganadores / perdedores | +0.81R / -1.03R |
| P&L | +4,891 USD |
| Mejor trade | GMAB 2026-10-28 (+1.74R) |
| Peor trade | GEN 2026-10-29 (-1.03R) |

## Por día

| Día | Trades | R | P&L $ |
|---|---|---|---|
| Lun 26/10 | TENB | +0.53R | +423 |
| Mar 27/10 | — | +0.00R | +0 |
| Mié 28/10 | GMAB, ADT | +2.30R | +4,288 |
| Jue 29/10 | GEN, BHC, CMG, CVNA | +1.00R | +179 |
| Vie 30/10 | — | +0.00R | +0 |

## Por setup

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| HOD | 2 | 1 (50%) | +0.71R | +0.35R | +3,261 |
| VWAP | 5 | 5 (100%) | +3.12R | +0.62R | +1,630 |

## Sistema vs. salidas manuales

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| Según plan | 6 | 5 (83%) | +3.30R | +0.55R | +4,467 |
| Manual | 1 | 1 (100%) | +0.53R | +0.53R | +423 |

## Motivos de salida

| Motivo | Trades |
|---|---|
| Stop movido | 3 |
| Cierre manual pedido por el usuario a CIC | 1 |
| Target | 1 |
| Lock 50% | 1 |
| Stop | 1 |

## Sombra VWAP (salida por VWAP apagada)

No se activó en ningún trade medido (6 trades con registro).

## Trades

| Fecha | Ticker | Setup | Fill | Salida | Acc. | R | P&L $ | Motivo salida | Plan |
|---|---|---|---|---|---|---|---|---|---|
| 2026-10-26 | TENB | VWAP | 46.82 | 47.03 | 2016 | +0.53 | +423 | Cierre manual pedido por el usuario a CIC (plan CIC: BE +1R, trailing HL 1m) | No |
| 2026-10-28 | GMAB | HOD | 53.08 | 55.66 | 1406 | +1.74 | +3,627 | Target | Sí |
| 2026-10-28 | ADT | VWAP | 7.46 | 7.51 | 13212 | +0.56 | +661 | Lock 50% | Sí |
| 2026-10-29 | GEN | HOD | 27.88 | 27.47 | 894 | -1.03 | -367 | Stop | Sí |
| 2026-10-29 | BHC | VWAP | 8.44 | 8.54 | 2917 | +0.71 | +292 | Stop movido (8.54) | Sí |
| 2026-10-29 | CMG | VWAP | 30.79 | 30.99 | 805 | +0.57 | +161 | Stop movido (30.99) | Sí |
| 2026-10-29 | CVNA | VWAP | 67.68 | 67.93 | 372 | +0.75 | +93 | Stop movido (67.99) | Sí |

## Descartados

28 candidatos descartados en la semana.

| Motivo | Cantidad |
|---|---|
| Debajo de VWAP | 9 |
| Spread | 8 |
| Extendido | 5 |
| Market cap / precio | 3 |
| Otros | 2 |
| Sin tendencia / rango | 1 |

## Acumulado desde el inicio (22/10)

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| Todos | 9 | 8 (89%) | +5.66R | +0.63R | +5,804 |
| Según plan | 6 | 5 (83%) | +3.30R | +0.55R | +4,467 |
| Manual | 3 | 3 (100%) | +2.36R | +0.79R | +1,337 |

Muestra: 9 trades. Con menos de 20–30 trades el R promedio todavía no es una estimación confiable.
