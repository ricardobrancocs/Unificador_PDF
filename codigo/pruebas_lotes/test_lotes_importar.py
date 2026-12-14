"""Pruebas de la importación masiva: recorrido de carpetas, filtros y escritura por lotes en la base."""
import inspect
import os
import subprocess
import threading
import time
import unittest
from unittest import mock

from _comun import ConCarpeta
import lotes_db as L
import lotes_importar as I


class Base(ConCarpeta):
    def crear(self, rel, tam=100, mtime=None):
        ruta = self.ruta("origen", *rel.split("/"))
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        with open(ruta, "wb") as f:
            f.write(b"x" * tam)
        if mtime is not None:
            os.utime(ruta, (mtime, mtime))
        return ruta

    def nombres(self, rutas):
        return sorted(os.path.relpath(r, self.ruta("origen")).replace(os.sep, "/") for r in rutas)

    def listar(self, filtros=None, origenes=None):
        f = I.normalizar_filtros(filtros or {})
        return [e[1] for e in I.recorrer(origenes or [self.ruta("origen")], f) if e[0] == "archivo"]

    def contar_motivos(self, filtros=None):
        f = I.normalizar_filtros(filtros or {})
        m = {}
        for e in I.recorrer([self.ruta("origen")], f):
            if e[0] == "descartado":
                m[e[1]] = m.get(e[1], 0) + 1
        return m


class PruebasRecorrido(Base):
    def test_es_perezoso_y_recorre_subcarpetas_en_orden_estable(self):
        for rel in ("b.pdf", "a.pdf", "sub/c.pdf", "sub/hondo/d.pdf"):
            self.crear(rel)
        gen = I.recorrer([self.ruta("origen")], I.normalizar_filtros({}))
        self.assertTrue(inspect.isgenerator(gen))
        self.assertEqual(self.nombres(self.listar()), sorted(["a.pdf", "b.pdf", "sub/c.pdf", "sub/hondo/d.pdf"]))
        self.assertEqual(self.listar(), self.listar())                      # orden determinista

    def test_sin_subcarpetas_y_profundidad(self):
        for rel in ("a.pdf", "s1/b.pdf", "s1/s2/c.pdf", "s1/s2/s3/d.pdf"):
            self.crear(rel)
        self.assertEqual(self.nombres(self.listar({"subcarpetas": False})), ["a.pdf"])
        self.assertEqual(self.nombres(self.listar({"profundidad_max": 1})), ["a.pdf", "s1/b.pdf"])

    def test_filtro_de_extensiones_sin_distinguir_mayusculas(self):
        for rel in ("a.PDF", "b.docx", "c.xlsx", "d.txt", "e.Jpg"):
            self.crear(rel)
        self.assertEqual(self.nombres(self.listar({"extensiones": [".pdf", "docx", ".JPG"]})),
                         ["a.PDF", "b.docx", "e.Jpg"])
        self.assertEqual(self.contar_motivos({"extensiones": [".pdf"]}), {"extension": 4})

    def test_filtro_de_tamano(self):
        self.crear("chico.pdf", 10)
        self.crear("medio.pdf", 1000)
        self.crear("grande.pdf", 100000)
        self.assertEqual(self.nombres(self.listar({"tam_min": 100, "tam_max": 5000})), ["medio.pdf"])
        m = self.contar_motivos({"tam_min": 100, "tam_max": 5000})
        self.assertEqual(m, {"tamano_min": 1, "tamano_max": 1})

    def test_filtro_de_fecha_de_modificacion(self):
        dia = 86400
        base = 1_750_000_000
        self.crear("viejo.pdf", mtime=base - 30 * dia)
        self.crear("medio.pdf", mtime=base)
        self.crear("nuevo.pdf", mtime=base + 30 * dia)
        r = self.listar({"modif_desde": base - dia, "modif_hasta": base + dia})
        self.assertEqual(self.nombres(r), ["medio.pdf"])
        self.assertEqual(self.contar_motivos({"modif_desde": base - dia, "modif_hasta": base + dia}), {"fecha": 2})

    def test_filtro_de_nombre_incluir_y_excluir(self):
        for rel in ("factura_001.pdf", "factura_002.pdf", "borrador_factura.pdf", "contrato.pdf"):
            self.crear(rel)
        self.assertEqual(self.nombres(self.listar({"incluir": ["factura*"]})), ["factura_001.pdf", "factura_002.pdf"])
        self.assertEqual(self.nombres(self.listar({"excluir": ["*borrador*", "contrato*"]})),
                         ["factura_001.pdf", "factura_002.pdf"])
        self.assertEqual(self.nombres(self.listar({"incluir": ["FACTURA*"]})), ["factura_001.pdf", "factura_002.pdf"])

    def test_no_sigue_enlaces_simbolicos(self):
        real = self.crear("real/doc.pdf")
        self.crear("otra/x.pdf")
        try:
            os.symlink(self.ruta("origen", "real"), self.ruta("origen", "enlace_carpeta"))
            os.symlink(real, self.ruta("origen", "enlace_archivo.pdf"))
        except (OSError, NotImplementedError) as e:
            self.skipTest(f"este sistema no deja crear enlaces simbólicos (en Windows hace falta el modo desarrollador "
                          f"o ser administrador): {e}")
        if not {"enlace_carpeta", "enlace_archivo.pdf"} <= {e.name for e in os.scandir(self.ruta("origen"))}:
            self.skipTest("el sistema no lista los enlaces recién creados (ocurre con Wine): aquí no se puede comprobar")
        self.assertEqual(self.nombres(self.listar()), ["otra/x.pdf", "real/doc.pdf"])
        self.assertEqual(self.contar_motivos(), {"enlace": 2})

    @unittest.skipUnless(os.name == "nt", "las uniones (junctions) solo existen en Windows")
    def test_no_sigue_uniones_de_windows(self):
        """Una unión (`mklink /J`, no pide permisos) apunta a otra carpeta: seguirla duplicaría o saldría de la carpeta
        elegida. NUNCA se ha ejecutado hasta el final: Wine no sabe crear uniones; pendiente de comprobar en Windows real."""
        self.crear("real/doc.pdf")
        r = subprocess.run(["cmd", "/c", "mklink", "/J", self.ruta("origen", "union"), self.ruta("origen", "real")],
                           capture_output=True, text=True)
        if r.returncode != 0 or "union" not in {e.name for e in os.scandir(self.ruta("origen"))}:
            self.skipTest(f"no se pudo crear la unión en este sistema: {(r.stdout + r.stderr).strip()[:120]}")
        self.assertEqual(self.nombres(self.listar()), ["real/doc.pdf"])
        self.assertEqual(self.contar_motivos(), {"enlace": 1})

    def test_ignora_temporales_y_ocultos_salvo_que_se_pidan(self):
        for rel in ("~$informe.docx", "Thumbs.db", "desktop.ini", ".oculto.pdf", "normal.pdf"):
            self.crear(rel)
        self.assertEqual(self.nombres(self.listar({"extensiones": None})), ["normal.pdf"])
        m = self.contar_motivos({"extensiones": None})
        self.assertEqual(m, {"temporal": 3, "oculto": 1})
        self.assertIn(".oculto.pdf", self.nombres(self.listar({"incluir_ocultos": True})))
        self.assertNotIn("~$informe.docx", self.nombres(self.listar({"incluir_ocultos": True})))

    def test_omite_archivos_solo_en_la_nube_por_defecto(self):
        self.crear("local.pdf")
        self.crear("nube.pdf")

        def attrs(entrada, st):
            return 0x400000 if entrada.name == "nube.pdf" else 0       # RECALL_ON_DATA_ACCESS
        with mock.patch.object(I, "atributos", attrs):
            self.assertEqual(self.nombres(self.listar()), ["local.pdf"])
            self.assertEqual(self.contar_motivos(), {"nube": 1})
            self.assertEqual(self.nombres(self.listar({"omitir_nube": False})), ["local.pdf", "nube.pdf"])

    def test_una_carpeta_sin_acceso_no_detiene_el_recorrido(self):
        self.crear("ok/a.pdf")
        self.crear("vedada/b.pdf")
        real = os.scandir

        def scandir(ruta):
            if os.path.basename(str(ruta)) == "vedada":
                raise PermissionError(13, "Acceso denegado", str(ruta))
            return real(ruta)
        with mock.patch.object(I.os, "scandir", scandir):
            eventos = list(I.recorrer([self.ruta("origen")], I.normalizar_filtros({})))
        self.assertEqual(self.nombres([e[1] for e in eventos if e[0] == "archivo"]), ["ok/a.pdf"])
        self.assertEqual([os.path.basename(e[1]) for e in eventos if e[0] == "sin_acceso"], ["vedada"])

    def test_un_archivo_elegido_a_mano_tambien_pasa_por_los_filtros(self):
        a = self.crear("a.pdf")
        b = self.crear("b.txt")
        self.assertEqual(self.listar({"extensiones": [".pdf"]}, origenes=[a, b]), [a])

    def test_origenes_anidados_no_cuentan_dos_veces(self):
        self.crear("s/a.pdf")
        self.crear("b.pdf")
        r = self.listar(origenes=[self.ruta("origen"), self.ruta("origen", "s"), self.ruta("origen")])
        self.assertEqual(self.nombres(r), ["b.pdf", "s/a.pdf"])

    def test_el_origen_inexistente_se_informa(self):
        eventos = list(I.recorrer([self.ruta("no_existe")], I.normalizar_filtros({})))
        self.assertEqual([e[0] for e in eventos], ["sin_acceso"])


class PruebasImportar(Base):
    def setUp(self):
        super().setUp()
        self.base = L.BaseLotes(self.ruta("lotes.db"))
        self.addCleanup(self.base.cerrar)
        self.t = self.base.crear_trabajo("X", "comprimir", {}, self.ruta("salida"))

    def test_importa_por_lotes_y_marca_el_trabajo_como_importado(self):
        for i in range(25):
            self.crear(f"d{i % 3}/doc_{i:03d}.pdf", 10 + i)
        self.crear("otro.txt")
        r = I.importar(self.base, self.t, [self.ruta("origen")], I.normalizar_filtros({"extensiones": [".pdf"]}), lote=10)
        self.assertEqual((r["nuevos"], r["repetidos"], r["aceptados"]), (25, 0, 25))
        self.assertEqual(r["descartados"], {"extension": 1})
        self.assertEqual(r["bytes"], sum(10 + i for i in range(25)))
        self.assertFalse(r["cancelado"])
        self.assertEqual(self.base.total_archivos(self.t), 25)
        self.assertEqual(self.base.trabajo(self.t)["importado"], 1)

    def test_importar_otra_vez_no_duplica(self):
        for i in range(5):
            self.crear(f"doc_{i}.pdf")
        f = I.normalizar_filtros({})
        I.importar(self.base, self.t, [self.ruta("origen")], f)
        r = I.importar(self.base, self.t, [self.ruta("origen")], f)
        self.assertEqual((r["nuevos"], r["repetidos"]), (0, 5))
        self.assertEqual(self.base.total_archivos(self.t), 5)

    def test_cancelar_deja_lo_ya_importado_y_no_marca_importado(self):
        for i in range(200):
            self.crear(f"doc_{i:03d}.pdf")
        parar = threading.Event()
        vistos = []

        def emitir(resumen):
            vistos.append(resumen["aceptados"])
            if resumen["aceptados"] >= 50:
                parar.set()
        r = I.importar(self.base, self.t, [self.ruta("origen")], I.normalizar_filtros({}), parar, emitir,
                       lote=10, cada=0.0)
        self.assertTrue(r["cancelado"])
        n = self.base.total_archivos(self.t)
        self.assertTrue(50 <= n < 200, n)
        self.assertEqual(n, r["nuevos"])
        self.assertEqual(self.base.trabajo(self.t)["importado"], 0)

    def test_analizar_no_toca_la_base_y_resume_por_extension(self):
        self.crear("a.pdf", 100)
        self.crear("b.pdf", 300)
        self.crear("c.docx", 50)
        r = I.analizar([self.ruta("origen")], I.normalizar_filtros({}))
        self.assertEqual(r["aceptados"], 3)
        self.assertEqual(r["por_extension"][".pdf"], (2, 400))
        self.assertEqual(r["por_extension"][".docx"], (1, 50))
        self.assertEqual(self.base.total_archivos(self.t), 0)

    def test_guarda_tamano_y_fecha_de_cada_archivo(self):
        ruta = self.crear("a.pdf", 77, mtime=1_700_000_000)
        I.importar(self.base, self.t, [self.ruta("origen")], I.normalizar_filtros({}))
        self.base.crear_tareas(self.t)
        x = self.base.reservar_tareas(self.t, 1)[0]["archivos"][0]
        self.assertEqual((x["ruta"], x["tam"]), (ruta, 77))
        self.assertEqual(x["mtime_ns"] // 1_000_000_000, 1_700_000_000)

    def test_el_progreso_se_emite_con_frecuencia_limitada(self):
        for i in range(300):
            self.crear(f"doc_{i:03d}.pdf", 1)
        emitidos = []
        I.analizar([self.ruta("origen")], I.normalizar_filtros({}), emitir=emitidos.append, cada=3600)
        self.assertEqual(len(emitidos), 1)                         # solo el resumen final


if __name__ == "__main__":
    unittest.main()
