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

## Backtest 09/12 (pilares/evitadas_bt.py, sombra Ross v2 2024-26 con reglas del paper, 2.922 trades)
Base: -0.080R/trade, -$89.657. Ningun filtro vuelve positivo al bot.

| Filtro | Trades | R/trade | $ | Mejora en periodos | Ganadores >=1R bloqueados |
|---|---|---|---|---|---|
| base (paper hoy) | 2922 | -0.080 | -89.657 | - | - |
| volumen >= 1M antes de entrar | 1782 | -0.124 | -110.158 | 2/5 | 57 |
| topping tails = 0 (ult. 10 velas) | 2050 | -0.092 | -65.931 | 4/5 | 97 |
| rojo/verde <= 1 | 2827 | -0.093 | -109.850 | 2/5 | 4 |
| extendida < 50% (suba antes de 04:00) | 2712 | -0.077 | -83.432 | 4/5 | 5 |
| no easy_to_borrow (dato de HOY, sesgado) | 2408 | -0.088 | -81.428 | 3/5 | 24 |
| cortar el dia tras la 1ra perdida | 1058 | -0.060 | -24.503 | 5/5 | 125 |
| cortar tras 2 perdidas seguidas | 2204 | -0.083 | -67.803 | 5/5 | 51 |

Lectura:
- Los filtros de Ross NO se trasladan a nuestras entradas: con poco volumen o con topping tails el bot no pierde mas
  (los ganadores del bot tienen mediana 1 topping tail, los perdedores 0). Filtrar por volumen empeora.
- "Cortar tras la 1ra perdida" pierde menos en los 5 periodos, pero sobre todo porque opera 1/3 de los trades de un
  sistema que pierde; la mejora por trade es chica (-0.080 -> -0.060R) y bloquea 125 ganadores >= 1R.
- "Extendida < 50%" es lo unico casi neutro y que bloquea pocos ganadores (5), pero la mejora (-0.003R) es ruido.
- Conclusion: el problema no es lo que Ross evita; es el momento de entrada. Nada aplicado (no-filtrar-ganadores).

## Actualizacion 09/12 (39 videos, 06/10-09/12)
Conteo de motivos al sumar octubre:
- **Evito:** PRECIO_BAJO 15, MUY_NEGOCIADA 10, POCO_VOLUMEN 8, FLOAT_ALTO 7, YA_SE_DIO_VUELTA 5,
  TOPPING_TAILS 4, VOL_ROJO_MAYOR 4, BUYOUT 4, CATALIZADOR_DEBIL 4, HISTORIAL_POP_DROP 4.
- **En sus perdidas (27):** TOPPING_TAILS 5, RESISTENCIA_PROBADA 4, EXTENDIDA 4, EASY_BORROW 3,
  RUPTURA_TECHO_PLANO 3, VOL_ROJO_MAYOR 3, COMPRAR_DIP_EN_CAIDA 2.

Codigos nuevos:
- MUY_NEGOCIADA / NO_SE_ALEJA: compradores y vendedores apilados en el level 2; la accion no "se aleja".
- COMPRAR_DIP_EN_CAIDA: compro un dip que era reversion. DKI 08/10 (-$7.6k desde el pico) y CLRO 27/10.
- DIA3, BAJO_VWAP, BAJO_SMA200, SECTOR_FLOJO (energia), RIESGO_DESLISTADO, SOBREOPERAR_BACKSIDE.
- Accion `Hubiera`: lo que dice que habria operado un dia que estuvo ausente (YMAT 19/10).

Pistas de ENTRADA, que es donde esta la diferencia con el bot:
- **"Pull away" (que se aleje).** Espera rebotes cada vez mas grandes con volumen creciente antes de entrar.
  Ejemplos: VIVK 09/10, DKI 08/10 y AI? 27/10. En AI? el primer curl tenia poco volumen y entro cuando llego una
  vela de 800k acciones.
- **Dip vs reversion (dicho por el en DKI 08/10).** Si antes del dip hay topping tails o un tweezer top y la venta
  trae mas volumen que la suba, es reversion y no se compra.
- **Cambio de atencion.** Cuando la lider cae y otra empieza a curvar, entra en la otra. Ejemplos: WX 26/10,
  TCRT 13/10 y GIXI 12/10.
- **Sus grandes ganadores.** Son rupturas de techo plano o doble techo en chinas sin noticia, con float < 2M, que
  ya se movieron after hours: SXTC 07/10 (+$50k), PARA 03/11 (+$15k) y NRSN 25/11 (+$28k).

## Actualizacion 09/12, tanda 2 (22/09-05/10, 48 videos en total)
Patron de perdida que se repite, en palabras de Ross (29/09):
- **"1ra vela 1m en hacer nuevo maximo" en mercado frio.** Perdio asi LABT -6k y PMAX -14k (28/09) y NXL -2.8k
  (01/10). Antes de la entrada aparecen velas cada vez mas chicas con volumen decreciente en la subida, un pullback
  con alto volumen y topping tails. En frio espera que falle, entra cerca de un soporte ya formado, toma ganancia
  en el doble techo y no agrega.
- **Agrandar o agregar arriba despues de ganar.** KITT 25/09 -18k, IMCC 23/09 -15k con 40k acciones, MTEC 28/09
  -10k con 60k acciones. Codigos TAMANO_GRANDE y AGREGAR_ARRIBA.
- **Regla dicha el 24/09.** "Evito las acciones que ya mostraron topping tails grandes: si lo hicieron una vez,
  lo vuelven a hacer".
- **Sus ganadores grandes de esta tanda.** BENF +22k (short interest 43%, utilizacion 98%, costo de prestamo
  +200%) y SXTC +50k. Son short squeezes de float chico que ya venian moviendose.
