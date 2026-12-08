# Busqueda de SHORTS para mercado nervioso (pedido de Lean 02/12/2026)

Reglas escritas ANTES de correr nada. SOLO LECTURA, ninguna orden.

## Datos
- Regimen HMM de `shortgap/backtest.regimes()`: usa info hasta el cierre previo y esta disponible desde 2018.
- Dias NERVIOSO por año: 2018 53, 2019 8, 2020 88, 2021 22, 2022 165, 2023 14, 2024 13, 2025 32, 2026 28.
- ETFs: diarias ajustadas 2016-2026. Indices: SPY, QQQ, IWM, DIA. Sectores: los 9 SPDR.
- Intradia: velas 5m RTH de QQQ, SPY e IWM, 2018-2026.
- Acciones: diarias split-ajustadas 2018-2026 del universo `datos_sip`, que incluye deslistadas.
  - Ojo: la lista de deslistadas de Alpaca es incompleta para 2018-2020. Faltan acciones que se fueron a cero, y eso le juega EN CONTRA a los shorts, o sea que el sesgo es conservador.
- Facil de pedir prestado (ETB): dato actual de Alpaca. Es un proxy imperfecto.

## Episodios para validar
| Episodio | Periodo |
|---|---|
| E1 | 2018 |
| E2 | 2019-2020 (covid) |
| E3 | 2021-2022 (bear 2022) |
| E4 | 2023-2026 |

## Criterio para "sirve", fijado antes
En los trades con señal en dia NERVIOSO:
1. Promedio neto > 0 en al menos 3 de los 4 episodios. Cada uno de esos episodios necesita 5 o mas trades.
2. t-stat del total NERVIOSO >= 2.0, agrupando por fecha de señal (los trades del mismo dia no son independientes).
3. Las variantes vecinas tambien tienen que dar positivo, no un solo pico.
4. En acciones ademas:
   - tiene que sobrevivir con cobertura contra QQQ (exceso vs QQQ > 0), para no ser solo "el mercado bajo";
   - y tiene que sobrevivir solo con acciones ETB.

Se prueban unas 100+ variantes, asi que se esperan 5+ falsos positivos con t ~ 2. Por eso pesa mas la consistencia entre episodios que el t-stat.

## Costos
| Tipo | Costo |
|---|---|
| ETFs diario | 0.04% ida y vuelta |
| Intradia ETF | 0.02% ida y vuelta |
| Acciones | 0.10% ida y vuelta + prestamo 3% anual |

## Estrategias

### ETFs diarios (SPY, QQQ, IWM, DIA; S8 usa sectores)
Todas entran al cierre del dia de señal y salen al cierre.

| # | Estrategia | Señal de entrada | Salida |
|---|---|---|---|
| S1 | RSI2 short (Connors) | cierre < SMA200 y RSI2 > 90 (variante 95) | cierre < SMA5 (tope 20 dias) |
| S2 | Double 7s (Connors) | cierre < SMA200 y cierre = maximo de 7 cierres | cierre = minimo de 7 cierres (tope 20 dias) |
| S3 | IBS | cierre < SMA200, IBS > 0.85 y dia verde | variante a: al dia siguiente; variante b: con IBS < 0.2 o 5 dias |
| S4 | 3 dias arriba | cierre < SMA200 y 3 subas seguidas | cierre < SMA5 (tope 20 dias) |
| S5 | Rebote muerto a SMA20 | cierre < SMA50, SMA50 bajando (vs 10 dias atras), maximo >= SMA20, cierre < SMA20, 3 cierres previos < SMA20 | stop: cierre > maximo del dia de señal; si no, a los 10 dias |
| S6 | Donchian (tortuga) | cierre < minimo de 20 dias | cierre > maximo de 10 dias (tope 60 dias) |
| S7 | Momentum temporal (Moskowitz) | cada viernes: retorno 6m < 0 y cierre < SMA200 | se sostiene mientras siga la condicion |
| S8 | Sectores debiles | cada viernes, con SPY < SMA200: short a los 2 de 9 sectores con peor retorno a 63 dias | 1 semana |

### Intradia (5m; QQQ, SPY, IWM)
| # | Estrategia | Regla |
|---|---|---|
| S9 | Momentum intradia (Gao et al. 2018) | si el retorno cierre previo -> 10:00 es < 0: short a las 15:30 y cubre 15:55. Variante Baltussen: si el retorno cierre previo -> 15:30 es < 0 |
| S10 | Fade de gap arriba del indice | gap >= +0.5% (variantes 0.3/0.8) y la primera vela de 5m es roja: short al cierre de esa vela, stop en el maximo del dia, salida 15:55 |
| S11 | Rechazo de VWAP | despues de 10:00 y antes de 15:00, con 6+ velas seguidas debajo de VWAP: vela con maximo >= VWAP y cierre < VWAP -> short. Stop maximo de la vela +0.05%; target 2R o 15:55. Un trade por dia |
| S12 | Arranque bajista | 9:30 -> 10:00 <= -0.4% (variante -0.7%): short 10:00, stop en el maximo 9:30-10:00, salida 15:55 |
| S13 | Descomposicion (referencia) | short de noche (cierre -> apertura) vs short de dia (apertura -> cierre) |

### Acciones (precio >= $5, $vol 20d >= $20M; entrada al cierre)
| # | Estrategia | Señal | Salida |
|---|---|---|---|
| S14 | Deriva tras gap abajo | gap <= -5% y volumen >= 3x | a los 5/10/20 dias. Variante "cierre debil": cierre en el 30% inferior del rango |
| S15 | Perdedores semanales | cada viernes, los 20 peores a 5 dias (variante 10) | 1 semana |
| S16 | Pata short del momentum | ultimo dia del mes, 20 peores por retorno de 126 dias saltando 5 dias | 21 dias |
| S17 | Beta alta | cada viernes, 20 con mayor beta a 60 dias vs QQQ | 1 semana |
| S18 | Parabolico (Qullamaggie) | +50% en 5 dias y primer dia rojo (cierre < apertura y < cierre previo) | stop: cierre > maximo de la corrida; salida 5/10 dias |
| S19 | Ruptura fallida | maximo > maximo de 20 dias, pero cierra debajo de ese nivel, en el 30% inferior del rango, rojo y con volumen >= 1.5x (variante con maximo de 250 dias) | stop: cierre > maximo del dia; salida 5 dias |
| S20 | Debil en dia fuerte | QQQ >= +1%, accion <= -2%, volumen >= 1.5x | 5 dias |
| S21 | Gap and crap diario | gap >= +5%, cierre < apertura y < cierre previo, volumen >= 3x | 5/10 dias |

### Mezclas
Se definen despues de la primera ronda y se anotan aca antes de correrlas.

## Ronda 1, lo que salio (02/12, noche)

### ETFs
- Seguir la tendencia bajista pierde: Donchian, momentum temporal, sectores debiles y el rebote a SMA20.
- Lo unico que da positivo con NERVIOSO es la familia "vender el rebote sobrecomprado dentro de una baja": S1 RSI2, S3 IBS y S4 3 subas.
  - Solo S3b pasa el criterio, y por poco.
  - Casi todo viene de E2 y E3; E4 da flojo.

### Intradia
- Ningun short intradia en indices sirve en dias nerviosos: S9 a S12 dan negativo o cero.
- En dias nerviosos el indice tiende a SUBIR de apertura a cierre: el short de dia da -0.13%.

### Mezclas, fijadas antes de correrlas
| # | Regla |
|---|---|
| M1 | Consenso: cierre < SMA200 y 2 de 3 entre {RSI2 > 90, IBS > 0.85 con dia verde, 3 subas seguidas}. Cubre con cierre < SMA5 o IBS < 0.2 (tope 10 dias). |
| M2 | S3b solo si QQQ tambien esta bajo su SMA200 (mercado bajista confirmado). |
| M3 | S3b con stop catastrofico: cierre > maximo del dia de señal x 1.03. |
| M4 | Transferencia, la validacion honesta: S1(90), S3b, S4 y M1 SIN CAMBIOS en otros ETFs que no se usaron. Son 9 sectores SPDR + SMH, XBI, KRE, XHB, XRT. |
| M5 | Cartera: S1(90) + S3b + S4 en los 4 indices, solo señales NERVIOSO, $10k por señal. Curva por año y peor caida. |

## Ronda 2, lo que salio
- M4, la transferencia a 14 ETFs no usados, mantiene el patron: positivo en E1-E3 con NERVIOSO.
  - M1 consenso pasa: +0.94%, t 3.3, 165 trades.
  - Pero E4 (2023-26) da NEGATIVO en casi todo. Los nerviosos recientes fueron caidas cortas con rebote en V (ago-24, abr-25), y ahi el rebote sigue.
- M5 cartera en indices: +$10.2k en 9 años a $10k por señal. Viene casi todo de 2020 y 2022. 2023-2026 da +$0.3k.

Ultima mezcla permitida, para no minar: **M6** = M1 + SMA50 < SMA200 del propio ETF (baja prolongada, no caida corta). Se corre en indices y en los 14 ETFs.

## Ronda 3: acciones S14 a S21 (resultado)
- En dias NERVIOSO, TODOS los shorts de acciones pierden. En acciones ETB pierden en los 4 episodios.
  | Estrategia | NERVIOSO, solo ETB |
  |---|---|
  | S14 gap abajo, 20 dias | -3.7% |
  | S15 perdedores semanales | -2.8%/sem |
  | S17 beta alta | -2.6% |
  | S20 debil en dia fuerte | -1.7% |
- Los que dan positivo en total (S16 momentum, S18 parabolico, S21 gap and crap) solo ganan en acciones que NO son ETB, y no en dias nerviosos.
  - Es lo mismo que el fade de gaps: el edge esta donde no se puede pedir prestado.

### Hipotesis espejo, fijada antes de correrla
Reversion de liquidez de Nagel (2012, "Evaporating Liquidity"): con VIX alto, comprar a los perdedores de corto plazo rinde mas. 2018-2026 es fuera de la muestra de ese paper.

**L1:**
- Cuando: cada viernes cuyo dia esta en NERVIOSO.
- Que: COMPRAR los 20 peores a 5 dias (variante 10). Universo: precio >= $5, $vol 20d >= $20M.
- Salida: 1 semana.
- Costo: 0.1% ida y vuelta.
- Control: lo mismo en semanas NO nerviosas.
- Es LONG; se reporta como alternativa, no como short.
