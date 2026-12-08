# Bot Ross en paper (Reddit PA34IWQOLVVB) — 2026-12-07

**Funcionamiento:** vivo.py arrancó solo a las 05:50 CT, una sola instancia, con el ejecutor activo en PA34IWQOLVVB (equity inicial $99.343,45). Corrió sin errores y terminó solo a las 10:15 CT. Al cierre no queda **ninguna posición ni orden abierta** en la cuenta Reddit. No hizo falta ninguna intervención de emergencia.

## Señales del día

| Hora CT | Ticker | Operó | Motivo | Entrada (plan → fill) | Salida | Motivo salida | R | $ |
|---|---|---|---|---|---|---|---|---|
| 07:29:30 | POAS | Sí | Señal v2, 1ra entrada | 2.62 → 2.65 x1908 | 2.5542 | Bailout 2 min | -0.33R | -$183 |
| 07:32:20 | POAS | No | Re-entrada (una sola entrada por acción) | 2.61 | – | – | – | – |
| 09:05:00 | VEEA | Sí | Señal v2, 1ra entrada | 9.24 → 9.20 x541 | 9.2598 | Bailout 2 min | +0.07R | +$32 |
| 09:07:30 | VEEA | No | Re-entrada | 9.40 | – | – | – | – |
| 09:11:00 | VEEA | No | Re-entrada | 9.12 | – | – | – | – |
| 09:32:20 | WFF | Sí | Señal v2, 1ra entrada | 2.25 → 2.29 x**163** (de 2222; fill parcial) | 2.39 | Bailout 2 min | +0.38R | +$16 |
| 09:52:30 | WFF | No | Re-entrada | 2.505 | – | – | – | – |
| 09:59:30 | JLHL | Sí | Señal v2, 1ra entrada | 8.24 → 8.17 x606 | 7.2524 | Stop | -1.22R | -$556 |

**Total del día en paper:** 4 trades, **-1.10R / -$690**. Equity de la cuenta Reddit al cierre: $98.653,20.

**Acumulado del bot en paper desde el 04/12:** 5 trades (GOVX +1.38R/+$725 el 04/12, más los 4 de hoy) = **+0.28R / +$35**.

## Paper vs sombra (mismo trade)

| Ticker | Paper | Sombra | Dif R | Dif $ |
|---|---|---|---|---|
| POAS 07:29:30 | -0.33R / -$183 | -0.19R / -$95 | -0.14R | -$88 |
| VEEA 09:05:00 | +0.07R / +$32 | +0.04R / +$20 | +0.03R | +$12 |
| WFF 09:32:20 | +0.38R / +$16 | +0.53R / +$265 | -0.15R | -$249 |
| JLHL 09:59:30 | -1.22R / -$556 | -1.02R / -$509 | -0.20R | -$47 |

- **WFF:** la diferencia de $ viene del fill parcial: entraron 163 acciones de 2222 y el resto se canceló a los 20 s. Sin eso, la ganancia habría sido de unos +$265.
- **JLHL:** la venta por stop salió a 7.2524 con un stop de 7.416, así que la pérdida pasó de 1R. Una parte también se explica porque el fill de entrada (8.17) quedó por debajo del plan (8.24) y eso achicó el riesgo real por acción.
- **POAS:** la compra se llenó 0.03 arriba del plan y la venta del bailout salió peor que en la sombra.
- **Histórico (sombra_vs_paper.py):** la diferencia promedio es -0.01R por trade y -$121 en total, sobre 5 trades.

## Sombra del día (journal_vivo.csv, 2026-12-07)

| Modo | Trades | R | $ | Detalle |
|---|---|---|---|---|
| vivo IEX (v2, con re-entradas) | 8 | -1.33R | -$665 | POAS -0.19/-0.15, VEEA +0.04/+0.36/-0.48, WFF +0.53/-0.42, JLHL -1.02 |
| v2 sin re-entradas (lo que copia paper) | 4 | -0.64R | -$319 | – |
| vivo IEX v3 | 2 | +0.59R | +$299 | VEEA +0.06, WFF +0.53 |
| vivo IEX v4 | 4 | -0.62R | -$308 | POAS -0.19, VEEA +0.06, WFF +0.53, JLHL -1.02 |
| vivo IEX v5 | 1 | +0.53R | +$265 | WFF +0.53 |

Hoy quedarse sin re-entradas ayudó: las re-entradas de la sombra v2 sumaron -0.69R. Los filtros de v3 y v5 dejaron afuera a POAS y JLHL, y por eso terminaron en positivo.

## Notas para Lean
- comparar_ross.py --fecha 2026-12-07 no muestra nada de hoy porque todavía no está cargado el video/los trades de Ross. Es normal.
- Dos temas de ejecución para mirar (no toqué ninguna regla): (1) el fill parcial de WFF, que se comió casi toda la ganancia en $, y (2) el slippage del stop de JLHL, que dejó la pérdida en -1.22R.
- No se tocó Jarvis ni ninguna orden que no fuera del bot Ross.
