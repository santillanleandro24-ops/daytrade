# Bot de day trading — Alpaca Paper y LIVE

Bot de day trading automático en Alpaca: paper `PA3YVWVSEVR7` por defecto, o cuenta real `196985472` con `--live`. El asistente coordina escaneo, análisis, entradas, gestión y journal sin intervención por trade cuando la ejecución está configurada en ese modo.

> Paper usa dinero simulado; LIVE usa dinero real. Cambiar estas instrucciones no inicia operaciones ni activa LIVE en una automatización existente.

---

## 1. Flujo de un día

```
08:00–08:25 CT   scan.py        → candidatos (TradingView + spread)
                 analyze.py     → VWAP, ATR, ORB, HOD, extendido, contexto SPY/QQQ
                 (decisión)     → tabla del candidato: setup, entrada, stop, target, riesgos
                 order.py       → chequeos de reglas → bracket en Alpaca → journal
                 manage.py      → cada 60 s: breakeven, lock, trailing, cortes horarios
hasta 11:30 CT   (nuevas entradas permitidas; máx. 4 trades)
14:45 CT         manage.py      → flatten.py --force → nada queda abierto overnight
```

Todas las horas son de Chicago (CT), que es la hora del usuario. El mercado abre 08:30 CT y cierra 15:00 CT.

---

## 2. Archivos

| Archivo | Qué hace |
|---|---|
| `alpaca_common.py` | Carga las keys del `.env` y verifica endpoint y cuenta del modo seleccionado. |
| `check_alpaca.py` | Muestra cuenta, reloj del mercado, equity y buying power. |
| `scan.py` | Scanner de TradingView + spread de Alpaca. |
| `analyze.py` | Métricas intradía por ticker (más SPY y QQQ). |
| `order.py` | Valida reglas y envía la orden bracket. |
| `manage.py` | Gestiona posiciones abiertas en loop. |
| `flatten.py` | Paper: cancela y cierra todo. LIVE: cancela órdenes y cierra posiciones completas de los tickers con filas abiertas en el journal real. |
| `loop_scan.py` | Escáner en loop (cada 2 min hasta 11:25 CT): busca señales ORB / HOD / pullback VWAP en movers del día y termina al encontrar una. |
| `weekly_report.py` | Genera `reportes/resumen_semana_<lunes>.md` desde el journal: totales, R, por día/setup, plan vs. manual, sombra VWAP, descartados, acumulado. |
| `journal.py` | Lee/escribe `journal.csv` y `descartados.csv`. |
| `journal.csv` | Una fila por trade. |
| `descartados.csv` | Una fila por candidato descartado, con el motivo. |
| `.env` | Keys de Alpaca (`APCA_API_KEY_ID`, `APCA_API_SECRET_KEY`, `APCA_API_BASE_URL`). Está en `.gitignore`. |

---

## 3. Seguridad (en todos los scripts)

| Qué | Por qué |
|---|---|
| Paper: la URL debe contener `paper-api`; LIVE: debe ser `https://api.alpaca.markets` | El modo LIVE requiere `--live` y credenciales `APCA_LIVE_*`. |
| La cuenta debe ser `PA3YVWVSEVR7` en paper o `196985472` en LIVE | Impide operar con otra cuenta. |
| Nunca imprime las keys | Evitar que queden en logs o capturas. |
| `.env` en `.gitignore` | Evitar subir las keys a git. |
| `.env` manda sobre variables del sistema (`override=True`) | Que no se cuelen keys de otra cuenta definidas en el entorno. |

---

## 3b. Capital virtual ($25,000)

Desde el 28/10 los trades se dimensionan sobre un **capital virtual**, no sobre el equity real de la cuenta paper (~$99k):

```
capital = VIRTUAL_CAPITAL + (equity real − VIRTUAL_BASE_EQUITY)
        = 25,000 + (equity real − 97,475.70)
```

Así las ganancias se reinvierten y las pérdidas se descuentan, como si la cuenta tuviera $25,000. El 2% de riesgo, el tope de nocional y el umbral del lock (1%) usan este capital. `check_alpaca.py` lo muestra con su % desde el inicio. Se configura en `alpaca_common.py` (`VIRTUAL_CAPITAL = None` vuelve al equity real).

**Por qué:** el usuario quiere operar con $25,000 sin resetear la cuenta paper (que borraría el historial y podría cambiar el número de cuenta que verifican los scripts).

## 4. `scan.py` — selección de candidatos

**Qué hace:** consulta el scanner de TradingView con estos filtros y ordena por volumen relativo:

| Filtro | Valor | Por qué |
|---|---|---|
| Precio | $5–$200 (paper); $5–$100 en real | Evita penny stocks (manipulables, spreads grandes). Desde 23/11 los escáneres llegan a $200 (ej. NVDA ~$164 con +33% quedó afuera), pero > $100 va a paper; en real solo como **excepción con puntaje 80+** aprobada por Lean para ese trade (`order.py --live --permitir-mas-100 --puntaje N`; sin eso lo frena). Backtest `backtest_price_band.py` (2024-26, mismo método): $100-$200 rinde igual o un poco mejor que $5-$100; no hay evidencia de que mejore ni empeore. |
| Market cap | > $2B | Empresas con liquidez y menos riesgo de movimientos erráticos. |
| Volumen promedio 10d | > 1M | Liquidez para entrar y salir sin mover el precio. |
| Dollar volume | > $20M | Idem, medido en dinero. |
| Orden | RVOL descendente, top 15 | Lo que hoy opera con volumen anormal tiene más chances de moverse. |

Por cada candidato muestra precio, % cambio, gap %, RVOL, una marca `*` si RVOL > 2, y el spread de Alpaca (marca si > 0.3%).

**Limitaciones conocidas:**
- El spread sale del feed **IEX**, que es un solo exchange: en los primeros minutos o en acciones poco líquidas da spreads absurdos. Para decidir se usa SIP con 15 min de demora (`feed=delayed_sip`), porque el plan gratuito no permite SIP en tiempo real.
- Temprano en la sesión el RVOL diario subestima el volumen real.

---

## 5. `analyze.py` — lectura del gráfico

**Uso:** `python analyze.py TICKER [TICKER...]` (SPY y QQQ se agregan siempre, como contexto de mercado).

| Métrica | Cómo se calcula | Para qué |
|---|---|---|
| VWAP | Desde las 9:30 ET con barras 1m (precio promedio ponderado por volumen) | Referencia principal: arriba = compradores en control. |
| ATR(14) 5m | Wilder sobre velas 5m cerradas | Mide cuánto se mueve "normalmente" la acción. |
| Distancia al VWAP en ATRs | (precio − VWAP) / ATR | Saber si está estirado. |
| Premarket high/low/volumen | Del scanner de TradingView | IEX casi no tiene datos de premarket. |
| HOD / LOD | Máximo/mínimo desde la apertura | Niveles de ruptura y resistencia. |
| ORB 5m | Rango de los primeros 5 minutos | Base del setup ORB. |
| Velas verdes seguidas 5m | Verdes con cada mínimo ≥ al anterior | Detectar subidas sin pausa. |
| **Extendido** | Sí si > 1 ATR **sobre** VWAP o ≥ 3 verdes seguidas | Comprar extendido = comprar tarde, con poco margen. |
| Debajo VWAP | Aparte de "Extendido" | Sólo operamos long; debajo de VWAP no hay setup. |
| Tendencia de volumen | Pendiente de las últimas 5 velas 5m | Una ruptura con volumen cayendo es sospechosa. |

---

## 6. Setups permitidos (sólo long)

| Setup | Condición | Tipo de entrada |
|---|---|---|
| **ORB 5m** | Ruptura del rango de los primeros 5 min, con volumen y sobre VWAP. Si ya corrió > 1R, no perseguir. | Stop-limit |
| **Pullback VWAP** | Acción en tendencia que retrocede a VWAP con volumen decreciente y rebota con confirmación. | Limit |
| **Breakout HOD** | Ruptura del máximo del día tras ≥ 5 min de consolidación. | Stop-limit |

**Por qué stop-limit en las rupturas:** una orden limit de compra por encima del precio se ejecuta *ya*, antes de la ruptura. La stop-limit sólo se activa cuando el precio llega a la entrada, y el límite (+0.3%) evita pagar cualquier precio si se dispara. Alpaca acepta brackets con entrada stop-limit (confirmado el 28/10 con GMAB). Si alguna vez la rechazara, `order.py` cae a un plan B: vigila el precio cada 5 s (máx. 15 min) y cuando toca la entrada manda un bracket limit.

Descarte automático por criterio: spread > 0.3%, setup extendido, debajo de VWAP, sin tendencia clara, o SPY/QQQ claramente en contra.

---

## 7. `order.py` — reglas antes de enviar

**Uso:**
```
python order.py TICKER ENTRADA STOP TARGET --setup {ORB,VWAP,HOD}
       [--signal HH:MM] [--extended Si/No] [--fake-bo "..."] [--reason "..."] [--dry-run]
```

| Regla | Valor | Por qué |
|---|---|---|
| Corte horario | No entra después de 11:30 CT | Después de la primera parte de la sesión el volumen cae y los setups fallan más. |
| Entrada temprana (desde 02/12) | No entra antes de las 09:00 CT (`NO_ENTRY_BEFORE_CT`) | Backtest 01/12 sobre 55 trades: antes de 09:00 hubo 7 ganadores (+$2.429) y 15 perdedores (−$4.240), neto +$1.829, positivo en los dos períodos. Solo Jarvis; los manuales no. Las señales previas se anotan en `descartados.csv` como "Sombra 09:00" para seguir midiéndolas. Deja sin efecto la regla 08:55 de media posición. |
| Máximo de trades | 4 por día | Evitar sobreoperar. |
| Pérdidas seguidas | Tras 3, se termina el día | Cortar los días malos antes de que se agraven. |
| Target mínimo | ≥ 2R | Con 2R alcanza con acertar ~1 de cada 3 para no perder. |
| Riesgo por trade | 2% del equity | Ninguna pérdida individual es grave. |
| Acciones | floor(equity × 2% ÷ (entrada − stop)) | El tamaño se ajusta a la distancia del stop: stop ajustado = más acciones, mismo riesgo. |
| Tope de notional | La posición no supera el 100% del equity (calculado al precio límite) | Con stops muy ajustados el 2% pediría más dinero del que hay. |
| No perseguir | Frena si el último precio está > 0.3% sobre la entrada | Entrar tarde empeora el riesgo/beneficio. |
| Sólo long | El stop debe estar debajo de la entrada | Alcance del experimento. |
| **Una posición por industria** | Frena si ya hay una posición abierta o entrada pendiente de la misma industria (TradingView, ej. "Precious Metals") | 02/11: HMY y CDE (metales preciosos) bajaron juntas. Verificado: no habría bloqueado ningún ganador previo. |

Los trades del día y las pérdidas seguidas se reconstruyen desde los fills del día en Alpaca (un trade = la posición pasa de 0 a algo y vuelve a 0), así cuentan también los cierres manuales.

**Envío:** orden **bracket** con time-in-force **DAY**: entrada + take profit + stop loss en un solo envío. Así la posición nunca queda sin stop. Después espera hasta 60 s el fill, muestra la hora (CT) y el precio, y agrega la fila al journal.

`--dry-run` corre todos los chequeos y muestra la orden sin enviarla.

---

## 8. `manage.py` — gestión de la posición

**Uso:** `python manage.py [--vwap-exit]` (corre en loop cada 60 s mientras haya posiciones o entradas pendientes).

R se mide desde el **fill real** y el **stop inicial** del journal: `R = (precio − fill) / (fill − stop inicial)`.

Breakeven, trailing y lock se disparan con el **pico**: el máximo de las velas 1m desde la entrada (no sólo el último precio), para no perder un toque que pase entre dos revisiones. La "entrada" es la hora real del fill (`filled_at` de Alpaca), no la de envio: fix del 25/11 (HPQ: una limit enviada 08:57 que lleno 09:02 tomo el maximo de 08:58, previo al fill, como pico de +1R y subio el stop a breakeven al instante; salio -0.08R en 65 s).

| Regla | Qué hace | Por qué |
|---|---|---|
| **+1R → breakeven** | Sube el stop al precio de fill | A partir de ahí el trade no puede perder. |
| **Lock 50% del pico** | Se activa cuando el pico llegó a **+1R** y la ganancia del pico es **≥ 1% del equity**. Desde ahí el stop asegura el 50% del pico (pico +$1,400 → asegura +$700). Si el precio ya está en ese nivel, o Alpaca rechaza el stop por estar pegado al precio, vende a mercado | Pedido del usuario el 28/10: nunca devolver más de la mitad de lo ganado. El % del equity escala con el capital; esperar a +1R deja respirar al trade al principio. |
| **+1.5R → trailing** | Stop 1 centavo debajo del último higher low de velas 1m | Acompañar la suba protegiendo la estructura. |
| **Nunca bajar el stop** | Se queda con el stop más alto de todas las reglas | Regla del brief: no mover el stop en contra. |
| Salida por VWAP | Si una vela 5m cierra debajo de VWAP con volumen > promedio de 5: cierra | Regla del brief. **Apagada por defecto**; se activa con `--vwap-exit`. Apagada, se evalúa igual **en sombra**: la primera vez que se hubiera disparado se anota en la columna `Sombra VWAP` del journal (hora, precio, R), sin cerrar nada (ver §11). |
| **11:30 CT** | Cancela entradas del journal que no llenaron | Una stop-limit DAY podría activarse después del corte. |
| **14:45 CT** | Ejecuta `flatten.py --force` y termina | Nada overnight. Las órdenes DAY vencen al cierre y la posición quedaría sin stop. |

Los stops se mueven con *replace* (PATCH) de la orden stop hija del bracket, no con órdenes nuevas: así el take profit y el stop siguen vinculados (si se ejecuta uno, se cancela el otro).

Al cerrarse un trade completa en el journal: precio y hora de salida, resultado en R, motivo (Target / Stop / Stop movido / VWAP 5m / Flatten 14:45 / Cierre manual) y si la salida fue según el plan.

**Pruebas sin tocar nada:** `--dry-run`, `--simulate TICKER FILL STOP TARGET`, `--now HH:MM`.

---

## 9. `flatten.py` — botón de pánico

Cancela todas las órdenes abiertas y cierra todas las posiciones de la cuenta paper. Pide escribir `SI` para confirmar; `--force` saltea la confirmación (sólo lo usa `manage.py` a las 14:45).

---

## 10. Journal

**`journal.csv`** (columnas del brief diario): Fecha, Ticker, Setup, Hora señal, Hora orden, Entrada plan, Fill entrada, Stop, Target, Acciones, Precio salida, Hora salida, Resultado R, Extendido, Alerta fake BO, Aprobado, Motivo selección, Motivo salida, **Salida según plan**, **Sombra VWAP**, Order ID.

"Sombra VWAP" dice si la salida por VWAP (apagada) se hubiera disparado y dónde: comparar esa R con el "Resultado R" real muestra si la regla habría sumado o restado.

"Salida según plan = No" marca las intervenciones manuales, para poder medir por separado el resultado del sistema y el de las decisiones del momento.

**`descartados.csv`**: Fecha, Hora, Ticker, Motivo.

Se guardan en UTF-8 con BOM para que Excel muestre bien los acentos.

---

## 11. Decisiones tomadas y por qué

| Fecha | Decisión | Por qué |
|---|---|---|
| 12/10 | Sólo lectura en la primera etapa | Validar datos y cuenta antes de operar. |
| 12/10 | Ejecución por API en vez del ticket de TradingView | Verifica cuenta y endpoint por código, más confiable que leer "Paper USD" en pantalla. |
| 12/10 | Premarket desde TradingView | IEX no registra la mayoría del volumen premarket. |
| 12/10 | "Extendido" sólo hacia arriba | Estar debajo de VWAP no es estar extendido para un long; se muestra aparte. |
| 12/10 | Stop-limit para ORB/HOD | Una limit sobre el precio compra antes de la ruptura. |
| 26/10 | Análisis de CSX, RITM, TENB (operados desde el navegador, cerrados a mano) | Los 3 tocaron +1R después; ninguno tocó el stop. Salir antes de +1R fue lo que más costó. |
| 26/10 | Simulación: plan "Chrome" (BE +1R, trailing 1m) +$3,799 vs. salidas manuales +$1,337 vs. `manage.py` original +$1,307 | Base para cambiar `manage.py`. Muestra chica (3 trades), resultado sólo orientativo. |
| 28/10 | Trailing con velas 1m (antes 2m) | Lo pide el brief (el plan Basic de TradingView no tiene 2m) y en la simulación protegió mejor. |
| 02/11 | Una posición por industria (`order.py`) | Pedido del usuario: posiciones del mismo sector se mueven juntas y duplican el riesgo. Backtest contra el journal: sólo habría frenado CDE (02/11). |
| 28/10 | Capital virtual de $25,000 con reinversión (`VIRTUAL_CAPITAL`) | Operar con el capital que el usuario piensa usar en real, sin resetear la cuenta paper. |
| 28/10 | Salida por VWAP apagada por defecto + registro en sombra | En RITM habría cerrado en +0.07R un trade que después hizo +1.4R; en un pullback a VWAP la entrada está en el VWAP y cruzarlo un rato es normal. Con 1 sólo caso no alcanza para descartarla: la sombra mide en cada trade si habría sumado o restado. Revisar con 20–30 trades. |
| 28/10 | Cancelar entradas pendientes a las 11:30 | Las órdenes DAY siguen vivas después del corte. |
| 28/10 | Lock de ganancia ($2,000 → asegura $1,000) | Pedido del usuario durante GMAB. |
| 28/10 | Reemplazado por lock 50% del pico desde +$1,000 (`LOCK_MIN_USD`, `LOCK_KEEP`) | Pedido del usuario durante ADT: "si llegó a +$1,400, no dejar en la mesa más de $700". |
| 28/10 | Breakeven/trailing/lock usan el máximo de velas 1m | Corrige el punto ciego de revisar sólo el último precio cada 60 s. |
| 28/10 | Lock: umbral 1% del equity (`LOCK_MIN_PCT`) y sólo después de +1R (`LOCK_MIN_R`) | Un monto fijo no escala con el capital. Simulación del día: lock desde el 1% sin esperar +1R habría sacado a GMAB en +$826 (pico temprano de +0.62R) en vez de +$3,610; con "1% y +1R" el día da +$4,403 vs. +$1,619. |
| 28/10 | Journal con columnas del brief + `descartados.csv` | Medir el sistema y los descartes, no sólo los trades. |

---

## 12. Limitaciones y riesgos conocidos

- **Revisión cada 60 s:** los niveles se detectan con el máximo de velas 1m, pero el stop se mueve recién en la siguiente revisión; si el precio sube y baja muy rápido dentro del mismo minuto, el stop llega tarde.
- **Lock 50% con stops ajustados:** en acciones de movimiento chico el nivel del 50% queda a centavos del precio y puede vender en un retroceso normal (pasó en ADT).
- **VWAP de IEX ≠ VWAP real:** IEX es ~2–3% del volumen; en TENB difirió 20 centavos del SIP.
- **Notional al 100% del equity:** con stops ajustados en acciones baratas casi todas las posiciones usan toda la cuenta. Un gap brusco puede superar la pérdida planeada; el stop no protege de saltos.
- **Fill por encima del disparo en stop-limit:** en GMAB llenó 13 centavos arriba, el riesgo real fue 2.19% en vez de 2%.
- **Muestra chica:** las conclusiones sobre gestión salen de 3–5 trades; revisar con 20–30.

---

## 13. Comandos útiles

```bash
python check_alpaca.py
python scan.py
python analyze.py TICKER1 TICKER2
python order.py ADT 7.46 7.37 7.64 --setup VWAP --dry-run
python manage.py
python flatten.py
python loop_scan.py --exclude ADT,PRCH
python weekly_report.py            # semana actual
python weekly_report.py --fecha 2026-10-22
```

### 02/11 — Salida por tiempo (90 min en 0)
Si un trade no llegó a +1R en 90 minutos desde la entrada y el precio vuelve a la entrada (≥ fill), `manage.py` cierra a mercado ("Tiempo 90 min"). Busca evitar que una posición que oscila alrededor de 0 termine perdiendo. Backtest contra el journal: todos los ganadores llegaron a +1R antes de los 90 min (el más lento, BHC, en 85 min), así que la regla no frena a ninguno. Constante `TIME_STOP_MIN` en manage.py.

### 02/11 — HMY y DAL no cuentan
A las 12:50 CT se cerraron HMY y DAL a pedido del usuario: la lógica cambió a mitad del día (una posición por industria + salida por tiempo). El día cuenta con RIVN (+1,38R, +$685,80) y CDE (stop, −1R, −$384,30) = +$301,50. HMY (−$147,24) y DAL (−$171,00) no cuentan: `VIRTUAL_BASE_EQUITY` se ajustó 99.226,37 → 98.908,13 y `weekly_report.py` las excluye (`EXCLUDED_TRADES`). Siguen en el journal como registro.

### 02/11 — Carpeta propia
Todos los scripts, el journal, los reportes y el skill se movieron de la raíz de `openclaw` a `openclaw\daytrading\`. Los comandos se corren desde esa carpeta. Tiene su propia copia de `.env` (ignorada por git); la de la raíz queda para otros scripts.

### 03/11 — Dashboard
`python dashboard.py` (o `python weekly_report.py`, que lo llama al final) genera `reportes/dashboard.html`: capital desde $25.000, ganadores/perdedores con %, ganancia diaria promedio, rendimiento del período, curva de capital y % por semana o mes, filtrable por semana o mes. Arranca en $25.000 el 22/10: los trades anteriores al 29/10 (operados sobre ~$99k) se escalan a $25k, por eso su capital es más alto que el "capital virtual" de `check_alpaca.py`, que empezó el 29/10.

### 03/11 — El capital virtual incluye los primeros 5 trades
Pedido del usuario: los trades del 22 al 28/10 (CSX, RITM, TENB, GMAB, ADT) también los hizo el bot, así que su ganancia escalada a $25k (+$1.417,30) se suma al capital y se reinvierte. `VIRTUAL_BASE_EQUITY` pasó de 98.908,13 a 97.475,70 (incluye un ajuste de −$10,58 entre journal y equity real). Desde ahora el capital virtual de `check_alpaca.py`/`order.py` es igual al capital del dashboard: $25.000 + todos los trades que cuentan.

### 04/11 — HOD/ORB antes de las 08:55 CT van con media posición (en prueba hasta los 30 trades)
Pedido del usuario: desde el 05/11, un HOD u ORB cuyo fill sea antes de las 08:55 CT va con la mitad de las acciones (constante `EARLY_HALF_UNTIL` en `order.py`). Motivo: hasta el 04/11 los 5 HOD/ORB que llenaron antes de 08:55 perdieron (GEN, CDE, INTC, NVO, RKT) y los 3 ganadores llenaron a las 08:56 o después (RIVN, GMAB, TEVA). Backtest sobre los 19 trades: real +$2.184 / +9,02R → con la regla +$2.983 / +11,55R. No frena ganadores: solo achica.
Cómo funciona: si `order.py` corre antes de las 08:55 con un setup ORB/HOD, no manda el stop-limit nativo sino que hace polling. Si el precio toca la entrada antes de las 08:55, manda un bracket limit con la mitad de las acciones y anota "Mitad de tamaño (fill antes de 08:55 CT)" en Motivo selección. Si llegan las 08:55 sin tocar, manda el stop-limit nativo con el tamaño completo, igual que antes. VWAP no cambia.
Evaluación a los 30 trades: comparar el resultado real de los trades marcados contra el doble (tamaño completo). Si la mitad perdió plata frente al tamaño completo, sacar la regla.

### 06/11 — Lock por plata: pico ≥ $400 asegura la mitad aunque no llegue a +1R (en prueba hasta los 30 trades)
Pedido del usuario después de LUNR (06/11): llegó a +$487 (+0,96R), no activó breakeven ni lock por medio centavo y terminó en stop (−1,06R, −$546). Desde el 06/11, `manage.py` activa el lock del 50% también cuando el pico de ganancia del trade llega a $400 (constante `LOCK_USD`), aunque no haya llegado a +1R. El stop sube a entrada + 50% del pico y sigue subiendo con el pico; nunca baja. La salida queda como "Lock $400" en Motivo salida si cierra a mercado; si salta la pierna stop, queda como Stop. Las demás reglas no cambian.
Backtest (`backtest_be_lock.py` + variante en $, 23 trades escalados a $25k): real +$1.766 → +$2.535 (+$769); solo cambian LUNR (−$546 → +$216) y VERX (+$199 → +$207); no frena ganadores. Ojo: muy sensible al umbral ($300 frena GMAB y BHC; $500 no cambia nada) y elegido mirando LUNR.
Evaluación a los 30 trades: para cada trade con pico ≥ $400 y < +1R, comparar el resultado real contra lo que habría hecho sin la regla. Si costó plata, sacarla.

### 08/11 — Desde el 09/11 los HOD no se operan: van "en sombra"
Pedido del usuario. Si `order.py` recibe `--setup HOD` desde el 09/11 (`SHADOW_SETUPS`, `SHADOW_FROM`), hace todos los chequeos y calcula el tamaño igual que siempre, pero no manda nada a Alpaca: registra la señal en `sombra.csv` (con los FRENOS que habría tenido en real). Los HOD en sombra no cuentan para el máximo de trades ni ocupan industria.
Al cierre, `python sombra_eval.py` simula cada HOD en sombra con velas 1m y las reglas actuales: entrada stop-limit hasta las 11:30 sin cancelaciones a mano, mitad si llena antes de 08:55, breakeven +1R, lock 50% (+1R y 1% del capital, o pico ≥ $400), trailing desde +1.5R, stop por tiempo a los 90 min, flatten 14:45. Dentro de una vela, primero el stop (conservador). El fill simulado es el precio planeado (en real los HOD llenaron hasta 0,27% peor).
Validación con los 8 HOD pasados: GEN, NVO, INTC, RIVN y TEVA dan casi igual que en real; las diferencias (GMAB, CDE, LUNR) salen de reglas agregadas después (lock $400, stop por tiempo).
08/11: `sombra.csv` tiene la columna "Min base": minutos desde que se hizo el máximo que el HOD rompe, medido en el minuto del fill (0 = rompe un máximo recién hecho). Hasta el 06/11 los 3 HOD ganadores tuvieron 16–35 min de base y 4 de 5 perdedores 0–8 min (LUNR, 25 min, perdió igual). Evaluar con la sombra si "HOD solo con base ≥ 15 min" se sostiene.
08/11 (más tarde): el usuario decidió NO pasar HOD a sombra y seguir operándolo con las reglas nuevas (mitad antes de 08:55 y lock $400). Motivo: aplicando esas reglas a los 23 trades, HOD pasa de −$60 a ~+$1.335 y el total de +$1.763 a ~+$3.305 (optimista: reglas elegidas mirando estos trades; RIVN llenó 1 min después del corte y GMAB quedó a $2 del lock). `SHADOW_SETUPS = ()` en order.py; el modo sombra queda armado por si se quiere activar. Los minutos de base de los HOD reales se pueden calcular a posteriori con velas 1m (`sombra_eval.base_minutes`).

### 08/11 — HOD solo con 15 min de base (en prueba hasta los 30 trades, desde el 09/11)
Pedido del usuario. `order.py` (constante `HOD_MIN_BASE = 15`): para un HOD calcula los minutos de base (desde que se hizo el máximo del día, velas 1m). Si son menos de 15, no manda la orden todavía: espera (cada 15 s) a que la base llegue a 15 min y recién ahí manda el stop-limit. Si mientras espera el precio toca la entrada, se descarta ("rompió sin base"). Después de esperar, la regla 08:55 se vuelve a evaluar con la hora real. Pasado el corte de 11:30, cancela.
Con los 8 HOD al 06/11: pasan GMAB (16), RIVN (20), TEVA (35) y LUNR (25); quedan afuera GEN, CDE, INTC (0) y NVO (8). Real −1,31R → +2,76R; no frena ganadores, pero el corte se eligió mirando esos 8 trades.
Evaluación a los 30 trades: HOD operados (todos con base ≥ 15) y HOD descartados por "rompió sin base" (en descartados.csv): qué habrían hecho estos últimos con velas 1m. Si algún descartado ganaba, revisar.

### 10/11 — Modo `--live` y autorización de ejecución automática
Pedido de Lean: permitir el mismo funcionamiento automático en LIVE que en paper. El asistente y la automatización pueden seleccionar setups, enviar, modificar y cancelar órdenes y gestionar salidas sin confirmación por trade cuando la ejecución esté configurada explícitamente como LIVE. Esto reemplaza la instrucción anterior de entregar comandos para que Lean los ejecute. Actualizar instrucciones no activa LIVE ni envía órdenes.
- Se activa solo agregando `--live` al comando (`order.py`, `manage.py`, `flatten.py`, `check_alpaca.py`). Sin `--live` todo sigue igual (paper PA3YVWVSEVR7). El modo se decide en `alpaca_common.py` al importar (`LIVE = "--live" in sys.argv`).
- Con `--live`: keys `APCA_LIVE_*` del `.env`; frena si la URL no es exactamente `https://api.alpaca.markets` o si la cuenta no es `LIVE_ACCOUNT = "196985472"`; capital = equity real (sin capital virtual); `journal_real.csv` y `descartados_real.csv`; imprime `*** MODO LIVE: CUENTA REAL, DINERO REAL ***`.
- En la ejecución LIVE, usar `check_alpaca.py --live`, `order.py ... --live` y `manage.py --live`. El gestor debe mantenerse activo con posiciones o entradas pendientes; volver a iniciarlo tras una nueva entrada si terminó por quedar vacío. No cambiar de modo ni saltar controles ante errores; reconciliar envíos inciertos antes de reintentarlos.
- `flatten.py --live` pide `SI`; el cierre automático usa `--live --force` y no requiere intervención. Filtra por tickers con filas abiertas de `journal_real.csv`, pero cierra la posición completa y cancela las órdenes de cada símbolo incluido. No operar tickers con inversiones u órdenes ajenas al bot. En `order.py --live` la regla de "una posición por industria" solo cuenta posiciones del bot.
- Probado offline con una API simulada (sin red, keys falsas): config, frenos de URL y de cuenta, sizing con equity $26.000 (CNH 12.38/12.19 → 2.100 acciones por tope notional), flatten solo del bot, manage dry-run. Paper probado sin cambios.
- Respaldos: `*.bak_prelive`. La preparación LIVE puede hacerla el asistente con `python check_alpaca.py --live` y `order.py ... --dry-run --live` dentro de una ejecución configurada como LIVE. Esta actualización de instrucciones no ejecutó esas comprobaciones ni operaciones. Pendiente: dashboard live; decidir setups live en la revisión de los 30 trades. Los reportes y el dashboard actuales siguen siendo paper.

### 11/11 — Día y revisión de los 30 trades
Día: INTC stop (−1R, −$253), SMCI target (+1.91R, +$575), RKLB salida por tiempo 90 min (+0.71R, +$194), OKLO manual (−0.11R, −$21) = **+$495**. Capital virtual $27.886.
Intervenciones del usuario: stop de RKLB subido a mano a 66.98 y luego 67.00 (salió igual por la regla de tiempo, cuenta como plan); stop de OKLO a breakeven 26.48 con el precio en 26.475, disparó al instante y llenó 26.46 (marcado "Salida según plan: No"). Lección: antes de mover un stop a mano, verificar que quede debajo del bid.
Revisión de los 30 trades: `reportes/revision_30_trades_2026-11-11.md`. Resumen: +12.76R en 31 trades (+0.41R, PF 1.97, DD 2.75%); VWAP aporta el 86% del R; fills antes de 08:55 suman −1.93R. Mitad antes de 08:55: cumple el criterio para sacarla (costó $603 en 2 ganadores), decisión pendiente del usuario. Lock $400: sin activaciones, sigue en prueba. HOD base 15: +2.10R en 4 trades, no frenó ganadores, se mantiene. Sombra VWAP: −0.26R neto, sigue apagada.

### 11/11 — Botón EJECUTAR ORDEN para LIVE (desde el 12/11)
El asistente no envía órdenes con dinero real. Flujo LIVE: el asistente detecta y analiza la señal y corre `python preparar_orden.py <args de order.py> --live`, que hace el `--dry-run` y, si pasa todos los chequeos, deja `orden_pendiente.json` con vencimiento a los 5 min (si algo frena, no deja nada). Después avisa al usuario. El usuario hace doble clic en **EJECUTAR ORDEN** (escritorio, o `EJECUTAR ORDEN.bat`) → ve el resumen → ENTER envía / ESC cancela. `ejecutar_pendiente.py` borra la pendiente antes de enviar (no se puede mandar dos veces), corre `order.py` (que repite todos los chequeos, incluido "no perseguir") y, si `manage.py` no está corriendo, lo arranca en otra ventana (`--live` si la orden es real). Registro en `logs/ordenes_boton.log`. `PROBAR BOTON.bat` = mismo flujo con `--dry-run`; una pendiente con `"solo_prueba": true` nunca se envía. Probado el 11/11: rechazo de orden frenada, dry-run LIVE de INTC (410 acc., riesgo $164) y botón de prueba del usuario. Riesgo LIVE: 2% (igual que paper).
Actualización 11/11: el botón de escritorio ahora es **BOTON TRADING** (`boton.pyw`, ventana tkinter siempre arriba): revisa `orden_pendiente.json` cada 2 s; sin orden queda gris; con orden se pone verde, suena, muestra resumen y cuenta regresiva, y **un clic** envía (botón "Cancelar orden" aparte). Misma lógica de seguridad que `ejecutar_pendiente.py` (que queda como respaldo de consola). Probado por el usuario el 11/11 con una orden "solo_prueba".


### 12/11 — Primer día LIVE (cuenta 196985472) + paper en paralelo
Corte manual a las 11:07 (pedido del usuario). Mercado: gap fuerte en IA (CRWV +15%), giro bajista 09:05–09:30 (QQQ bajo VWAP) y recuperación desde 09:40.
- **Real**: CRWV HOD 433 acc. 57.2494 → 57.8903 (stop movido) = **+$277.51** (+0.53R). Equity $26,000 → $26,276.98.
- **Paper**: SMCI HOD 980 acc. 28.3475 → 28.67 (+$316, +0.64R, lock 50%); CRWV HOD 469 acc. 57.3558 → 57.97 (+$288, +0.47R). INTC VWAP limit 60.70 nunca llenó (cancelada al cortar). Total **+$604**, capital virtual $28,483.
- **Real vs paper en CRWV**: la real compró 10.6 ¢ mejor y vendió 8 ¢ peor → +2.7 ¢ por acción a favor de la real (slippage nulo).
- **Señales perdidas en real por la demora del clic**: INTC (VWAP; al ejecutar ya estaba >0.3% sobre la entrada → no perseguir) y SMCI (HOD; el stop-limit llegó con el precio ya en 28.35 y Alpaca lo **rechazó**; el reintento lo frenó la regla de base porque el nuevo HOD reinició la base — error del asistente al preparar el reintento).
- Frenadas por regla: IREN (08:48) y SMCI (08:46) rompieron sin base (<15 min) y volvieron — la regla de base evitó dos fake breakouts. SMCI 09:32 frenado a mano (pedido del usuario) cuando la base perdió su piso con QQQ bajo VWAP.

Cambios del día (efectivos desde el 13/11):
1. **Botón: gestor real**. `manage_corriendo(live)` ahora distingue paper de real (antes el `manage.py` de paper hacía creer que la cuenta real ya tenía gestor y el botón no arrancaba `manage.py --live`; el usuario lo arrancó con `GESTIONAR LIVE.bat`, que queda en el escritorio como respaldo).
2. **order.py "YA ROMPIO"**: en ORB/HOD, si al enviar el último precio ya está en la entrada o arriba (dentro de no perseguir 0.3%), manda limit al precio limit en vez de stop-limit; si Alpaca rechaza el stop-limit de forma asincrónica, reintenta una vez como limit si sigue dentro del margen. Probado con simulación (4 casos, nada enviado).
3. **preparar_orden.py**: las rupturas (ORB/HOD) vencen a los 10 min (VWAP sigue en 5). Proceso: preparar las rupturas cuando el precio está a ≥0.5% de la entrada, para que el clic llegue antes.
4. **Dashboard**: selector Paper / Real / Comparar (comparación señal por señal con P&L de cada cuenta y diferencia por acción). Lee `journal_real.csv` y las notas "REAL:" de `descartados.csv`.
Pendiente (no aplicado): para VWAP, evaluar chequear "no perseguir" al preparar y dejar la limit esperando — antes backtest contra ganadores (regla: no filtrar ganadores).
5. **Botones de venta en la CUENTA REAL** (abajo en la ventana BOTON TRADING): cada 10 s lee (solo lectura) las posiciones reales del bot (tickers de `journal_real.csv` sin salida) y muestra un botón **VENDER <TICKER>** por posición con acciones y P&L (verde si gana, ámbar si pierde), más el rojo **VENDER TODO (REAL)**. Un clic + "Sí" corre `flatten.py --live --force [--only TICKER]`: cancela stop/target de ese ticker y vende a mercado; el resto de la cuenta no se toca. Tiene su propio bloqueo (funciona aunque haya una entrada esperando fill). Queda en `logs/ordenes_boton.log`; `manage.py --live` anota la salida como "Cierre manual/flatten", Salida según plan = No. Para paper, Claude corre `flatten.py [--only TICKER]` a pedido.

Revisión HOD base 15 min (12/11, barras SIP 1m del 09/11): **ASX** (rompió 33.56→ ~08:46, stop base 33.19) habría llegado a +1.25R a las 08:58 y el lock 50% lo sacaba a las 09:00 en ~33.90 → **≈ +0.6R** (tope de nocional ~741 acc., ≈ +$200): la regla filtró un ganador chico. ASX volvió a romper con base de 30 min a las 09:28 (válido; no se tomó) y llegó a 34.79 sin tocar 1R → ≈ +0.1R por tiempo. **AG** (rompió 15.83 a las 08:47, base mínima 15.60) nunca llegó a +1R (máx. 15.97), tocó 15.60 a las 09:07 → **≈ −1R** (o +0.3R por tiempo si el stop quedaba 1 ¢ abajo). Con SMCI e IREN del 12/11 (rupturas falsas), balance de lo frenado: 1 ganador chico, 1 perdedor/neutro, 2 falsas → la regla sigue a favor. Seguir midiendo.

Backtest idea VWAP "limit esperando" (12/11, `backtest_vwap_limit_esperando.py`, 18 señales VWAP del journal, barras SIP 1m, salidas simuladas iguales en todos los escenarios): clic con demora de 1/2/3 min vs. envío inmediato. **Idea descartada**: casi no cambia nada. Con 2 min de demora, idéntico (+6.2R); con 1 min, peor (−1R: la limit esperando llena SMCI 06/11, perdedor que la regla actual salteaba); con 3 min, recupera solo BHC (+0.8R) — CVNA, NVTS, MDLN e INTC, una vez que se escapan, no vuelven a la entrada. Los VWAP que corren son los buenos y no vuelven; los que vuelven suelen fallar. **Lo que sí importa es la demora del clic**: regla actual con 1 min +7.2R (prom +0.48R), 2 min +6.2R, 3 min +0.5R (prom +0.04R) → el edge de VWAP se pierde si el clic tarda ~3 min. Prioridad: clic rápido (aviso inmediato, teléfono más adelante).
Demora del clic (12/11): Lean hace clic ~5 s después de que el botón se pone verde; los ~70 s entre la orden paper y el clic real (INTC, SMCI, CRWV) eran del proceso de Claude (mandaba primero la paper, que espera el fill, y después preparaba la real). Desde el 13/11: **preparar la REAL primero, después la paper**. `preparar_orden.py` ahora escribe "PREPARADA" en `logs/ordenes_boton.log` para medir preparada → clic.

Backup (12/11): `backup_drive.py` zipea toda la carpeta daytrading + los .bat del escritorio (SIN `.env` ni `__pycache__`) a `..\backups` y a `G:\My Drive\Backup bot trading` (Google Drive para escritorio; guarda los últimos 30). Lo corre `weekly_report.py` al cierre de cada día. Las claves del `.env` las guarda Lean aparte.


### 13/11 — Día LIVE 2
Mercado: QQQ −2.4% (venta fuerte desde la apertura), semis e IWM débiles. Corte 10:15 por decisión de Lean tras el +2R.
- **NU HOD** (base 15 min desde 08:53, entrada 12.75, stop 12.59, target 13.07): real 2054 acc. 12.745 → 13.07 target = **+$666.97 (+2.10R)**, equity $26,943.95; paper 2227 acc. 12.751 → 13.07 = +$711 (+1.98R). Clic 3 s después de preparar (preparar REAL primero funcionó).
- KDP HOD frenada antes de enviar (base rompió el piso 36.49 < stop 36.54; luego cayó a 35.92). LUNR gap falló en el ORB.
- **Regla QQQ sobre VWAP eliminada** (backtest 33 trades: con QQQ bajo VWAP 9/10 ganadores, +0.83R prom.). NU entró con QQQ en caída.
- Lean quiso cerrar NU en 0 cuando estaba lateral; se dejó según plan (salida 90 min) y terminó en +2R.
- Conexión: Git Bash se colgó >5 min; desde hoy los scripts corren por PowerShell con corte de 30 s.
- **Medición VWAP (desde 14/11, sin cambiar reglas)**: `analyze.py` muestra "Retroceso" (% de la subida del día devuelta: hod−precio / hod−apertura) y "VWAP 15 min" (pendiente del VWAP). En cada VWAP se anota ambos en Motivo selección. Hipótesis (13/11, 16 VWAP): perdedoras SMCI/OKLO devolvieron 67–73% (ninguna ganadora con subida real >49%); IONQ/CDE entraron con VWAP subiendo +0.3–1.3% en 15 min (ganadoras ~0%). Revisar con 10 VWAP más antes de convertirlo en regla.

## Escaneo de fuerza relativa: scan_rs.py (16/11)
- `python -u scan_rs.py [--top 20] [--min-cap 10]`. Solo lectura, no cambia reglas: solo suma candidatos.
- TradingView, todo el mercado: acciones (no ETFs) con market cap > $10B, precio $3-100, verdes en el dia, volumen promedio > 1M y $ volumen > $20M. Ordena por % de cambio y muestra cuanto le ganan a QQQ (columna vsQQQ).
- Correrlo junto con scan.py, sobre todo cuando QQQ esta debajo del VWAP: muestra las grandes que aguantan (el 16/11 aparecieron TSN, CMCSA, KHC, T, GIS).
- El spread sale de IEX y en acciones grandes suele exagerar (marca SPREAD>0.3% aunque el NBBO real sea angosto): confirmar con delayed_sip antes de descartar.
- Despues, los candidatos pasan por analyze.py y las mismas reglas de siempre (VWAP, base HOD, 2R).

## Dia 16/11 (lunes)
- Mercado debil: QQQ debajo del VWAP casi toda la mañana; lo recupero 09:55.
- Descartados: SMCI (rompio sin base), TSN e INTC (perdieron VWAP), KDP HOD (orden en ambas cuentas, perdio el piso de la base 36.71 a las 10:01 antes de romper 36.93: cancelada; paper la cancelo Claude, real Lean con VENDER TODO).
- CMCSA VWAP (primer candidato de scan_rs.py): toco 25.63 con VWAP 25.62, vela 10:08 verde con vol 2.7x. Retroceso 40%, VWAP 15 min +0.02%. Limit 25.66, stop 25.57, target 25.84.
  - Paper: fill 25.66 10:11, +1R a las 10:37 -> breakeven, salio en 25.66 11:26 (0R, segun plan).
  - Real: clic 10:11:29 (33 s despues de preparada), fill 25.66 a las 10:22:50; Lean vendio a 25.66 10:23:51 con VENDER CMCSA por un malentendido (penso que yo le decia que venda). 0R, "Salida segun plan: No".
- Aprendizaje: aclarar siempre que el boton VENDER es opcional y que el plan es dejar correr.

## Modo premarket en scan.py y scan_rs.py (17/11)
- Problema: antes de las 08:30 CT los campos regulares de TradingView (close, change, gap, RVOL, Value.Traded) son de la sesion anterior, asi que el escaneo de las 08:00 repetia los candidatos de ayer.
- Ahora, antes de las 08:30 CT de un dia habil, los dos scanners pasan solos a MODO PREMARKET (forzar con --pm, o --regular para lo contrario):
  - scan.py: premarket_close $5-100, cap > $2B, vol promedio > 1M, vol PM > 100k. Ordena por PMvol% = volumen premarket / volumen diario promedio 10d (no es RVOL).
  - scan_rs.py: cap > $10B, premarket_change > 0, vol PM > 50k, orden por % premarket y vsQQQ con el % premarket de QQQ.
  - Sin spread (IEX en premarket da spreads absurdos).
- Despues de las 08:30 volver a correrlos (modo normal). Solo cambia el armado de candidatos, no las reglas.
- Ojo: los snapshots de Alpaca antes de la apertura comparan contra el cierre de 2 dias atras (prevDailyBar), no sirven para el % premarket.

## Dia 17/11 (martes)
- Mercado: QQQ/SPY laterales en la apertura y despues caida (QQQ minimo 646.9, SPY 727). QQQ debajo del VWAP casi todo el dia.
- NKE ORB 08:35 (gap PM +6%): paper media posicion (regla 08:55) 359 @ 40.50, fake breakout, stop 40.05 08:36:50 (-0.90R). Real: el polling de order.py --live seguia esperando; Lean aprobo frenarlo (no habia enviado nada). Real sin perdida. Lean hizo doble clic en el boton: se proceso una sola vez (ejecutar_pendiente borra la pendiente antes de enviar).
- CHYM VWAP 08:50 (toco 33.79, VWAP 33.86, vela vol 2.6x, retroceso 22%, VWAP 15 min +0.25%): real 790 @ 34.07, paper 852 @ 34.02. Stop 09:35: real 33.755 (-$249, -0.98R), paper 33.74 (-1.03R).
- Despues de 2 perdidas, Lean pidio solo setups muy claros (QQQ sobre VWAP, vol >= 2x). No hubo. Corte 11:00.
- Hallazgo: el scanner publico de TradingView mostro los datos de ayer hasta ~09:30 CT (casi 1 hora despues de la apertura). Revisar: posible demora del endpoint sin login. Mientras tanto, en la primera hora usar analyze.py / movers de Alpaca para los candidatos.

## ORB solo en paper (17/11, decision de Lean)
- order.py: LIVE_EXCLUDED_SETUPS = ("ORB",). Con --live, un ORB da FRENO "ORB esta excluido de la cuenta real", asi que preparar_orden.py --live no deja orden pendiente y el boton nunca se pone verde con un ORB.
- Paper sigue operando ORB igual (con la regla 08:55 de media posicion) para juntar datos.
- Motivo: 4 ORB en paper = -$32 (RITM +$52*, RKT -$331, CNH +$409, NKE -$162). Lean prefiere probar en paper antes de usar dinero real. Va contra "no filtrar ganadores" (filtraria CNH), pero es decision explicita del usuario y no frena la toma de datos.
- Re-evaluar en la revision de los 60 trades paper (ideal >= 10 ORB). Backup: logs/order_backup_20261117.py.
- Proceso: cuando haya un ORB, Claude lo manda solo en paper y le avisa a Lean que no hay orden real.

## Regimen de mercado: regimen.py (17/11, solo informativo)
- `python -u regimen.py` a las 08:00 CT, junto con check_alpaca. HMM gaussiano de 3 estados (CALMO / NORMAL / NERVIOSO) sobre QQQ diario desde 2018 (retorno y rango). Con el cierre de ayer da la probabilidad de cada regimen para hoy. Implementado en numpy (sin librerias extra).
- Guarda una fila por dia en regimen_diario.csv para cruzar con el journal en la revision de los 60 trades.
- Analisis inicial (16 dias paper): NORMAL +$276/trade (9/10 ganadores), NERVIOSO +$54/trade (9/19), CALMO 2 dias. Los 2 peores dias fueron NERVIOSO + gap arriba y caida.
- NO cambia reglas. Se le muestra a Lean cada mañana y se decide con datos que conviene hacer.

## Puntaje de setup 1-100 (desde 18/11, informativo)
Pedido de Lean: calificar cada señal antes de operar. 100 = cumple todo y tiende a ser claro ganador; 50 = puede ganar o darse vuelta facil.
Requisito previo: si falla una regla dura (2R, extendido, spread, horario, industria) no se puntua, se descarta.

| Criterio | Puntos |
|---|---|
| Contexto mercado: QQQ arriba de VWAP y con pendiente a favor; sin patron gap y caida | 25 |
| Fuerza relativa vs QQQ (sube mas que QQQ, aguanta cuando QQQ baja) | 15 |
| Volumen: vela de señal > 1.5x el promedio; en pullback VWAP, volumen decreciente al bajar | 20 |
| Estructura: consolidacion limpia >= 5 min / toque real del VWAP, minimos crecientes, sin mechas largas de rechazo | 20 |
| Espacio hasta el target: sin resistencia (high premarket, cierre/high de ayer, numero redondo) antes de 2R | 10 |
| Catalizador o volumen premarket fuerte (ver escala abajo, desde 23/11) | 0 a 20 |

**Catalizador (desde 23/11, pedido de Lean):** un buen catalizador puede ser algo muy fuerte y le puede subir el puntaje a una señal no tan fuerte.
- 0 = sin noticia · +5 = débil (noticia del sector, PMvol alto sin noticia clara) · +10 = medio (resultados arriba de lo esperado, upgrade, guidance mejor) · +20 = fuerte (cambio/vuelta de CEO, fusión/compra, aprobación FDA, contrato muy grande, guidance muy por encima), mejor todavía si el mercado acompaña.
- Con +20 una señal de 65-79 puede pasar a 80+ (paper + real). El puntaje total se topa en 100.
- No salva una regla dura: si falla 2R, extendido, spread, horario o industria, se descarta igual.
- Caso que lo origino: NVDA 23/11 (vuelve el CEO, QQQ +7.8%): Lean compro a mano el rebote a 160.63 y vendio a 164.02 (+$847).
- Se anota en el journal: `order.py ... --puntaje NN --catalizador "tipo: detalle"` (columnas Puntaje y Catalizador). En la revision de 60 trades se mide si las señales con catalizador fuerte rinden más.

Bandas (escala de Lean): 90-100 cumple todo, claro ganador · 80-89 mucha mas pinta de ganador que de perdedor (paper + real) · 65-79 mas a favor que en contra pero con dudas (paper; real solo si el contexto ayuda) · 50-64 moneda al aire, se puede dar vuelta facil (solo paper) · < 50 no se opera.
El puntaje va en --puntaje NN (columna Puntaje del journal, desde 23/11; antes iba en --reason). En la revision de 60 trades se mide si el puntaje separa ganadores de perdedores antes de usarlo como filtro (regla "no filtrar ganadores").

## 18/11: dia sin trades (regimen NERVIOSO 68%)
- QQQ gap arriba (+0.76% PM, high 665) y perdio VWAP en la apertura: patron gap y caida. Recupero VWAP 09:02-09:22 y volvio a perderlo; nuevos minimos a las 10:20 (653.07). El regimen anticipo bien el dia.
- 0 trades en ambas cuentas. Descartados: BRBR (extendida, luego retroceso 56%), RBLX y VIK (rompieron HOD extendidas >1.9 ATR), CMG (pullback VWAP limpio pero rebote sin volumen, puntaje ~42).
- Patron del dia: las lideres de fuerza relativa subieron en linea recta sin pausas (sin pullback ni base) mientras el indice caia, con volumen IEX casi nulo. Primer dia usando el puntaje 1-100: ninguna señal paso 65.
- Corte manual 10:47 CT (Lean), sin posiciones ni ordenes abiertas.

## Salida +0.5R en dias NERVIOSO (en prueba desde el 30/11, solo paper; pedido de Lean 26/11)
- Si `regimen_diario.csv` dice NERVIOSO para hoy (correr `regimen.py` a las 08:00, si no, manage.py no lo activa), `manage.py` (solo paper, nunca `--live`) mueve el limit del bracket a **fill + 0.5R** apenas toma la posicion y vende todo ahi; si el precio ya esta en ese nivel, vende a mercado. Esos dias no aplica la salida por tiempo de 90 min. Motivo en el journal: "Target +0.5R (nervioso)". La orden se planifica igual que siempre (target 2R en `order.py`), asi la columna Target guarda el plan normal.
- Motivo (backtest_teorias.py, 48 trades): 15 de los 22 perdedores fueron en dias NERVIOSO. Vendiendo en +0.5R esos dias: ganadores 11 -> 17 de 27, -2.50R -> -1.50R, -$235 -> +$799 (regla neta: perdedores salvados > ganadores recortados). Costo: los ganadores grandes quedan en +0.5R (NVTS, CNH, SMCI ~+2R). Con +0.5R/-1R hace falta 67% de aciertos; el backtest dio 63%. En dias no nerviosos seria muy malo (+10.87R -> +3.41R), por eso solo esos dias.
- Sombra: despues del cierre correr `python -u sombra_05r.py`. Simula el plan normal de manage.py (2R, BE +1R, locks, higher low, 90 min, 14:45) en velas 1m y anota en `sombra_05r.csv` como habria terminado cada trade y la diferencia en $. Calibracion (`--calibrar`, 26/11): 35 de 42 trades dentro de 0.25R del resultado real; las diferencias son reglas que no existian todavia (lock $400, 90 min) y el bug de hora de fill arreglado el 25/11.
- Evaluacion: a los ~20 trades nerviosos con esta regla. Si el acumulado de `sombra_05r.csv` dice que la regla CUESTA plata contra el plan normal, sacarla (constante `NERV_TP_R` / `NERV_MODE` en manage.py).

## Dias de cierre temprano (26/11)
`alpaca_common.horarios_del_dia()` lee el calendario de Alpaca: si el mercado cierra antes (Black Friday, vispera de Navidad: 13:00 ET = 12:00 CT), `order.py` corta entradas a cierre - 60 min (11:00 CT) y `manage.py` cancela entradas a esa hora y hace flatten a cierre - 15 min (11:45 CT). Dias normales: 11:30 y 14:45 como siempre. Reddit (shortgap/live.py) no tiene este ajuste: no correrlo en dias de cierre temprano.

## Revision de 60 trades y opciones C + D (08/12, decision de Lean)
Revision completa: `reportes/revision_60_trades_2026-12-08.md` (`python -u revision_60.py`). 60 trades +3.87R (+0.06R/tr),
+$1,096; desde el 12/11 -0.31R/tr (VWAP -10.68R en 21 trades). Ventaja no probada.
- **C - Puntaje P4 (desde el 09/12, paper):** `puntaje4.py` calcula 4 factores en la vela 1m de la senal:
  volumen de la vela >= 1x (+10 / -10), base desde el HOD >= 15 min (+10 / -10), hora >= 09:30 CT (+10; 08:55-09:30 0;
  antes -10), QQQ debajo de su VWAP (+5). P4 = 50 + factores. `order.py` lo calcula solo, lo agrega al Motivo de
  seleccion y **solo envia si P4 >= 70**. Si es menor, no envia y lo anota en `descartados.csv` como "Sombra P4" con el
  plan (revision_60.py las simula con el plan normal). En los 60 trades (dentro de la muestra): P4 >= 70 24 trades
  +7.99R; < 70 36 trades -4.12R; habria pasado a sombra 8 ganadores >= 1R (entre ellos SPCX 08/12 +2.85R, P4 65).
  El puntaje 1-100 manual (seccion de 18/11) sigue como dato, pero ya no decide el envio en paper.
- **Quinto factor de P4, tendencia (08/12, Lean):** cierre del dia anterior de QQQ vs su promedio de 200 dias:
  arriba +10, debajo -10 (`tendencia_qqq` en `puntaje4.py`, se sabe antes de abrir). Backtest `p4_tendencia_bt.py`
  en los 60 trades: P4 >= 70 pasa a 20 trades +13.61R (+$3,072), 80% ganadores; desde el 12/11 7 trades -0.05R
  (+$449). No pasa a sombra ningun ganador >= 1R que el P4 de 4 factores enviaba. Con QQQ debajo del promedio
  (desde el 13/11) una senal necesita volumen + base + hora >= 09:30 a favor para llegar a 70: habra pocas senales.
  Version anterior: `versiones/puntaje4_2026-12-08_antes-de-tendencia-QQQ.py`.
- **D - Cuenta real en pausa:** `order.py` (LIVE_PAUSED = True) frena toda orden --live. Vuelve cuando 20 trades paper
  con P4 >= 70 (desde el 09/12) den resultado positivo y Lean lo decida. Avance: `python puntaje4.py --progreso`.
