# Revisión de los 60 trades de Jarvis — 22/10 al 08/12/2026

Cuenta paper PA3YVWVSEVR7. 60 trades cerrados que cuentan (62 en el journal, menos HMY y DAL del 02/11). Los $ son como en el dashboard: capital virtual de $25.000. Los datos crudos están en `reportes/revision_60_raw.txt`, que se genera con `python -u revision_60.py`. Es análisis técnico de un experimento, no asesoramiento financiero.

## 1. Resultado general

| | |
|---|---|
| Trades | 60, en 28 días operados (13 positivos y 14 negativos) |
| Ganadores | 48% |
| R total / promedio | +3.87R / **+0.06R por trade** |
| Profit factor | 1.16 |
| Capital | $25.000 → **$26.096 (+4.4%)** |
| Máximo drawdown | 11.4%. Peor racha: 9 perdedores seguidos |
| Rango probable del promedio (90%, bootstrap) | de −0.18R a +0.30R por trade. **34% de probabilidad de que la ventaja real sea cero o negativa** |
| Próximos 60 trades (re-muestreo) | mediana +$1.074; entre −$2.977 y +$5.045; 33% de probabilidad de perder; drawdown típico 7.5%, el peor 5% de los casos 16.5% |
| $ por R efectivo | **$253** (mediana), contra ~$500 teóricos |

El tope de nocional (posición de hasta el 100% del capital) achica la mayoría de los trades: cada R vale la mitad de lo que dice la regla del 2%.

## 2. El sistema cambió a mitad de camino

| Período | Trades | Ganadores | R | $ |
|---|---|---|---|---|
| Hasta el 11/11 (revisión de 30) | 31 | 65% | +12.76R (+0.41R/tr) | +$2.879 |
| 12/11 al 30/11 | 18 | 39% | −3.19R (−0.18R/tr) | −$355 |
| Diciembre | 11 | 18% | −5.70R (−0.52R/tr) | −$1.427 |
| Últimos 20 trades | 20 | 30% | −7.78R | −$1.998 |

## 3. Por setup

| Setup | Total | Desde el 12/11 |
|---|---|---|
| VWAP | 37 trades, +0.27R, −$888 | **21 trades, 19% ganadores, −10.68R, −$2.939** |
| HOD | 18 trades, +2.83R, +$1.807 | 6 trades, 67% ganadores, +2.04R, +$1.109 |
| ORB | 5 trades, +0.77R, +$177 | 2 trades, −0.25R, +$47 |

VWAP era el motor en la revisión de 30 (+0.68R por trade). Desde el 12/11 es lo que más pierde.

## 4. Qué separa a los ganadores de los perdedores

| Corte | Mejor grupo | Peor grupo | Ganadores que bloquearía filtrar |
|---|---|---|---|
| **Volumen de la vela de entrada** | ≥ 1x: 30 trades, 67% gan., **+11.02R**, +$2.504 | < 1x: 30 trades, 30% gan., **−7.15R**, −$1.408 | 9 |
| **Base desde el HOD** | ≥ 15 min: 45 trades, +9.39R, +$2.104 | < 15 min: 15 trades, 27% gan., −5.52R, −$1.008 | 4 |
| **Hora de entrada** | 09:30 o después: 21 trades, 62% gan., +7.82R | 08:30–08:55: 15 trades, 33% gan., −4.87R | 5 |
| **QQQ al entrar** | debajo de su VWAP: 21 trades, 57% gan., +7.56R | arriba: 39 trades, 44% gan., −3.69R | 17 |
| Racimo (otra entrada ±5 min) | sola: +3.08R | en racimo: +0.79R | diferencia chica |
| Régimen HMM | NORMAL: 22 trades, +3.16R, +$1.331. CALMO: 8 trades, +3.24R, $+6 | NERVIOSO: 30 trades, −2.53R, −$240 | — |

Las tres primeras ya aparecían en el análisis del 26/11 y del 01/12. Con 60 trades se mantienen, pero todas bloquearían ganadores pasados, así que la regla no-filtrar-ganadores no deja aplicarlas como filtro duro.

## 5. Puntaje y catalizador
- **Puntaje (23 trades):** menos de 60 → −0.36R por trade. De 60 a 69 → −0.51R por trade (16 trades, 19% ganadores). 70 o más → solo 2 trades. **Por ahora el puntaje no separa ganadores de perdedores.**
- **Catalizador:** se anota desde fines de noviembre, justo en el período malo. "Fuerte": 0 de 6 ganadores (−$1.168). No se puede concluir nada.

## 6. Salidas
- **Según plan:** 55 trades, +0.04R por trade. **Manuales:** 5 trades, +$231 mejor que lo que habría dado el plan, sobre todo ARIS y OKLO.
- De los 30 perdedores, **15 llegaron a +0.5R antes de perder y 5 a +1R**.
- **Sombra VWAP** (salir al perder el VWAP): se activó en 4 trades y habría sumado ~$705. Salva CDE, CHYM e INTC, pero corta a SONY (de +1.17R a −0.04R), así que no pasa la regla no-filtrar-ganadores.
- **+0.5R en días NERVIOSO:** 2 trades, **costó $164** frente al plan normal (AG).
- **Regla 09:00** (desde el 02/12): bloqueó 16 señales, de las que 14 habrían llenado. Habrían sumado **−1.58R (−$462)**, con 7 ganadores (NWL +$1.000, AKAM +$713). La regla ahorró poco. Estimación generosa: suma todas las señales sin el tope de 4 trades por día ni el de una posición por industria.

## 7. Cuenta real
4 trades: +1.65R, **+$700**. Paper y real casi iguales (CRWV, NU, CMCSA y CHYM).

## 8. Conclusiones (para que decida Lean)
1. **La ventaja no está probada.** +0.06R por trade en 60 trades es cero en términos estadísticos. Lo bueno de octubre y la primera mitad de noviembre (+0.41R) no se repitió desde el 12/11 (−0.31R).
2. **No apoya subir la cuenta real a $50k**, que era la idea del 13/11 si la revisión salía bien.
3. **Lo que más cayó es VWAP.** HOD con base de 15 min sigue positivo.
4. **Hay patrones fuertes en los datos:** volumen de la vela ≥ 1x, base ≥ 15 min, entrar después de las 09:30 y QQQ debajo de su VWAP. Como filtros duros bloquearían ganadores. Como puntaje (sumar o restar puntos) no bloquean nada y se pueden medir.
5. **El riesgo efectivo es la mitad del teórico ($253 por R)** por el tope de nocional. Eso explica por qué los $ quedan chicos aunque la R sea buena.

**Opciones a decidir (ninguna aplicada):**
- **A.** Seguir igual hasta 90–100 trades.
- **B.** Pasar VWAP a sombra (anotar sin operar) y seguir con HOD y ORB.
- **C.** Rehacer el puntaje con los cuatro factores de arriba y operar en paper solo con puntaje ≥ 70, midiendo los de menos de 70 en sombra.
- **D.** Pausar la cuenta real hasta que paper vuelva a dar positivo en 20 trades seguidos.
