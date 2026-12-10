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
| nsBr1f_zSxs | 2026-11-13 | sin trades; evito FCUV, ONFO |
| a3ff_ysqA-k | 2026-11-11 | sin trades; evito OMH, INLF, YMAT, CHSN |
| qTGI47S7uTE | 2026-11-10 | -$12,000: WCT, PEPG, SMX, PXLW; evito OFAL, MNDO |
| dOtQ8h59o-k | 2026-11-09 | +$6,500: NWGL, OMH, EDSA |
| MzAs5IjwreU | 2026-11-06 | +$470: CIIT, VSA; evito VIVK, DBGI |
| _-IQnCQ1UIM | 2026-11-05 | ~-$15,000: ELPW, AEL, OMH, FLYE; evito ZNB, LABT |
| jggZkJnaOOI | 2026-11-04 | ~+$9,900: CRIS, DKI, CHSN, VCIG |
| 0bUU4emKCYA | 2026-11-03 | ~+$16,400: RDAC, PARA (evitada y despues +$15k) |
| 41hbKO7djyk | 2026-11-02 | +$133: ELAB; evito INO, EVGO, CLRO, LIITB, PERI |
| xyvRPWfA-F8 | 2026-10-30 | +$2,757: TNMG; evito BURU |
| UYmZJ48O4h0 | 2026-10-29 | -$1,500: PCLA, NUE, DAVI; evito AXG, NCPL, DAIC |
| xDZ2Sn92R5Q | 2026-10-27 | +$5,256: AI? +$9,448 (3 entradas con precio), CLRO -$4,000 |
| 3eKM8cH229k | 2026-10-26 | +$975: CLRO, WX, FMFC; evito SPRC, AZTR, SRTM |
| skcHzVpZBC0 | 2026-10-23 | sin trades; evito AI?, BKYI, AIXI |
| Q_-WcYNu7Dw | 2026-10-22 | +$23: GIXI; evito STAK |
| QGjLEIOeAW4 | 2026-10-21 | sin trades; evito SDEV, SPHL, RBNE |
| 6CFQZz3ZGCI | 2026-10-20 | +$603: WX 4.05 a las 07:15 ET; evito BRZ, FRTT, GMEX |
| Ygh50rxhrIg | 2026-10-19 | sin trades; 'hubiera' YMAT; evito SLN, RPGL, XLAB, PLA |
| FmDkfY71Rng | 2026-10-15 | +$519: VBIO 2.02; evito SDST, WETO |
| 2RozFNg-Z6I | 2026-10-14 | ~-$9,900: AEHL -$13k, GNK?, FFAI, DLXY; evito TGL, GLND, TC |
| UeNm0A-_3fE | 2026-10-13 | -$1,800: AIXI, SCNI, TCRT, PFAI, JBDI; evito BKYI |
| mr6KZk0AeQY | 2026-10-12 | +$9,671: MEDS, MNDR 1.70, GIXI, WFF, DAIC |
| qpV3SY2OdTs | 2026-10-09 | verde: VIVK (espero que 'se aleje'); evito VEEA, MI |
| vku212drcYc | 2026-10-08 | -$847: DKI, FLYE +$8,600, AIXI, HKIT |
| yVqfP2kFuuU | 2026-10-07 | +$53k: SXTC 2.50 +$50k, LGCL, MTEN?, LPCN; evito BIYA |
| FUA6a12nrKM | 2026-10-06 | sin trades; evito JAGX, XHG, IPDN, VIVK |
| (ya estaban) | 01/12-09/12 | dias 1-7 del challenge |

Evitadas: cargar SIEMPRE con su motivo en la columna Motivo (codigos en pilares/ross_evitadas.md); en filas de
perdida, Motivo = PERDIDA;<por que perdio segun el>.

## Siguientes (en orden): recaps de oct-nov 2026 y despues hacia atras
kmh6-PnLIEs,
sz4wEOLtReg, juAnjxYV4CA, pE28gatGmwo, 0yaq1jVucSw, 2FMq35RvcbQ, v1gjl51UiTA, H6UQrcZ5_F8, lJ3GmD_ocIg ...
(los recaps del challenge con $2.000 son los mas utiles: dan entrada, salida y $ de cada trade)
