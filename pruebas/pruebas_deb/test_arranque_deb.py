"""
Arranque del programa YA INSTALADO (paquete .deb instalado con apt/dpkg): lanza /usr/bin/unificador-pdf en una pantalla
virtual y comprueba que abre su ventana, sigue vivo, no escribe errores y deja su carpeta de configuración.

Existe porque la inspección del paquete (test_paquete_deb) NO detecta esta clase de fallos: un programa puede estar bien
empaquetado y abortar al abrir la ventana (así pasó con tkdnd + el Tk del paquete).

Requiere: paquete instalado, una pantalla X (DISPLAY, p. ej. Xvfb) y xwininfo (paquete x11-utils). Si falta algo, se
omite diciendo qué.
"""
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest

LANZADOR = os.environ.get("UNIFICADOR_LANZADOR", "/usr/bin/unificador-pdf")
PANTALLA = os.environ.get("DISPLAY", "")
ESPERA_VENTANA = 25          # segundos como máximo hasta ver la ventana
VIVO_DESPUES = 6             # y segundos más que debe seguir vivo y sin errores


def _hay_pantalla():
    return bool(PANTALLA) and shutil.which("xwininfo") and subprocess.run(
        ["xwininfo", "-root"], capture_output=True, env=dict(os.environ, DISPLAY=PANTALLA)).returncode == 0


@unittest.skipUnless(os.path.isfile(LANZADOR), f"el paquete no está instalado ({LANZADOR})")
@unittest.skipUnless(_hay_pantalla(), "hace falta una pantalla X (DISPLAY) y xwininfo (x11-utils)")
class ArranqueDelProgramaInstalado(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hogar = tempfile.mkdtemp(prefix="hogar_arranque_")
        cls.err = os.path.join(cls.hogar, "stderr.txt")
        entorno = dict(os.environ, HOME=cls.hogar, DISPLAY=PANTALLA)
        for v in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "PYTHONPATH", "PYTHONHOME"):
            entorno.pop(v, None)
        cls.salida = open(cls.err, "wb")
        cls.proc = subprocess.Popen([LANZADOR], stdout=cls.salida, stderr=subprocess.STDOUT, env=entorno,
                                    start_new_session=True)
        cls.clase = cls.vista = None
        limite = time.time() + ESPERA_VENTANA
        while time.time() < limite and cls.proc.poll() is None:
            arbol = subprocess.run(["xwininfo", "-root", "-tree"], capture_output=True, text=True,
                                   env=dict(os.environ, DISPLAY=PANTALLA)).stdout
            m = re.search(r'^\s*(0x[0-9a-f]+) "Unificador PDF[^"]*": \("([^"]*)" "([^"]*)"\)', arbol, re.M)
            if m:
                cls.vista, cls.clase = m.group(1), m.group(3)
                break
            time.sleep(0.5)
        if cls.vista:
            time.sleep(VIVO_DESPUES)

    @classmethod
    def tearDownClass(cls):
        if cls.proc.poll() is None:
            os.killpg(cls.proc.pid, signal.SIGTERM)
            try:
                cls.proc.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(cls.proc.pid, signal.SIGKILL)
        cls.salida.close()
        shutil.rmtree(cls.hogar, True)

    def mensajes(self):
        self.salida.flush()
        with open(self.err, encoding="utf-8", errors="replace") as f:
            return f.read()

    def test_abre_su_ventana_y_no_se_cae(self):
        self.assertIsNone(self.proc.poll(), f"el programa terminó (código {self.proc.poll()}):\n{self.mensajes()}")
        self.assertIsNotNone(self.vista, f"no apareció la ventana «Unificador PDF» en {ESPERA_VENTANA} s:\n{self.mensajes()}")

    def test_no_escribe_errores_ni_avisos(self):
        self.assertEqual(self.mensajes().strip(), "")

    def test_la_clase_de_ventana_coincide_con_la_entrada_de_menu(self):
        # sin esto el escritorio no asocia la ventana con el ícono y el nombre del menú (y se ve un ícono genérico)
        ruta = "/usr/share/applications/unificador-pdf.desktop"
        with open(ruta, encoding="utf-8") as f:
            esperada = re.search(r"^StartupWMClass=(.+)$", f.read(), re.M).group(1).strip()
        self.assertEqual(self.clase, esperada)

    def test_crea_su_carpeta_de_configuracion_en_el_lugar_estandar(self):
        self.assertTrue(os.path.isdir(os.path.join(self.hogar, ".config", "UnificadorPDF")))
        self.assertFalse(os.path.exists(os.path.join(self.hogar, "UnificadorPDF")),
                         "no debe ensuciar la carpeta personal")


@unittest.skipUnless(os.path.isfile("/usr/lib/unificador-pdf/python/bin/python3"), "el paquete no está instalado")
@unittest.skipUnless(_hay_pantalla(), "hace falta una pantalla X (DISPLAY) y xwininfo (x11-utils)")
@unittest.skipUnless(shutil.which("fc-list"), "hace falta fc-list (fontconfig)")
class TkDelProgramaInstalado(unittest.TestCase):
    """El Tk con el que corre el programa debe ver y usar las fuentes TrueType del sistema (Xft + fontconfig)."""
    PYTHON = "/usr/lib/unificador-pdf/python/bin/python3"

    def correr(self, codigo):
        r = subprocess.run([self.PYTHON, "-I", "-c", codigo], capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, DISPLAY=PANTALLA))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_respeta_las_fuentes_instaladas_en_vez_de_caer_en_fixed(self):
        instaladas = set(subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout.replace(",", "\n").split("\n"))
        pedida = next((f for f in ("DejaVu Sans", "Liberation Sans", "Noto Sans") if f in instaladas), None)
        if not pedida:
            self.skipTest("no hay ninguna de DejaVu / Liberation / Noto Sans instalada")
        real = self.correr("import tkinter as tk\nfrom tkinter import font as F\nr = tk.Tk()\n"
                           f"print(F.Font(family={pedida!r}, size=15).actual()['family'])")
        self.assertEqual(real, pedida, "el Tk del programa ignora las fuentes del sistema (¿sin Xft/fontconfig?)")

    def test_ve_todas_las_familias_que_tiene_instaladas_el_sistema(self):
        # Sin Xft el Tk solo ve las ~37 fuentes de servidor X y no las instaladas; con Xft ve las de fontconfig, sean
        # muchas o pocas (un Ubuntu mínimo tiene ~14, un escritorio ~100): por eso se compara con fontconfig y no con un número.
        # «%{family[0]}» da el nombre sin escapes («Unifont-JP»); «fc-list : family» lo escapa («Unifont\\-JP») y no coincidiría
        lineas = subprocess.run(["fc-list", "--format", "%{family[0]}\\n"], capture_output=True, text=True).stdout.splitlines()
        del_sistema = {l.strip() for l in lineas if l.strip()}
        self.assertTrue(del_sistema, "fontconfig no lista ninguna familia: no se puede comparar")
        ve_tk = set(self.correr("import tkinter as tk\nfrom tkinter import font as F\nr = tk.Tk()\n"
                                "print('\\n'.join(sorted(F.families())))").split("\n"))
        faltan = sorted(del_sistema - ve_tk)
        self.assertEqual(faltan, [], "el Tk del programa no ve fuentes que el sistema sí tiene (¿sin Xft/fontconfig?)")

    def test_tkdnd_carga_con_este_tk_sin_abortar(self):
        # tkdnd + un Tk con su propia Xlib = «[xcb] Unknown sequence number … Aborting» (rc 134)
        v = self.correr("import tkinter as tk\nfrom tkinterdnd2 import TkinterDnD\nr = tk.Tk()\nTkinterDnD._require(r)\n"
                        "r.update()\nprint(r.tk.call('package', 'present', 'tkdnd'))")
        self.assertRegex(v, r"^2\.")


if __name__ == "__main__":
    unittest.main()
