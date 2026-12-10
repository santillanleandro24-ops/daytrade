# Conclusiones de 21 recaps de Ross (18/08 - 21/09/2026)

Pedido de Lean (09/12, noche): "Analiza 20 videos, saca conclusiones, de esas conclusiones proba distintos bots y hace
backtests a ver si funcionan". Filas en `pilares/ross_real.csv` (fuente `youtube <id>`), lista en
`pilares/ross_videos_procesados.md`. 21 videos: 45 trades, 48 acciones evitadas, 20 totales del dia.

## Lo que muestran los videos

### 1. El mercado manda (su "6to pilar": el sentimiento)
- Agosto caliente: dias de +$10k a +$47k con setups comunes.
- Desde el 28/08 se enfria, y los mismos setups le dan los peores dias del ano:
  - TN −$47k el 11/09 (dia 3 de continuacion; agrego hasta 60k acciones).
  - AEHL −$16.6k el 03/09.
  - YJ / VRAX / CISS −$18k el 19/08 (FOMO y revancha).
- Sus reglas para mercado frio:
  - Bajar el tamano o sacar plata de la cuenta.
  - Tomar base hits y salir enseguida si no funciona.
  - Si no gano en el premarket, no romper el hielo mas tarde.
  - Quedarse afuera hasta ver de nuevo acciones +80-150%.
- Lo mide "a ojo" con los grandes ganadores recientes.

### 2. Cuando gana
- **Primera ruptura del lider obvio a las 7:00 ET:**
  - SGLY: maximo premarket 6.00 a las 7:00 en punto, +$6.5k.
  - PFSA: VWAP / 10.15 a las 7:01, +$3.1k.
  - DAIC: pivote 6.19 justo despues de las 7:00.
- **Aceleracion con micro pullback:** velas cada vez mas grandes y una mecha inferior chica, despues agrega en cada redondo. Ejemplo: HUIZ 2.60 → 4.00, +$12.8k; vende cuando aparece un vendedor grande en $4.
- **Retest del nivel roto o de la resistencia previa:**
  - GRML 6.55: retest de la ruptura falsa, +$5k.
  - JUNS 8.75: doble piso sobre la resistencia previa, +$2.5k.
  - SXTC 5.50: dip en la consolidacion, +$5.7k.
- **Hombro-cabeza-hombro invertido y ruptura de VWAP en una lider:**
  - BMGL (14/09).
  - AEMD (17/09): compra los dips y el primer pullback, no arriba de la ruptura.
- **Salidas:** vende en el spike (un redondo o un vendedor grande en el L2). Si aparece una topping tail, sale en breakeven (WYHG 6.00, AEHL 7.09).

### 3. Cuando pierde (casi siempre lo mismo)
- **Agrega arriba / sube el tamano despues de ganar:** TN, PBBT $3, AAN, JUNS (grande), CISS.
- **Revancha despues de la primera perdida del dia:** VRAX y CISS el 19/08, GRML el 25/08 justo despues de +$17k.
- **Sostiene la perdedora esperando que vuelva:** XP 9.50 → 8.63, YJ, SLE.
- **Dia 3 o backside de un corredor:** TN el 11/09, AEHL el 03/09 (un solo pop sin noticia), PBBT en $3.
- **Dilucion:** shelf o prospecto reciente (TN, SGLY, PFSA), compania que vende en cada suba. Igual opera si es la lider, pero con menos confianza.
- **Mercado frio:** el mismo setup rinde mucho menos.

### 4. Lo que evita (48 filas)
- Muy negociada / espesa (pilas de compra y venta): 8.
- Poco volumen / sin liquidez: 8.
- Precio bajo (< $2): 6.
- Float alto: 7.
- Sector flojo (energia, solar, cripto): 6.
- Dilucion (shelf): 4.
- Halts: 4.
- Easy to borrow: 2.
- Backside: 3.

## Que se probo (backtests, solo lectura)

Todos usan las reglas del bot en paper: 1 posicion, 3 perdidas seguidas = fin del dia, $500/R.

### A. Ideas de los videos como filtros sobre la v2
`pilares/ross_videos_bt.py`; 2,922 trades 2024-26, base −0.080R.

| Filtro | Trades | R/trade | Periodos + | Comentario |
|---|---|---|---|---|
| CALIENTE | 887 | −0.014R | 2/5 | indice de calor sesgado por el universo, ver C |
| NO_FRIO | 1,897 | −0.053R | 2/5 | |
| FRESCA (sin corredora los 3 dias previos) | 2,527 | −0.079R | 1/5 | |
| REDONDO (rompe entero o medio dolar) | 1,329 | −0.110R | 0/5 | **peor** |
| SIETE (07:00-07:20 ET) | 408 | +0.007R | 3/5 | ~0, corta 183 ganadores |

Nada arregla la v2.

### B. Entradas nuevas copiadas de sus ganadores
`pilares/ross_entradas_bt.py`, log `reportes/ross_entradas_bt.log`; velas 1m 2024-26, salida de la segunda pierna.

| Entrada | Trades | R/trade | $ |
|---|---|---|---|
| RETEST del nivel roto (GRML/JUNS/SXTC) | 698 | −0.156R | −$54k |
| PMH7, ruptura del maximo premarket 07:00-07:30 ET (SGLY/PFSA/DAIC) | 211 | −0.271R | −$28k |

- Negativas en casi todos los periodos y con cualquier filtro.
- Sus entradas no se pueden copiar con velas de 1m: la diferencia es la lectura de la cinta y el L2.

### C. "Mercado frio" (su 6to pilar) sobre los bots que ya tienen ventaja
`pilares/calor_smallcaps.py` y `pilares/calor_bt.py`, log `reportes/calor_bt.log`.

Primera mirada, con el indice sesgado sobre la segunda pierna TODO TODAS:

| | Trades | R/trade | $ | Periodos + |
|---|---|---|---|---|
| Sin dias frios | 349 | +0.156R | +$27.2k | 5/5 |
| Solo dias frios | 129 | −0.123R | −$7.9k | 1/5 |

El indice absoluto crece con los anos: la mediana de calor5 fue 5 en 2023 y 16 en 2026. Por eso se fijo una version relativa ANTES de mirar:
- FRIO = calor5 < 0.8 x la mediana de las 60 sesiones previas.
- Dias frios: 2023 60, 2024 55, 2025 88, 2026 62.

| Bot | Todos | Sin dias frios | Solo frios | Ganadores >=1R que corta |
|---|---|---|---|---|
| Segunda pierna TODO TODAS (2023-26, 7 periodos) | 589 +0.105R +$30.8k, 7/7 | 443 +0.158R +$35.0k, 7/7 | 146 −0.057R −$4.2k, 3/7 | 17 ($15.9k) |
| Segunda pierna TODO CAL | 255 +0.130R +$16.5k, 6/7 | 204 +0.165R +$16.8k, **7/7** | 51 −0.012R | 6 ($6.8k) |
| v5 | 341 +0.052R +$8.8k | 278 +0.085R +$11.8k | 63 −0.095R | 5 |
| v2 | −$89.7k | −$58.9k | −$30.7k | 50 |

- El 6to pilar mejora el R por trade en todos los bots.
- Pero no es perfecto: en 2026b (jul-nov) los dias frios de la segunda pierna fueron BUENOS (+0.27R).
- Ademas corta ganadores grandes, asi que no se aplica sin el OK de Lean (no-filtrar-ganadores).
- **La segunda pierna TODO ya es positiva en los 7 periodos, incluido 2023 fuera de muestra, sin ningun filtro.** Es el bot que mas se parece a como gana Ross (curl despues de la sacudida, H&S invertido) y que da positivo a largo plazo.

### D. Reglas de disciplina sobre la segunda pierna
Cortar tras el 1er ganador, solo antes de las 9:30, cortar tras 2 perdidas: efectos chicos (±$2k sobre ~$19k) y no consistentes. Solo-premarket empeora. No se aplican.

### E. Sus pilares de lider y float sobre la segunda pierna
`pilares/sp_ross_filtros_bt.py`, log `reportes/sp_ross_filtros_bt.log`; 2023-26, 7 periodos.

Segunda pierna TODO TODAS:

| Filtro | Trades | R/trade | $ | Periodos + | Ganadores >=1R que corta |
|---|---|---|---|---|---|
| Todos | 589 | +0.105R | +$30.8k | 7/7 | 0 |
| TOP2 (solo la 1ra o 2da que mas sube) | 332 | +0.079R | +$13.1k | 5/7 | 46 |
| TOP5 | 529 | +0.110R | +$29.0k | 5/7 | 8 |
| Float <20M | 405 | +0.117R | +$23.7k | 7/7 | 29 |
| Float <10M | 316 | +0.162R | +$25.5k | 6/7 | 41 |
| **Sin dias frios** | 443 | **+0.158R** | **+$35.0k** | **7/7** | 17 |
| TOP5 + sin frio | 393 | +0.166R | +$32.5k | 7/7 | 24 |

- "Solo la lider" (su regla del 20/08) no ayuda a la segunda pierna. Por ranking: la #1 da +0.12R, la #2 +0.03R y la #4 +0.31R.
- Float chico sube el R pero baja los $.
- El unico filtro que sube R y $ y queda 7/7 es el de mercado frio.

## Veredicto (10/12 madrugada)

1. **El bot positivo a largo plazo que mas se parece a como gana Ross es la segunda pierna TODO**: curl despues de la sacudida, el H&S invertido de BMGL y AEMD.
   - Sin filtros: 589 trades, +0.105R, +$30.8k a $500/R, positiva en los 7 semestres 2023-2026. 2023 es fuera de muestra (nunca mirado al disenarla).
   - La variante CAL ya esta en paper en Reddit desde el 10/12.
2. **Mejora candidata: no operar en dias frios** (6to pilar de Ross).
   - +0.158R y +$35.0k, 7/7.
   - Corta 17 ganadores >=1R, y en 2026b los dias frios fueron buenos.
   - Necesita el OK de Lean (regla no-filtrar-ganadores). Si se aprueba: primero en sombra al lado de la paper.
3. **Copiar sus entradas no funciona** (RETEST, PMH7, rupturas de redondos, v2): su ventaja esta en el tape y el L2, que con velas de 1m no se ven.
4. Riesgos de la segunda pierna (ya conocidos):
   - La ventaja es fina y depende de pocos corredores grandes.
   - Con 5-8c de slippage se rompe.
   - El paper de diciembre va a medir el slippage real.
