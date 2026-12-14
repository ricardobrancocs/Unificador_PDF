"""Independencia del motor masivo: las herramientas de siempre NO dependen de él ni de SQLite.
Se comprueba leyendo el código (sin ejecutarlo), así que vale en cualquier equipo."""
import ast
import glob
import os
import unittest

from _comun import CODIGO

MODULOS_LOTES = {os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(CODIGO, "lotes_*.py"))}
HERRAMIENTAS = ["motor_pdf", "herramientas_pdf", "herramientas2_pdf", "editor_pdf", "grilla_paginas", "compilacion_pdf"]


def leer(ruta):
    with open(ruta, encoding="utf-8") as f:
        return f.read()


def importaciones(ruta):
    """[(nombre_del_modulo, nombre_de_la_funcion_que_lo_importa_o_None)] de todo el archivo."""
    arbol = ast.parse(leer(ruta))
    encontradas = []

    def visitar(nodo, funcion):
        for hijo in ast.iter_child_nodes(nodo):
            f = hijo.name if isinstance(hijo, (ast.FunctionDef, ast.AsyncFunctionDef)) else funcion
            if isinstance(hijo, ast.Import):
                for a in hijo.names:
                    encontradas.append((a.name.split(".")[0], funcion))
            elif isinstance(hijo, ast.ImportFrom) and hijo.module:
                encontradas.append((hijo.module.split(".")[0], funcion))
            visitar(hijo, f)
    visitar(arbol, None)
    return encontradas


class PruebasIndependencia(unittest.TestCase):
    def test_hay_modulos_de_lotes_que_comprobar(self):
        self.assertTrue({"lotes_db", "lotes_cola", "lotes_servicio", "lotes_pestana", "lotes_catalogo"} <= MODULOS_LOTES)

    def test_las_herramientas_existentes_no_importan_nada_del_motor_masivo(self):
        for nombre in HERRAMIENTAS:
            with self.subTest(nombre):
                malos = [m for m, _ in importaciones(os.path.join(CODIGO, nombre + ".py")) if m in MODULOS_LOTES]
                self.assertEqual(malos, [])

    def test_la_ventana_principal_solo_importa_la_pestana_y_dentro_de_su_funcion_protegida(self):
        usos = [(m, f) for m, f in importaciones(os.path.join(CODIGO, "unificador_pdf.py")) if m in MODULOS_LOTES]
        self.assertEqual(usos, [("lotes_pestana", "_pestana_lotes")])

    def test_la_funcion_que_construye_la_pestana_aisla_cualquier_error(self):
        arbol = ast.parse(leer(os.path.join(CODIGO, "unificador_pdf.py")))
        f = next(n for n in ast.walk(arbol) if isinstance(n, ast.FunctionDef) and n.name == "_pestana_lotes")
        intentos = [n for n in ast.walk(f) if isinstance(n, ast.Try)]
        self.assertEqual(len(intentos), 1)
        self.assertEqual([h.type.id for h in intentos[0].handlers], ["Exception"])

    def test_solo_la_base_de_trabajos_importa_sqlite(self):
        for ruta in sorted(glob.glob(os.path.join(CODIGO, "*.py"))):
            nombre = os.path.splitext(os.path.basename(ruta))[0]
            usa = any(m == "sqlite3" for m, _ in importaciones(ruta))
            with self.subTest(nombre):
                self.assertEqual(usa, nombre == "lotes_db")

    def test_ningun_modulo_de_lotes_usa_la_red(self):
        """El motor masivo es 100 % local: no importa nada de red ni contiene direcciones de internet en su código."""
        red = {"socket", "ssl", "http", "urllib", "urllib3", "ftplib", "smtplib", "poplib", "imaplib", "telnetlib",
               "xmlrpc", "requests", "httpx", "aiohttp", "webbrowser", "socketserver"}
        for nombre in sorted(MODULOS_LOTES):
            ruta = os.path.join(CODIGO, nombre + ".py")
            with self.subTest(nombre):
                self.assertEqual(sorted({m for m, _ in importaciones(ruta)} & red), [])
                direcciones = [n.value for n in ast.walk(ast.parse(leer(ruta)))
                               if isinstance(n, ast.Constant) and isinstance(n.value, str)
                               and ("http://" in n.value or "https://" in n.value or "ftp://" in n.value)]
                self.assertEqual(direcciones, [])

    def test_la_pestana_y_el_catalogo_no_importan_la_base_ni_el_motor_ni_el_servicio_al_cargarse(self):
        pesados = {"lotes_db", "lotes_cola", "lotes_servicio"}
        for nombre in ("lotes_pestana", "lotes_catalogo"):
            with self.subTest(nombre):
                arriba = [m for m, f in importaciones(os.path.join(CODIGO, nombre + ".py")) if f is None and m in pesados]
                self.assertEqual(arriba, [])

    def test_la_pestana_solo_trae_el_servicio_dentro_de_su_fabrica(self):
        usos = [(m, f) for m, f in importaciones(os.path.join(CODIGO, "lotes_pestana.py")) if m in {"lotes_servicio"}]
        self.assertEqual(usos, [("lotes_servicio", "_fabrica_normal")])


if __name__ == "__main__":
    unittest.main()
