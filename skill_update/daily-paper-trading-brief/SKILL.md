---
name: "daily-paper-trading-brief"
description: "Run Lean's automated Alpaca day-trading workflow: scan, analyze, size, execute, manage, and journal in paper by default or explicitly configured LIVE mode."
---

# Brief diario: bot de trading automático (Alpaca Paper y LIVE)

Responder en español, conciso y práctico.

## Dos modos de trabajo
- **Con terminal** (Claude Code en `C:\Users\lean2\projects\openclaw\daytrading`): usar los scripts (`check_alpaca.py`, `scan.py`, `analyze.py`, `order.py`, `manage.py`, `flatten.py`). Aplican las reglas por código. Documentación completa en `DAYTRADING_BOT.md`.
- **Sin terminal** (Claude in Chrome): TradingView + Trading Panel, aplicando las mismas reglas a mano.

## Límites (no negociables)
- Lean autoriza al asistente y a la automatización a seleccionar setups, enviar, modificar y cancelar órdenes y gestionar salidas sin pedir confirmación por trade, tanto en paper como en una ejecución configurada explícitamente como LIVE. Mantener las reglas de riesgo y los controles de cuenta y endpoint.
- Paper sigue siendo el modo predeterminado. Esta autorización no inicia operaciones ni cambia una automatización paper a LIVE: para una ejecución LIVE, usar `--live` en `check_alpaca.py`, `order.py`, `manage.py` y `flatten.py`. No cambiar de modo durante una ejecución ni usar paper como alternativa si LIVE falla.
- Es análisis técnico para un experimento, no asesoramiento financiero.
- Cuenta: paper `PA3YVWVSEVR7`; LIVE `196985472`. Debe coincidir con la cuenta esperada por los scripts y con el modo de la ejecución. Ante una discrepancia, no enviar órdenes nuevas y avisar; no quitar los controles.
- No operar es una decisión válida: descartar setups dudosos.
- Antes de cada orden, verificar la cuenta:
  - Con terminal: los scripts verifican el endpoint y la cuenta del modo seleccionado. LIVE requiere `APCA_LIVE_*` y la URL exacta `https://api.alpaca.markets`; utiliza equity real, `journal_real.csv` y `descartados_real.csv`.
  - Sin terminal: el Trading Panel de TradingView debe decir **"Paper USD"** arriba. Si muestra 196985472 u otra cuenta, no operar y avisar.
- La ejecución automática LIVE se realiza con los scripts, no mediante el Trading Panel. Si falla un control o una solicitud de envío tiene resultado incierto, consultar el estado de órdenes antes de reintentar; no duplicar órdenes ni saltar frenos para continuar.
- En LIVE, no operar un ticker que tenga posiciones u órdenes ajenas al bot: el cierre filtra por símbolo y cierra la posición completa, sin distinguir participaciones del usuario en ese mismo ticker.

## 0. Arranque
1. Chequear la hora CT y si el mercado está abierto. Con terminal: `python check_alpaca.py` en paper o `python check_alpaca.py --live` en LIVE. Verificar modo, cuenta y capital antes de enviar órdenes; tomar la hora del reloj de Alpaca.
2. Decir qué ventanas siguen vigentes: escaneo 8:00–8:25, ORB solo en los primeros minutos post-apertura (8:30), corte de entradas 11:30, todo cerrado 14:45.

## 1. Escaneo (8:00–8:25 CST)
- Con terminal: `python scan.py` (filtros abajo, top 15 por RVOL, marca RVOL > 2 y spread).
- Sin terminal: screener guardado **"AI Scanner"** en TradingView. Plan Basic: los filtros manuales son pagos; usar los presets (precio y rangos de market cap: 2–10B, 10–200B, >200B), ordenar por RVOL y filtrar a mano el resto.

Filtros:
- Precio $5–$100 · Market cap > $2B · Volumen promedio > 1M · Dollar volume > $20M.
- Ordenar por Relative Volume (desc), priorizar > 2. En premarket y la primera hora, el RVOL diario subestima: confirmar con el volumen premarket real del gráfico.
- Gap > 3% suma puntos, pero no es obligatorio.
- Spread < 0,3%: verificar en la cotización de Alpaca (solo lectura). El feed IEX da spreads absurdos en los primeros minutos o en acciones poco líquidas; usar SIP con 15 min de demora (`feed=delayed_sip`).
Los filtros solo generan candidatos; decide el gráfico.

## 2. Análisis
Top 5–10: gráficos 1m, 5m y 15m. Revisar tendencia, VWAP, niveles premarket, HOD/LOD, volumen, noticias/catalizadores y contexto SPY/QQQ.
Con terminal: `python analyze.py TICKER [TICKER...]` (VWAP, ATR 5m, distancia al VWAP en ATR, premarket, HOD/LOD, ORB, velas verdes seguidas, Extendido, Debajo VWAP, tendencia de volumen; agrega SPY y QQQ).
Prioridad: setups que se desarrollan en 3–5 minutos. Descartar movimientos explosivos de segundos.

Setups permitidos (solo long, siempre etiquetados):
1. **ORB 5m**: ruptura del rango de los primeros 5 min, con volumen y precio arriba de VWAP. Si ya corrió más de 1R, no perseguir: descartar o esperar retest.
2. **Pullback VWAP**: acción en tendencia que retrocede a VWAP con volumen decreciente y rebota con confirmación. Tiene que tocar el VWAP de verdad (no "cerca" a 0,7 ATR) y la vela de confirmación debe tener volumen.
3. **Breakout HOD**: ruptura del máximo del día tras consolidación ≥ 5 min.

## 3. Tabla por candidato (antes de cada trade)
| Campo | Contenido |
|---|---|
| Ticker / Setup | uno de los 3 setups |
| Entrada | precio. VWAP: orden limit. ORB/HOD: stop-limit (stop = entrada, limit = entrada + 0,3%) |
| Stop | nivel técnico (debajo de VWAP, del rango o del último higher low) |
| Target | mínimo 2R |
| Acciones | ver Riesgo |
| Extendido | Sí/No. "Sí" si está a > 1 ATR(5m) sobre VWAP o tras ≥ 3 velas verdes seguidas sin pullback |
| Riesgo de fake breakout | Sí/No y por qué (volumen débil, mecha larga, rechazo en nivel, SPY en contra) |
| Riesgo clave | una línea |
| Motivo | 2–3 líneas |
| Hora señal | HH:MM CST |

Si está extendido: no entrar en la ruptura. Solo vale el pullback/retest que aguante con volumen; si no llega, descartar.

## 4. Riesgo
- **Capital de trabajo:** en paper, $25.000 virtuales más la diferencia entre equity paper y `VIRTUAL_BASE_EQUITY` de `alpaca_common.py`; en LIVE, equity real de la cuenta (sin capital virtual). Los scripts calculan el capital del modo seleccionado; `check_alpaca.py` lo muestra.
- 2% del capital por trade. Acciones = (capital × 2%) ÷ (entrada − stop), redondeado hacia abajo. Pedir o leer el equity (solo lectura).
- Tope de nocional: acciones = mínimo entre (capital × 2% ÷ (entrada − stop)) y (capital ÷ precio límite). Nunca superar el capital en una posición.
- Máximo 4 trades/día. Tras 3 pérdidas seguidas, se termina el día.
- **Una sola posición por industria** a la vez (ej. dos mineras de oro/plata, dos aerolíneas): si ya hay una abierta o pendiente, descartar la segunda. `order.py` lo frena solo.
- Sin entradas nuevas después de las 11:30 CST.
- Sin promediar a la baja. Sin mover el stop en contra.

## 5. Ejecución (la hace Claude)
- Siempre orden **bracket** (entrada + take profit + stop loss en un solo envío), time in force **DAY** (no GTC).
- ORB/HOD con entrada **stop-limit** (Alpaca acepta bracket con entrada stop-limit, confirmado el 28/10). Una limit por encima del precio compraría antes de la ruptura.
- Con terminal:
  `python order.py TICKER ENTRADA STOP TARGET --setup {ORB,VWAP,HOD} --signal HH:MM --extended Si/No --fake-bo "..." --reason "..."`
  Verifica cuenta, horario, trades del día, pérdidas seguidas, 2R, tamaño, tope de nocional y "no perseguir"; envía el bracket, muestra hora y fill y escribe el journal. Probar antes con `--dry-run`.
- En una ejecución LIVE, agregar `--live` al comando de entrada y al `--dry-run`. El asistente ejecuta las entradas válidas sin esperar que Lean copie el comando ni confirme cada operación. Las reglas vigentes de `order.py` (incluidas base HOD y tamaño temprano) siguen aplicándose.
- Sin terminal: ticket del **Trading Panel de TradingView** (Alpaca, Paper USD), activando los toggles de Take profit y Stop loss y cambiando TIF a DAY.
- Mostrarle al usuario la hora de envío y el fill.
- Si el precio se alejó > 0,3% de la entrada planificada: mensaje de no perseguir, no enviar.

## 6. Gestión (revisar cada ~1 minuto con posición abierta)
Con terminal: `python manage.py` en segundo plano. Aplica todo esto solo y escribe la salida en el journal.
En LIVE: `python manage.py --live`. Asegurar que el gestor esté activo mientras haya posiciones o entradas pendientes del bot; si termina por quedar sin posiciones, volver a iniciarlo tras una nueva entrada. El cierre horario transmite `--live` a `flatten.py --force`, sin pedir `SI`. Para el cierre previsto desde la automatización, usar `python flatten.py --live --force`; no cerrar inversiones ajenas al bot.

R se mide desde el fill real y el stop inicial. Los niveles se miden con el **pico**: el máximo de las velas 1m desde la entrada, no sólo el último precio (así no se pierde un toque entre dos revisiones).
- En +1R: subir el stop a breakeven (precio de fill).
- **Lock 50%**: cuando el pico llegó a +1R **y** la ganancia del pico es ≥ 1% del capital, el stop asegura el 50% del pico (pico +$1.400 → asegura +$700). Si el precio ya está en ese nivel o el stop queda pegado al precio, vender a mercado. Antes de +1R no se aplica, para que el trade respire.
- En +1,5R: stop debajo del último higher low en 1m.
- El stop nunca baja: se queda con el más alto de las tres reglas.
- **Salida por tiempo (90 min)**: si a los 90 minutos de la entrada el trade nunca llegó a +1R, vender a mercado en cuanto el precio vuelva a la entrada (≥ fill). Motivo en el journal: "Tiempo 90 min". Mientras siga debajo, manda el stop original. Backtest 02/11: todos los ganadores llegaron a +1R en ≤ 85 min, así que la regla no frena a ninguno.
- Si pierde VWAP con volumen: **no cerrar**. Anotarlo como "Sombra VWAP" en el journal (hora, precio, R) para medir si la regla habría ayudado. Regla en evaluación desde el 28/10.
- 11:30 CST: cancelar entradas que no llenaron (una stop-limit DAY podría activarse después del corte).
- Todo cerrado antes de las 14:45 CST. Nada overnight (las órdenes DAY vencen al cierre y la posición quedaría sin stop). Con terminal: `manage.py` corre `flatten.py --force` a las 14:45.

## 7. Journal (al cierre)
Con terminal: `journal.csv` y `descartados.csv` se completan solos (`order.py` y `manage.py`); revisar y agregar los descartados.
En LIVE usar `journal_real.csv` y `descartados_real.csv`; no mezclar resultados ni presentar los reportes y el dashboard paper como resultados LIVE.

Una fila por trade: Fecha, Ticker, Setup, Hora señal, Hora orden, Entrada plan, Fill entrada, Stop, Target, Acciones, Precio salida, Hora salida, Resultado R, Extendido, Alerta fake BO, Aprobado, Motivo selección, Motivo salida, Salida según plan (Sí/No), Sombra VWAP.
Una salida manual del usuario se marca "No", para separar el resultado del setup del de las decisiones discrecionales.
Más los candidatos descartados, una línea cada uno con el motivo (`descartados.csv`: Fecha, Hora, Ticker, Motivo).
