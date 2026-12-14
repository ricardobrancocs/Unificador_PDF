"""Logo genérico original: dos hojas apiladas + insignia verde con flechas que se unen."""
import sys

from PIL import Image, ImageDraw, ImageFilter

S = 1024  # se dibuja grande y se reduce para que quede nítido


def redondeado(d, caja, r, **kw):
    d.rounded_rectangle(caja, radius=r, **kw)


def hoja(img, x, y, w, h, angulo, color_hoja, color_lineas, sombra=True):
    capa = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    doblez = int(w * 0.26)
    cuerpo = [(x, y), (x + w - doblez, y), (x + w, y + doblez), (x + w, y + h), (x, y + h)]
    d.polygon(cuerpo, fill=color_hoja)
    d.polygon([(x + w - doblez, y), (x + w - doblez, y + doblez), (x + w, y + doblez)], fill=(205, 216, 230, 255))
    # renglones de texto
    margen = int(w * 0.14)
    alto_linea = int(h * 0.045)
    yy = y + int(h * 0.30)
    for i, frac in enumerate((0.72, 0.86, 0.80, 0.62, 0.84, 0.50)):
        largo = int((w - 2 * margen) * frac)
        redondeado(d, (x + margen, yy, x + margen + largo, yy + alto_linea), alto_linea // 2, fill=color_lineas)
        yy += int(h * 0.105)
    capa = capa.rotate(angulo, resample=Image.BICUBIC, center=(x + w / 2, y + h / 2))
    if sombra:
        s = capa.split()[3].point(lambda a: int(a * 0.35))
        sombra_img = Image.new("RGBA", (S, S), (10, 25, 50, 0))
        sombra_img.putalpha(s)
        sombra_img = sombra_img.filter(ImageFilter.GaussianBlur(14))
        img.alpha_composite(sombra_img, (10, 18))
    img.alpha_composite(capa)


def logo():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # fondo: cuadrado redondeado con degradado azul
    fondo = Image.new("RGBA", (S, S))
    df = ImageDraw.Draw(fondo)
    for i in range(S):
        t = i / S
        c = (int(31 + (47 - 31) * t), int(78 + (111 - 78) * t), int(121 + (176 - 121) * t), 255)
        df.line([(0, i), (S, i)], fill=c)
    mascara = Image.new("L", (S, S), 0)
    redondeado(ImageDraw.Draw(mascara), (24, 24, S - 24, S - 24), 210, fill=255)
    img.paste(fondo, (0, 0), mascara)

    # hojas
    hoja(img, 250, 170, 420, 560, 9, (221, 230, 242, 255), (170, 186, 207, 255))
    hoja(img, 330, 250, 420, 560, -4, (255, 255, 255, 255), (150, 168, 192, 255))

    # insignia verde con dos flechas que se juntan
    d = ImageDraw.Draw(img)
    cx, cy, r = 735, 735, 175
    d.ellipse((cx - r - 14, cy - r - 14, cx + r + 14, cy + r + 14), fill=(255, 255, 255, 255))
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(46, 125, 50, 255))
    blanco = (255, 255, 255, 255)
    g = 30  # grosor
    # flecha superior: entra desde arriba-izquierda hacia el centro
    d.line([(cx - 95, cy - 80), (cx - 10, cy - 80), (cx + 45, cy - 5)], fill=blanco, width=g, joint="curve")
    # flecha inferior: entra desde abajo-izquierda hacia el centro
    d.line([(cx - 95, cy + 80), (cx - 10, cy + 80), (cx + 45, cy + 5)], fill=blanco, width=g, joint="curve")
    # salida única hacia la derecha con punta
    d.line([(cx + 35, cy), (cx + 70, cy)], fill=blanco, width=g)
    d.polygon([(cx + 60, cy - 52), (cx + 125, cy), (cx + 60, cy + 52)], fill=blanco)
    for px, py in ((cx - 95, cy - 80), (cx - 95, cy + 80)):
        d.ellipse((px - g / 2, py - g / 2, px + g / 2, py + g / 2), fill=blanco)
    return img


if __name__ == "__main__":
    salida = sys.argv[1]
    grande = logo()
    grande.resize((256, 256), Image.LANCZOS).save(f"{salida}/icono.png")
    grande.resize((512, 512), Image.LANCZOS).save(f"{salida}/icono_512.png")
    grande.resize((32, 32), Image.LANCZOS).save(f"{salida}/icono_32.png")
    tamanos = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)]
    grande.resize((256, 256), Image.LANCZOS).save(f"{salida}/icono.ico", sizes=tamanos)
    # vista para revisar en distintos tamaños
    vista = Image.new("RGBA", (720, 280), (244, 246, 249, 255))
    x = 10
    for t in (256, 128, 64, 48, 32, 16):
        vista.alpha_composite(grande.resize((t, t), Image.LANCZOS), (x, 140 - t // 2))
        x += t + 20
    vista.save(f"{salida}/vista_logo.png")
    print("logo listo")
