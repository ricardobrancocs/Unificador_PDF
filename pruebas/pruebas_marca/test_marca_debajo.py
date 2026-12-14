"""Marca de agua «Debajo»: tiene que verse también cuando la hoja tiene fondo blanco, es un escaneo o tiene celdas
rellenas de blanco (antes quedaba tapada y la app no avisaba). Primero las pruebas, después el código.

Se mide siempre lo que ve la persona (el PDF dibujado), no cómo está hecho por dentro.
Uso:  python -W error -m unittest discover -s pruebas_marca -v   (desde la carpeta del código)
"""
import os
import shutil
import subprocess
import sys
import time
import tempfile
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
if CODIGO not in sys.path:
    sys.path.insert(0, CODIGO)
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402
import herramientas2_pdf as h2  # noqa: E402

GS = os.environ.get("UNIFICADOR_GS") or shutil.which("gs") or ""


def hoja(doc, fondo=None, rot=0, lineas=40, ancho=595, alto=842):
    """Una hoja con texto negro. fondo: None (transparente) | 'blanco' | 'escaneo' | 'mitad'."""
    p = doc.new_page(width=ancho, height=alto)
    if fondo == "escaneo":
        pm = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 300, 420))
        pm.set_rect(pm.irect, (255, 255, 255))
        p.insert_image(p.rect, pixmap=pm)
    elif fondo == "blanco":
        p.draw_rect(p.rect, color=None, fill=(1, 1, 1))
    elif fondo == "mitad":      # celdas blancas que tapan solo la mitad izquierda
        p.draw_rect(pymupdf.Rect(0, 0, ancho / 2, alto), color=None, fill=(1, 1, 1))
    for i in range(lineas):
        p.insert_text((50, 70 + i * 12), f"Linea {i} del documento de prueba 0123456789 abcdefghij", fontsize=9)
    if rot:
        p.set_rotation(rot)
    return p


def dibujar(pagina, dpi=72):
    pm = pagina.get_pixmap(dpi=dpi, alpha=False)
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, pm.n).astype(int)


def rojo(a):
    """Porcentaje de píxeles claramente rojizos (la marca roja al 76 % sobre blanco da ≈ (206, 80, 80))."""
    return 100.0 * ((a[:, :, 0] > 150) & (a[:, :, 1] < 150) & (a[:, :, 2] < 150)).mean()


class MarcaDebajo(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="marca_debajo_")
        self.addCleanup(shutil.rmtree, self.dir, True)

    # ------------------------------------------------------------------ ayudas
    def marcar(self, doc, **o):
        base = dict(tipo="texto", texto="CONFIDENCIAL", opacidad=0.76, angulo=45, posicion="centro-centro",
                    tamano=60, encima=False)
        base.update(o)
        h2.marca_avanzada(doc, base)
        ruta = os.path.join(self.dir, f"salida_{len(os.listdir(self.dir))}.pdf")
        doc.save(ruta, garbage=2, deflate=True)       # igual que guarda el programa
        return pymupdf.open(ruta)

    def comparar(self, fondo, rot=0, **o):
        """(rojo con «Debajo», rojo con «Encima», dibujo original, dibujo con «Debajo»)."""
        res = {}
        for encima in (False, True):
            d = pymupdf.open()
            hoja(d, fondo, rot)
            if encima is False:
                original = dibujar(d[0])
            r = self.marcar(d, encima=encima, **o)
            res[encima] = dibujar(r[0])
            r.close()
        return rojo(res[False]), rojo(res[True]), original, res[False]

    def assertVisible(self, fondo, minimo=0.6, **o):
        debajo, encima, _, _ = self.comparar(fondo, **o)
        self.assertGreater(encima, 0.3, "la propia prueba: «Encima» debe verse")
        self.assertGreaterEqual(debajo, minimo * encima,
                                f"fondo={fondo} {o}: «Debajo» se ve {debajo:.2f} % de la hoja; «Encima» {encima:.2f} %")

    # ------------------------------------------------------------------ lo que se arregla
    def test_debajo_sobre_fondo_blanco_se_ve(self):
        self.assertVisible("blanco")

    def test_debajo_sobre_escaneo_se_ve(self):
        self.assertVisible("escaneo")

    def test_debajo_con_celdas_blancas_que_tapan_la_mitad_se_ve_entera(self):
        self.assertVisible("mitad", minimo=0.9)

    def test_debajo_en_hojas_giradas_sobre_fondo_blanco(self):
        for rot in (90, 180, 270):
            with self.subTest(giro=rot):
                self.assertVisible("blanco", rot=rot)

    def test_debajo_en_mosaico_sobre_fondo_blanco(self):
        self.assertVisible("blanco", posicion="mosaico", tamano=30, texto="MUESTRA")

    def test_debajo_con_logo_sobre_fondo_blanco(self):
        import cv2
        logo = os.path.join(self.dir, "logo.png")
        a = np.zeros((300, 300, 4), np.uint8)
        cv2.circle(a, (150, 150), 120, (20, 20, 200, 255), -1)       # círculo rojo (BGRA) con fondo transparente
        cv2.imwrite(logo, a)
        self.assertVisible("blanco", tipo="imagen", imagen=logo, angulo=0, ancho_pct=50)

    def test_debajo_con_texto_vectorial_sobre_fondo_blanco_se_ve_y_sigue_siendo_texto(self):
        self.assertVisible("blanco", vectorial=True)
        d = pymupdf.open()
        hoja(d, "blanco")
        r = self.marcar(d, vectorial=True)
        self.assertIn("CONFIDENCIAL", r[0].get_text())
        r.close()

    def test_debajo_respeta_la_transparencia_pedida(self):
        verde = {}
        for op in (0.2, 0.76):
            d = pymupdf.open()
            hoja(d, "blanco", lineas=0)        # sin texto: así el verde más oscuro es el de la marca, no el del texto negro
            r = self.marcar(d, opacidad=op)
            verde[op] = dibujar(r[0])[:, :, 1].min()
            r.close()
        # con 20 % el verde más oscuro de la marca (color 0,1) queda alto; con 76 %, mucho más bajo
        self.assertGreater(verde[0.2], 150)
        self.assertLess(verde[0.76], 120)

    def test_debajo_no_tapa_el_texto_del_documento(self):
        _, _, original, con_marca = self.comparar("blanco")
        oscuros = original.max(axis=2) < 80
        self.assertGreater(oscuros.sum(), 500)
        siguen = (con_marca.max(axis=2)[oscuros] < 100).mean()
        self.assertGreater(siguen, 0.98, f"el {100 * (1 - siguen):.1f} % del texto negro quedó aclarado por la marca")

    def test_debajo_con_recursos_graficos_previos_conserva_los_anteriores(self):
        d = pymupdf.open()
        p = hoja(d, "blanco")
        p.insert_text((100, 800), "vector con transparencia", fontsize=10, fill_opacity=0.5)   # crea /ExtGState previo
        antes = d.xref_get_key(p.xref, "Resources")
        self.assertEqual(antes[0], "xref")
        r = self.marcar(d)
        self.assertGreater(rojo(dibujar(r[0])), 0.3)
        self.assertIn("vector con transparencia", r[0].get_text())
        res = r.xref_get_key(r[0].xref, "Resources")
        objeto = r.xref_object(int(res[1].split()[0]))
        self.assertIn("ExtGState", objeto)
        self.assertGreaterEqual(objeto.count("gs") + objeto.count("GS"), 1)
        r.close()

    def test_documento_mixto_cada_hoja_se_ve(self):
        d = pymupdf.open()
        for fondo in (None, "blanco", "escaneo", "mitad", None):
            hoja(d, fondo)
        r = self.marcar(d)
        for i, fondo in enumerate((None, "blanco", "escaneo", "mitad", None)):
            with self.subTest(hoja=i + 1, fondo=fondo):
                self.assertGreater(rojo(dibujar(r[i])), 0.3)
        self.assertEqual(r.page_count, 5)
        r.close()

    def test_no_pierde_el_texto_del_documento(self):
        d = pymupdf.open()
        hoja(d, "blanco")
        antes = d[0].get_text()
        r = self.marcar(d)
        self.assertEqual(r[0].get_text(), antes)
        r.close()

    # ------------------------------------------------------------------ lo que no debe cambiar
    def test_debajo_en_hoja_transparente_sigue_yendo_realmente_debajo(self):
        """Hoja con mucho texto pero sin fondo: la marca va de verdad debajo (sin mezcla), como siempre."""
        d = pymupdf.open()
        hoja(d, None, lineas=60)
        r = self.marcar(d)
        n_mezcla = sum("Multiply" in r.xref_object(x) for x in range(1, r.xref_length()))
        self.assertEqual(n_mezcla, 0, "no debe haber mezcla en una hoja donde la marca ya se ve debajo")
        self.assertGreater(rojo(dibujar(r[0])), 0.3)
        r.close()

    def test_encima_nunca_usa_mezcla(self):
        d = pymupdf.open()
        hoja(d, "blanco")
        r = self.marcar(d, encima=True)
        n_mezcla = sum("Multiply" in r.xref_object(x) for x in range(1, r.xref_length()))
        self.assertEqual(n_mezcla, 0)
        r.close()

    # ------------------------------------------------------------------ escala: que sea rápido y no crezca de más
    def pdf_blanco(self, n):
        d = pymupdf.open()
        for _ in range(n):
            hoja(d, "blanco", lineas=10)
        return d

    def tiempo(self, n, encima, repeticiones=3):
        """Mejor de varias mediciones (la más limpia) de marcar n hojas con fondo blanco."""
        mejor = None
        for _ in range(repeticiones):
            d = self.pdf_blanco(n)
            t0 = time.perf_counter()
            h2.marca_avanzada(d, dict(tipo="texto", texto="CONFIDENCIAL", opacidad=0.76, angulo=45, tamano=60, encima=encima))
            t = time.perf_counter() - t0
            d.close()
            mejor = t if mejor is None else min(mejor, t)
        return mejor

    def test_debajo_no_es_mucho_mas_lento_que_encima(self):
        """Medido en la misma máquina: poner la marca debajo (con la comprobación de si queda tapada) cuesta
        como mucho 5 veces lo que costaba ponerla encima. Antes de guardar la máscara una vez por documento: ≈ 14 veces."""
        encima, debajo = self.tiempo(200, True), self.tiempo(200, False)
        self.assertLess(debajo, 5 * encima, f"200 hojas: encima {encima:.2f} s, debajo {debajo:.2f} s ({debajo / encima:.1f} veces)")

    def test_la_marca_se_decodifica_una_sola_vez_por_documento(self):
        """La comprobación necesita la forma de la marca; es la misma imagen en todas las hojas, así que se decodifica
        una vez, no una por hoja (era casi todo el tiempo)."""
        from unittest import mock
        d = self.pdf_blanco(60)
        decodificaciones = []

        class Vigilado(pymupdf.Pixmap):          # igual que Pixmap, pero anota cuándo se le pasa un PNG a decodificar
            def __init__(self, *a, **k):
                if a and isinstance(a[0], (bytes, bytearray)):
                    decodificaciones.append(len(a[0]))
                super().__init__(*a, **k)

        class Delegado:                          # el mismo módulo pymupdf, con Pixmap vigilado (solo para el código probado)
            Pixmap = Vigilado

            def __getattr__(self, nombre):
                return getattr(pymupdf, nombre)
        with mock.patch.object(h2, "pymupdf", Delegado()):
            h2.marca_avanzada(d, dict(tipo="texto", texto="CONFIDENCIAL", opacidad=0.76, angulo=45, tamano=60, encima=False))
        d.close()
        self.assertLessEqual(len(decodificaciones), 2, f"se decodificó la marca {len(decodificaciones)} veces para 60 hojas")

    def test_el_tiempo_crece_en_linea_recta_con_las_hojas(self):
        """Guarda contra un coste que crezca con el cuadrado: 4 veces más hojas deben costar menos de 8 veces más."""
        t1, t4 = self.tiempo(150, False), self.tiempo(600, False)
        self.assertLess(t4, 8 * t1, f"150 hojas: {t1:.2f} s; 600 hojas: {t4:.2f} s ({t4 / t1:.1f} veces)")

    def test_el_archivo_no_crece_de_mas_y_la_marca_se_guarda_una_sola_vez(self):
        d = self.pdf_blanco(300)
        antes = len(d.tobytes(garbage=2, deflate=True))
        r = self.marcar(d)
        crecimiento = os.path.getsize(r.name) - antes
        imagenes = len({i[0] for p in r for i in p.get_images()})     # la máscara de transparencia va dentro de cada imagen
        r.close()
        self.assertEqual(imagenes, 1, "la marca debe guardarse una sola vez en el archivo, no una por hoja")
        self.assertLess(crecimiento / 300, 2048, f"el archivo crece {crecimiento / 300:.0f} bytes por hoja")

    # ------------------------------------------------------------------ otros visores
    @unittest.skipUnless(GS and os.path.exists(GS), "no hay Ghostscript")
    def test_debajo_sobre_fondo_blanco_se_ve_en_ghostscript(self):
        d = pymupdf.open()
        hoja(d, "blanco")
        r = self.marcar(d, encima=False)
        ruta = r.name
        r.close()
        png = os.path.join(self.dir, "gs.png")
        subprocess.run([GS, "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=png16m", "-r72", f"-sOutputFile={png}", ruta], check=True)
        pm = pymupdf.Pixmap(png)
        a = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, pm.n).astype(int)
        self.assertGreater(rojo(a), 0.3)

    @unittest.skipUnless(shutil.which("soffice"), "no hay LibreOffice")
    def test_debajo_sobre_fondo_blanco_se_ve_en_libreoffice(self):
        d = pymupdf.open()
        hoja(d, "blanco")
        r = self.marcar(d, encima=False)
        ruta = r.name
        r.close()
        salida = os.path.join(self.dir, "lo")
        env = dict(os.environ, HOME=os.path.join(self.dir, "home"))
        os.makedirs(env["HOME"])
        subprocess.run(["soffice", "--headless", "--norestore", "--infilter=draw_pdf_import",
                        "--convert-to", "png:draw_png_Export", "--outdir", salida, ruta],
                       check=True, env=env, timeout=180, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pm = pymupdf.Pixmap(os.path.join(salida, os.path.splitext(os.path.basename(ruta))[0] + ".png"))
        a = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, pm.n).astype(int)
        self.assertGreater(rojo(a), 0.3)


if __name__ == "__main__":
    unittest.main()
