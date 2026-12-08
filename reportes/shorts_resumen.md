# Shorts para mercado nervioso: resumen (02/12/2026)

Reglas y criterio fijados antes de correr nada: `shorts/PLAN.md`.

## Alcance
- **Datos:** 2018-2026, regimen HMM al cierre previo.
- **Cuatro episodios:** 2018, 2019-20 (covid), 2021-22 (bear) y 2023-26.
- **Probado:** 21 estrategias, unas 55 variantes.
- **Universo de acciones:** 6.391 acciones, incluidas las deslistadas.
- **Scripts:**
  - `shorts/bt_etfs.py`
  - `shorts/bt_intradia.py`
  - `shorts/bt_acciones.py`
  - `shorts/bt_mezclas.py`
  - `shorts/bt_m6.py`
  - `shorts/bt_l1.py`
- **Salidas:** `reportes/shorts_*.txt`

**Criterio para "sirve":**
- con señal en dia NERVIOSO, positivo en al menos 3 de 4 episodios;
- t-stat de 2.0 o mas;
- en acciones, ademas, sobrevivir con cobertura contra QQQ y solo con acciones ETB.

## Resultado corto
1. **En dias nerviosos, el short en general pierde.**
   - Shortear el indice 1 dia cada dia nervioso da -0.21% por trade.
   - De apertura a cierre en dia nervioso, el indice tiende a SUBIR: el short de dia da -0.13%.
   - En dias nerviosos el mercado rebota fuerte y los shorts se comen el rebote.
2. **Shorts que siguen la baja:** Donchian, momentum, sectores debiles, ruptura hacia abajo, arranque bajista, rechazo de VWAP y momentum intradia. Todos pierden o dan cero.
3. **Shorts en acciones con señal en dia nervioso:** pierden todos. Solo en acciones ETB pierden en los 4 episodios.
   - Gap abajo: -3.7%.
   - Perdedores semanales: -2.8%/semana.
   - Beta alta: -2.6%.
   - Debil en dia fuerte: -1.7%.
   - Los que ganan en total (parabolico, pata short del momentum, gap and crap) ganan solo en acciones dificiles de pedir prestado y no en dias nerviosos.
4. **Lo unico que pasa el criterio:** vender el REBOTE SOBRECOMPRADO en ETFs que estan bajo su SMA200 (RSI2 > 90, IBS > 0.85 o 3 subas seguidas).
   - El "consenso 2 de 3" (M1) con las reglas sin tocar en 14 ETFs no usados: +0.94% por trade, t 3.3, 165 trades.
   - **Pero solo gana en bajas largas** (2018, 2020, 2022).
   - En 2023-26 pierde (-2.1% en 12 trades): los nerviosos recientes fueron caidas cortas con rebote en V.
   - Cartera en los 4 indices a $10k por señal: +$10.2k en 9 años, casi todo de 2020 y 2022. 2023-26: +$0.3k. Peor caida -$6k.
5. **Espejo, LONG (no pedido, pero es lo que aparece):** comprar los 20 peores de la semana cuando la semana es NERVIOSA (Nagel 2012).
   - Positivo en los 4 episodios: +1.8% por semana, mediana +1.1%.
   - Las semanas calmas pierden: -1.0%.
   - t 1.8, no llega al criterio.
   - Colas enormes: -31% en la semana del 06/03/2020. Sin las 5 mejores semanas queda en +0.3%.
   - Conclusion: no pasa.

## Conclusion
No aparecio un short que funcione de forma confiable en mercados nerviosos, tampoco mezclando. El unico candidato (vender rebotes sobrecomprados en ETFs bajo su SMA200) es real en bajas largas tipo 2022, pero no sirvio en los nerviosos de los ultimos 3 años. Hay pocas señales por año.

La sombra RSI2 ya tiene una parte de esto (short RSI2 > 90 en dia nervioso).
