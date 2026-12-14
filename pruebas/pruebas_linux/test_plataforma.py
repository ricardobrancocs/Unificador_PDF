"""
Compatibilidad con Linux, parte 1: carpetas de datos (estándar XDG) y papelera (estándar freedesktop.org).
Las pruebas de Windows comprueban que NADA cambió respecto de la versión anterior.
"""
import os
import re
import shutil
import tempfile
import unittest
from urllib.parse import unquote

from _comun import ConCarpeta
import plataforma as P


class CarpetaDeConfiguracion(unittest.TestCase):
    def test_linux_por_defecto_usa_dot_config(self):
        self.assertEqual(P.carpeta_config(env={}, sistema="linux", home="/home/ana"),
                         "/home/ana/.config/UnificadorPDF")

    def test_linux_respeta_xdg_config_home(self):
        self.assertEqual(P.carpeta_config(env={"XDG_CONFIG_HOME": "/datos/cfg"}, sistema="linux", home="/home/ana"),
                         "/datos/cfg/UnificadorPDF")

    def test_linux_ignora_xdg_vacio_o_relativo(self):
        # el estándar dice que una ruta no absoluta no es válida
        for malo in ("", "cfg", "./cfg"):
            self.assertEqual(P.carpeta_config(env={"XDG_CONFIG_HOME": malo}, sistema="linux", home="/home/ana"),
                             "/home/ana/.config/UnificadorPDF", malo)

    def test_linux_no_ensucia_la_carpeta_personal(self):
        # antes se creaba «~/UnificadorPDF», a la vista, junto a Documentos y Descargas
        self.assertNotEqual(P.carpeta_config(env={}, sistema="linux", home="/home/ana"), "/home/ana/UnificadorPDF")

    def test_windows_no_cambia(self):
        env = {"APPDATA": r"C:\Users\Ana\AppData\Roaming"}
        self.assertEqual(P.carpeta_config(env=env, sistema="win32", home=r"C:\Users\Ana"),
                         os.path.join(env["APPDATA"], "UnificadorPDF"))

    def test_windows_sin_appdata_usa_la_carpeta_personal_como_antes(self):
        self.assertEqual(P.carpeta_config(env={}, sistema="win32", home=r"C:\Users\Ana"),
                         os.path.join(r"C:\Users\Ana", "UnificadorPDF"))


class CarpetaDeDatosLocales(unittest.TestCase):
    def test_linux_por_defecto(self):
        self.assertEqual(P.carpeta_datos_local(env={}, sistema="linux", home="/home/ana"), "/home/ana/.local/share")

    def test_linux_respeta_xdg_data_home(self):
        self.assertEqual(P.carpeta_datos_local(env={"XDG_DATA_HOME": "/datos/d"}, sistema="linux", home="/home/ana"),
                         "/datos/d")

    def test_linux_ignora_xdg_relativo(self):
        self.assertEqual(P.carpeta_datos_local(env={"XDG_DATA_HOME": "d"}, sistema="linux", home="/home/ana"),
                         "/home/ana/.local/share")

    def test_windows_no_cambia(self):
        env = {"LOCALAPPDATA": r"C:\Users\Ana\AppData\Local"}
        self.assertEqual(P.carpeta_datos_local(env=env, sistema="win32", home=r"C:\Users\Ana"), env["LOCALAPPDATA"])


class PapeleraLinux(ConCarpeta):
    """Estándar freedesktop.org «Trash» 1.0: files/ + info/*.trashinfo, restaurable desde Nautilus, Dolphin, etc."""

    def setUp(self):
        super().setUp()
        self.xdg = self.ruta("xdg")
        self.env = {"XDG_DATA_HOME": self.xdg}
        self.papelera = os.path.join(self.xdg, "Trash")

    def info_de(self, nombre_en_papelera):
        with open(os.path.join(self.papelera, "info", nombre_en_papelera + ".trashinfo"), encoding="utf-8") as f:
            return f.read()

    def test_el_archivo_va_a_la_papelera_y_NO_se_borra_para_siempre(self):
        r = self.crear("docs", "factura.pdf", contenido=b"%PDF-importante")
        n = P.enviar_a_papelera_linux([r], env=self.env)
        self.assertEqual(n, 1)
        self.assertFalse(os.path.exists(r))
        guardado = os.path.join(self.papelera, "files", "factura.pdf")
        self.assertTrue(os.path.isfile(guardado), "el archivo debe poder recuperarse de la papelera")
        with open(guardado, "rb") as f:
            self.assertEqual(f.read(), b"%PDF-importante")

    def test_la_ficha_info_dice_de_donde_venia_y_cuando(self):
        r = self.crear("docs", "factura.pdf")
        P.enviar_a_papelera_linux([r], env=self.env)
        texto = self.info_de("factura.pdf")
        self.assertTrue(texto.startswith("[Trash Info]\n"))
        self.assertEqual(unquote(re.search(r"^Path=(.*)$", texto, re.M).group(1)), os.path.abspath(r))
        self.assertRegex(texto, r"(?m)^DeletionDate=\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")

    def test_nombres_con_espacios_tildes_y_signos_se_restauran_exactos(self):
        r = self.crear("Mi carpeta", "Año 2026 – 100% listo #1 ñandú.pdf")
        P.enviar_a_papelera_linux([r], env=self.env)
        nombre = "Año 2026 – 100% listo #1 ñandú.pdf"
        self.assertTrue(os.path.isfile(os.path.join(self.papelera, "files", nombre)))
        ruta = re.search(r"^Path=(.*)$", self.info_de(nombre), re.M).group(1)
        self.assertNotIn(" ", ruta)                       # va codificada, como pide el estándar
        self.assertEqual(unquote(ruta), os.path.abspath(r))

    def test_dos_archivos_con_el_mismo_nombre_no_se_pisan(self):
        a = self.crear("a", "informe.pdf", contenido=b"AAA")
        b = self.crear("b", "informe.pdf", contenido=b"BBB")
        n = P.enviar_a_papelera_linux([a, b], env=self.env)
        self.assertEqual(n, 2)
        contenidos = set()
        for nombre in os.listdir(os.path.join(self.papelera, "files")):
            with open(os.path.join(self.papelera, "files", nombre), "rb") as f:
                contenidos.add(f.read())
            self.assertTrue(os.path.isfile(os.path.join(self.papelera, "info", nombre + ".trashinfo")), nombre)
        self.assertEqual(contenidos, {b"AAA", b"BBB"})

    def test_lo_que_ya_estaba_en_la_papelera_no_se_toca(self):
        previo = os.path.join(self.papelera, "files", "informe.pdf")
        os.makedirs(os.path.dirname(previo))
        with open(previo, "wb") as f:
            f.write(b"VIEJO")
        r = self.crear("a", "informe.pdf", contenido=b"NUEVO")
        P.enviar_a_papelera_linux([r], env=self.env)
        with open(previo, "rb") as f:
            self.assertEqual(f.read(), b"VIEJO")

    def test_rutas_que_no_existen_se_ignoran_sin_error(self):
        self.assertEqual(P.enviar_a_papelera_linux([self.ruta("no_existe.pdf"), ""], env=self.env), 0)

    def test_una_carpeta_tambien_se_puede_enviar(self):
        r = self.crear("lote", "uno.pdf")
        P.enviar_a_papelera_linux([os.path.dirname(r)], env=self.env)
        self.assertTrue(os.path.isfile(os.path.join(self.papelera, "files", "lote", "uno.pdf")))

    def test_si_la_papelera_no_se_puede_usar_el_original_SIGUE_AHI(self):
        # la carpeta de datos cuelga de un ARCHIVO: es imposible crear la papelera
        bloqueo = self.crear("bloqueo", contenido=b"x")
        r = self.crear("docs", "factura.pdf", contenido=b"importante")
        n = P.enviar_a_papelera_linux([r], env={"XDG_DATA_HOME": os.path.join(bloqueo, "xdg")})
        self.assertEqual(n, 0)
        self.assertTrue(os.path.exists(r), "jamás se borra definitivamente un original por no poder usar la papelera")

    def test_un_fallo_con_un_archivo_no_impide_enviar_los_demas(self):
        bueno = self.crear("docs", "bueno.pdf")
        n = P.enviar_a_papelera_linux([self.ruta("no_existe.pdf"), bueno], env=self.env)
        self.assertEqual(n, 1)
        self.assertFalse(os.path.exists(bueno))


@unittest.skipUnless(os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK)
                     and os.stat("/dev/shm").st_dev != os.stat(tempfile.gettempdir()).st_dev,
                     "no hay un segundo sistema de archivos para probar")
class PapeleraEnOtroDisco(ConCarpeta):
    """Un archivo de otro disco/partición va a la papelera DE ESE disco (.Trash-UID), sin copiar gigas a la carpeta personal."""

    def setUp(self):
        super().setUp()
        self.otro = tempfile.mkdtemp(prefix="linux_otro_disco_", dir="/dev/shm")
        self.addCleanup(shutil.rmtree, self.otro, True)
        self.env = {"XDG_DATA_HOME": self.ruta("xdg")}
        self.punto = "/dev/shm"
        self.top = os.path.join(self.punto, f".Trash-{os.getuid()}")
        self.addCleanup(shutil.rmtree, self.top, True)

    def test_va_a_la_papelera_del_propio_disco_con_ruta_relativa(self):
        r = os.path.join(self.otro, "grande.pdf")
        with open(r, "wb") as f:
            f.write(b"GRANDE")
        self.assertEqual(P.enviar_a_papelera_linux([r], env=self.env), 1)
        self.assertFalse(os.path.exists(r))
        self.assertTrue(os.path.isfile(os.path.join(self.top, "files", "grande.pdf")))
        with open(os.path.join(self.top, "info", "grande.pdf.trashinfo"), encoding="utf-8") as f:
            texto = f.read()
        ruta = unquote(re.search(r"^Path=(.*)$", texto, re.M).group(1))
        self.assertEqual(ruta, os.path.relpath(r, self.punto))     # relativa al disco, como manda el estándar
        self.assertFalse(os.path.exists(os.path.join(self.ruta("xdg"), "Trash", "files", "grande.pdf")))

    def test_si_el_disco_no_admite_papelera_se_copia_a_la_personal_y_no_se_pierde(self):
        shutil.rmtree(self.top, True)
        with open(self.top, "wb") as f:                              # un ARCHIVO ocupa el nombre: no se puede crear la carpeta
            f.write(b"x")
        self.addCleanup(lambda: os.path.isfile(self.top) and os.remove(self.top))
        r = os.path.join(self.otro, "otro.pdf")
        with open(r, "wb") as f:
            f.write(b"DATOS")
        self.assertEqual(P.enviar_a_papelera_linux([r], env=self.env), 1)
        self.assertFalse(os.path.exists(r))
        with open(os.path.join(self.ruta("xdg"), "Trash", "files", "otro.pdf"), "rb") as f:
            self.assertEqual(f.read(), b"DATOS")
        with open(os.path.join(self.ruta("xdg"), "Trash", "info", "otro.pdf.trashinfo"), encoding="utf-8") as f:
            texto = f.read()
        self.assertEqual(unquote(re.search(r"^Path=(.*)$", texto, re.M).group(1)), os.path.abspath(r))


class ClaseDeVentana(unittest.TestCase):
    """El escritorio de Linux une la ventana con el ícono y el nombre del menú por su clase (WM_CLASS ↔ StartupWMClass).
    Con la clase por defecto («Tk») todas las aplicaciones Tk se agruparían como una sola y sin ícono propio."""

    def test_windows_no_cambia(self):
        self.assertEqual(P.clase_de_ventana("win32"), "Tk")

    def test_linux_usa_una_clase_propia(self):
        self.assertEqual(P.clase_de_ventana("linux"), "Unificador_pdf")

    def test_es_la_que_declara_la_entrada_de_menu_del_paquete(self):
        plantilla = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "deb",
                                 "plantillas", "unificador-pdf.desktop")
        plantilla = os.environ.get("UNIFICADOR_DESKTOP", plantilla)
        if not os.path.isfile(plantilla):
            self.skipTest("la plantilla de la entrada de menú no está en este árbol")
        with open(plantilla, encoding="utf-8") as f:
            self.assertIn("StartupWMClass=" + P.clase_de_ventana("linux"), f.read())


if __name__ == "__main__":
    unittest.main()
