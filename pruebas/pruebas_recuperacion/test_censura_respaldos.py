"""Censurar y Tapar frente a las copias de seguridad (4.2.1, prioridad 4).

Censurar y Tapar no guardan copia de lo que reemplazan (por diseño). Pero las copias que OTRAS operaciones hicieron antes
sobre el mismo archivo siguen en el almacén con lo que se quería ocultar. Se prueba que:
  * esas copias se marcan (anterior_a_censura), se avisa de que existen y se pueden borrar (solo con consentimiento);
  * no se crea ninguna copia nueva, y en todo el almacén (copias, trabajo sin guardar, temporales) el texto eliminado
    aparece únicamente en las copias previas ya avisadas;
  * la verificación (auditar_contenido) encuentra el texto con mayúsculas/tildes distintas y en copias que no son PDF.

Uso:  python -W error -m unittest discover -s pruebas_recuperacion -v   (desde la carpeta del código)
"""
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
if CODIGO not in sys.path:
    sys.path.insert(0, CODIGO)
import pymupdf  # noqa: E402
import motor_pdf as m  # noqa: E402
import recuperacion_pdf as r  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="censura_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.carpeta = os.path.join(self.dir, "almacen")
        anterior = os.environ.get(r.VARIABLE_CARPETA)
        os.environ[r.VARIABLE_CARPETA] = self.carpeta
        r._instancias.clear()

        def restaurar():
            r._instancias.clear()
            if anterior is None:
                os.environ.pop(r.VARIABLE_CARPETA, None)
            else:
                os.environ[r.VARIABLE_CARPETA] = anterior
        self.addCleanup(restaurar)
        self.al = r.almacen()

    def pdf(self, nombre, texto="Cliente: Juan Perez Lopez", sub="docs"):
        carpeta = os.path.join(self.dir, sub)
        os.makedirs(carpeta, exist_ok=True)
        ruta = os.path.join(carpeta, nombre)
        doc = pymupdf.open()
        p = doc.new_page(width=300, height=200)
        p.insert_text((30, 60), texto, fontsize=12)
        doc.save(ruta)
        doc.close()
        return ruta

    def texto_de(self, ruta):
        doc = pymupdf.open(ruta)
        try:
            return " ".join(p.get_text() for p in doc)
        finally:
            doc.close()

    def trabajo(self):
        return m.Trabajo(lambda ev: None, threading.Event())

    def con_copias_previas(self, nombre="doc.pdf", n=2):
        """Un documento con n copias de seguridad hechas por otras operaciones, y su ruta."""
        ruta = self.pdf(nombre, "Cliente: Juan Perez Lopez")
        for i in range(n):
            self.assertIsNotNone(self.al.guardar_version(ruta, "Rotar"))
            ruta = self.pdf(nombre, f"Cliente: Juan Perez Lopez, version {i + 2}")
        return ruta


class MarcarCopiasPrevias(Base):
    def test_marca_las_copias_de_ese_archivo_y_devuelve_cuantas(self):
        ruta = self.con_copias_previas(n=3)
        marcadas = self.al.marcar_anteriores_a_censura(ruta, "Censurar")
        self.assertEqual(len(marcadas), 3)
        for v in self.al.versiones(ruta):
            self.assertTrue(v["anterior_a_censura"])
            self.assertEqual(v["censura_motivo"], "Censurar")

    def test_no_marca_copias_de_otros_archivos(self):
        ruta = self.con_copias_previas("uno.pdf")
        otra = self.con_copias_previas("dos.pdf")
        self.al.marcar_anteriores_a_censura(ruta, "Tapar")
        self.assertTrue(all("anterior_a_censura" not in v for v in self.al.versiones(otra)))

    def test_una_copia_hecha_despues_no_queda_marcada(self):
        ruta = self.con_copias_previas(n=1)
        self.al.marcar_anteriores_a_censura(ruta, "Censurar")
        self.pdf("doc.pdf", "otro texto distinto, ya censurado")
        nueva = self.al.guardar_version(ruta, "Rotar")
        self.assertNotIn("anterior_a_censura", self.al.versiones(ruta)[0])
        self.assertEqual(self.al.versiones(ruta)[0]["id"], nueva["id"])

    def test_marcar_dos_veces_no_cambia_la_fecha_de_la_marca(self):
        ruta = self.con_copias_previas(n=1)
        self.al.marcar_anteriores_a_censura(ruta, "Censurar")
        primera = self.al.versiones(ruta)[0]["anterior_a_censura"]
        time.sleep(0.01)
        self.assertEqual(len(self.al.marcar_anteriores_a_censura(ruta, "Tapar")), 1)
        v = self.al.versiones(ruta)[0]
        self.assertEqual((v["anterior_a_censura"], v["censura_motivo"]), (primera, "Censurar"))

    def test_sin_copias_no_hay_nada_que_marcar(self):
        self.assertEqual(self.al.marcar_anteriores_a_censura(self.pdf("x.pdf"), "Censurar"), [])

    def test_la_copia_marcada_sigue_siendo_valida_y_restaurable(self):
        ruta = self.con_copias_previas(n=1)
        antes = self.al.versiones(ruta)[0]
        self.al.marcar_anteriores_a_censura(ruta, "Censurar")
        despues = self.al.versiones(ruta)[0]
        self.assertEqual((despues["sha256"], despues["tamano"], despues["ruta"], despues["motivo"]),
                         (antes["sha256"], antes["tamano"], antes["ruta"], antes["motivo"]))
        self.al.restaurar(despues["id"])
        self.assertIn("Perez", self.texto_de(ruta))

    @unittest.skipUnless(os.name == "posix", "permisos de Linux/macOS")
    def test_reescribir_la_meta_la_deja_privada(self):
        ruta = self.con_copias_previas(n=1)
        self.al.marcar_anteriores_a_censura(ruta, "Censurar")
        meta = os.path.join(self.carpeta, "versiones", self.al.versiones(ruta)[0]["id"], "meta.json")
        self.assertEqual(stat.S_IMODE(os.stat(meta).st_mode), 0o600)

    def test_borrar_solo_las_marcadas_deja_las_posteriores_y_las_de_otros_archivos(self):
        ruta = self.con_copias_previas(n=2)
        otra = self.con_copias_previas("otro.pdf", n=1)
        self.al.marcar_anteriores_a_censura(ruta, "Censurar")
        self.pdf("doc.pdf", "ya censurado, otra cosa")
        posterior = self.al.guardar_version(ruta, "Rotar")
        self.assertEqual(self.al.borrar_versiones_de(ruta, solo_anteriores_a_censura=True), 2)
        self.assertEqual([v["id"] for v in self.al.versiones(ruta)], [posterior["id"]])
        self.assertEqual(len(self.al.versiones(otra)), 1)

    def test_borrar_las_marcadas_no_borra_el_documento(self):
        ruta = self.con_copias_previas(n=1)
        self.al.marcar_anteriores_a_censura(ruta, "Censurar")
        self.al.borrar_versiones_de(ruta, solo_anteriores_a_censura=True)
        self.assertTrue(os.path.isfile(ruta))


class AuditarContenido(Base):
    def test_encuentra_el_texto_en_las_copias_aunque_cambien_mayusculas_y_tildes(self):
        ruta = self.pdf("doc.pdf", "Cliente: José Pérez López")
        v = self.al.guardar_version(ruta, "Rotar")
        for buscado in ("pérez", "PEREZ", "José Perez"):
            self.assertEqual(self.al.auditar_contenido([buscado])["copias"], [v["id"]], buscado)

    def test_no_marca_las_copias_que_ya_no_tienen_el_texto(self):
        ruta = self.pdf("doc.pdf", "Cliente: Juan Perez")
        self.al.guardar_version(ruta, "Rotar")
        ruta = self.pdf("doc.pdf", "Cliente: [censurado]")
        limpia = self.al.guardar_version(ruta, "Rotar")
        encontradas = self.al.auditar_contenido(["Perez"])["copias"]
        self.assertNotIn(limpia["id"], encontradas)
        self.assertEqual(len(encontradas), 1)

    def test_restringe_a_un_archivo_si_se_indica(self):
        a = self.pdf("a.pdf", "Perez en a")
        b = self.pdf("b.pdf", "Perez en b")
        va, vb = self.al.guardar_version(a, "Rotar"), self.al.guardar_version(b, "Rotar")
        self.assertEqual(self.al.auditar_contenido(["Perez"], ruta=a)["copias"], [va["id"]])
        self.assertEqual(sorted(self.al.auditar_contenido(["Perez"])["copias"]), sorted([va["id"], vb["id"]]))

    def test_encuentra_el_texto_en_copias_que_no_son_pdf(self):
        carpeta = os.path.join(self.dir, "docs")
        os.makedirs(carpeta, exist_ok=True)
        ruta = os.path.join(carpeta, "notas.txt")
        with open(ruta, "wb") as f:
            f.write("Dato: Juan Pérez".encode("utf-8"))
        v = self.al.guardar_version(ruta, "Convertir")
        self.assertEqual(self.al.auditar_contenido(["pérez"])["copias"], [v["id"]])

    def test_encuentra_el_texto_en_el_trabajo_sin_guardar(self):
        ruta = self.pdf("doc.pdf")
        self.al.guardar_trabajo(ruta, [{"tipo": "texto", "texto": "escribí el nombre Perez aquí"}], 0)
        encontrado = self.al.auditar_contenido(["perez"])
        self.assertEqual(len(encontrado["trabajos"]), 1)
        self.assertEqual(self.al.auditar_contenido(["otra cosa"])["trabajos"], [])

    def test_encuentra_el_texto_en_temporales_huerfanos_del_almacen(self):
        os.makedirs(os.path.join(self.carpeta, "trabajo"), exist_ok=True)
        with open(os.path.join(self.carpeta, "trabajo", ".resto.tmp"), "wb") as f:
            f.write("ediciones con Perez".encode("utf-8"))
        self.assertEqual(len(self.al.auditar_contenido(["perez"])["temporales"]), 1)

    def test_sin_textos_o_sin_almacen_no_falla(self):
        self.assertEqual(self.al.auditar_contenido([]), {"copias": [], "trabajos": [], "temporales": []})
        self.assertEqual(self.al.auditar_contenido(["", "  "]), {"copias": [], "trabajos": [], "temporales": []})
        self.assertEqual(r.Almacen(os.path.join(self.dir, "nada")).auditar_contenido(["x"])["copias"], [])

    def test_una_copia_ilegible_no_rompe_la_auditoria(self):
        ruta = self.pdf("doc.pdf", "Perez")
        v = self.al.guardar_version(ruta, "Rotar")
        archivo = self.al.ruta_de_version(v["id"])
        with open(archivo, "wb") as f:
            f.write(b"%PDF-1.7 roto roto roto")
        self.assertIsInstance(self.al.auditar_contenido(["Perez"])["copias"], list)


class CensurarYTaparEnElMotor(Base):
    def censurar(self, ruta, carpeta, terminos="Perez"):
        trabajo = self.trabajo()
        opciones = {"accion": "herramienta", "herramienta": "censurar", "rutas": [ruta], "terminos": terminos, "patrones": [],
                    "metadatos": False, "destino": carpeta, "reemplazar": True}
        m.ejecutar_trabajo(opciones, trabajo)
        self.assertEqual(trabajo.errores, [])
        return trabajo

    def preparar_salida(self, copias=2):
        """Una salida de «censurar» que ya existía y que tiene copias de seguridad hechas antes por otras operaciones."""
        carpeta = os.path.join(self.dir, "salida")
        os.makedirs(carpeta)
        salida = os.path.join(carpeta, "doc_censurado.pdf")
        for i in range(copias):
            doc = pymupdf.open()
            doc.new_page(width=300, height=200).insert_text((30, 60), f"Cliente: Juan Perez Lopez (version {i})", fontsize=12)
            doc.save(salida)
            doc.close()
            self.al.guardar_version(salida, "Rotar")
        doc = pymupdf.open()
        doc.new_page(width=300, height=200).insert_text((30, 60), "Cliente: Juan Perez Lopez (la actual)", fontsize=12)
        doc.save(salida)
        doc.close()
        return carpeta, salida

    def test_censurar_encima_de_un_resultado_con_copias_previas_las_marca_y_avisa(self):
        carpeta, salida = self.preparar_salida(copias=2)
        entrada = self.pdf("doc.pdf", "Cliente: Juan Perez Lopez y su telefono")
        trabajo = self.trabajo()
        avisos = []
        trabajo.log = lambda t, n="info": avisos.append((n, t))
        opciones = {"accion": "herramienta", "herramienta": "censurar", "rutas": [entrada], "terminos": "Perez", "patrones": [],
                    "metadatos": False, "destino": carpeta, "reemplazar": True}
        m.ejecutar_trabajo(opciones, trabajo)
        versiones = self.al.versiones(salida)
        self.assertEqual(len(versiones), 2)                                   # ninguna copia nueva
        self.assertTrue(all(v.get("anterior_a_censura") for v in versiones))
        self.assertNotIn("Perez", self.texto_de(salida))
        censura = [f for f in self.al.fallos() if f["tipo"] == "censura"]
        self.assertEqual(len(censura), 1)
        self.assertEqual(censura[0]["cantidad"], 2)
        self.assertEqual(censura[0]["nombre"], "doc_censurado.pdf")
        texto = [t for n, t in avisos if "copia" in t and "censur" in t.lower()]
        self.assertTrue(texto, avisos)
        self.assertIn("2", texto[0])

    def test_el_aviso_dice_cuantas_copias_todavia_contienen_el_texto_censurado(self):
        carpeta, salida = self.preparar_salida(copias=2)
        self.censurar(self.pdf("doc.pdf", "Cliente: Juan Perez Lopez"), carpeta, "Perez")
        f = [f for f in self.al.fallos() if f["tipo"] == "censura"][0]
        self.assertIn("2 de ellas", f["texto"])
        self.assertIn("Perez", f["texto"].replace("«Perez»", "Perez"))

    def test_en_todo_el_almacen_el_texto_solo_esta_en_las_copias_previas_avisadas(self):
        carpeta, salida = self.preparar_salida(copias=2)
        self.censurar(self.pdf("doc.pdf", "Cliente: Juan Perez Lopez"), carpeta, "Perez")
        hallado = self.al.auditar_contenido(["Perez"])
        previas = {v["id"] for v in self.al.versiones(salida)}
        self.assertEqual(set(hallado["copias"]), previas)
        self.assertEqual((hallado["trabajos"], hallado["temporales"]), ([], []))

    def test_sin_copias_previas_no_hay_aviso_y_no_queda_nada_en_el_almacen(self):
        carpeta = os.path.join(self.dir, "salida")
        os.makedirs(carpeta)
        self.censurar(self.pdf("doc.pdf", "Cliente: Juan Perez Lopez"), carpeta, "Perez")
        self.assertEqual([f for f in self.al.fallos() if f["tipo"] == "censura"], [])
        self.assertEqual(self.al.versiones(), [])
        self.assertEqual(self.al.auditar_contenido(["Perez"]), {"copias": [], "trabajos": [], "temporales": []})
        self.assertEqual([n for n in os.listdir(carpeta) if n.endswith(".tmp")], [])

    def test_tapar_en_el_editor_sobre_el_mismo_archivo_marca_las_copias_previas(self):
        ruta = self.pdf("contrato.pdf", "Cliente: Juan Perez Lopez")
        self.al.guardar_version(ruta, "Rotar")
        tapa = {"tipo": "tapar", "pagina": 0, "rect": (20, 40, 290, 75), "color": (1, 1, 1)}
        m.ejecutar_trabajo({"accion": "editar", "ruta": ruta, "ediciones": [tapa], "destino": ruta}, self.trabajo())
        self.assertNotIn("Perez", self.texto_de(ruta))
        self.assertEqual(len(self.al.versiones(ruta)), 1)                    # sin copia nueva
        self.assertTrue(self.al.versiones(ruta)[0]["anterior_a_censura"])
        self.assertEqual(self.al.versiones(ruta)[0]["censura_motivo"], "Tapar")
        f = [f for f in self.al.fallos() if f["tipo"] == "censura"]
        self.assertEqual((len(f), f[0]["cantidad"]), (1, 1))

    def test_tapar_no_deja_copia_de_lo_que_reemplaza_ni_el_texto_en_otro_sitio(self):
        ruta = self.pdf("contrato.pdf", "Cliente: Juan Perez Lopez")
        tapa = {"tipo": "tapar", "pagina": 0, "rect": (20, 40, 290, 75), "color": (1, 1, 1)}
        m.ejecutar_trabajo({"accion": "editar", "ruta": ruta, "ediciones": [tapa], "destino": ruta}, self.trabajo())
        self.assertEqual(self.al.versiones(), [])
        self.assertEqual(self.al.auditar_contenido(["Perez"]), {"copias": [], "trabajos": [], "temporales": []})

    def test_otras_ediciones_en_el_mismo_archivo_siguen_guardando_copia_y_no_se_marcan(self):
        ruta = self.pdf("contrato.pdf", "Cliente: Juan Perez Lopez")
        e = {"tipo": "texto", "pagina": 0, "rect": (30, 100, 200, 130), "texto": "agregado", "color": (0, 0, 0)}
        m.ejecutar_trabajo({"accion": "editar", "ruta": ruta, "ediciones": [e], "destino": ruta}, self.trabajo())
        self.assertEqual(len(self.al.versiones(ruta)), 1)
        self.assertNotIn("anterior_a_censura", self.al.versiones(ruta)[0])
        self.assertEqual([f for f in self.al.fallos() if f["tipo"] == "censura"], [])

    def test_la_vista_previa_de_censurar_no_marca_ni_avisa(self):
        carpeta = os.path.join(self.dir, "salida")
        os.makedirs(carpeta)
        previa = os.path.join(carpeta, "previa.pdf")
        shutil.copy(self.pdf("p.pdf"), previa)
        self.al.guardar_version(previa, "Rotar")                 # (no pasa en la práctica, pero la vista previa no debe tocar nada)
        m.vista_previa_herramienta({"herramienta": "censurar", "rutas": [self.pdf("doc.pdf")], "terminos": "Perez", "patrones": [],
                                    "metadatos": False, "destino": carpeta, "reemplazar": False}, previa)
        self.assertEqual([f for f in self.al.fallos() if f["tipo"] == "censura"], [])
        self.assertNotIn("anterior_a_censura", self.al.versiones(previa)[0])

    def test_dentro_de_una_vista_previa_el_aviso_de_respaldos_no_hace_nada(self):
        """mutante: «censura: aviso dentro de una copia previa» (la protección existe aunque hoy la vista previa no llame al aviso)"""
        ruta = self.pdf("doc.pdf", "Cliente: Juan Perez Lopez")
        self.al.guardar_version(ruta, "Rotar")
        m._CONTEXTO_COPIA.previa = True
        try:
            m._avisar_respaldos_previos(ruta, "Censurar", ["Perez"])
        finally:
            m._CONTEXTO_COPIA.previa = False
        self.assertEqual([f for f in self.al.fallos() if f["tipo"] == "censura"], [])
        self.assertNotIn("anterior_a_censura", self.al.versiones(ruta)[0])
        m._avisar_respaldos_previos(ruta, "Censurar", ["Perez"])           # fuera de la vista previa sí avisa
        self.assertEqual(len([f for f in self.al.fallos() if f["tipo"] == "censura"]), 1)

    def test_un_error_al_marcar_no_impide_censurar(self):
        carpeta, salida = self.preparar_salida(copias=1)
        original = r.Almacen.marcar_anteriores_a_censura

        def rota(self, *a, **k):
            raise OSError("disco de solo lectura")
        r.Almacen.marcar_anteriores_a_censura = rota
        self.addCleanup(setattr, r.Almacen, "marcar_anteriores_a_censura", original)
        self.censurar(self.pdf("doc.pdf", "Cliente: Juan Perez Lopez"), carpeta, "Perez")
        self.assertNotIn("Perez", self.texto_de(salida))


if __name__ == "__main__":
    unittest.main()
