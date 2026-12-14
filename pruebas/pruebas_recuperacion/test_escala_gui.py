"""«7 · Recientes» y la ventana en pantallas pequeñas y con la escala de Windows al 125 % y 150 %, con la aplicación REAL.

Cada caso arranca el programa con Tk a 96/120/144 ppp (lo que Windows hace con «escala 100/125/150 %») y una ventana de un
tamaño concreto (el mínimo en esa escala y pantallas típicas de portátil), y mide:
  * las 7 pestañas se ven enteras (la barra se compacta si no caben);
  * ningún botón o campo queda apretado por falta de ancho (y nada se corta por la derecha);
  * las filas de las listas son más altas que la letra (a 150 % las de 26 px cortaban el texto);
  * si el contenido no cabe en alto, aparece la barra de desplazamiento y lo de abajo se puede alcanzar;
  * con todo abierto (aviso de copias, trabajo sin guardar, ajustes, condiciones y privacidad) sigue siendo usable.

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

# (escala de Windows, pantalla del equipo, ventana): «min» = lo más pequeño que deja el programa; «max» = pantalla menos barra de tareas
CASOS = [
    (1.0, "1280x720", "min"),
    (1.0, "1366x768", "min"),
    (1.0, "1920x1080", "min"),
    (1.25, "1366x768", "min"),      # portátil de 1366×768 con la escala recomendada de Windows
    (1.25, "1366x768", "max"),
    (1.25, "1920x1080", "min"),
    (1.5, "1366x768", "min"),       # portátil de 1366×768 al 150 %: el caso más estrecho
    (1.5, "1366x768", "max"),
    (1.5, "1920x1080", "min"),
    (1.75, "1920x1080", "min"),
    (2.0, "2560x1440", "min"),
]


def _crear(escala, pantalla, geo):
    class Caso(Escenario):
        ESCENARIO = "escala"
        EXTRA = {"ESCALA": str(escala), "PANTALLA": pantalla, "GEO": geo}

        def test_la_escala_detectada_es_la_del_sistema(self):
            self.assertAlmostEqual(self.dato("escala_detectada"), escala, places=2)

        def test_la_ventana_es_del_tamano_que_se_pidio(self):
            """Si el programa la hiciera más grande que lo pedido (mínimo mal calculado) la prueba no mediría el caso que dice."""
            self.assertEqual(self.dato("ventana_real"), self.dato("ventana_pedida"))

        def test_la_ventana_cabe_en_la_pantalla(self):
            w, h = (int(n) for n in pantalla.split("x"))
            real = self.dato("ventana_real")
            self.assertLessEqual(real[0], w)
            self.assertLessEqual(real[1], h - 60 if geo != "min" else h)

        def test_el_encabezado_no_se_corta(self):
            """El botón «Conversión» siempre se ve entero, y el subtítulo se acorta o se quita antes que cortarse a la mitad."""
            e = self.dato("encabezado")
            self.assertIs(e["boton_dentro"], True, e)
            self.assertIs(e["boton_entero"], True, e)
            if e["subtitulo_visible"]:
                self.assertIs(e["subtitulo_entero"], True, e)

        def test_las_7_pestanas_se_ven_enteras(self):
            p = self.dato("pestanas")
            self.assertEqual(p["indices"], list(range(7)), p)
            self.assertLessEqual(p["borde_derecho"], p["ancho_cuaderno"] - 2, p)

        def test_las_pestanas_usan_el_aspecto_menos_compacto_que_cabe(self):
            """Ni más compacto de lo necesario (se perdería el número y la letra grande sin motivo) ni menos (no cabrían).
            mutante: «escala: pestañas siempre cortas»."""
            p = self.dato("pestanas")
            n = p["nivel"]
            if n < len(p["niveles"]) - 1:
                self.assertLessEqual(p["anchos"][n], p["disponible"], p)
            if n > 0:
                self.assertGreater(p["anchos"][n - 1], p["disponible"], p)

        def test_el_texto_y_el_relleno_de_las_pestanas_son_los_de_su_nivel(self):
            """mutantes: «escala: pestañas sin cambiar el texto» y «…sin cambiar el relleno»."""
            p = self.dato("pestanas")
            nivel = p["niveles"][p["nivel"]]
            for texto in p["textos"]:
                self.assertEqual("·" in texto, not nivel["corto"], (nivel, texto))
            self.assertEqual(p["relleno_real"][:2], p["relleno_esperado"][p["nivel"]], p)

        def test_ningun_boton_ni_campo_queda_apretado(self):
            for estado in ("cerrado", "ajustes_abiertos", "todo_abierto"):
                self.assertEqual(self.dato(estado)["apretados"], [], estado)

        def test_no_hay_nada_cortado_por_la_derecha(self):
            """Ningún botón, campo, lista, barra ni texto sobresale del borde derecho de la pestaña (ni con la barra de
            desplazamiento puesta, que le quita ~17 px de ancho)."""
            for estado in ("cerrado", "ajustes_abiertos", "todo_abierto"):
                self.assertEqual(self.dato(estado)["cortados_a_la_derecha"], [], estado)

        def test_las_filas_son_mas_altas_que_la_letra(self):
            for estado in ("cerrado", "todo_abierto"):
                for nombre, a in self.dato(estado)["arboles"].items():
                    self.assertGreaterEqual(a["rowheight"], a["linespace"] + 4, (nombre, a))

        def test_las_listas_siguen_siendo_usables(self):
            for estado in ("cerrado", "ajustes_abiertos", "todo_abierto"):
                a = self.dato(estado)["arboles"]
                self.assertGreaterEqual(a["arbol_docs"]["alto"], 3 * a["arbol_docs"]["rowheight"], estado)
                self.assertGreaterEqual(a["arbol_versiones"]["alto"], 3 * a["arbol_versiones"]["rowheight"], estado)

        def test_si_no_cabe_en_alto_hay_barra_y_se_llega_hasta_abajo(self):
            for estado in ("cerrado", "ajustes_abiertos", "todo_abierto"):
                m = self.dato(estado)
                if m["pedido_alto"] > m["alto_visor"]:
                    self.assertTrue(m["barra_visible"], (estado, m))
                    self.assertTrue(m["se_puede_bajar"], (estado, m))
                else:
                    self.assertFalse(m["barra_visible"], (estado, m))
                self.assertTrue(m["ultimo_boton_alcanzable"], (estado, m))

        def test_con_el_peor_caso_estan_los_avisos_y_el_trabajo_sin_guardar(self):
            m = self.dato("todo_abierto")
            self.assertTrue(m["banner_avisos"])
            self.assertTrue(m["banner_trabajo"])

    Caso.__name__ = Caso.__qualname__ = f"Escala_{str(escala).replace('.', '_')}_{pantalla}_{geo}"
    return PANTALLA(Caso)


for _e, _p, _g in CASOS:
    _c = _crear(_e, _p, _g)
    globals()[_c.__name__] = _c


@PANTALLA
class ElTamanoInicialSigueLaFuncion(Escenario):
    """El tamaño mínimo e inicial de la ventana son los de geometria_inicial con la pantalla y la escala del equipo."""
    ESCENARIO = "escala"
    EXTRA = {"ESCALA": "1.5", "PANTALLA": "1366x768", "GEO": "min"}

    def test_el_minimo_es_el_de_la_funcion(self):
        sys.path.insert(0, os.path.dirname(AQUI))
        import plataforma as P
        w, h = self.dato("pantalla")
        self.assertEqual((w, h), (1366, 768))
        g = P.geometria_inicial(w, h, 1.5)
        self.assertEqual(self.dato("minsize"), [g["min_ancho"], g["min_alto"]])
        self.assertEqual(self.dato("inicial"), [g["ancho"], g["alto"]])

    def test_en_un_1366x768_al_150_el_minimo_deja_sitio_a_la_barra_de_tareas(self):
        self.assertEqual(self.dato("minsize"), [1350, 708])


if __name__ == "__main__":
    unittest.main()
