"""
Compatibilidad con Linux, parte 3: tipografías. La interfaz está escrita con fuentes de Windows («Segoe UI», «Consolas»…).
En Linux se elige la más parecida que esté instalada; en Windows NADA cambia.
"""
import os
import re
import unittest

from _comun import CODIGO
import plataforma as P

UI = ["unificador_pdf.py", "grilla_paginas.py", "editor_pdf.py"]


class EleccionDeFuente(unittest.TestCase):
    def elegir(self, nombre, disponibles, tam=10, estilo=(), sistema="linux", defecto="Sans", fijo="Mono"):
        return P.elegir_fuente(nombre, tam, estilo, disponibles, defecto, fijo, sistema)

    def test_windows_no_cambia_nada(self):
        for nombre in ("Segoe UI", "Segoe UI Semibold", "Segoe UI Symbol", "Consolas"):
            self.assertEqual(self.elegir(nombre, {"DejaVu Sans"}, 9, sistema="win32"), (nombre, 9))
        self.assertEqual(self.elegir("Consolas", {"x"}, 9, ("bold",), sistema="win32"), ("Consolas", 9, "bold"))

    def test_linux_elige_la_primera_preferida_que_este_instalada(self):
        self.assertEqual(self.elegir("Segoe UI", {"DejaVu Sans", "Liberation Sans"}), ("Liberation Sans", 10))
        self.assertEqual(self.elegir("Segoe UI", {"DejaVu Sans", "Liberation Sans", "Noto Sans"}), ("Noto Sans", 10))

    def test_linux_semibold_se_convierte_en_negrita(self):
        self.assertEqual(self.elegir("Segoe UI Semibold", {"Noto Sans"}, 11), ("Noto Sans", 11, "bold"))

    def test_si_existe_la_fuente_original_se_usa(self):
        self.assertEqual(self.elegir("Segoe UI", {"Segoe UI", "Noto Sans"}), ("Segoe UI", 10))
        self.assertEqual(self.elegir("Segoe UI Semibold", {"Segoe UI Semibold", "Noto Sans"}), ("Segoe UI Semibold", 10))
        self.assertEqual(self.elegir("Segoe UI Semibold", {"Segoe UI"}), ("Segoe UI", 10, "bold"))

    def test_no_se_duplica_la_negrita(self):
        self.assertEqual(self.elegir("Segoe UI Semibold", {"Noto Sans"}, 10, ("bold",)), ("Noto Sans", 10, "bold"))

    def test_consolas_se_cambia_por_una_monoespaciada(self):
        self.assertEqual(self.elegir("Consolas", {"DejaVu Sans Mono", "Liberation Mono"}, 9), ("DejaVu Sans Mono", 9))
        self.assertEqual(self.elegir("Consolas", {"Liberation Mono"}, 9, ("bold",)), ("Liberation Mono", 9, "bold"))

    def test_simbolos(self):
        self.assertEqual(self.elegir("Segoe UI Symbol", {"DejaVu Sans"}, 30), ("DejaVu Sans", 30))

    def test_sin_ninguna_preferida_se_usa_la_fuente_por_defecto_del_sistema(self):
        self.assertEqual(self.elegir("Segoe UI", {"Fuente Rara"}, defecto="Cantarell"), ("Cantarell", 10))
        self.assertEqual(self.elegir("Consolas", {"Fuente Rara"}, fijo="Courier 10 Pitch"), ("Courier 10 Pitch", 10))

    def test_mayusculas_y_minusculas_no_importan(self):
        self.assertEqual(self.elegir("Segoe UI", {"dejavu sans"}), ("dejavu sans", 10))

    def test_una_fuente_desconocida_no_se_toca(self):
        self.assertEqual(self.elegir("Arial", {"Noto Sans"}, 9), ("Arial", 9))

    def test_sin_iniciar_se_devuelve_tal_cual(self):
        self.assertEqual(P.elegir_fuente("Segoe UI", 9, (), None, "Sans", "Mono", "linux"), ("Segoe UI", 9))


class NoQuedanFuentesDeWindowsEnLaInterfaz(unittest.TestCase):
    def test_la_interfaz_pide_las_fuentes_con_plataforma_fuente(self):
        sueltas = []
        for nombre in UI:
            with open(os.path.join(CODIGO, nombre), encoding="utf-8") as f:
                for n, linea in enumerate(f, 1):
                    if re.search(r'(?<!\w)\("(Segoe UI|Consolas)', linea):      # una tupla suelta, no una llamada _fuente("…")
                        sueltas.append(f"{nombre}:{n}")
        self.assertEqual(sueltas, [], "fuentes de Windows escritas a mano (en Linux saldrían con el tipo equivocado)")


class ConUnaVentanaReal(unittest.TestCase):
    def test_tk_realmente_usa_la_familia_elegida_y_la_negrita(self):
        import tkinter as tk
        import tkinter.font as tkf
        try:
            raiz = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"sin pantalla (Xvfb): {e}")
        self.addCleanup(raiz.destroy)
        self.addCleanup(P.iniciar_fuentes, None)
        P.iniciar_fuentes(raiz, sistema="linux")
        normal = P.fuente("Segoe UI", 10, sistema="linux")
        semi = P.fuente("Segoe UI Semibold", 10, sistema="linux")
        self.assertIn("bold", semi)
        real = tkf.Font(root=raiz, font=semi).actual()
        self.assertEqual(real["family"].lower(), semi[0].lower())
        self.assertEqual(real["weight"], "bold")
        self.assertEqual(tkf.Font(root=raiz, font=normal).actual()["family"].lower(), normal[0].lower())
        self.assertNotEqual(P.fuente("Consolas", 9, sistema="linux")[0], "Consolas")


if __name__ == "__main__":
    unittest.main()
