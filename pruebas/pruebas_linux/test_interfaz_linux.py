"""
Compatibilidad con Linux, parte 4: la interfaz REAL (bajo un servidor gráfico virtual) no corta ningún texto, ni con la
fuente que elige el sistema ni en el peor caso (un sistema que solo trae DejaVu, la fuente más ancha), y los mensajes
hablan en los términos del sistema del usuario.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

from _comun import AQUI, CODIGO
import plataforma as P


class TerminosDelSistema(unittest.TestCase):
    def test_papelera(self):
        self.assertEqual(P.nombre_papelera("win32"), "Papelera de reciclaje")
        self.assertEqual(P.nombre_papelera("linux"), "Papelera")

    def test_explorador(self):
        self.assertEqual(P.nombre_explorador("win32"), "el Explorador")
        self.assertEqual(P.nombre_explorador("linux"), "el gestor de archivos")

    def test_la_aplicacion_ya_no_dice_papelera_de_reciclaje_ni_explorador_a_mano(self):
        with open(os.path.join(CODIGO, "unificador_pdf.py"), encoding="utf-8") as f:
            for n, linea in enumerate(f, 1):
                if "def nombre_" in linea or linea.lstrip().startswith(("#", '"""')):
                    continue
                self.assertNotIn("Papelera de reciclaje", linea.replace("Envía archivos a la Papelera de reciclaje", ""),
                                 f"unificador_pdf.py:{n} escribe «Papelera de reciclaje» fijo")
                self.assertNotIn("desde el Explorador", linea, f"unificador_pdf.py:{n} escribe «Explorador» fijo")


def _pantalla():
    if not os.environ.get("DISPLAY"):
        return False
    try:
        import tkinter as tk
        tk.Tk().destroy()
        return True
    except Exception:
        return False


@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class SinTextosCortados(unittest.TestCase):
    def correr(self, *extra):
        salida = tempfile.mkdtemp(prefix="gui_prueba_")
        r = subprocess.run([sys.executable, os.path.join(AQUI, "capturar_interfaz.py"), "--salida", salida, "--sin-capturas", *extra],
                           capture_output=True, text=True, timeout=240)
        return r

    def test_con_la_fuente_que_elige_el_sistema(self):
        r = self.correr()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_en_el_peor_caso_solo_dejavu(self):
        r = self.correr("--fuentes", "DejaVu Sans,DejaVu Sans Mono")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
