"""Avisos visibles cuando una copia de seguridad falla, con la aplicación REAL en una pantalla virtual (4.2.1).

Un trabajo real (rotar guardando encima de un archivo de más de 1 MB con el límite por documento en 1 MB) hace que la
copia previa falle. Se comprueba lo que ve la persona según la política elegida:
  continuar  -> el trabajo termina, un cuadro avisa «sin copia de seguridad» y la pestaña Recientes lo deja a la vista;
  detener    -> el original no se toca, el temporal no queda y el mensaje de error dice cómo salir del paso;
  preguntar  -> UNA pregunta; «Sí» continúa (y avisa), «No» detiene.
Además: si no se puede guardar el trabajo del editor para recuperarlo, se avisa UNA vez aunque se repita.

Uso:  python -W error -m unittest discover -s pruebas_recuperacion -v   (desde la carpeta del código; necesita DISPLAY)
"""
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)
from test_recientes_gui import Escenario, _pantalla  # noqa: E402

PANTALLA = unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")


def llamadas(res, nombre):
    return [c for c in res.get("llamadas", []) if c["f"] == nombre]


@PANTALLA
class ContinuarYAvisar(Escenario):
    ESCENARIO = "aviso_continuar"

    def test_el_trabajo_termina_y_el_archivo_se_reemplaza(self):
        self.assertTrue(self.dato("salida_cambio"))
        self.assertEqual(self.dato("quedan_temporales"), [])

    def test_un_cuadro_dice_que_ese_archivo_quedo_sin_copia_y_como_arreglarlo(self):
        avisos = llamadas(self.res, "showwarning")
        self.assertEqual(len(avisos), 1, self.res.get("_salida"))
        texto = avisos[0]["mensaje"]
        self.assertIn("entrada_rotado.pdf", texto)
        self.assertIn("sin copia de seguridad", texto)
        self.assertIn("límite", texto)
        self.assertIn("Ajustes", texto)

    def test_no_se_pregunta_nada(self):
        self.assertEqual(llamadas(self.res, "askyesno"), [])
        self.assertEqual(llamadas(self.res, "showerror"), [])

    def test_el_cuadro_sale_antes_del_resumen_final(self):
        nombres = [c["f"] for c in self.res["llamadas"]]
        self.assertLess(nombres.index("showwarning"), nombres.index("dialogo_final"))

    def test_el_fallo_queda_registrado_como_continuado(self):
        self.assertEqual(self.dato("fallos"), [["copia", "entrada_rotado.pdf", "continuo"]])

    def test_la_pestana_recientes_lo_deja_a_la_vista(self):
        banner = self.dato("banner")
        self.assertTrue(banner["visible"])
        self.assertIn("entrada_rotado.pdf", banner["texto"])
        self.assertIn("sin copia", banner["texto"])

    def test_cerrar_el_aviso_lo_oculta_y_lo_olvida(self):
        self.assertEqual(self.dato("cerrar_aviso"), {"visible": False, "fallos": 0})


@PANTALLA
class Detener(Escenario):
    ESCENARIO = "aviso_detener"

    def test_el_original_no_se_toca_y_no_quedan_temporales(self):
        self.assertFalse(self.dato("salida_cambio"))
        self.assertEqual(self.dato("quedan_temporales"), [])

    def test_el_error_explica_que_paso_y_como_cambiarlo(self):
        errores = llamadas(self.res, "showerror")
        self.assertEqual(len(errores), 1, self.res.get("_salida"))
        texto = errores[0]["mensaje"]
        for pieza in ("entrada_rotado.pdf", "copia de seguridad", "no se tocó", "Ajustes"):
            self.assertIn(pieza, texto)

    def test_no_hay_ademas_un_cuadro_de_sin_copia_ni_pregunta(self):
        self.assertEqual(llamadas(self.res, "showwarning"), [])
        self.assertEqual(llamadas(self.res, "askyesno"), [])

    def test_queda_registrado_como_detenido(self):
        self.assertEqual(self.dato("fallos"), [["copia", "entrada_rotado.pdf", "detenido"]])
        self.assertTrue(self.dato("banner")["visible"])
        self.assertIn("no se guardó", self.dato("banner")["texto"].lower())


@PANTALLA
class PreguntarYSi(Escenario):
    ESCENARIO = "aviso_preguntar_si"

    def test_una_sola_pregunta_con_el_nombre_y_el_motivo(self):
        preguntas = llamadas(self.res, "askyesno")
        self.assertEqual(len(preguntas), 1, self.res.get("_salida"))
        self.assertIn("entrada_rotado.pdf", preguntas[0]["mensaje"])
        self.assertIn("límite", preguntas[0]["mensaje"])

    def test_si_continua_y_despues_avisa_que_quedo_sin_copia(self):
        self.assertTrue(self.dato("salida_cambio"))
        self.assertEqual(len(llamadas(self.res, "showwarning")), 1)
        self.assertEqual(self.dato("fallos"), [["copia", "entrada_rotado.pdf", "continuo"]])


@PANTALLA
class PreguntarYNo(Escenario):
    ESCENARIO = "aviso_preguntar_no"

    def test_no_detiene_y_deja_el_original(self):
        self.assertEqual(len(llamadas(self.res, "askyesno")), 1)
        self.assertFalse(self.dato("salida_cambio"))
        self.assertEqual(len(llamadas(self.res, "showerror")), 1)
        self.assertEqual(self.dato("fallos"), [["copia", "entrada_rotado.pdf", "detenido"]])
        self.assertEqual(self.dato("quedan_temporales"), [])


@PANTALLA
class TrabajoSinGuardarQueNoSePudoGuardar(Escenario):
    ESCENARIO = "aviso_trabajo"

    def test_avisa_una_sola_vez_aunque_el_editor_lo_intente_tres_veces(self):
        avisos = llamadas(self.res, "showwarning")
        self.assertEqual(len(avisos), 1, self.res.get("_salida"))
        texto = avisos[0]["mensaje"]
        self.assertIn("editando.pdf", texto)
        self.assertIn("luz", texto)                       # explica el riesgo: si se va la luz no se podrá recuperar

    def test_queda_una_sola_entrada_con_contador(self):
        self.assertEqual(self.dato("fallos"), [["trabajo", "editando.pdf", 3]])


@PANTALLA
class CensurarConCopiasPrevias_Si(Escenario):
    ESCENARIO = "aviso_censura_si"

    def test_el_resultado_queda_censurado(self):
        self.assertTrue(self.dato("salida_sin_texto"))

    def test_pregunta_una_vez_si_borrar_las_copias_previas_explicando_que_se_borra(self):
        preguntas = llamadas(self.res, "askyesno")
        self.assertEqual(len(preguntas), 1, self.res.get("_salida"))
        texto = preguntas[0]["mensaje"]
        for pieza in ("doc_censurado.pdf", "2 copia", "contener", "borrar", "no se toca"):
            self.assertIn(pieza, texto)

    def test_al_decir_que_si_se_borran_solo_esas_copias(self):
        """Quedan las copias que NO eran anteriores a censurar: la que otra operación guardó con el cuadro abierto
        (ya contiene el documento censurado). mutante: «censura: borra todas las copias»."""
        self.assertEqual(self.dato("copias_tras_el_trabajo"), [False])
        self.assertEqual(self.dato("versiones_en_pantalla"), ["Rotar"])

    def test_ya_no_queda_aviso_de_copias_previas(self):
        self.assertNotIn("anteriores", self.dato("banner"))


@PANTALLA
class PreguntaSinContestar(Escenario):
    ESCENARIO = "aviso_sin_respuesta"

    def test_si_nadie_contesta_se_detiene_y_el_original_no_se_toca(self):
        """mutante: «pregunta: sin respuesta continúa»"""
        self.assertEqual(self.dato("respuesta"), "detener")
        self.assertGreaterEqual(self.dato("espero_segundos"), 0.3)


@PANTALLA
class MuchosArchivosSinCopia(Escenario):
    """Con muchos archivos sin copia, los avisos se resumen (no se llena la pantalla) pero se dice cuántos faltan."""
    ESCENARIO = "aviso_muchos"

    def test_el_cuadro_lista_seis_y_dice_cuantos_mas(self):
        """mutante: «aviso copia: sin límite de líneas»"""
        cuadros = llamadas(self.res, "showwarning")
        self.assertEqual(len(cuadros), 1, self.res.get("_salida"))
        texto = cuadros[0]["mensaje"]
        self.assertEqual(texto.count("•"), 6)
        self.assertIn("… y 3 más.", texto)

    def test_el_cuadro_sale_una_sola_vez(self):
        """mutante: «aviso copia: no marca como visto» (si no se marcan, el mismo cuadro saldría tras cada operación)"""
        self.assertEqual(self.res["sin_ver_despues"], 0)

    def test_la_pestana_recientes_resume_en_cuatro_y_cuenta_el_resto(self):
        """mutante: «avisos: sin límite de líneas»"""
        self.assertTrue(self.res["banner_visible"])
        self.assertEqual(self.res["banner"].count("•"), 4)
        self.assertIn("… y 5 más.", self.res["banner"])


@PANTALLA
class CensurarConCopiasPrevias_No(Escenario):
    ESCENARIO = "aviso_censura_no"

    def test_al_decir_que_no_las_copias_se_quedan_marcadas(self):
        self.assertEqual(self.dato("copias_tras_el_trabajo"), [True, True])
        filas = self.dato("versiones_en_pantalla")
        self.assertEqual(len(filas), 2)
        for fila in filas:
            self.assertIn("antes de censurar", fila.lower())

    def test_el_aviso_de_la_pestana_las_menciona(self):
        banner = self.dato("banner")
        self.assertIn("doc_censurado.pdf", banner)
        self.assertIn("2 copia", banner)

    def test_hay_un_boton_para_borrar_las_previas_y_esta_activo(self):
        self.assertEqual(self.dato("boton_borrar_previas_activo"), "normal")

    def test_restaurar_una_copia_anterior_al_censurado_pide_confirmacion_clara(self):
        preguntas = llamadas({"llamadas": self.dato("pregunta_de_restaurar")}, "askyesno")
        self.assertEqual(len(preguntas), 1)
        texto = preguntas[0]["mensaje"]
        for pieza in ("ANTES", "censur", "volverá a tener"):
            self.assertIn(pieza, texto)

    def test_el_texto_censurado_no_aparece_en_ningun_archivo_del_programa_fuera_de_las_copias_avisadas(self):
        self.assertEqual(self.dato("rastros_fuera_de_las_copias"), [])
        auditoria = self.dato("auditoria")
        self.assertEqual((auditoria["trabajos"], auditoria["temporales"]), ([], []))
        self.assertEqual(len(auditoria["copias"]), 2)                       # solo las dos copias previas, ya avisadas

    def test_si_dice_que_no_el_documento_no_cambia_y_si_dice_que_si_vuelve_el_texto(self):
        self.assertTrue(self.dato("tras_decir_no_a_restaurar"))
        self.assertTrue(self.dato("tras_decir_si_a_restaurar_vuelve_el_texto"))


if __name__ == "__main__":
    unittest.main()
