# Bot Ross en paper (cuenta Reddit PA34IWQOLVVB): 04/12/2026

Prueba de un día aprobada por Lean: v2 sin re-entradas, riesgo $500 por trade, una posición a la vez, ventana de 06:00 a 10:00 CT.

## Resultado

**1 trade, +1,38R = +$725,18.** El equity de la cuenta pasó de $98.618,40 a $99.343,58. No quedaron posiciones ni órdenes abiertas.

| Acción | Compra | Venta | Motivo | R | $ |
|---|---|---|---|---|---|
| GOVX (+150%) | 09:35:57, 353 acciones a 14,23 | 09:43:07, 353 a 16,28 | Venta en el spike (vela de 10 s pierde el mínimo de la anterior) | +1,38 | +$725 |

## Señales y qué hizo el bot con cada una

| Hora CT | Acción | Qué hizo | Motivo |
|---|---|---|---|
| 08:32 | CHPT | No operó | Orden sin fill en 20 s (falla de `extended_hours`) |
| 08:34 | EHGO | No operó | Orden sin fill en 20 s (falla de `extended_hours`) |
| 08:38 | EHGO | No operó | Contada como re-entrada por la orden sin fill (regla vieja) |
| 08:41 | CHPT | No operó | Contada como re-entrada por la orden sin fill (regla vieja) |
| 08:42 | CHPT | No operó | Señal vieja: detectada 81 s después, durante el reinicio |
| **09:35** | **GOVX** | **Operó** | **1ra entrada: +$725** |
| 09:43 | GOVX | No operó | Re-entrada |
| 09:44 | GOVX | No operó | Re-entrada |

## Falla encontrada y arreglo (08:44 CT, con OK de Lean)

- Las compras limitadas con `extended_hours=True` no se llenaron en paper con el mercado abierto. Las cotizaciones SIP lo confirman: durante los 20 s de cada orden, el ask estuvo siempre por debajo del límite (CHPT 189/189 cotizaciones, EHGO 274/274).
- Arreglo en `pilares/ejecutor_reddit.py`:
  - `extended_hours` solo se usa fuera de 09:30–16:00 ET (`_ext()`);
  - una acción cuenta como operada solo si la orden se llenó.
- Copia del archivo anterior: `pilares/ejecutor_reddit_bak_0412.py`.
- Después del arreglo, GOVX se llenó en 1 s y la venta en el spike también.

## Simulaciones (trades IEX, estimadas)

**Las 2 órdenes sin fill, si se hubieran llenado:**
- CHPT 08:32: −0,12R, −$49.
- EHGO 08:34: +1,02R, +$523.

**El día sin fallas** (una posición a la vez, una entrada por acción):
- EHGO 08:34 quedaba bloqueada porque CHPT seguía abierta 2 s más (cerraba a las 08:34:14). En ese caso entraba EHGO 08:38, que perdía −$403. Total: **+0,37R / +$273**.
- Si EHGO 08:34 entraba: **+2,28R / +$1.199**.

**Re-entradas de GOVX, si las hubiera tomado:**
- 09:43: entre −$350 y +$469, según el fill.
- 09:44:50: stop en 7 s, **−$657**.

Con re-entradas el día quedaba entre +$68 y +$375, contra los +$725 reales.

## Sombra v2–v5

| Versión | Replay del día completo | Sombra en vivo (desde 08:44) |
|---|---|---|
| v2 | 5 trades, −0,71R, −$354 (cortó por 3 pérdidas antes de GOVX) | 4 trades, +0,29R, +$146 |
| v3 | 2 trades, +0,38R, +$189 | 2 trades, +0,40R, +$200 |
| v4 | 2 trades, +0,38R, +$189 | 2 trades, +0,40R, +$200 |
| v5 | 0 trades (artefacto: hereda el corte de 3 pérdidas de v2) | 1 trade (GOVX), +0,95R, +$475 |

## Para revisar

- **v5 con su propio corte de pérdidas:** hoy la v5 hereda los trades de la v2 y el corte de 3 pérdidas de la v2 le saca a GOVX. Va a la revisión de enero.
- **Umbral de la v5 (pedido de Lean):** bajarlo de 100% a 90% empeora (38 trades extra, ganan 13/38, −0,10R, −$2.219). Subirlo a 120% da +0,073R, pero sale de mirar los mismos datos: no se aplica. Ver `pilares/v5_umbral.py`.
- **Pendiente después del cierre (pedido de Lean):** backtest de la v2 con hasta 2 posiciones a la vez.
- **Comparación con el Ross real:** pendiente del video del día 5 (`ross_real.csv` + `comparar_ross.py --fecha 2026-12-04`).
