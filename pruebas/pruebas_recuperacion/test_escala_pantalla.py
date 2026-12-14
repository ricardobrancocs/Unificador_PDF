"""Pantallas pequeñas y escalado de Windows al 125 % y 150 % (4.2.1, prioridad 6) — la parte sin ventana.

Windows con «escala 150 %» hace que Tk use 144 puntos por pulgada (en vez de 96): las letras crecen, pero los tamaños en
píxeles fijos (ventana mínima 900×600, alto de fila 26…) no. Aquí se prueban las funciones que calculan todo en
«píxeles lógicos» y lo multiplican por la escala, y que la barra de pestañas se compacta cuando no cabe.

Uso:  python -W error -m unittest discover -s pruebas_recuperacion -v   (desde la carpeta del código)
"""
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
if CODIGO not in sys.path:
    sys.path.insert(0, CODIGO)
import plataforma as P  # noqa: E402


class Falsa:
    def __init__(self, ppp):
        self.ppp = ppp

    def winfo_fpixels(self, texto):
        assert texto == "1i"
        return self.ppp


def formula_de_4_2_0(pantalla_w, pantalla_h):
    """Lo que hacía el programa a escala 100 %: la nueva función no debe cambiar nada ahí."""
    ancho = min(1240, max(940, int(pantalla_w * 0.85)))
    alto = min(860, max(600, pantalla_h - 110))
    return ancho, alto


class EscalaDePantalla(unittest.TestCase):
    def test_los_valores_de_windows(self):
        for ppp, esperado in ((96, 1.0), (120, 1.25), (144, 1.5), (168, 1.75), (192, 2.0)):
            self.assertAlmostEqual(P.escala_de_pantalla(Falsa(ppp)), esperado, msg=ppp)

    def test_el_ruido_de_milimetros_se_redondea(self):
        """Tk pasa por milímetros enteros: 144 ppp puede salir como 144.11 (visto en la pantalla virtual). La escala de
        Windows son pasos de 25 % o valores propios de 1 %; el ruido de una milésima no debe cambiar ningún tamaño."""
        for ppp, esperado in ((144.113, 1.5), (120.09, 1.25), (96.01, 1.0), (167.9, 1.75), (110.4, 1.15)):
            self.assertEqual(P.escala_de_pantalla(Falsa(ppp)), esperado, ppp)

    def test_por_debajo_de_100_no_se_encoge(self):
        self.assertEqual(P.escala_de_pantalla(Falsa(72)), 1.0)
        self.assertEqual(P.escala_de_pantalla(Falsa(0)), 1.0)

    def test_un_valor_absurdo_tiene_tope(self):
        self.assertEqual(P.escala_de_pantalla(Falsa(5000)), 3.0)

    def test_si_la_consulta_falla_es_100(self):
        class Rota:
            def winfo_fpixels(self, t):
                raise RuntimeError("sin ventana")
        self.assertEqual(P.escala_de_pantalla(Rota()), 1.0)
        self.assertEqual(P.escala_de_pantalla(None), 1.0)


    def test_un_valor_que_no_es_numero_es_100(self):
        """mutante: «escala: NaN» (sin esa guarda, un NaN acababa en 300 %)"""
        self.assertEqual(P.escala_de_pantalla(Falsa(float("nan"))), 1.0)

    def test_infinito_tiene_tope(self):
        self.assertEqual(P.escala_de_pantalla(Falsa(float("inf"))), 3.0)


class GeometriaInicial(unittest.TestCase):
    PANTALLAS = [(800, 600), (1024, 768), (1280, 720), (1366, 768), (1440, 900), (1536, 864), (1600, 900), (1920, 1080),
                 (2560, 1440), (3840, 2160)]
    ESCALAS = [1.0, 1.25, 1.5, 1.75, 2.0]

    def test_a_100_por_cien_es_igual_que_antes(self):
        for w, h in self.PANTALLAS:
            g = P.geometria_inicial(w, h, 1.0)
            if w < 940:
                continue                                  # antes se salía de la pantalla; ahora no (se prueba abajo)
            self.assertEqual((g["ancho"], g["alto"]), formula_de_4_2_0(w, h), (w, h))
            self.assertEqual((g["min_ancho"], g["min_alto"]), (min(900, w), min(600, h - 60)), (w, h))

    def test_la_ventana_queda_centrada(self):
        """mutante: «geometría: ventana en una esquina»"""
        for w, h in ((1920, 1080), (1366, 768), (2560, 1440)):
            for escala in (1.0, 1.5):
                g = P.geometria_inicial(w, h, escala)
                self.assertEqual(g["x"], max(0, (w - g["ancho"]) // 2), (w, h, escala))
                self.assertEqual(g["y"], max(0, (h - g["alto"] - 60) // 2), (w, h, escala))

    def test_nunca_se_sale_de_la_pantalla(self):
        for w, h in self.PANTALLAS:
            for e in self.ESCALAS:
                g = P.geometria_inicial(w, h, e)
                self.assertLessEqual(g["ancho"], w, (w, h, e))
                self.assertLessEqual(g["alto"], h - 60, (w, h, e))
                self.assertGreaterEqual(g["x"], 0)
                self.assertGreaterEqual(g["y"], 0)
                self.assertLessEqual(g["x"] + g["ancho"], w)

    def test_el_minimo_nunca_supera_el_tamano_inicial_ni_la_pantalla(self):
        for w, h in self.PANTALLAS:
            for e in self.ESCALAS:
                g = P.geometria_inicial(w, h, e)
                self.assertLessEqual(g["min_ancho"], g["ancho"], (w, h, e))
                self.assertLessEqual(g["min_alto"], g["alto"], (w, h, e))
                self.assertLessEqual(g["min_ancho"], w)
                self.assertLessEqual(g["min_alto"], h)

    def test_a_mayor_escala_el_minimo_crece_en_pixeles_hasta_donde_cabe(self):
        a, b, c = (P.geometria_inicial(1920, 1080, e)["min_ancho"] for e in (1.0, 1.25, 1.5))
        self.assertEqual((a, b, c), (900, 1125, 1350))
        self.assertEqual(P.geometria_inicial(1920, 1080, 1.5)["min_alto"], 900)

    def test_portatil_1366x768_a_150_el_minimo_cabe_y_deja_sitio_a_la_barra_de_tareas(self):
        g = P.geometria_inicial(1366, 768, 1.5)
        self.assertEqual((g["min_ancho"], g["min_alto"]), (1350, 708))
        self.assertLessEqual(g["min_alto"], 768 - 60)

    def test_tamanos_logicos_no_se_ven_mas_chicos_al_subir_la_escala(self):
        """La ventana, en píxeles lógicos (px/escala), no baja de lo que había a 100 % salvo que la pantalla no dé más."""
        for w, h in ((1920, 1080), (2560, 1440)):
            logico = [P.geometria_inicial(w, h, e)["ancho"] / e for e in (1.0, 1.25, 1.5)]
            self.assertGreaterEqual(min(logico), min(1240, 0.85 * w / 1.5) - 1)

    def test_valores_enteros(self):
        for e in self.ESCALAS:
            for v in P.geometria_inicial(1366, 768, e).values():
                self.assertIsInstance(v, int)


class Pestanas(unittest.TestCase):
    def test_hay_cuatro_niveles_cada_vez_mas_compactos(self):
        niveles = P.NIVELES_PESTANAS
        self.assertEqual(len(niveles), 4)
        self.assertEqual(niveles[0], {"padx": 11, "pady": 5, "puntos": 10, "corto": False})      # el aspecto de siempre
        for antes, despues in zip(niveles, niveles[1:]):
            self.assertLessEqual(despues["padx"], antes["padx"])
            self.assertLessEqual(despues["puntos"], antes["puntos"])
        self.assertTrue(niveles[-1]["corto"])
        self.assertFalse(any(n["corto"] for n in niveles[:-1]))

    def test_elige_el_primer_nivel_que_cabe(self):
        necesario = {0: 1500, 1: 1300, 2: 1100, 3: 900}
        self.assertEqual(P.elegir_nivel_pestanas(2000, lambda n: necesario[n]), 0)
        self.assertEqual(P.elegir_nivel_pestanas(1500, lambda n: necesario[n]), 0)
        self.assertEqual(P.elegir_nivel_pestanas(1499, lambda n: necesario[n]), 1)
        self.assertEqual(P.elegir_nivel_pestanas(1150, lambda n: necesario[n]), 2)
        self.assertEqual(P.elegir_nivel_pestanas(950, lambda n: necesario[n]), 3)

    def test_si_nada_cabe_se_queda_con_el_mas_compacto(self):
        self.assertEqual(P.elegir_nivel_pestanas(300, lambda n: 1000), 3)

    def test_no_pide_medir_mas_de_lo_necesario(self):
        pedidos = []
        P.elegir_nivel_pestanas(2000, lambda n: pedidos.append(n) or 100)
        self.assertEqual(pedidos, [0])

    def test_texto_corto_quita_el_numero(self):
        self.assertEqual(P.texto_de_pestana("  7 · Recientes  ", corto=True), " Recientes ")
        self.assertEqual(P.texto_de_pestana("  1 · Unir y convertir  ", corto=True), " Unir y convertir ")
        self.assertEqual(P.texto_de_pestana("  7 · Recientes  ", corto=False), "  7 · Recientes  ")

    def test_texto_corto_deja_igual_lo_que_no_tiene_numero(self):
        self.assertEqual(P.texto_de_pestana("Otra", corto=True), "Otra")


if __name__ == "__main__":
    unittest.main()
