# Revisión de los 30 trades — 22/10 al 11/11/2026

Cuenta paper PA3YVWVSEVR7. 31 trades cerrados que cuentan (sin HMY y DAL del 02/11). P&L en dólares escalado a $25.000, como en el dashboard. Análisis técnico de un experimento, no asesoramiento financiero.

## 1. Resultado general

| | |
|---|---|
| Trades | 31 (12 días operados) |
| Ganadores | 20 (65%) |
| R total / promedio | **+12.76R / +0.41R por trade** |
| Profit factor | 1.97 |
| Capital | $25.000 → **$27.879 (+11.5%)** |
| Días positivos / negativos | 10 / 2 (04/11 −$173, 06/11 −$757) |
| Máximo drawdown | 2.75% |
| Racha perdedora más larga | 2 trades |

La expectativa es positiva y bastante estable: ningún día perdió más del 3% y no hubo rachas largas.

## 2. Por setup

| Setup | Trades | Ganadores | R total | R prom. | P&L | PF |
|---|---|---|---|---|---|---|
| **VWAP** | 16 | 75% | **+10.95R** | **+0.68R** | +$2.051 | 4.67 |
| HOD | 12 | 50% | +0.79R | +0.07R | +$698 | 1.34 |
| ORB | 3 | 67% | +1.02R | +0.34R | +$130 | 1.39 |

**VWAP es el motor del sistema**: el 86% del R total con la mitad de los trades. HOD queda casi en cero en R, aunque positivo en dólares porque los ganadores fueron con tamaño completo. ORB tiene muy pocos trades para concluir algo.

## 3. Por hora de entrada (lo más claro de la muestra)

| Fill | Trades | Ganadores | R total | R prom. |
|---|---|---|---|---|
| **Antes de 08:55 CT** | 12 | 42% | **−1.93R** | −0.16R |
| 08:55–09:30 | 10 | 70% | +6.28R | +0.63R |
| 09:30 o después | 9 | 89% | +8.41R | +0.93R |

Por setup antes y después de 08:55:

| | Antes de 08:55 | Desde 08:55 |
|---|---|---|
| VWAP | 3 trades, −0.97R | 13 trades, **+11.92R** (85% ganadores) |
| HOD | 6 trades, −1.98R | 6 trades, +2.77R |
| ORB | 3 trades, +1.02R | — |

Todo el resultado viene de las entradas desde las 08:55. Los primeros 25 minutos, en conjunto, restan.

## 4. Reglas en prueba

### Mitad de tamaño en HOD/ORB antes de 08:55 (desde el 05/11)
- Se aplicó en 2 trades, los dos ganadores: CNH +1.89R (+$409) y RKLB +0.71R (+$194).
- Con tamaño completo habrían dado **+$603 más**.
- **Criterio acordado** ("si la mitad perdió plata frente al tamaño completo, sacarla"): **se cumple → sacar la regla.**
- Ojo: son solo 2 trades. En todo el historial, los HOD/ORB que llenaron antes de 08:55 suman −0.96R en 9 trades; la regla tenía sentido con los datos previos. Decisión del usuario.

### Lock por plata: pico ≥ $400 sin llegar a +1R (desde el 06/11)
- **No se activó nunca** en su caso específico (ningún trade llegó a $400 sin pasar +1R). SMCI de hoy llegó a $425 pero ya estaba en +1.3R, así que activó el lock normal.
- Sin evidencia a favor ni en contra → **seguir en prueba.**

### HOD solo con 15 min de base (desde el 09/11)
- 4 HOD operados, todos con base ≥ 15 min: TTD +0.48R, RKLB +0.71R, SMCI +1.91R, INTC −1.00R → **+2.10R, 3 de 4 ganadores.**
- Descartados por "rompió sin base", simulados con velas 1m y las reglas actuales: ASX 09/11 → breakeven (0R), AG 09/11 → stop (−1R). ASX 10/11 no se pudo simular (rompió en la apertura).
- **No frenó ningún ganador** → **mantener.**

### Salida por VWAP en sombra (desde el 28/10)
- Se habría activado en 2 de 28 trades medidos: CDE 02/11 (salía en −0.05R en vez de −1.00R: **+0.95R**) y SONY 05/11 (salía en −0.04R en vez de +1.17R: **−1.21R**).
- Neto: **−0.26R** → **dejarla apagada.** Seguir registrando en sombra no cuesta nada.

### Salida por tiempo a los 90 min (desde el 02/11)
- 1 activación: RKLB hoy, +0.71R. No frenó ningún ganador. **Mantener.**

### ¿ORB aporta? ¿HOD siempre con mitad? (pendientes del 05/11)
- **ORB:** 3 trades (RITM +0.13R, RKT −1.00R, CNH +1.89R) = +1.02R. Positivo pero sin muestra: **seguir operándolo en paper** y revisarlo con 10 trades.
- **HOD siempre a mitad:** el R no cambia (+0.79R) y el P&L bajaría de +$698 a ~+$349. Desde que se exige base de 15 min, HOD va +2.10R en 4 trades. **No conviene**: achicaría justo la parte que mejoró.

## 5. Sistema vs. decisiones manuales

| | Trades | Ganadores | R total | R prom. |
|---|---|---|---|---|
| Según plan | 27 | 63% | +10.51R | +0.39R |
| Manual | 4 | 75% | +2.25R | +0.56R |

Las 4 manuales son pocas para comparar. Hoy hubo 2 intervenciones sobre stops (RKLB a 67.00, OKLO a breakeven): RKLB igual salió por la regla de tiempo; OKLO quedó como manual (−0.11R).

## 6. Calidad de datos
- "Alerta fake BO" solo está cargada en 8 trades: no alcanza para medirla.
- Los fills son de paper: en real puede haber más deslizamiento, sobre todo en stop-limit (en real los HOD llenaron hasta 0.27% peor).
- VWAP y volúmenes vienen de IEX (2–3% del volumen total).

## 7. Recomendación para LIVE

El sistema muestra expectativa positiva (+0.41R por trade, PF ~2, drawdown bajo), pero son 31 trades en 12 días de un solo tipo de mercado. Si se pasa a LIVE:

1. **Setups:** VWAP como base. HOD solo con base ≥ 15 min. ORB en paper hasta tener más trades.
2. **Horario:** las entradas antes de 08:55 son la parte débil. "No entrar antes de 08:55" **queda descartado**: habría bloqueado 4 ganadores (RIVN, CNH, DB, RKLB), y la regla es no filtrar ganadores. Lo que sí no bloquea a ninguno es reducir el tamaño, pero es lo que la regla de mitad acaba de reprobar con 2 trades.
3. **Riesgo inicial:** empezar con 0.5–1% por trade en vez de 2% durante las primeras 20 operaciones reales, para medir el deslizamiento real.
4. **Mantener paper en paralelo** con las mismas reglas, para comparar fills.

## 8. Decisiones pendientes para el usuario
- [ ] Sacar la regla de mitad antes de 08:55 (criterio cumplido, con muestra de 2).
- [ ] Lock $400: seguir en prueba.
- [ ] Fecha y riesgo inicial para LIVE.
