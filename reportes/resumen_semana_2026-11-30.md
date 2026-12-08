# Resumen semanal — 30/11 al 04/12/2026

Cuenta paper PA3YVWVSEVR7. Generado desde `journal.csv` por `weekly_report.py`.
Desde el 29/10 los trades se dimensionan sobre un capital virtual de $25,000; antes, sobre el equity real (~$95k). **Los P&L en dólares no son comparables entre esos períodos; el R sí.**

## Totales

| | |
|---|---|
| Trades | 9 |
| Ganadores | 1 (11%) |
| R total | **-7.42R** |
| R promedio por trade (expectativa) | **-0.82R** |
| R promedio ganadores / perdedores | +0.14R / -0.94R |
| P&L | -1,478 USD |
| Mejor trade | YPF 2026-12-01 (+0.14R) |
| Peor trade | TENB 2026-12-03 (-1.58R) |

## Por día

| Día | Trades | R | P&L $ |
|---|---|---|---|
| Lun 30/11 | — | +0.00R | +0 |
| Mar 01/12 | NVDA, CIFR, YPF, TEM | -2.97R | -783 |
| Mié 02/12 | RKT | -1.00R | -84 |
| Jue 03/12 | ASX, ARIS, TENB | -2.45R | -246 |
| Vie 04/12 | S | -1.00R | -365 |

## Por setup

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| HOD | 2 | 0 (0%) | -1.52R | -0.76R | -365 |
| VWAP | 7 | 1 (14%) | -5.90R | -0.84R | -1,113 |

## Sistema vs. salidas manuales

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| Según plan | 8 | 1 (12%) | -6.88R | -0.86R | -1,335 |
| Manual | 1 | 0 (0%) | -0.54R | -0.54R | -143 |

## Motivos de salida

| Motivo | Trades |
|---|---|
| Stop | 7 |
| Stop movido | 1 |
| Cierre manual/flatten | 1 |

## Sombra VWAP (salida por VWAP apagada)

No se activó en ningún trade medido (9 trades con registro).

## Trades

| Fecha | Ticker | Setup | Fill | Salida | Acc. | R | P&L $ | Motivo salida | Plan |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-01 | NVDA | HOD | 158.72 | 157.43 | 172 | -0.98 | -222 | Stop | Sí |
| 2026-12-01 | CIFR | VWAP | 7.02 | 6.88 | 3067 | -1.00 | -429 | Stop | Sí |
| 2026-12-01 | YPF | VWAP | 34.87 | 34.89 | 770 | +0.14 | +15 | Stop (fill 34.87 debajo del stop 34.89: salio al instante, +$15, ~0R) | Sí |
| 2026-12-01 | TEM | VWAP | 63.96 | 63.61 | 420 | -1.13 | -147 | Stop | Sí |
| 2026-12-02 | RKT | VWAP | 15.82 | 15.77 | 1686 | -1.00 | -84 | Stop | Sí |
| 2026-12-03 | ASX | VWAP | 35.26 | 35.25 | 753 | -0.33 | -8 | Stop movido (35.26) | Sí |
| 2026-12-03 | ARIS | HOD | 14.90 | 14.82 | 1784 | -0.54 | -143 | Cierre manual/flatten | No |
| 2026-12-03 | TENB | VWAP | 52.80 | 52.61 | 503 | -1.58 | -96 | Stop | Sí |
| 2026-12-04 | S | VWAP | 30.97 | 30.54 | 849 | -1.00 | -365 | Stop | Sí |

## Descartados

106 candidatos descartados en la semana.

| Motivo | Cantidad |
|---|---|
| Otros | 39 |
| Spread | 38 |
| Debajo de VWAP | 18 |
| Extendido | 5 |
| Sin tendencia / rango | 3 |
| Market cap / precio | 3 |

## Acumulado desde el inicio (22/10)

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| Todos | 58 | 28 (48%) | +2.15R | +0.04R | +5,254 |
| Según plan | 53 | 25 (47%) | +0.44R | +0.01R | +4,080 |
| Manual | 5 | 3 (60%) | +1.71R | +0.34R | +1,173 |

Muestra: 58 trades. Con menos de 20–30 trades el R promedio todavía no es una estimación confiable.
