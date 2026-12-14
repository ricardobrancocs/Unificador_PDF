"""
Genera un lote SINTÉTICO de PDF para medir el rendimiento del motor masivo.

    python generar_lote.py <carpeta> <cantidad> [--perfil mixto|ligero] [--semilla N]

Qué son estos documentos (para no confundirlos con documentos reales):
  - Son datos de prueba hechos con PyMuPDF (+ numpy para el «ruido» de los escaneos). No son facturas, contratos ni
    nada real; el texto es una mezcla de palabras de oficina con el número de documento.
  - Cada documento es distinto (el texto lleva su número), de modo que no hay dos archivos con el mismo contenido.
  - Los «escaneos» son una foto JPEG por página (ruido suave, ~A4 a 105 ppp, calidad 80); se reparten desde un pequeño
    conjunto de imágenes. Su peso (≈0,25 MB por página) es parecido al de un escaneo en gris real, pero la
    compresibilidad de un escaneo real puede ser distinta: los tiempos de «comprimir» y «OCR» con papel real pueden
    variar.
  - Se reparten en carpetas Departamento/Año/Mes para ejercitar la importación de carpetas completas.

Perfiles (proporciones por documento):
  mixto : 70 % digital de 1-3 págs. (texto) · 20 % escaneo de 2-8 págs. · 8 % escaneo de 10-30 págs. · 2 % escaneo de 40-60
  ligero: 85 % digital de 1-3 págs. (texto) · 12 % escaneo de 2-6 págs. · 3 % escaneo de 8-20 págs.
          (lote más ligero: 10 000 documentos ≈ 1 GB, frente a ≈ 2,7 GB del «mixto»)
"""
import argparse
import os
import random
import sys
import time

DEPARTAMENTOS = ("Contabilidad", "Administracion", "Legal", "RecursosHumanos", "Compras")
PALABRAS = ("contrato factura proveedor cliente pago saldo oficio informe acta resolucion nomina boleta recibo "
            "orden compra anexo adenda liquidacion planilla comprobante").split()

PERFILES = {
    # (probabilidad acumulada, (paginas_min, paginas_max), es_escaneo)
    "mixto": ((0.70, (1, 3), False), (0.90, (2, 8), True), (0.98, (10, 30), True), (1.00, (40, 60), True)),
    "ligero": ((0.85, (1, 3), False), (0.97, (2, 6), True), (1.00, (8, 20), True)),
}


def _pool_jpeg(semilla, cuantas=12):
    import numpy as np
    import pymupdf
    rng = np.random.default_rng(semilla)
    pool = []
    for _ in range(cuantas):
        base = rng.integers(180, 255, (62, 44), dtype=np.uint8)
        img = np.kron(base, np.ones((14, 14), dtype=np.uint8))[:874, :616]
        img = np.clip(img.astype(np.int16) + rng.integers(-18, 18, img.shape), 0, 255).astype(np.uint8)
        pix = pymupdf.Pixmap(pymupdf.csGRAY, img.shape[1], img.shape[0], img.tobytes(), False)
        pool.append(pix.tobytes("jpeg", jpg_quality=80))
    return pool


def generar(carpeta, cantidad, perfil="mixto", semilla=1, silencio=False):
    import pymupdf
    rnd = random.Random(semilla)
    pool = _pool_jpeg(semilla)
    tramos = PERFILES[perfil]
    t0 = time.time()
    total = paginas_total = escaneos = 0
    for i in range(cantidad):
        r = rnd.random()
        for limite, (pmin, pmax), escaneo in tramos:
            if r < limite:
                break
        paginas = rnd.randint(pmin, pmax)
        carpeta_doc = os.path.join(carpeta, DEPARTAMENTOS[i % len(DEPARTAMENTOS)], str(2024 + (i // 7) % 3),
                                   f"{1 + (i // 3) % 12:02d}")
        os.makedirs(carpeta_doc, exist_ok=True)
        d = pymupdf.open()
        for p in range(paginas):
            pg = d.new_page(width=595, height=842)
            if escaneo:
                pg.insert_image(pg.rect, stream=pool[(i + p) % len(pool)])
                pg.insert_text((60, 60), f"Documento {i} pagina {p + 1}", fontsize=9)
            else:
                texto = " ".join(rnd.choice(PALABRAS) for _ in range(150)) + f"\nDocumento {i} pagina {p + 1}"
                pg.insert_textbox(pymupdf.Rect(50, 50, 545, 780), texto, fontsize=10)
        ruta = os.path.join(carpeta_doc, f"doc_{i:05d}.pdf")
        d.save(ruta, deflate=True)
        d.close()
        total += os.path.getsize(ruta)
        paginas_total += paginas
        escaneos += bool(escaneo)
        if not silencio and (i + 1) % 2000 == 0:
            print(f"  … {i + 1}/{cantidad}", flush=True)
    return {"cantidad": cantidad, "perfil": perfil, "semilla": semilla, "bytes": total, "paginas": paginas_total,
            "escaneos": escaneos, "segundos": round(time.time() - t0, 1)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("carpeta")
    ap.add_argument("cantidad", type=int)
    ap.add_argument("--perfil", choices=sorted(PERFILES), default="mixto")
    ap.add_argument("--semilla", type=int, default=1)
    a = ap.parse_args(argv)
    if os.path.isdir(a.carpeta) and os.listdir(a.carpeta):
        print("La carpeta ya tiene contenido; usa una vacía.", file=sys.stderr)
        return 2
    r = generar(a.carpeta, a.cantidad, a.perfil, a.semilla)
    print(f"{r['cantidad']} PDF ({r['perfil']}, {r['escaneos']} escaneos, {r['paginas']} páginas) en {a.carpeta}: "
          f"{r['bytes'] / 1048576:.1f} MB, {r['segundos']} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
