"""Tapar con el color que la persona elija (por ejemplo BLANCO), no solo negro.

Antes: «Censurar» pintaba siempre recuadros negros, y «Tapar» del editor solo respetaba el negro (con cualquier otro
color borraba y dejaba el fondo). Primero las pruebas, después el código.

Se mide siempre lo que ve la persona (el PDF dibujado) y si el texto se borró DE VERDAD, no cómo está hecho por dentro.
Un recuadro blanco sobre una hoja blanca no se distingue de «no pintar nada», por eso las pruebas de color usan una
franja gris detrás del texto: ahí un recuadro blanco solo es blanco si realmente se pintó de blanco.

Uso:  python -W error -m unittest discover -s pruebas_color_tapado -v   (desde la carpeta del código)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
if CODIGO not in sys.path:
    sys.path.insert(0, CODIGO)
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402
import herramientas_pdf as hx  # noqa: E402
import motor_pdf as m  # noqa: E402


def hoja_gris(doc):
    """Una página con una franja gris y dos renglones de texto negro encima de ella."""
    p = doc.new_page(width=595, height=842)
    p.draw_rect(pymupdf.Rect(40, 60, 555, 200), color=None, fill=(0.7, 0.7, 0.7))
    p.insert_text((60, 100), "Cliente: Juan Perez Lopez", fontsize=14)
    p.insert_text((60, 140), "Observacion: sin cambios", fontsize=14)
    return p


def pixeles(pagina, rect, dpi=72):
    """Los píxeles dibujados dentro de «rect», sin el borde (por el suavizado de los bordes)."""
    pm = pagina.get_pixmap(dpi=dpi, alpha=False, clip=pymupdf.Rect(rect) + (2, 2, -2, -2))
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, pm.n).astype(int)


def todo_de(a, rgb, tol=3):
    return bool((abs(a - np.array(rgb)) <= tol).all())


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="color_tapado_")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def pdf_de_prueba(self, nombre="entrada.pdf"):
        ruta = os.path.join(self.dir, nombre)
        doc = pymupdf.open()
        hoja_gris(doc)
        doc.save(ruta)
        doc.close()
        return ruta


# =========================================================================================== el motor de «Censurar»
class CensurarElMotor(ConCarpeta):
    def censurar(self, **opciones):
        doc = pymupdf.open()
        p = hoja_gris(doc)
        zona = p.search_for("Perez")[0]
        n = hx.censurar_documento(doc, {"terminos": "Perez", "patrones": [], "metadatos": False, **opciones})
        return doc, doc[0], zona, n

    def test_sin_pedir_color_sigue_tapando_en_negro(self):
        _, p, zona, n = self.censurar()
        self.assertEqual(n, 1)
        self.assertTrue(todo_de(pixeles(p, zona), (0, 0, 0)), "lo de siempre: recuadro negro")

    def test_con_relleno_blanco_el_recuadro_es_blanco(self):
        _, p, zona, _ = self.censurar(relleno=(1, 1, 1))
        a = pixeles(p, zona)
        self.assertTrue(todo_de(a, (255, 255, 255)),
                        f"sobre la franja gris debe verse blanco puro; se ve de {a.min()} a {a.max()}")

    def test_con_relleno_blanco_el_texto_se_borra_de_verdad(self):
        # un recuadro blanco que solo TAPARA dejaría el nombre al copiar y pegar: tiene que desaparecer del archivo
        doc, p, _, _ = self.censurar(relleno=(1, 1, 1))
        texto = p.get_text()
        self.assertNotIn("Perez", texto)
        self.assertIn("Juan", texto, "solo se borra lo pedido")
        self.assertIn("Observacion", texto, "y lo demás queda intacto")
        guardado = os.path.join(self.dir, "salida.pdf")
        doc.save(guardado, garbage=3, deflate=True, clean=True)
        with open(guardado, "rb") as f:
            self.assertNotIn(b"Perez", f.read())
        with pymupdf.open(guardado) as abierto:
            self.assertNotIn("Perez", abierto[0].get_text())

    def test_con_otro_color_el_recuadro_es_de_ese_color(self):
        _, p, zona, _ = self.censurar(relleno=(1, 0, 0))
        self.assertTrue(todo_de(pixeles(p, zona), (255, 0, 0)))

    def test_el_relleno_puede_venir_como_lista(self):
        # las opciones viajan también como JSON (listas, no tuplas)
        _, p, zona, _ = self.censurar(relleno=[1, 1, 1])
        self.assertTrue(todo_de(pixeles(p, zona), (255, 255, 255)))

    def test_un_relleno_invalido_no_deja_nada_a_la_vista(self):
        # ante cualquier valor raro se tapa en negro (lo seguro: nunca dejar el dato visible)
        for malo in (None, "blanco", (1, 1), (2, 0, 0), (-1, 0, 0), (1, 1, 1, 1), [1, "a", 1]):
            with self.subTest(relleno=malo):
                _, p, zona, n = self.censurar(relleno=malo)
                self.assertEqual(n, 1)
                self.assertTrue(todo_de(pixeles(p, zona), (0, 0, 0)))

    def test_en_una_pagina_escaneada_la_imagen_se_borra_y_queda_del_color(self):
        doc = pymupdf.open()
        p = doc.new_page(width=300, height=300)
        gris = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 150, 150))
        gris.set_rect(gris.irect, (128, 128, 128))
        p.insert_image(p.rect, pixmap=gris)
        zona = pymupdf.Rect(100, 100, 220, 160)
        self.assertEqual(hx.censurar_pagina(p, [zona], relleno=(1, 1, 1)), 1)
        self.assertTrue(todo_de(pixeles(p, zona), (255, 255, 255)))
        self.assertTrue(todo_de(pixeles(p, pymupdf.Rect(10, 10, 60, 60)), (128, 128, 128)), "fuera de la zona no se toca")

    def test_censurar_pagina_sin_color_sigue_en_negro(self):
        doc = pymupdf.open()
        p = hoja_gris(doc)
        zona = p.search_for("Perez")[0]
        hx.censurar_pagina(p, [zona])
        self.assertTrue(todo_de(pixeles(p, zona), (0, 0, 0)))


# ============================================================================== por el camino que usa el programa
class CensurarPorElProgramaCompleto(ConCarpeta):
    def opciones(self, ruta, **extra):
        return {"herramienta": "censurar", "rutas": [ruta], "terminos": "Perez", "patrones": [], "metadatos": True,
                "destino": self.dir, "reemplazar": False, **extra}

    def test_la_vista_previa_respeta_el_color(self):
        ruta = self.pdf_de_prueba()
        destino = os.path.join(self.dir, "previa.pdf")
        info = m.vista_previa_herramienta(self.opciones(ruta, relleno=(1, 1, 1)), destino)
        self.assertEqual(info["censurados"], 1)
        doc = pymupdf.open(destino)
        zona = pymupdf.open(ruta)[0].search_for("Perez")[0]
        self.assertTrue(todo_de(pixeles(doc[0], zona), (255, 255, 255)))
        self.assertNotIn("Perez", doc[0].get_text())

    def test_el_guardado_final_respeta_el_color(self):
        ruta = self.pdf_de_prueba()
        trabajo = m.Trabajo(lambda ev: None, threading.Event())
        m.ejecutar_herramienta(self.opciones(ruta, relleno=(1, 1, 1)), trabajo)
        self.assertEqual(trabajo.errores, [])
        self.assertEqual(len(trabajo.salidas), 1)
        doc = pymupdf.open(trabajo.salidas[0])
        zona = pymupdf.open(ruta)[0].search_for("Perez")[0]
        self.assertTrue(todo_de(pixeles(doc[0], zona), (255, 255, 255)))
        self.assertNotIn("Perez", doc[0].get_text())

    def test_sin_color_el_guardado_sigue_en_negro(self):
        ruta = self.pdf_de_prueba()
        trabajo = m.Trabajo(lambda ev: None, threading.Event())
        m.ejecutar_herramienta(self.opciones(ruta), trabajo)
        doc = pymupdf.open(trabajo.salidas[0])
        zona = pymupdf.open(ruta)[0].search_for("Perez")[0]
        self.assertTrue(todo_de(pixeles(doc[0], zona), (0, 0, 0)))


# ================================================================================= «Tapar» del editor (el motor)
class TaparDelEditorElMotor(ConCarpeta):
    """El motor YA sabe pintar un recuadro con el relleno pedido; estas pruebas protegen eso y lo que el editor le pasa."""

    def aplicar(self, relleno):
        ruta = self.pdf_de_prueba()
        zona = pymupdf.open(ruta)[0].search_for("Perez")[0]
        e = {"tipo": "tapar", "pagina": 0, "rect": tuple(zona), "color": (1, 1, 1)}
        if relleno is not None:
            e["relleno"] = relleno
        salida = os.path.join(self.dir, "editado.pdf")
        m.aplicar_ediciones(ruta, [e], salida)
        return pymupdf.open(salida)[0], zona

    def test_con_relleno_blanco_queda_blanco_aunque_el_fondo_sea_gris(self):
        p, zona = self.aplicar((1, 1, 1))
        self.assertTrue(todo_de(pixeles(p, zona), (255, 255, 255)))
        self.assertNotIn("Perez", p.get_text())

    def test_sin_relleno_toma_el_color_del_fondo(self):
        # lo de siempre: «borrar» deja el fondo como estaba (aquí, el gris de la franja)
        p, zona = self.aplicar(None)
        self.assertTrue(todo_de(pixeles(p, zona), (179, 179, 179), tol=4))


# ====================================================================================== la regla del editor (pura)
class ReglaDelEditor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import editor_pdf as E
        cls.E = E

    def test_automatico_con_negro_tapa_en_negro(self):
        self.assertEqual(self.E.relleno_de_tapar("#000000", self.E.TAPAR_AUTOMATICO), (0, 0, 0))

    def test_automatico_con_blanco_tapa_en_blanco_puro(self):
        for blanco in ("#FFFFFF", "#ffffff"):
            self.assertEqual(self.E.relleno_de_tapar(blanco, self.E.TAPAR_AUTOMATICO), (1, 1, 1))

    def test_automatico_con_otro_color_deja_el_fondo(self):
        for otro in ("#1F4FD1", "#C62828", "#2E7D32", "#F9D71C"):
            self.assertIsNone(self.E.relleno_de_tapar(otro, self.E.TAPAR_AUTOMATICO))

    def test_color_elegido_usa_exactamente_ese_color(self):
        self.assertEqual(self.E.relleno_de_tapar("#C62828", self.E.TAPAR_COLOR_ELEGIDO), self.E._rgb("#C62828"))
        self.assertEqual(self.E.relleno_de_tapar("#1F4FD1", self.E.TAPAR_COLOR_ELEGIDO), self.E._rgb("#1F4FD1"))
        self.assertEqual(self.E.relleno_de_tapar("#FFFFFF", self.E.TAPAR_COLOR_ELEGIDO), (1, 1, 1))

    def test_un_modo_desconocido_se_trata_como_automatico(self):
        self.assertIsNone(self.E.relleno_de_tapar("#C62828", "algo raro"))
        self.assertEqual(self.E.relleno_de_tapar("#000000", None), (0, 0, 0))


# =========================================================================== la interfaz real, en pantalla virtual
def _pantalla():
    if not os.environ.get("DISPLAY"):
        return False
    try:
        import tkinter as tk
        tk.Tk().destroy()
        return True
    except Exception:
        return False


def _correr(args, timeout):
    """Ejecuta un conductor con la salida en UTF-8 en ambos lados (en Windows el hijo escribiría en cp1252 y el padre leería UTF-8)."""
    return subprocess.run([sys.executable] + args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"), timeout=timeout)


@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class LaInterfazReal(ConCarpeta):
    @classmethod
    def setUpClass(cls):
        cls.dir_clase = tempfile.mkdtemp(prefix="color_tapado_gui_")
        ruta = os.path.join(cls.dir_clase, "hoja.pdf")
        doc = pymupdf.open()
        hoja_gris(doc)
        doc.save(ruta)
        doc.close()
        r = _correr([os.path.join(AQUI, "conductor_gui.py"), ruta], 300)
        lineas = [l for l in r.stdout.splitlines() if l.startswith("RESULTADO_JSON ")]
        cls.salida = r.stdout + r.stderr
        cls.res = json.loads(lineas[-1][len("RESULTADO_JSON "):]) if lineas else {}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir_clase, ignore_errors=True)

    def test_el_conductor_llego_al_final(self):
        self.assertTrue(self.res, "el conductor no terminó:\n" + self.salida[-1500:])
        self.assertTrue(self.res.get("editor_abierto"), "el editor no abrió el documento de prueba")

    # ---- Censurar
    def test_censurar_sin_tocar_nada_pide_negro(self):
        self.assertEqual(self.res.get("censurar_sin_tocar"), [0, 0, 0])

    def test_censurar_tiene_selector_de_color(self):
        self.assertTrue(self.res.get("censurar_tiene_selector"), self.res.get("errores"))

    def test_censurar_con_blanco_pide_blanco(self):
        self.assertEqual(self.res.get("censurar_blanco"), [1, 1, 1], self.res.get("errores"))

    def test_censurar_con_rojo_pide_ese_rojo(self):
        r = self.res.get("censurar_rojo")
        self.assertIsNotNone(r, self.res.get("errores"))
        self.assertGreater(r[0], 0.5)
        self.assertLess(r[1], 0.3)

    def test_la_descripcion_de_censurar_ya_no_promete_solo_negro(self):
        self.assertIs(self.res.get("censurar_ayuda_dice_negro_fijo"), False)

    # ---- Tapar del editor
    def test_tapar_con_negro(self):
        self.assertEqual(self.res.get("tapar_negro"), [0, 0, 0])

    def test_tapar_con_blanco_es_blanco_puro(self):
        self.assertEqual(self.res.get("tapar_blanco"), [1, 1, 1], self.res.get("errores"))

    def test_tapar_automatico_con_otros_colores_sigue_borrando_con_el_fondo(self):
        self.assertIsNone(self.res.get("tapar_azul_automatico"))
        self.assertIsNone(self.res.get("tapar_rojo_automatico"))
        self.assertNotIn("tapar_azul_automatico", self.res.get("errores", {}))

    def test_tapar_con_color_elegido_usa_el_color(self):
        rojo = self.res.get("tapar_rojo_color_elegido")
        self.assertIsNotNone(rojo, self.res.get("errores"))
        self.assertAlmostEqual(rojo[0], 0xC6 / 255, places=3)
        azul = self.res.get("tapar_azul_color_elegido")
        self.assertIsNotNone(azul, self.res.get("errores"))
        self.assertAlmostEqual(azul[2], 0xD1 / 255, places=3)

    def test_el_selector_solo_aparece_con_la_herramienta_tapar(self):
        self.assertIs(self.res.get("selector_visible_con_tapar"), True, self.res.get("errores"))
        self.assertIs(self.res.get("selector_visible_con_texto"), False, self.res.get("errores"))

    def test_el_selector_ofrece_las_dos_formas_y_empieza_en_automatico(self):
        self.assertEqual(self.res.get("selector_valores"), ["Automático", "Color elegido"], self.res.get("errores"))
        self.assertEqual(self.res.get("selector_por_defecto"), "Automático")

    def test_con_tapar_activo_no_se_corta_ningun_texto_del_editor(self):
        # el selector nuevo no debe quitarle sitio a los botones de siempre (p. ej. «✕ Quitar lo seleccionado»)
        self.assertEqual(self.res.get("textos_cortados_con_tapar"), [], self.res.get("errores"))

    def correr_persistencia(self, color_guardado):
        r = _correr([os.path.join(AQUI, "conductor_persistencia.py"), os.path.join(self.dir_clase, "hoja.pdf"), color_guardado], 200)
        lineas = [l for l in r.stdout.splitlines() if l.startswith("RESULTADO_JSON ")]
        self.assertTrue(lineas, r.stdout[-800:] + r.stderr[-800:])
        return json.loads(lineas[-1][len("RESULTADO_JSON "):])

    def test_censurar_recuerda_el_color_que_se_uso_la_vez_anterior(self):
        r = self.correr_persistencia("Blanco")
        self.assertEqual(r["color_al_abrir"], "Blanco")
        self.assertEqual(r["color_guardado_en_la_configuracion"], "Rojo", "al aplicar guarda el color nuevo")

    def test_un_color_guardado_que_ya_no_existe_se_cambia_por_negro(self):
        self.assertEqual(self.correr_persistencia("Verde fosforescente")["color_al_abrir"], "Negro")

    def test_el_relleno_viaja_al_guardar(self):
        rellenos = self.res.get("recuadros_guardables_con_relleno")
        self.assertIsNotNone(rellenos, self.res.get("errores"))
        self.assertIn([1, 1, 1], rellenos)
        self.assertIn([0, 0, 0], rellenos)


if __name__ == "__main__":
    unittest.main()
