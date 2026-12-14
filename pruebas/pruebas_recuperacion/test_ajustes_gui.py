"""Ajustes nuevos de «7 · Recientes» (4.2.1), con la aplicación REAL:
  * el límite por documento (MB) se puede cambiar, lo no válido se rechaza y los documentos que lo pasan se marcan;
  * qué hacer si no se puede guardar la copia anterior (continuar / preguntar / detener);
  * los paneles «Condiciones de recuperación» y «Privacidad»;
  * «Borrar todos los datos de recuperación…» (pregunta antes; si se dice que no, no se toca nada).

Uso:  python -W error -m unittest discover -s pruebas_recuperacion -v   (desde la carpeta del código; necesita DISPLAY)
"""
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)
from test_recientes_gui import Escenario, _pantalla  # noqa: E402


@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class AjustesNuevos(Escenario):
    ESCENARIO = "ajustes"

    # ---------------------------------------------------------------- límite por documento
    def test_los_ajustes_nuevos_estan_a_la_vista_al_abrir_ajustes(self):
        v = self.dato("valores_iniciales")
        self.assertIs(v["entrada_visible"], True)
        self.assertEqual(v["radios_visibles"], [True, True, True])

    def test_los_valores_de_fabrica_son_300_mb_y_continuar(self):
        v = self.dato("valores_iniciales")
        self.assertEqual(v["mb_archivo"], "300")
        self.assertEqual(v["si_falla"], "continuar")

    def test_cambiar_el_limite_lo_guarda(self):
        self.assertEqual(self.dato("limite_a_1"), {"var": "1", "guardado": 1})

    def test_un_documento_que_pasa_el_limite_se_marca_en_la_lista(self):
        fila = self.dato("fila_grande")
        self.assertEqual(len(fila), 1)
        self.assertIn("pasa de 1 MB", fila[0])
        self.assertIn("sin copias", fila[0])

    def test_uno_que_cabe_no_se_marca(self):
        self.assertEqual(self.dato("fila_normal"), ["solo_reciente_b.pdf"])

    def test_un_texto_que_no_es_numero_vuelve_al_valor_que_rige(self):
        self.assertEqual(self.dato("limite_invalido"), {"var": "1", "guardado": 1})

    def test_cero_no_es_un_limite_valido(self):
        self.assertEqual(self.dato("limite_cero"), {"var": "1", "guardado": 1})

    def test_subir_el_limite_quita_la_marca_sin_reanotar(self):
        self.assertEqual(self.dato("limite_a_400"), {"var": "400", "guardado": 400})
        self.assertEqual(self.dato("fila_grande_con_400"), ["grande_g.pdf"])

    # ---------------------------------------------------------------- qué hacer si falla la copia
    def test_los_tres_botones_de_politica_se_guardan(self):
        self.assertEqual(self.dato("radio_detener"), ["detener", "detener"])
        self.assertEqual(self.dato("radio_preguntar"), "preguntar")
        self.assertEqual(self.dato("radio_detener_otra_vez"), "detener")

    # ---------------------------------------------------------------- paneles
    def test_los_paneles_empiezan_cerrados(self):
        self.assertEqual(self.dato("paneles_al_inicio"), {"condiciones": False, "privacidad": False})

    def test_condiciones_se_abre_y_explica_con_los_ajustes_de_ahora(self):
        p = self.dato("condiciones_abierto")
        self.assertIs(p["visible"], True)
        self.assertIn("▾", p["boton"])
        self.assertIn("hasta 1 MB", p["texto"])                  # el límite que había en ese momento (se volvió a poner en 1)
        self.assertIn("se detiene", p["texto"])                  # la política elegida: detener
        self.assertIn("Censurar y Tapar nunca guardan copia", p["texto"])

    def test_privacidad_se_abre_y_dice_donde_estan_las_copias_y_que_no_se_cifran(self):
        p = self.dato("privacidad_abierto")
        self.assertIs(p["visible"], True)
        self.assertIn("Carpeta de recuperación", p["texto"])
        self.assertIn("no cifra", p["texto"])
        self.assertIn("BitLocker", p["texto"])

    def test_los_dos_paneles_pueden_estar_abiertos_a_la_vez(self):
        self.assertEqual(self.dato("ambos_abiertos"), {"condiciones": True, "privacidad": True})

    def test_el_boton_cierra_el_panel(self):
        p = self.dato("condiciones_cerrado")
        self.assertIs(p["visible"], False)
        self.assertIn("▸", p["boton"])

    def test_cerrar_uno_no_cierra_el_otro(self):
        self.assertIs(self.dato("privacidad_sigue"), True)

    def test_al_cambiar_un_ajuste_el_panel_se_actualiza(self):
        self.assertIn("7 MB", self.dato("condiciones_se_actualiza"))

    # ---------------------------------------------------------------- borrar todos los datos
    def test_antes_de_borrar_hay_de_todo(self):
        a = self.dato("antes_de_borrar")
        self.assertGreaterEqual(a["copias"], 1)
        self.assertGreaterEqual(a["recientes"], 1)
        self.assertGreaterEqual(a["trabajos"], 1)

    def test_si_se_dice_que_no_no_se_borra_nada(self):
        self.assertEqual(self.dato("borrar_no"), self.dato("antes_de_borrar"))

    def test_la_pregunta_dice_que_se_borra_y_que_los_documentos_no_se_tocan(self):
        preguntas = self.dato("pregunta_borrar")
        self.assertEqual(len(preguntas), 1)
        t = preguntas[0]
        for frase in ("TODOS los datos", "copia(s)", "recientes", "sin guardar", "Tus documentos y tus ajustes no se tocan", "No se puede deshacer"):
            self.assertIn(frase, t)

    def test_si_se_dice_que_si_no_queda_nada_guardado(self):
        self.assertEqual(self.dato("borrar_si"), {"copias": 0, "recientes": 0, "trabajos": 0})
        self.assertEqual(self.dato("lista_vacia"), 0)
        self.assertIs(self.dato("trabajo_banner_oculto"), False)

    def test_los_ajustes_y_los_documentos_se_conservan(self):
        self.assertEqual(self.dato("ajustes_tras_borrar"), {"max_mb_archivo": 7, "si_falla_copia": "detener"})
        self.assertIs(self.dato("documentos_siguen_en_disco"), True)

    def test_en_la_carpeta_solo_quedan_los_ajustes_y_carpetas_vacias(self):
        nombres = set(self.dato("carpeta_sin_rutas"))
        self.assertLessEqual(nombres, {"ajustes.json", "versiones", "trabajo"})
        self.assertIn("ajustes.json", nombres)


if __name__ == "__main__":
    unittest.main()
