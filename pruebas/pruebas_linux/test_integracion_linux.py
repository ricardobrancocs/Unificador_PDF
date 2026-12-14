"""
Compatibilidad con Linux, parte 2: la APLICACIÓN usa de verdad lo anterior (carpetas XDG, papelera, rueda del ratón).
Cada prueba arranca un intérprete aparte con una carpeta personal falsa (HOME), así no se toca la del equipo.
"""
import os
import re
import subprocess
import sys
import unittest
from unittest import mock

from _comun import CODIGO, ConCarpeta


def correr(codigo, home, **extra):
    env = {k: v for k, v in os.environ.items() if k not in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "APPDATA", "LOCALAPPDATA")}
    env.update(HOME=home, PYTHONPATH=CODIGO, **extra)
    r = subprocess.run([sys.executable, "-W", "error::ResourceWarning", "-c", codigo], env=env, capture_output=True,
                       text=True, timeout=120, cwd=home)
    return r


@unittest.skipIf(sys.platform.startswith("win"), "pruebas de Linux")
class LaAplicacionUsaLasCarpetasDeLinux(ConCarpeta):
    def setUp(self):
        super().setUp()
        self.home = self.ruta("casa")
        os.makedirs(self.home)

    def test_los_datos_van_a_dot_config_y_no_a_la_carpeta_personal(self):
        r = correr("import unificador_pdf as u; print(u.DATA_DIR); print(u.ARCHIVO_CONFIG)", self.home)
        self.assertEqual(r.returncode, 0, r.stderr)
        esperado = os.path.join(self.home, ".config", "UnificadorPDF")
        self.assertEqual(r.stdout.splitlines()[0], esperado)
        self.assertTrue(os.path.isdir(esperado))
        self.assertFalse(os.path.exists(os.path.join(self.home, "UnificadorPDF")),
                         "no debe crearse una carpeta «UnificadorPDF» a la vista en la carpeta personal")

    def test_respeta_xdg_config_home(self):
        cfg = self.ruta("otra_config")
        r = correr("import unificador_pdf as u; print(u.DATA_DIR)", self.home, XDG_CONFIG_HOME=cfg)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines()[0], os.path.join(cfg, "UnificadorPDF"))

    def test_los_modelos_de_traduccion_respetan_xdg_data_home(self):
        datos = self.ruta("mis_datos")
        r = correr("import herramientas_pdf as h; print(h.carpeta_modelos())", self.home, XDG_DATA_HOME=datos)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines()[0], os.path.join(datos, "UnificadorPDF", "modelos"))

    def test_enviar_a_papelera_de_la_aplicacion_usa_la_papelera_de_linux(self):
        f = self.crear("docs", "original.pdf", contenido=b"IMPORTANTE")
        datos = self.ruta("mis_datos")
        r = correr(f"import unificador_pdf as u; print(u.enviar_a_papelera([{f!r}]))", self.home, XDG_DATA_HOME=datos)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "1")
        self.assertFalse(os.path.exists(f))
        with open(os.path.join(datos, "Trash", "files", "original.pdf"), "rb") as g:
            self.assertEqual(g.read(), b"IMPORTANTE", "el original debe poder recuperarse de la papelera")


class AvisoDeLaPapelera(unittest.TestCase):
    def test_todo_enviado(self):
        import plataforma as P
        self.assertEqual(P.aviso_papelera(3, 3, "originales"), ("info", "Listo: 3 archivo(s) originales enviados a la Papelera."))
        self.assertEqual(P.aviso_papelera(2, 2, ""), ("info", "Listo: 2 archivo(s) enviados a la Papelera."))

    def test_si_alguno_no_se_pudo_se_dice_y_se_aclara_que_siguen_en_su_sitio(self):
        import plataforma as P
        tipo, texto = P.aviso_papelera(1, 3, "originales")
        self.assertEqual(tipo, "aviso")
        self.assertIn("1 de 3", texto)
        self.assertIn("siguen donde estaban", texto)
        self.assertNotIn("Listo", texto)

    def test_ninguno(self):
        import plataforma as P
        tipo, texto = P.aviso_papelera(0, 2, "")
        self.assertEqual(tipo, "aviso")
        self.assertIn("No se pudo enviar ninguno", texto)


class RuedaDelRaton(unittest.TestCase):
    """En Windows y macOS la rueda llega como <MouseWheel>; en Linux/X11 llega como los botones 4 y 5."""

    def test_ningun_archivo_enlaza_la_rueda_sin_los_botones_4_y_5(self):
        sin = []
        for nombre in sorted(os.listdir(CODIGO)):
            if not nombre.endswith(".py"):
                continue
            with open(os.path.join(CODIGO, nombre), encoding="utf-8") as f:
                texto = f.read()
            if '"<MouseWheel>"' in texto and not ('"<Button-4>"' in texto and '"<Button-5>"' in texto):
                sin.append(nombre)
        self.assertEqual(sin, [], "en Linux la rueda no funcionaría en: " + ", ".join(sin))

    def _tk(self):
        import tkinter as tk
        try:
            raiz = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"sin pantalla (Xvfb): {e}")
        self.addCleanup(raiz.destroy)
        raiz.geometry("300x200+0+0")
        lienzo = tk.Canvas(raiz, width=300, height=200, scrollregion=(0, 0, 300, 5000))
        lienzo.pack()
        raiz.update()
        return raiz, lienzo

    def test_enlazar_rueda_mueve_el_lienzo_con_los_tres_tipos_de_evento(self):
        import plataforma as P
        raiz, lienzo = self._tk()
        pasos = []
        P.enlazar_rueda(raiz, lambda n: (pasos.append(n), lienzo.yview_scroll(n, "units")))
        raiz.event_generate("<Button-5>", x=10, y=10)
        raiz.update()
        self.assertEqual(pasos, [1], "botón 5 = rueda hacia abajo")
        raiz.event_generate("<Button-4>", x=10, y=10)
        raiz.update()
        self.assertEqual(pasos, [1, -1], "botón 4 = rueda hacia arriba")
        raiz.event_generate("<MouseWheel>", delta=-120, x=10, y=10)
        raiz.update()
        self.assertEqual(pasos[-1], 1, "Windows/macOS: delta negativo = hacia abajo")
        raiz.event_generate("<MouseWheel>", delta=240, x=10, y=10)
        raiz.update()
        self.assertEqual(pasos[-1], -2, "una rueda rápida (delta 240) avanza dos unidades")
        raiz.event_generate("<MouseWheel>", delta=1, x=10, y=10)
        raiz.update()
        self.assertEqual(pasos[-1], -1, "macOS entrega deltas pequeños: siempre al menos una unidad")


class ClaseDeVentanaConTkReal(unittest.TestCase):
    """Fija la suposición de la que depende todo: con className=X, Tk anuncia al escritorio (nombre=x, clase=X)."""

    def test_tk_anuncia_nombre_y_clase_derivados_del_className(self):
        import tkinter as tk
        import plataforma as P
        try:
            raiz = tk.Tk(className=P.clase_de_ventana("linux"))
        except tk.TclError as e:
            self.skipTest(f"sin pantalla (Xvfb): {e}")
        self.addCleanup(raiz.destroy)
        self.assertEqual((raiz.winfo_name(), raiz.winfo_class()), ("unificador_pdf", "Unificador_pdf"))


if __name__ == "__main__":
    unittest.main()
