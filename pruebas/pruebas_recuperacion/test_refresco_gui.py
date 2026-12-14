"""«7 · Recientes» no repite trabajo al refrescar (4.2.1), con la aplicación REAL.

Medido con 10.000 documentos (20.000 copias): la pestaña tardaba ~23 s en abrirse la primera vez, ~8,6 s al refrescar y ~17,6 s
al cambiar un ajuste, porque leía TODAS las copias cuatro veces por refresco (cantidad, tamaño, lista de documentos...), armaba
el panel de privacidad aunque estuviera cerrado y limpiaba toda la carpeta aunque el ajuste no podara nada.

Qué cambio de código hace fallar cada prueba:
  * una sola lectura: volver a llamar a versiones()/uso_bytes() sueltos dentro de _refrescar() o de _documentos().
  * paneles cerrados: volver a armar «Privacidad»/«Condiciones» en cada refresco aunque estén cerrados.
  * panel abierto: dejar de refrescar el panel que SÍ está abierto (quedaría con datos viejos).
  * ajustes: llamar a limpiar() con cualquier cambio (cambiar la política no poda nada) o NO llamarlo al bajar un límite.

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
class RefrescoSinTrabajoRepetido(Escenario):
    ESCENARIO = "refresco"

    def test_refrescar_lee_la_lista_de_copias_una_sola_vez(self):
        self.assertEqual(self.dato("refresco_con_paneles_cerrados")["versiones_de_todo"], 1)

    def test_con_los_paneles_cerrados_no_los_arma(self):
        c = self.dato("refresco_con_paneles_cerrados")
        self.assertEqual((c["revisar_privacidad"], c["condiciones"]), (0, 0))

    def test_refrescar_tampoco_limpia_la_carpeta(self):
        self.assertEqual(self.dato("refresco_con_paneles_cerrados")["limpiar"], 0)

    def test_lo_que_se_ve_sigue_siendo_lo_mismo(self):
        v = self.dato("uso_y_lista_coinciden")
        self.assertIn(f"Copias guardadas: {v['copias_reales']} ", v["uso"])
        self.assertIn(f"({v['uso_real']})", v["uso"])               # el tamaño mostrado es el de los archivos en disco
        self.assertEqual(v["documentos"], 3)                      # informe_a, solo_reciente_b y solo_copias_c

    def test_el_panel_que_esta_abierto_si_se_refresca(self):
        c = self.dato("refresco_con_privacidad_abierta")
        self.assertEqual((c["revisar_privacidad"], c["condiciones"]), (1, 0))
        self.assertTrue(self.dato("texto_de_privacidad_abierta").strip())

    def test_con_un_panel_abierto_las_lecturas_siguen_acotadas(self):
        self.assertLessEqual(self.dato("refresco_con_privacidad_abierta")["versiones_de_todo"], 2)

    def test_cambiar_la_politica_o_el_limite_por_documento_no_limpia_la_carpeta(self):
        c = self.dato("ajuste_que_no_poda")
        self.assertEqual(c["limpiar"], 0)
        self.assertEqual(self.dato("ajuste_que_no_poda_guardado"), {"si_falla_copia": "detener", "max_mb_archivo": 250})

    def test_cambiar_un_ajuste_tampoco_lee_las_copias_mas_de_una_vez(self):
        self.assertEqual(self.dato("ajuste_que_no_poda")["versiones_de_todo"], 1)

    def test_bajar_un_limite_si_limpia_y_se_nota(self):
        self.assertEqual(self.dato("copias_de_a_antes"), 3)
        self.assertGreaterEqual(self.dato("ajuste_que_baja_el_limite")["limpiar"], 1)
        self.assertEqual(self.dato("copias_de_a_despues"), 1)

    def test_tras_podar_el_contador_de_copias_se_actualiza(self):
        self.assertIn(f"Copias guardadas: {self.dato('copias_reales_tras_podar')} ", self.dato("uso_tras_podar"))


if __name__ == "__main__":
    unittest.main()
