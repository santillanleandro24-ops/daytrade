# Resumen semanal — 16/11 al 20/11/2026

Cuenta paper PA3YVWVSEVR7. Generado desde `journal.csv` por `weekly_report.py`.
Desde el 29/10 los trades se dimensionan sobre un capital virtual de $25,000; antes, sobre el equity real (~$95k). **Los P&L en dólares no son comparables entre esos períodos; el R sí.**

## Totales

| | |
|---|---|
| Trades | 3 |
| Ganadores | 0 (0%) |
| R total | **-1.93R** |
| R promedio por trade (expectativa) | **-0.64R** |
| R promedio ganadores / perdedores | +0.00R / -0.64R |
| P&L | -400 USD |
| Mejor trade | CMCSA 2026-11-16 (+0.00R) |
| Peor trade | CHYM 2026-11-17 (-1.03R) |

## Por día

| Día | Trades | R | P&L $ |
|---|---|---|---|
| Lun 16/11 | CMCSA | +0.00R | +0 |
| Mar 17/11 | NKE, CHYM | -1.93R | -400 |
| Mié 18/11 | — | +0.00R | +0 |
| Jue 19/11 | — | +0.00R | +0 |
| Vie 20/11 | — | +0.00R | +0 |

## Por setup

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| ORB | 1 | 0 (0%) | -0.90R | -0.90R | -162 |
| VWAP | 2 | 0 (0%) | -1.03R | -0.52R | -239 |

## Sistema vs. salidas manuales

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| Según plan | 3 | 0 (0%) | -1.93R | -0.64R | -400 |

## Motivos de salida

| Motivo | Trades |
|---|---|
| Stop | 2 |
| Stop movido | 1 |

## Sombra VWAP (salida por VWAP apagada)

Trades donde la regla se habría disparado (comparar con el R real):
- CHYM 2026-11-17: sombra 09:10 CT @ 33.94 (-0.30R) vs. real -1.03R

## Trades

| Fecha | Ticker | Setup | Fill | Salida | Acc. | R | P&L $ | Motivo salida | Plan |
|---|---|---|---|---|---|---|---|---|---|
| 2026-11-16 | CMCSA | VWAP | 25.66 | 25.66 | 1137 | +0.00 | +0 | Stop movido (25.66) | Sí |
| 2026-11-17 | NKE | ORB | 40.50 | 40.05 | 359 | -0.90 | -162 | Stop | Sí |
| 2026-11-17 | CHYM | VWAP | 34.02 | 33.74 | 852 | -1.03 | -239 | Stop | Sí |

## Descartados

8 candidatos descartados en la semana.

| Motivo | Cantidad |
|---|---|
| Otros | 5 |
| Debajo de VWAP | 3 |

## Acumulado desde el inicio (22/10)

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| Todos | 37 | 23 (62%) | +13.92R | +0.38R | +8,001 |
| Según plan | 33 | 20 (61%) | +11.67R | +0.35R | +6,685 |
| Manual | 4 | 3 (75%) | +2.25R | +0.56R | +1,316 |

Muestra: 37 trades. Con menos de 20–30 trades el R promedio todavía no es una estimación confiable.
