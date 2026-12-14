"""Calidad de la marca de agua: ¿es rápida y escala? Mide tiempo, memoria y tamaño del archivo al subir el número de hojas.

Cada medición se hace en un proceso aparte (memoria limpia) y el PDF de entrada se genera aparte (no cuenta).
Se puede comparar con otra versión del código: --codigo /ruta/a/otra/carpeta (por ejemplo, la 4.0.0).
Comprueba también el resultado (no solo la velocidad): una muestra de hojas del PDF final debe mostrar la marca y conservar su texto.

Uso:  python rendimiento_marca.py --escenario debajo_blanco --hojas 1000 --salida resultado.json [--codigo CARPETA]
Los números solo valen para la máquina donde se midieron: se escriben junto a ellos (CPU, memoria, sistema).
"""
import argparse
import json
import os
import platform
import resource
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
CARPETA_ENTRADAS = os.environ.get("MARCA_ENTRADAS", "/tmp/marca_entradas")
ESCENARIOS = {
    # nombre: (fondo de las hojas, opciones de la marca)
    "debajo_transparente": ("transparente", dict(encima=False)),
    "debajo_blanco": ("blanco", dict(encima=False)),
    "encima_blanco": ("blanco", dict(encima=True)),
    "debajo_blanco_mosaico": ("blanco", dict(encima=False, posicion="mosaico", tamano=30, texto="MUESTRA")),
    "debajo_escaneo": ("escaneo", dict(encima=False)),
    "debajo_escaneo300": ("escaneo300", dict(encima=False)),      # escaneos de 300 ppp (2480×1754 ×2: 2480×3508 px)
    "debajo_mixto": ("mixto", dict(encima=False)),
    "debajo_blanco_vectorial": ("blanco", dict(encima=False, vectorial=True)),
}


def entrada_de(fondo, n):
    return os.path.join(CARPETA_ENTRADAS, f"{fondo}_{n}.pdf")


def generar(fondo, n):
    """PDF de n hojas A4 con ~40 líneas de texto (y fondo blanco / escaneo según el caso)."""
    import numpy as np
    import cv2
    import pymupdf
    os.makedirs(CARPETA_ENTRADAS, exist_ok=True)
    ruta = entrada_de(fondo, n)
    if os.path.exists(ruta):
        return ruta
    rng = np.random.default_rng(7)
    d = pymupdf.open()
    texto = "\n".join(f"Linea {i} del documento de prueba 0123456789 abcdefghij ñandú" for i in range(40))
    for i in range(n):
        p = d.new_page(width=595, height=842)
        f = fondo if fondo != "mixto" else ("transparente", "blanco", "escaneo")[i % 3]
        if f == "blanco":
            p.draw_rect(p.rect, color=None, fill=(1, 1, 1))
        elif f in ("escaneo", "escaneo300"):      # imagen distinta en cada hoja, con ruido (pesa como un escaneo real)
            ancho_px, alto_px = (2480, 3508) if f == "escaneo300" else (1240, 1754)      # 300 ppp o 150 ppp
            im = np.full((alto_px, ancho_px), 245, np.uint8)
            im += rng.integers(0, 8, im.shape, dtype=np.uint8)
            esc = alto_px / 1754
            for y in range(120, 1600, 40):
                cv2.putText(im, f"Hoja {i} linea {y} texto escaneado de ejemplo", (int(80 * esc), int(y * esc)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8 * esc, 30, 2)
            ok, jpg = cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 80])
            p.insert_image(p.rect, stream=jpg.tobytes())
        if not f.startswith("escaneo"):
            p.insert_text((50, 70), texto, fontsize=9, lineheight=1.33)
    d.save(ruta, garbage=0, deflate=True)
    d.close()
    return ruta


def medir(escenario, n, codigo, salida):
    sys.path.insert(0, codigo)
    import numpy as np
    import pymupdf
    import herramientas2_pdf as h2
    fondo, opciones = ESCENARIOS[escenario]
    entrada = generar(fondo, n)
    base = dict(tipo="texto", texto="CONFIDENCIAL", opacidad=0.76, angulo=45, posicion="centro-centro", tamano=60)
    base.update(opciones)
    destino = os.path.join(CARPETA_ENTRADAS, f"salida_{escenario}_{n}_{os.getpid()}.pdf")
    rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    t0 = time.perf_counter()
    d = pymupdf.open(entrada)
    t1 = time.perf_counter()
    h2.marca_avanzada(d, base)
    t2 = time.perf_counter()
    d.save(destino, garbage=2, deflate=True)
    d.close()
    t3 = time.perf_counter()
    rss1 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # el resultado, no solo la velocidad: una muestra repartida de hojas
    r = pymupdf.open(destino)
    paso = max(1, n // 12)
    muestra = list(range(0, n, paso))[:12]
    visibles, con_texto = 0, 0
    for i in muestra:
        pm = r[i].get_pixmap(dpi=60, alpha=False)
        a = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, pm.n).astype(int)
        rojo = 100.0 * ((a[:, :, 0] > 150) & (a[:, :, 1] < 150) & (a[:, :, 2] < 150)).mean()
        visibles += rojo > 0.3
        esc = fondo.startswith("escaneo") or (fondo == "mixto" and i % 3 == 2)
        con_texto += esc or "Linea 0" in r[i].get_text()
    n_mezcla = sum("Multiply" in r.xref_object(x) for x in range(1, r.xref_length()))
    n_imagenes_marca = len({im[0] for p in (r[0],) for im in p.get_images()})
    paginas_out = r.page_count
    r.close()
    res = dict(
        escenario=escenario, hojas=n, codigo=os.path.abspath(codigo), pymupdf=pymupdf.__version__,
        abrir_s=round(t1 - t0, 3), marcar_s=round(t2 - t1, 3), guardar_s=round(t3 - t2, 3), total_s=round(t3 - t0, 3),
        ms_por_hoja=round(1000 * (t2 - t1) / n, 2), ms_por_hoja_total=round(1000 * (t3 - t0) / n, 2),
        memoria_pico_mb=round(rss1 / 1024, 1), memoria_antes_mb=round(rss0 / 1024, 1),
        entrada_mb=round(os.path.getsize(entrada) / 1e6, 2), salida_mb=round(os.path.getsize(destino) / 1e6, 2),
        crecimiento_mb=round((os.path.getsize(destino) - os.path.getsize(entrada)) / 1e6, 3),
        objetos_mezcla=n_mezcla, hojas_salida=paginas_out,
        muestra_hojas=len(muestra), muestra_con_marca_visible=int(visibles), muestra_con_texto_intacto=int(con_texto),
        maquina=f"{platform.system()} {platform.release()}, {os.cpu_count()} CPU, Python {platform.python_version()}",
    )
    os.remove(destino)
    with open(salida, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--escenario", required=True, choices=list(ESCENARIOS))
    ap.add_argument("--hojas", type=int, required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--codigo", default=os.path.dirname(AQUI))
    ap.add_argument("--solo-generar", action="store_true")
    a = ap.parse_args()
    if a.solo_generar:
        generar(ESCENARIOS[a.escenario][0], a.hojas)
        print("generado", entrada_de(ESCENARIOS[a.escenario][0], a.hojas))
    else:
        medir(a.escenario, a.hojas, a.codigo, a.salida)
