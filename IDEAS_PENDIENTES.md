
## VWAP antes de las 09:00 (13/11)
Con 34 trades: antes de 09:00 el sistema daba −0.04R prom. (47% ganadores) vs +0.86R desde 09:00. Por setup: HOD temprano −0.07R pero TODOS sus perdedores son previos a la regla de base 15 min (desde 09/11: TTD, RKLB, SMCI tempranos 3/3 ganadores) → ya resuelto. ORB es temprano por definición. VWAP antes de 09:00: solo 3 trades (IONQ −1.05, CDE −1.25, DB +1.33) → muestra chica. Seguir midiendo; si con 10–15 trades más VWAP temprano sigue flojo, backtest de "mitad de tamaño VWAP antes de 09:00" (no prohibir: DB fue ganador).

## Stop en breakeven +0.01 en vez de breakeven (16/11) - PROBADA Y DESCARTADA
- Idea: al llegar a +1R subir el stop a fill + $0.01, para que los breakeven cuenten como ganadores.
- Backtest (scratchpad bt_be_plus1.py, velas 1m SIP, 37 trades paper con salida, 19 llegaron a +1R):
  - SONY 05/11 VWAP: tras +1R bajo justo a fill+0.01 sin tocar el fill y termino +1.17R (+$136). Con BE+0.01 salia en +$10. Se pierde un ganador.
  - CMCSA 16/11: saldria +0.11R (~+$11) en vez de 0R. SMCI 12/11 sin cambio.
- Decision: no aplicar (regla "no filtrar ganadores"). El stop queda en breakeven exacto.

## Patron "gap y caida" de QQQ (17/11) - HIPOTESIS EN OBSERVACION
- Analisis (scratchpad mercado_dias.py, 16 dias paper 22/10-17/11): los 3 dias perdedores (02/11, 06/11, 17/11) tuvieron QQQ con gap arriba (prom +0.88%) y caida en la mañana (prom -0.69%), QQQ sobre VWAP solo 28% del tiempo. Dias ganadores: gap prom -0.11%, QQQ sobre VWAP 59%.
- Dias de caida que abren abajo NO son malos (05/11 -4.1% -> +1.88R; 13/11 -1.7% -> +1.98R).
- Mañana QQQ > +0.3%: +0.44R/trade (20 trades); plana: +0.15R; cae < -0.3%: +0.25R.
- Trades con QQQ sobre VWAP en la entrada: +0.38R/trade (61% ganadores); bajo VWAP: +0.25R (56%).
- Contra: solo 3 dias perdedores; hay dias con gap arriba ganadores (09/11, 11/11).
- PROCESO (decidido con Lean 17/11): si QQQ abre con gap arriba y pierde el VWAP antes de las 09:00 CT, avisarle a Lean al detectar una señal. PAPER: se opera normal (para juntar datos). REAL: se decide caso por caso con Lean. Anotar en Motivo seleccion "Patron gap y caida: Si".
- Revisar a los 60 trades paper.

## Estrategia "Reddit" (18/11, solo referencia, NO se opera)
Nombre que le puso Lean a la estrategia del post r/Daytrading "$84k in 1 week... copy trading" (resumen via ChatGPT; no pudimos leer el post directo).
- Scalping semidiscrecional en futuros NQ, mayormente short; copy trading = misma operacion replicada en varias cuentas (probablemente cuentas fondeadas).
- Niveles: perfil de volumen diario/semanal/mensual (+ niveles GEX de opciones). Entrada: footprint + CVD en 30 s (absorcion: compras agresivas que no mueven el precio -> short). Stop 10-20 ticks sobre el maximo local, target el siguiente nivel, trailing detras de maximos.
- Distinta a Jarvis: reversion/flujo de ordenes vs momentum long en acciones con reglas fijas. No replicable con Alpaca (sin futuros, sin datos tick/footprint; IEX casi sin volumen).
- Idea a tomar: usar niveles de alto volumen (dia/semana previos) para medir objetivamente el criterio "espacio hasta el target" del puntaje 1-100; en la revision de 60 trades ver si los trades con un nivel fuerte antes de 2R rinden peor.
- **Backtest 18/11 (reddit/backtest.py, QQQ, 65 dias 18/08-17/11, ticks SIP en velas 30 s, delta por regla del tick):**
  base absorcion K=2: 114 trades, 35% gan, +0.04R/trade, +$3,180 (+3.2%), DD $1,607 | control sin absorcion: 248 trades, -0.22R, -$9,558 (-9.6%).
  Variantes (K=3, K=4, solo short, solo niveles W/M, W/M+K=3): todas entre -0.12R y +0.07R con 24-61 trades = ruido.
  Conclusion: la absorcion SI filtra (saca los peores toques de nivel), pero no deja ventaja neta. No se opera en vivo.
  Limites: delta aproximado (regla del tick, no bid/ask real), QQQ en vez de NQ, reglas mecanicas vs lectura discrecional, 3 meses.
  Con tope de nocional 4x todas las posiciones quedan en ~555 acc (~$140 de riesgo, 0.14% del capital): sin apalancamiento de futuros el $ es chico.

## Short "gap y caida" en dias NERVIOSOS (18/11, backtest, NO se opera)
Codigo: `shortgap/` (fetch.py + backtest.py, no toca scripts de Jarvis). 30 acciones liquidas + QQQ, velas 5m SIP, 04/11/2024-18/11/2026.
Regla: regimen HMM del dia = NERVIOSO; QQQ gap >= 0.2% y pierde VWAP antes de 09:00 CT; accion con gap >= 1% pierde VWAP
antes de 10:00 CT, retest fallido del VWAP (vela roja que cierra debajo), short stop debajo del minimo del retest, stop arriba
del maximo, target 2R, BE en +1R, cierre 14:45 CT, 2% de $25k, max 4/dia.
Resultados (56 dias nerviosos, 24 pasan el filtro QQQ):
- Base: 96 trades, 29% gan, +0.06R/trade, +$3,289 ($25k -> $28,289), DD max $3,992. Sin ventaja clara (error ~0.13R).
- Gap >= 2%: 81 trades, +0.20R, +$6,579, DD $4,357; pero 2026 da +0.01R (la mejora viene de 2024-25). Posible sobreajuste.
- Sin filtro QQQ: 159 trades, +0.01R. Sin BE: +0.05R. Todos los regimenes: 707 trades, +0.03R (NERVIOSO no es mejor que el resto).
Conclusion: no hay ventaja suficiente para operarlo. Opcional: anotarlo como "sombra" en dias nerviosos (gap >= 2%) y revisar con 30+ casos nuevos.
Analisis de perdedores (18/11, `shortgap/perdedores.py`, 707 trades de todos los regimenes; descubrir 2024-25, verificar 2026):
- Perdedor tipico: QQQ no esta cayendo (> -0.20% desde la apertura) y el stop es chico (< 0.8 ATR de 5m): 15-29% gan, -0.02R / -0.25R; en NERVIOSO 26 trades, 12% gan.
- Lo que separa ganadores: stop >= 0.8 ATR (NERVIOSO: 35 trades +0.34R en 24-25, 21 trades +0.38R en 2026), QQQ <= -0.20% desde la apertura, gap ya cubierto >= 50%.
- Ojo: los umbrales se eligieron viendo tambien 2026 y las muestras en NERVIOSO son chicas. Candidato a prueba en sombra, no a operar.
PRUEBA EN PAPER desde 19/11/2026 (Lean la aprobo): cuenta Reddit PA34IWQOLVVB, `shortgap/live.py`, solo dias NERVIOSOS,
filtro stop >= 0.8 ATR, $25k virtual, 2% riesgo, max 4/dia. Correr a las 08:25 CT. Journal: `shortgap/journal_paper.csv`. Revisar a los 30 trades.
NOMBRES (18/11): el bot de shorts "gap y caida" (`shortgap/`, cuenta PA34IWQOLVVB) se llama **Reddit**; el de longs es **Jarvis**.
La idea original del post (order-flow/absorcion, `reddit/`) pasa a llamarse "Reddit original (order-flow)" y sigue parada.
Cambio 18/11 (Reddit): filtro de gap de QQQ 0.2% -> 0.1%. Backtest 2 anos, dias NERVIOSOS, stop >= 0.8 ATR aplicado ANTES del tope de 4/dia
(como lo hace live.py): 0.2% = 85 trades +0.14R (+0.21 / +0.03 en 2026); 0.1% = 93 trades +0.18R (+0.24 / +0.07); sin gap minimo = 111 trades +0.11R.
0.1% agrega 8 trades (+4.7R, 4 ganadores) y no saca ninguno de los actuales -> aplicado. Ojo: el +0.35R de antes estaba inflado
(el filtro de ATR se habia aplicado despues del tope de 4/dia); la cifra realista es ~+0.15-0.18R por trade.
Sombra (18/11, Reddit): QQQ con gap > 1.5% habria frenado los 4 stops del 11/11 y sube el R/trade (+0.32 vs +0.18), pero saca 10 ganadores -> NO se aplica (regla no filtrar ganadores). live.py lo marca 'SOMBRA: gap QQQ > 1.5%' en el motivo; evaluar a los 30 trades.

## Datos SIP en tiempo real (19/11)
- Hoy IEX dio senales falsas (MXL: HOD 51.98 vs 52.40 real, spread 29% vs 0.50%; HPE spread 4.39%). Se frenaron verificando con SIP demorado.
- Decision: no pagar SIP (~$99/mes) por ahora. En la revision de 60 trades de Jarvis medir: senales buenas perdidas por IEX y trades con entrada/salida mala por precio IEX. Si suma mas que el costo, pagarlo.

## Reddit 19/11 (simulado, regimen NORMAL, no opero)
- QQQ gap +1.78% y luego se desplomo (gap y caida de libro). Con --forzar: 4 shorts a las 08:40 CT (AMZN, GOOGL, SHOP, MSTR), los 4 a stop en 08:45-08:50 por un rebote antes de la caida: -4R, -$1,257.
- Segundo dia con el mismo patron que el 11/11 (gap QQQ > 1.5%, senales en los primeros 10 min, 4 stops): -8R entre los dos. Suma evidencia a la regla en sombra "gap QQQ > 1.5%" (revisar a los 30 trades; en el backtest de 2 anos saca 10 ganadores).

## Idea a investigar: filtro SPY vs VWAP para Jarvis (20/11)
- 19/11 PDD (pullback VWAP con SPY ~6 pts debajo de VWAP): breakeven -0.04R (-$7). 20/11 GAP (pullback VWAP con SPY 709.40 vs VWAP 712.98): stop -1.22R (-$291), perdio VWAP en 5 min.
- Idea: exigir SPY cerca o arriba de su VWAP (ej. >= -0.5 ATR 5m) al momento de la senal, sobre todo en pullback VWAP.
- Antes de aplicar: medir en journal.csv (SPY vs VWAP a la hora de cada entrada) y backtest; listar los ganadores que el filtro sacaria. Si saca alguno, no aplicar (regla no filtrar ganadores). Revisar en la de 60 trades.

## IPOs (20/11, solo analisis, codigo en ipo/)
- 455 IPOs reales 2024-2026 (sin SPACs), velas diarias SIP. Descubrir 2024-25, verificar 2026.
- Ruptura del maximo del dia 1 (dias 2-10): pierde en casi todas las combinaciones de target/stop. Descartada.
- Short en la apertura del dia 2: ~0% por trade, sin ventaja. Ademas los IPOs nuevos casi nunca se pueden shortear en Alpaca.
- Patron que si aparece: COMPRAR CUANDO VUELVE AL PRECIO DEL IPO (dias 2-30, solo si el dia 1 cerro arriba del precio IPO), target +10%, stop -15%, max 10 dias: 2024-25 n=72 60% gan +0.9%/trade; 2026 n=32 78% gan +4.2%/trade. Con IPO >= $8 y $vol dia 1 > $50M: 58% / 71%.
- No hay "10% que casi siempre gane": >80% de ganadores solo con target 5% y stop 20-30% (+0.5 a +1.7%/trade, un perdedor borra 4-6 ganadores).
- Es swing (varios dias, overnight), no intradia como Jarvis. Muestra chica (~4 trades/mes). Siguiente paso si se quiere: seguirlo en sombra (sin ordenes) con un scanner diario de IPOs que tocan su precio.
- Short del dia 1 cuando sube X% desde la apertura (ipo/short_d1.py, velas 5m): el patron existe solo SIN stop (ej. +20%, recompra al cierre del dia 2: 70% gan, +6.8%/trade en 2024-25) pero en 2026 el mismo sin stop da -17%/trade (pocos que siguen subiendo borran todo). Con stop 10-30% queda en ~0 o negativo. Unica excepcion: gatillo >= +50% con stop 30%: 2024-25 n=41, 54% gan, +4.2% (casi todos IPOs < $8 que abrieron >50% sobre su precio); 2026 sin muestra para verificar.
- Ademas: en Alpaca los IPOs recientes no se pueden shortear (20/11: ANT, MDRN, VVVV, WWB, ASPE, BBTX, LYCA, CTY, IAM, RTSN shortable=False; ADRX 25/09 y ATTO 05/08 si). El short aparece ~6-8 semanas despues del IPO. Descartado para Alpaca.
- 20/11: armado ipo/shadow.py (SOMBRA, sin ordenes). Correr 1 vez por dia despues del cierre. Patron 1 (long al volver al precio IPO, +10%/-15%, 10 dias) y patron 2 (short dia 1 +50%, stop 30%, solo para juntar datos: no se puede en Alpaca). Journal ipo/journal_sombra.csv, capital virtual $25k, riesgo 2%. Lista ipos.csv se actualiza a mano/agente (stockanalysis bloquea scripts) o con --add. Revisar a los 1-2 meses.
- Short desde el dia 2 (ipo/short_d2.py, se podria en IBKR): sin ventaja en general; 2026 pierde en casi todo (-1% a -14%/trade). Unico nicho: dia 1 CERRO >= +50% sobre su apertura, short apertura dia 2, stop 40%: 2024-25 n=13, 62% gan, +5.1%; 2026 sin casos. Agregado como patron 3 en shadow.py.
- Short tardio, ya shorteable en Alpaca (ipo/short_late.py): 8 semanas gana en IPOs 2024 (+3%) pero pierde en 2025 y 2026; lockup 90/180 dias pierde casi siempre. Descartado.
- Conclusion 20/11: el unico patron de IPOs que se sostiene en los 3 anos es el long "vuelve a la etiqueta". Lean tiene cuenta paper en IBKR: no conectarla hasta que la sombra muestre algo en el patron 3.

## 23/11: tope de precio $200 (solo paper) y filtros manuales del VWAP a codigo
- Lean subio el tope de los escaneres de $100 a $200: > $100 va a paper; en real solo excepcion con puntaje 80+ aprobada por Lean (order.py --live --permitir-mas-100 --puntaje N). Revisar en la evaluacion de 60 trades: cuantas senales > $100 hubo y como salieron.
- backtest_price_band.py (escaner mecanico minuto a minuto 2024-26, sin filtros manuales, top 12 gappers/dia, $25k, riesgo $500):
  - $5-$100: 2024 n=610 -0.30R | 2025 n=846 -0.26R | 2026 n=784 -0.26R.
  - $100-$200: 2024 n=348 -0.15R | 2025 n=453 -0.27R | 2026 n=478 -0.27R.
  - Por setup (5-100 / 100-200): HOD +0.18 / +0.16, PRE-HOD +0.01 / -0.03, ORB -0.32 / -0.64, VWAP -0.36 / -0.30.
- Hallazgo: el VWAP mecanico pierde -0.36R/trade (n=1,653), pero en el journal real va +0.26R (n=24) gracias a los descartes a mano
  (retroceso > 49% de la subida, VWAP cayendo, extendido). Idea: pasar esos filtros a loop_scan.check() y re-correr el backtest;
  aplicar solo si no deja afuera ganadores del journal (backtest_scanner.py).

## 23/11: "agotamiento de venta" (caso NVDA) -> DESCARTADA
- Idea de Lean: ver en el volumen cuando dejan de vender y empiezan a comprar, y subir la ola (NVDA 23/11: caida 167->157
  con volumen rojo 75M vs verde 16M, despues rebote a 171 con verde 104M vs rojo 65M; Lean compro a mano a 160.63, +$847).
- backtest_agotamiento.py (velas 1m IEX, gappers $5-$200, 2024-26, 16,945 accion-dias, costo 0.1%): caida >= 3% o 5% desde el HOD
  con rojo >= 1.5x verde, giro con verde >= 1.5x/2x rojo en las ultimas 3/5/10 velas; targets 1R, 2R, VWAP, mitad de la caida.
- Resultado: las 32 variantes negativas en 2024 y 2025 (-0.03R a -0.21R). El filtro de volumen NO mejora al control
  "sin volumen" (mismas entradas de precio): casi siempre da igual o peor. Unico positivo: 2026 con caida >= 5% y target VWAP
  (+0.10R), que no pasa la regla de 3 anos. Conclusion: con velas 1m el volumen verde/rojo no anticipa el rebote.
- Pendiente posible (otro dato): flujo real de compra/venta (tape con agresor, delta), que Alpaca no da en velas.

## Estilo manual de Lean: scalp de rebote en los primeros 30 min (24/11) — DESCARTADA como regla mecanica
- Trades manuales de Lean (cuenta Reddit): NVDA 23/11 +$847 (compro la caida debajo del VWAP 08:39, vendio el rebote 08:49) y ANF 24/11 +$458 (compro el pullback hacia el VWAP 08:54, vendio 172.55 bajo el HOD 08:55). En comun: primeros 25 min, catalizador muy fuerte (vuelta del CEO / resultados + Black Friday), compra en el retroceso, venta rapida con limit antes del maximo, sin stop, ~$40k nocional.
- Backtest `backtest_scalp_manual.py` (cache de backtest_price_band.py: top 12 gappers 2024-2026, $40k, costo 0.1%): patron A (pullback sobre VWAP, target HOD-0.1%) y B (caida debajo del VWAP) pierden en las 32 variantes los 3 anos. Sin stop gana 59-66% de las veces pero pierde en promedio (ganancias chicas, perdidas grandes). Unica celda positiva: A caida>=2.5% con stop, solo 2026 (+$65/tr, n=71).
- Conclusion: lo mecanico no tiene ventaja; si hay ventaja esta en elegir el catalizador (no testeable sin datos de noticias). Seguir anotando los manuales con el catalizador y la hora; evaluar a los 20 trades manuales. NVDA estuvo -2.3% (-$925) en contra antes de ganar: sin stop el riesgo es grande.
- 24/11 aclaracion de Lean: la idea es MOMENTUM ("si ves que esta subiendo, velas verdes, entrar grande, sacar 1-2% en 2-10 min, $400-500"). Backtest `backtest_momentum_scalp.py` (mismo universo, $40k, costo 0.1%): 2 o 3 velas verdes subiendo + sobre VWAP + vol creciente + >= +2% desde la apertura, 08:31-09:30 CT; target 1%/2%, stop 0.5%/1%/sin stop, 5/10 min -> pierde en las 24 variantes los 3 anos ($-15 a $-78 por trade). Con costo 0 (irreal) queda en +$8 a +$25 por trade: la ventaja bruta es mas chica que el spread + deslizamiento. Gana 33-55% de las veces. Conclusion igual: lo que gano Lean estuvo en la eleccion (catalizador fuerte), no en las velas.

## Backtest de 5 teorias + salida +0.5R en dias nerviosos (26/11) - backtest_teorias.py, 48 trades
Simulacion desde la vela real del fill (primera vela desde la orden que contiene el precio de fill), conservadora (stop primero si stop y objetivo caen en la misma vela). Real: +8.37R / +$6,408.
- BE en +0.5R/+0.6R: -3.18R, frena 8 ganadores. +0.7R: -0.25R. +0.8R: +1.66R pero frena 3 ganadores chicos -> fragil, DESCARTADA.
- Filtro vol vela entrada >= 1x: +4.00R pero -$3,578 (saca 8 ganadores, varios grandes) -> DESCARTADA.
- VWAP antes de 09:00 con media posicion: +1.54R / +$433, solo achica DB (+1.33 -> +0.67) -> MEJOR CANDIDATA, seguir midiendo.
- Cortar el dia con 2 perdidas: -5.32R (saca NVTS, MDLN, TEVA) -> DESCARTADA.
- Target 2.5R (aprox): +1.49R / +$492 -> candidata, simulacion aproximada.
- Mitad en +1R + resto con lock: -0.25R / +$863, empeora 11 ganadores -> DESCARTADA.
- Dias NERVIOSO (HMM): 27 trades, 15 de los 22 perdedores. Vender todo en +0.5R ahi: ganadores 11 -> 17 de 27, R -2.50 -> -1.50, $ -235 -> +799. De 15 perdedores, 5 pasan a ganar y 10 siguen en -1R; 9 ganadores ganan menos (NVTS/CNH/SMCI de ~+2R a +0.5R). Con +0.5R/-1R hace falta 67% de aciertos; dio 63%. En dias NO nerviosos destruye (+10.87R -> +3.41R). No aplicar; posible sombra.

## Patron de los 4 manuales de Lean (27/11) - backtest_patron_lean.py — DESCARTADO como regla mecanica
- Patron: la accion #1 del dia por % (top 12 gappers), 08:35-09:15 CT, sobre VWAP subiendo, minimos crecientes (5 velas vs 5 anteriores); entrada vela siguiente, target +0.5/1/1.5%, stop -0.5/1/1.5%/sin stop, maximo 15 min; $40k, costo 0.1%. 724 dias 2024-01-02 a 2026-11-20.
- Las 24 variantes pierden en total ($-16 a $-118 por trade); 2025 y 2026 negativos en todas. Mejor: >= +10%, target 1.5% stop 0.5%: -$16/tr (bruto sin costo ~ +$24/tr), gana 34%.
- Ser la #1 no agrega nada vs cualquier accion del top 12 (control +1%/-1%: -$47 vs -$48 con >=5%; -$30 vs -$40 con >=10%).
- Sin stop gana 71-73% de las veces y aun asi pierde -$85 a -$103 por trade: 4 de 4 ganados es esperable (~28% de probabilidad) incluso con una regla perdedora.
- Conclusion igual que 24/11: si hay ventaja esta en la eleccion discrecional (catalizador / lectura), no en el patron mecanico. Seguir anotando manuales y evaluar a los 20.
