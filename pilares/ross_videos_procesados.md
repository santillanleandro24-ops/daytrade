# Base de trades de Ross desde sus videos (09/12/2026, Lean: "Las dos")

Objetivo: juntar 150-300 trades reales de Ross (ticker, hora, entrada, salida, $) y comparar el tape (velas 10 s,
volumen, ruptura de numeros redondos) en el momento de SU entrada contra las entradas perdedoras del bot en las
mismas acciones. Las filas van a pilares/ross_real.csv (mismas columnas que la comparacion diaria).

Metodo (navegador integrado): abrir https://www.youtube.com/watch?v=<id>, leer publishDate de
ytInitialPlayerResponse.microformat, click #expand y el boton de ytd-video-description-transcript-section-renderer,
leer transcript-segment-view-model (primeros ~5.000 caracteres alcanzan para los trades). Ross dice las horas en ET.
Horas y entradas que no dice: ubicarlas despues por precio en velas SIP 1m (como MOBX 09/12).

Lista del canal: 390 videos al 09/12 (~250 recaps diarios, el resto watch lists / clases).

## Procesados
| Video | Fecha | Resultado |
|---|---|---|
| z7L7jg-_ERo | 2026-11-25 | NRSN +$28,211 (entrada 2.00), BNAI ~-$200 |
| ouUvQDsAwl8 | 2026-11-24 | AAN mencionada (sin trade claro) |
| B_EaUSFatLU | 2026-11-20 | NXAT evitada |
| 16_CMyw5ncE | 2026-11-19 | SEAT (verificar ticker) micro pullbacks 2.06-2.27 |
| WuqxgQzJU4w | 2026-11-17 | SLS evitada, GP perdida |
| vnIBu9TBLKc | 2026-11-16 | GMM ~+$6,000 |
| (ya estaban) | 01/12-09/12 | dias 1-7 del challenge |

## Siguientes (en orden): recaps de oct-nov 2026 y despues hacia atras
nsBr1f_zSxs, a3ff_ysqA-k, qTGI47S7uTE, dOtQ8h59o-k, MzAs5IjwreU, _-IQnCQ1UIM, jggZkJnaOOI, 0bUU4emKCYA, 41hbKO7djyk,
xyvRPWfA-F8, UYmZJ48O4h0, xDZ2Sn92R5Q, 3eKM8cH229k, skcHzVpZBC0, Q_-WcYNu7Dw, QGjLEIOeAW4, 6CFQZz3ZGCI, Ygh50rxhrIg,
FmDkfY71Rng, 2RozFNg-Z6I, UeNm0A-_3fE, mr6KZk0AeQY, qpV3SY2OdTs, vku212drcYc, yVqfP2kFuuU, FUA6a12nrKM, kmh6-PnLIEs,
sz4wEOLtReg, juAnjxYV4CA, pE28gatGmwo, 0yaq1jVucSw, 2FMq35RvcbQ, v1gjl51UiTA, H6UQrcZ5_F8, lJ3GmD_ocIg ...
(los recaps del challenge con $2.000 son los mas utiles: dan entrada, salida y $ de cada trade)
