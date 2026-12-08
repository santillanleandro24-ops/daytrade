"""Puntaje 1-100 de una senal SHORT del bot Reddit (desde 23/11, pedido de Lean). Solo informativo: no frena trades.

Es la tabla de Jarvis dada vuelta para shorts, calculada con las mismas velas de 5 min (IEX) que ve el bot
al momento de la senal (sin mirar el futuro). i = indice de la vela del retest fallido.

| Criterio                                                                 | Puntos |
| Mercado: QQQ debajo de su VWAP (15) y bajando en los ultimos 15 min (10) | 25     |
| Debilidad relativa: la accion cae mas que QQQ desde la apertura          | 15     |
|   (<= -1.0 pts = 15, <= -0.3 = 8)                                        |        |
| Volumen: vela del retest con volumen >= promedio de las 3 previas (10);  | 20     |
|   desde que perdio el VWAP, volumen rojo >= 1.3x el verde (10)           |        |
| Estructura: mecha de rechazo >= 30% del rango (7), maximo del retest     | 20     |
|   por debajo del maximo posterior a perder el VWAP (7), cierre en el     |        |
|   tercio inferior de la vela (6)                                         |        |
| Espacio hasta el target: el minimo del dia (5) y el cierre de ayer (5)   | 10     |
|   no quedan entre el gatillo y el target                                 |        |
| Catalizador negativo (manual: 0 / +5 / +10 / +20)                        | 0-20   |
Tope 100. Sin catalizador el maximo es 90. Bandas iguales a Jarvis (80+, 65-79, 50-64, < 50).
"""
import statistics as st


def score(bs, qqq, i, prev_c, trig, tgt, catalizador=0):
    """bs/qqq: velas 5m con 't','o','h','l','c','v','vw'. Devuelve (puntaje, detalle)."""
    b = bs[i]
    det = []
    pts = 0

    # 1. Mercado (25)
    qi = max(j for j, x in enumerate(qqq) if x["t"] <= b["t"])
    q = qqq[qi]
    if q["c"] < q["vw"]:
        pts += 15; det.append("QQQ<VWAP +15")
    else:
        det.append("QQQ>VWAP 0")
    if qi >= 3 and q["c"] < qqq[qi - 3]["c"]:
        pts += 10; det.append("QQQ bajando 15m +10")
    else:
        det.append("QQQ no baja 0")

    # 2. Debilidad relativa (15)
    rel = (b["c"] / bs[0]["o"] - 1) * 100 - (q["c"] / qqq[0]["o"] - 1) * 100
    p = 15 if rel <= -1.0 else 8 if rel <= -0.3 else 0
    pts += p; det.append(f"vs QQQ {rel:+.1f}pts +{p}")

    # 3. Volumen (20)
    prev3 = [x["v"] for x in bs[max(1, i - 3):i]]   # sin la vela de apertura (siempre enorme)
    if not prev3:
        pts += 5; det.append("vol retest sin referencia (2a vela) +5")
    elif b["v"] >= st.mean(prev3):
        pts += 10; det.append(f"vol retest {b['v'] / st.mean(prev3):.1f}x +10")
    else:
        det.append(f"vol retest {b['v'] / st.mean(prev3):.1f}x 0")
    lost = next((j for j, x in enumerate(bs) if x["c"] < x["vw"]), i)
    red = sum(x["v"] for x in bs[lost:i + 1] if x["c"] < x["o"])
    green = sum(x["v"] for x in bs[lost:i + 1] if x["c"] >= x["o"])
    ratio = "todo rojo" if not green else f"{red / green:.1f}x"
    if red >= 1.3 * max(green, 1):
        pts += 10; det.append(f"rojo/verde {ratio} +10")
    else:
        det.append(f"rojo/verde {ratio} 0")

    # 4. Estructura (20)
    rng = b["h"] - b["l"]
    if rng > 0 and (b["h"] - max(b["o"], b["c"])) / rng >= 0.30:
        pts += 7; det.append("mecha rechazo +7")
    mid = bs[lost:i]
    if mid and b["h"] < max(x["h"] for x in mid):
        pts += 7; det.append("maximo decreciente +7")
    if rng > 0 and (b["c"] - b["l"]) / rng <= 1 / 3:
        pts += 6; det.append("cierre abajo +6")

    # 5. Espacio hasta el target (10)
    lod = min(x["l"] for x in bs[:i + 1])
    if not (tgt < lod < trig):
        pts += 5; det.append("LOD fuera +5")
    else:
        det.append(f"LOD {lod:.2f} en el camino 0")
    if not (tgt < prev_c < trig):
        pts += 5; det.append("cierre ayer fuera +5")
    else:
        det.append(f"cierre ayer {prev_c:.2f} en el camino 0")

    # 6. Catalizador (manual)
    if catalizador:
        pts += catalizador; det.append(f"catalizador +{catalizador}")
    return min(pts, 100), "; ".join(det)


def banda(p):
    return "80+ (fuerte)" if p >= 80 else "65-79" if p >= 65 else "50-64 (moneda al aire)" if p >= 50 else "< 50"
