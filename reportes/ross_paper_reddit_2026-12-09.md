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
- El log qull\logs\paper_2026-12-09.txt existe pero **el ejecutor se cayó a las 08:15 CT**: `JSONDecodeError` al leer `qull\estado_paper_reddit.json`. El archivo tiene 21 bytes, todos nulos (\0), modificado 08/12 09:16 CT — coincide con el cuelgue de la PC del 08/12 ~09:15. Hoy no costó nada (0 selectivas, sin posiciones), pero **va a fallar todos los días hasta que se arregle el estado** **ARREGLADO por la tarde con OK de Lean:** estado reemplazado por `{"abiertas": {}}` (commit deb9da8) y guardado atómico en Qull (9a8aa4f) e IBIT (a71fa65).

## v5 + segunda pierna
- HOY (actualizado 13:50 CT): v5 0 tr $0 | segunda pierna 0 tr $0 | juntas 0 tr $0
- ACUMULADO desde 16/11: v5 14 tr +2,32R $+1.160 | segunda pierna 8 tr +0,78R $+394 | juntas 22 tr +3,10R $+1.554

## Agregado por la tarde (con Lean)
- **Ross real (video HjpYFzuu5b4, día 7): +$798.** MOBX −$45 y +$173 (entradas 1,41 y 1,83; cierre previo $0,94) y CODX +$670 (1,20 → 3,50). Cobertura del bot: 0 de 2.
  - MOBX: la deja afuera el precio mínimo de $2.
  - CODX: fue líder #1 desde las 08:10 CT, pero IEX vio solo 434 acciones en su primer minuto (SIP: 731.000) y no hubo señal. Con SIP, el mismo código daba 08:09:30 CT 2,56 → 3,25, **+2,71R / +$1.355**.
- **Backtest precio mínimo $1 (2024-26, reglas del paper):** $2 −$89.657 contra $1 −$185.717. Las entradas < $2 dieron 836 tr −0,29R −$111.914, negativas en los 5 períodos. No se aplica al paper.
- **Decisión de Lean: "Sombra $1, paper $2".** Nuevo modo "vivo IEX px1" en vivo.py, calculado al cierre; ya aparece en comparar_ross, en el dashboard y en el informe diario. Replay de hoy: px1 tomó MOBX 3 veces, −1,01R / −$505 (Ross +$128), y no tomó CODX. Revisar px1 contra Ross en 2-3 semanas. Commit ea7c79b.
