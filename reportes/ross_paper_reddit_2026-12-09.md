# Bot Ross paper Reddit — 2026-12-09 (miércoles)

## Ross
- Sombra vivo.py arrancó 05:50 CT; "EJECUTOR paper Reddit activo: cuenta PA34IWQOLVVB equity $97,467.93". Corrió sin errores hasta el cierre de ventana 10:15 CT.
- **0 señales en todo el día** (hasta 74 candidatas, máximo 6 líderes seguidos). Ninguna orden "ross-".

| Hora CT | Ticker | Operó | Entrada | Salida | R | $ |
|---|---|---|---|---|---|---|
| — | — | sin señales | — | — | 0,00R | $0 |

- **Total del día:** 0 trades, +0,00R / $0.
- **Acumulado paper desde 04/12** (journal_reddit_ross.csv, Opero): 8 trades, **−2,22R / −$1.150**.
- **Paper vs sombra hoy:** sin trades. Histórico sombra_vs_paper: dif promedio −0,01R/trade, −$86 total (7 trades con sombra).
- **Sombra hoy:** v2 0 trades $0 · v3 0 · v4 0 · v5 0 trades $0 (no hay filas de hoy en journal_vivo.csv).
- comparar_ross: falta el video de Ross de hoy (normal).
- Cuenta al cierre (10:18 CT): equity $97.467,93, **sin posiciones ni órdenes abiertas** (ni Ross, ni IBIT, ni Qull).

## IBIT
- Sin señal: cierre 26,85 < SMA20 34,39 (sí) pero RSI2 = 3 (no > 75). Sin posición abierta.

## Qull — ⚠️ URGENTE para Lean
- watchlist.csv (datos al 08/12): **0 selectivas** para hoy. Sin posiciones Qull en la cuenta.
- El log qull\logs\paper_2026-12-09.txt existe pero **el ejecutor se cayó a las 08:15 CT**: `JSONDecodeError` al leer `qull\estado_paper_reddit.json`. El archivo tiene 21 bytes, todos nulos (\0), modificado 08/12 09:16 CT — coincide con el cuelgue de la PC del 08/12 ~09:15. Hoy no costó nada (0 selectivas, sin posiciones), pero **va a fallar todos los días hasta que se arregle el estado** (el estado vacío correcto, sin posiciones abiertas, sería `{"abiertas": {}}`). No lo toqué (no es mi bot).

## v5 + segunda pierna
- HOY: combo_v5_sp.py no imprimió fila de 09/12 (v5 0 trades; segunda pierna todavía pendiente, cierra ~10:50 CT, 0 señales a 10:15).
- ACUMULADO desde 16/11: v5 14 tr +2,32R $+1.160 | segunda pierna 8 tr +0,78R $+394 | juntas 22 tr +3,10R $+1.554
