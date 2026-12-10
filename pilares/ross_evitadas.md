# Lo que Ross evita y por que (09/12/2026, pedido de Lean: "asi podemos evitar perdidas tambien")

Fuente: pilares/ross_real.csv, columna **Motivo** (codigos separados por `;`). Se carga en filas `Evito` (acciones
que descarto) y en sus filas `Opero` con `PERDIDA` (por que perdio, segun el). 23 videos procesados (30/10-09/12).

## Motivos, cuantas veces y si el bot lo puede medir

| Motivo | Evito | En sus perdidas | Que significa | ¿Medible con nuestros datos? |
|---|---|---|---|---|
| PRECIO_BAJO | 10 | - | < $1-2: rafagas de centavos, muy negociada; su punto dulce es $3-10 | Si (PX_MIN ya es $2; el backtest a $1 dio -0.29R) |
| FLOAT_ALTO | 3 | 1 | float de 40M a 300M | Si (float de la lista de candidatas) |
| POCO_VOLUMEN | 3 | 1 | pop con 100-400k acc: "si no hay volumen, los demas no ven lo que yo veo" | Si (volumen del dia antes de la senal) |
| EASY_BORROW | 1 | 3 | se puede shortear gratis -> vendedores aplastan las rupturas | Si: Alpaca da `easy_to_borrow` en /v2/assets |
| TOPPING_TAILS | 2 | 3 | varias velas con mecha larga arriba antes de la entrada = debilidad | Si (velas 1m) |
| VOL_ROJO_MAYOR | 1 | 1 | velas rojas con mas volumen que las verdes | Si (velas 1m) |
| RUPTURA_TECHO_PLANO | - | 2 | sus perdidas grandes de nov (PEPG, PXLW) fueron rupturas de techo plano en mercado frio | Si (patron) |
| EXTENDIDA | 1 | 1 | ya hizo la suba after hours y llega cansada | Si (suba after hours vs cierre) |
| RESISTENCIA_PROBADA / POCO_RECORRIDO | - | 2 | ya rechazada 2 veces en ese nivel, o target = max premarket a pocos centavos | Parcial |
| PRECIO_ALTO / SPREAD_GRANDE | 1 | 1 | > ~$15 con spread ancho y poco volumen | Si (spread de cotizaciones) |
| VENDEDORES_L2 / VENDEDORES_ARRIBA | 3 | - | ordenes grandes visibles en el ask | No (no tenemos level 2) |
| EXTRANJERA_DUMPING / HALTS_ERRATICOS | 3 | - | china/Singapur con venta sostenida desde el inicio | Parcial |
| BUYOUT / SUBA_FALSA_RS | 3 | - | compra de la empresa (lateral) o % falso por reverse split | Si (rango minimo; ajuste de split) |
| SIN_CATALIZADOR / DEBIL / VIEJO | 3 | - | sin noticia fuerte ni tema de mercado | Parcial (titulares) |
| ATENCION_DISPERSA | 1 | - | muchas baratas a la vez reparten el volumen | Si (cuantas candidatas con RVOL alto) |
| APERTURA_SIN_COLCHON | 1 | - | despues de 9:30 ET solo opera si ya esta verde en el dia | Si (regla de horario) |

## Ojo: evitar no es "nunca"
- **PARA 03/11**: la descarto por vendedores en el ask y despues fue su mejor trade (+$15,128) cuando probo fuerza.
- **TNMG 30/10**: no entro en 3.30 por poco volumen, espero ~1M de acciones y gano +$2,757.
Muchos motivos son "todavia no", no "nunca". Un filtro que bloquee para siempre se come ganadores.

## Reglas de manejo del dia que repite
- Primer trade del dia chico; usa la ganancia como colchon para arriesgar mas despues.
- Arranque rojo fuerte -> corta el dia ("mis dias buenos no empiezan asi").
- Despues de un dia rojo grande: stops super ajustados, sale si no funciona enseguida.
- Mercado frio: tamano chico hasta juntar +4x la meta diaria en la semana.

## Proximo paso (no aplicado todavia)
Probar en backtest como filtro de la sombra Ross los motivos medibles: EASY_BORROW, TOPPING_TAILS antes de la
entrada, VOL_ROJO_MAYOR, POCO_VOLUMEN (< ~1M acc al momento de la senal), FLOAT_ALTO, EXTENDIDA, y la regla de
arranque rojo. Por la regla no-filtrar-ganadores: solo se aplica si no bloquea ganadores pasados del bot.
