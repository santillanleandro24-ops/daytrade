"""Genera los iconos de los accesos directos del escritorio (25/11).

boton_trading.ico  -> fajo de billetes (BOTON TRADING: ejecutar ordenes y vender)
gestionar_live.ico -> escudo con grafico (GESTIONAR LIVE: gestor de la cuenta real)
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
S = 256
SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def font(px):
    for name in ("arialbd.ttf", "segoeuib.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default()


def billete(d, x, y, w, h, fondo, borde, simbolo=True):
    d.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=fondo, outline=borde, width=6)
    d.rounded_rectangle([x + 16, y + 14, x + w - 16, y + h - 14], radius=8, outline=borde, width=3)
    if simbolo:
        cx, cy = x + w / 2, y + h / 2
        r = h * 0.30
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill="#e8f5e3", outline=borde, width=4)
        f = font(int(r * 1.5))
        d.text((cx, cy + 2), "$", font=f, fill="#1f6b2e", anchor="mm")
        for dx in ():  # (sin circulitos: los tapan las fajas)
            d.ellipse([cx + dx - 9, cy - 9, cx + dx + 9, cy + 9], fill=borde)


def fajo():
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    verde, claro, borde = "#2e8b45", "#5cb85c", "#1b5e2b"
    # billetes apilados (de atras hacia adelante)
    for i, off in enumerate((0, 16, 32, 48)):
        billete(d, 14 + off * 0.4, 52 + off, 228 - off * 0.8, 112, claro if i % 2 else verde, borde,
                simbolo=(i == 3))
    # faja de papel cruzando el fajo
    d.rectangle([62, 96, 92, 216], fill="#f2d36b", outline="#b08d1e", width=4)
    d.rectangle([168, 96, 198, 216], fill="#f2d36b", outline="#b08d1e", width=4)
    return im


def escudo():
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pts = [(128, 14), (228, 50), (220, 150), (128, 242), (36, 150), (28, 50)]
    d.polygon(pts, fill="#1f5fa8", outline="#123d6e")
    d.line(pts + [pts[0]], fill="#123d6e", width=8, joint="curve")
    linea = [(66, 168), (104, 128), (136, 148), (190, 86)]
    d.line(linea, fill="white", width=16, joint="curve")
    d.polygon([(196, 76), (200, 110), (168, 92)], fill="white")
    return im


def tablero():
    """Dashboard: pantalla oscura con barras verdes/rojas y una linea de capital que sube."""
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([12, 28, 244, 206], radius=22, fill="#1c2430", outline="#0d1218", width=6)
    d.rectangle([108, 206, 148, 232], fill="#3a4554")
    d.rounded_rectangle([70, 226, 186, 242], radius=6, fill="#3a4554")
    for x in range(40, 228, 46):  # grilla suave
        d.line([(x, 46), (x, 188)], fill="#2a3442", width=2)
    barras = [(40, 150, "#4caf50"), (74, 128, "#e05252"), (108, 118, "#4caf50"),
              (142, 96, "#4caf50"), (176, 110, "#e05252"), (210, 70, "#4caf50")]
    for x, top, col in barras:
        d.rounded_rectangle([x - 12, top, x + 12, 188], radius=4, fill=col)
    d.line([(34, 160), (74, 138), (108, 128), (142, 100), (176, 112), (216, 62)], fill="#f2d36b", width=8,
           joint="curve")
    d.ellipse([206, 52, 226, 72], fill="#f2d36b")
    return im


if __name__ == "__main__":
    for nombre, im in (("boton_trading.ico", fajo()), ("gestionar_live.ico", escudo()),
                       ("dashboard.ico", tablero())):
        im.save(HERE / nombre, sizes=SIZES)
        im.save(HERE / nombre.replace(".ico", ".png"))
        print("ok", HERE / nombre)
