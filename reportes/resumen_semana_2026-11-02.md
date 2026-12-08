# Resumen semanal — 02/11 al 06/11/2026

Cuenta paper PA3YVWVSEVR7. Generado desde `journal.csv` por `weekly_report.py`.
Desde el 29/10 los trades se dimensionan sobre un capital virtual de $25,000; antes, sobre el equity real (~$95k). **Los P&L en dólares no son comparables entre esos períodos; el R sí.**

## Totales

| | |
|---|---|
| Trades | 14 |
| Ganadores | 7 (50%) |
| R total | **+3.14R** |
| R promedio por trade (expectativa) | **+0.22R** |
| R promedio ganadores / perdedores | +1.48R / -1.03R |
| P&L | +166 USD |
| Mejor trade | MDLN 2026-11-04 (+2.53R) |
| Peor trade | LUNR 2026-11-06 (-1.06R) |

## Por día

| Día | Trades | R | P&L $ |
|---|---|---|---|
| Lun 02/11 | CDE, RIVN | +0.38R | +302 |
| Mar 03/11 | INTC, IONQ, TEVA, NVTS | +0.74R | +460 |
| Mié 04/11 | NVO, RKT, UBS, MDLN | +2.24R | -173 |
| Jue 05/11 | SONY, VERX | +1.88R | +336 |
| Vie 06/11 | LUNR, SMCI | -2.10R | -757 |

## Por setup

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| HOD | 6 | 2 (33%) | -2.02R | -0.34R | -608 |
| ORB | 1 | 0 (0%) | -1.00R | -1.00R | -331 |
| VWAP | 7 | 5 (71%) | +6.16R | +0.88R | +1,105 |

## Sistema vs. salidas manuales

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| Según plan | 14 | 7 (50%) | +3.14R | +0.22R | +166 |

## Motivos de salida

| Motivo | Trades |
|---|---|
| Stop | 7 |
| Stop movido | 5 |
| Target | 2 |

## Sombra VWAP (salida por VWAP apagada)

Trades donde la regla se habría disparado (comparar con el R real):
- CDE 2026-11-02: sombra 09:55 CT @ 13.71 (-0.05R) vs. real -1.00R
- SONY 2026-11-05: sombra 09:35 CT @ 27.89 (-0.04R) vs. real +1.17R

## Trades

| Fecha | Ticker | Setup | Fill | Salida | Acc. | R | P&L $ | Motivo salida | Plan |
|---|---|---|---|---|---|---|---|---|---|
| 2026-11-02 | CDE | HOD | 13.72 | 13.51 | 1830 | -1.00 | -384 | Stop | Sí |
| 2026-11-02 | RIVN | HOD | 13.12 | 13.48 | 1905 | +1.38 | +686 | Stop movido (13.48) | Sí |
| 2026-11-03 | INTC | HOD | 62.46 | 62.00 | 406 | -1.00 | -187 | Stop | Sí |
| 2026-11-03 | IONQ | VWAP | 29.80 | 29.59 | 852 | -1.05 | -179 | Stop | Sí |
| 2026-11-03 | TEVA | HOD | 42.79 | 43.05 | 584 | +0.70 | +152 | Stop movido (43.06) | Sí |
| 2026-11-03 | NVTS | VWAP | 8.57 | 8.80 | 2928 | +2.09 | +673 | Target | Sí |
| 2026-11-04 | NVO | HOD | 43.18 | 42.66 | 631 | -1.04 | -328 | Stop | Sí |
| 2026-11-04 | RKT | ORB | 14.82 | 14.64 | 1840 | -1.00 | -331 | Stop | Sí |
| 2026-11-04 | UBS | VWAP | 50.09 | 50.37 | 534 | +1.75 | +150 | Stop movido (50.37) | Sí |
| 2026-11-04 | MDLN | VWAP | 38.12 | 38.60 | 701 | +2.53 | +336 | Target | Sí |
| 2026-11-05 | SONY | VWAP | 27.89 | 28.03 | 974 | +1.17 | +136 | Stop movido (28.04) | Sí |
| 2026-11-05 | VERX | VWAP | 17.67 | 17.80 | 1532 | +0.71 | +199 | Stop movido (17.81) | Sí |
| 2026-11-06 | LUNR | HOD | 9.57 | 9.38 | 2874 | -1.06 | -546 | Stop | Sí |
| 2026-11-06 | SMCI | VWAP | 28.98 | 28.76 | 959 | -1.04 | -211 | Stop | Sí |

## Excluidos (no cuentan)

Cerrados a mano por un cambio de lógica a mitad del día; quedan fuera de totales y acumulado.

- HMY 2026-11-02: -0.56R (-147 USD) — Cierre manual pedido por el usuario (cambio de logica, no cuenta)
- DAL 2026-11-02: -0.67R (-171 USD) — Cierre manual pedido por el usuario (cambio de logica, no cuenta)

## Descartados

77 candidatos descartados en la semana.

| Motivo | Cantidad |
|---|---|
| Spread | 44 |
| Otros | 17 |
| Debajo de VWAP | 10 |
| Sin tendencia / rango | 2 |
| Extendido | 2 |
| Market cap / precio | 2 |

## Acumulado desde el inicio (22/10)

| Grupo | Trades | Ganadores | R total | R prom. | P&L $ |
|---|---|---|---|---|---|
| Todos | 23 | 15 (65%) | +8.80R | +0.38R | +5,971 |
| Según plan | 20 | 12 (60%) | +6.44R | +0.32R | +4,633 |
| Manual | 3 | 3 (100%) | +2.36R | +0.79R | +1,337 |

Muestra: 23 trades. Con menos de 20–30 trades el R promedio todavía no es una estimación confiable.
