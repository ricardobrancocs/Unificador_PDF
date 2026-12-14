"""Pruebas de la capa «servicio» (lo que usa la pestaña Lotes). Sin tkinter."""
import os
import threading
import time
import unittest

from _comun import AQUI, ConCarpeta, crear_pdf, paginas_de, sha
import lotes_db as L
import lotes_servicio as V

CFG = dict(trabajadores=2, presupuesto_mb=4000, limite_proceso_mb=1500, margen_libre_mb=0, tiempo_max_s=60)


class BaseServicio(ConCarpeta):
    def setUp(self):
        super().setUp()
        self.datos = self.ruta("datos")
        self.origen = self.ruta("origen")
        self.salida = self.ruta("salida")
        self.eventos = []

    def servicio(self, datos=None, **extra):
        s = V.Servicio(datos or self.datos, al_evento=self.eventos.append, config=CFG,
                       extra_modulo="ops_prueba", extra_ruta=AQUI, secretos_extra={"eco_secreto": {"clave": True}},
                       operaciones_extra=("escribir", "eco_secreto"), **extra)
        self.addCleanup(s.apagar)
        s.iniciar()
        return s

    def pdfs(self, n=5, paginas=2, carpeta=None):
        carpeta = carpeta or self.origen
        rutas = []
        for i in range(n):
            r = os.path.join(carpeta, f"doc_{i:02d}.pdf")
            crear_pdf(r, paginas, f"documento {i}")
            rutas.append(r)
        return rutas

    def esperar(self, s, tid, estados=(L.T_TERMINADO, L.T_PAUSADO, L.T_CANCELADO), timeout=90):
        e = s.motor.esperar(tid, timeout, estados)
        if e is None:
            self.fail(f"el trabajo no llegó a {estados}: {s.resumen_trabajos()}")
        return e


class PruebasServicio(BaseServicio):
    def test_de_punta_a_punta_con_documentos_reales(self):
        rutas = self.pdfs(5)
        originales = {r: sha(r) for r in rutas}
        s = self.servicio()
        r = s.crear_trabajo("Comprimir facturas", "comprimir", {"nivel": "baja"}, self.salida, [self.origen])
        self.assertEqual(r["importados"], 5)
        self.assertEqual(self.esperar(s, r["trabajo_id"]), L.T_TERMINADO)
        fila = s.resumen_trabajos()[0]
        self.assertEqual((fila["estado"], fila["contadores"]["ok"], fila["fraccion"]), (L.T_TERMINADO, 5, 1.0))
        salidas = sorted(f for f in os.listdir(self.salida) if not f.startswith("~"))
        self.assertEqual(len(salidas), 5)
        for f in salidas:
            self.assertEqual(paginas_de(os.path.join(self.salida, f)), 2)
        self.assertEqual({r: sha(r) for r in rutas}, originales)

    def test_la_base_vive_en_la_carpeta_de_datos_indicada(self):
        self.servicio()
        self.assertTrue(os.path.isfile(os.path.join(self.datos, "lotes.db")))

    # ---------------------------------------------------------------- validaciones
    def test_la_carpeta_de_resultados_no_puede_estar_dentro_del_origen(self):
        self.pdfs(2)
        s = self.servicio()
        for destino in (self.origen, os.path.join(self.origen, "resultados")):
            with self.assertRaises(V.ErrorServicio) as cm:
                s.crear_trabajo("x", "comprimir", {"nivel": "baja"}, destino, [self.origen])
            self.assertIn("fuera", str(cm.exception).lower())
        self.assertEqual(s.resumen_trabajos(), [])                      # no quedó nada a medias
        self.assertFalse(os.path.exists(os.path.join(self.origen, "resultados")))

    def test_sin_archivos_que_cumplan_los_filtros_no_queda_un_trabajo_vacio(self):
        self.pdfs(3)
        s = self.servicio()
        with self.assertRaises(V.ErrorServicio) as cm:
            s.crear_trabajo("x", "comprimir", {"nivel": "baja"}, self.salida, [self.origen],
                            filtros={"extensiones": [".docx"]})
        self.assertIn("ningún archivo", str(cm.exception).lower())
        self.assertEqual(s.resumen_trabajos(), [])

    def test_una_importacion_cancelada_no_deja_trabajo(self):
        self.pdfs(3)
        s = self.servicio()
        cancelar = threading.Event()
        cancelar.set()
        with self.assertRaises(V.ImportacionCancelada):
            s.crear_trabajo("x", "comprimir", {"nivel": "baja"}, self.salida, [self.origen], cancelar=cancelar)
        self.assertEqual(s.resumen_trabajos(), [])

    def test_opciones_invalidas_se_rechazan_con_mensaje_claro(self):
        self.pdfs(1)
        s = self.servicio()
        casos = [
            ("comprimir", {"nivel": "raro"}, "nivel"),
            ("dividir", {"modo": "cada_n", "valor": "abc"}, "número"),
            ("dividir", {"modo": "inventado", "valor": "1"}, "modo"),
            ("unir", {"prefijo": "Bloque", "max_archivos": 0}, "archivos"),
            ("unir", {"prefijo": "", "max_archivos": 10}, "nombre"),
            ("organizar", {"plantilla_carpeta": "{inventada}"}, "marca"),
            ("inexistente", {}, "operación"),
        ]
        for operacion, opciones, palabra in casos:
            with self.assertRaises(V.ErrorServicio, msg=f"{operacion} {opciones}") as cm:
                s.crear_trabajo("x", operacion, opciones, self.salida, [self.origen])
            self.assertIn(palabra, str(cm.exception).lower(), f"{operacion}: {cm.exception}")
        self.assertEqual(s.resumen_trabajos(), [])

    # ---------------------------------------------------------------- contraseñas
    def test_proteger_exige_clave_y_esta_nunca_queda_en_el_disco(self):
        self.pdfs(2)
        s = self.servicio()
        with self.assertRaises(V.ErrorServicio) as cm:
            s.crear_trabajo("x", "proteger", {}, self.salida, [self.origen])
        self.assertIn("contraseña", str(cm.exception).lower())
        r = s.crear_trabajo("Proteger", "proteger", {}, self.salida, [self.origen],
                            secretos={"clave": "CLAVE-SECRETA-123"})
        self.assertEqual(self.esperar(s, r["trabajo_id"]), L.T_TERMINADO)
        import pymupdf
        for f in os.listdir(self.salida):
            if f.startswith("~"):
                continue
            d = pymupdf.open(os.path.join(self.salida, f))
            self.assertTrue(d.needs_pass)
            self.assertTrue(d.authenticate("CLAVE-SECRETA-123"))
            d.close()
        s.apagar()
        for raiz, _, archivos in os.walk(self.datos):
            for a in archivos:
                with open(os.path.join(raiz, a), "rb") as fh:
                    self.assertNotIn(b"CLAVE-SECRETA-123", fh.read(), f"la clave quedó en {a}")

    # ---------------------------------------------------------------- consulta
    def test_errores_dice_que_archivo_fallo_y_por_que(self):
        self.pdfs(3)
        malo = os.path.join(self.origen, "doc_01.pdf")
        with open(malo, "wb") as f:
            f.write(b"no soy un pdf")
        s = self.servicio()
        r = s.crear_trabajo("x", "comprimir", {"nivel": "baja"}, self.salida, [self.origen])
        self.esperar(s, r["trabajo_id"])
        errs = s.errores(r["trabajo_id"])
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["archivos"], ["doc_01.pdf"])
        self.assertEqual(errs[0]["rutas"], [malo])
        self.assertEqual(errs[0]["codigo"], "invalido")
        self.assertTrue(errs[0]["mensaje"])

    def test_borrar_historial_no_toca_los_resultados(self):
        self.pdfs(2)
        s = self.servicio()
        r = s.crear_trabajo("x", "comprimir", {"nivel": "baja"}, self.salida, [self.origen])
        self.esperar(s, r["trabajo_id"])
        antes = sorted(os.listdir(self.salida))
        self.assertEqual(s.borrar_historial(), 1)
        self.assertEqual(s.resumen_trabajos(), [])
        self.assertEqual(sorted(os.listdir(self.salida)), antes)

    def test_quitar_un_trabajo_en_marcha_se_rechaza_con_mensaje(self):
        self.pdfs(3)
        s = self.servicio()
        r = s.crear_trabajo("x", "escribir", {"espera": 30}, self.salida, [self.origen])
        fin = time.time() + 30
        while s.resumen_trabajos()[0]["contadores"]["en_curso"] < 1 and time.time() < fin:
            time.sleep(0.02)
        with self.assertRaises(V.ErrorServicio):
            s.quitar_trabajo(r["trabajo_id"])
        s.cancelar(r["trabajo_id"])
        self.esperar(s, r["trabajo_id"])
        s.quitar_trabajo(r["trabajo_id"])
        self.assertEqual(s.resumen_trabajos(), [])

    # ---------------------------------------------------------------- reabrir
    def test_al_reabrir_el_trabajo_queda_en_pausa_y_se_puede_continuar(self):
        self.pdfs(6)
        s = self.servicio()
        r = s.crear_trabajo("x", "escribir", {"espera": 20}, self.salida, [self.origen])
        tid = r["trabajo_id"]
        fin = time.time() + 30
        while s.resumen_trabajos()[0]["contadores"]["en_curso"] < 1 and time.time() < fin:
            time.sleep(0.02)
        s.apagar()
        s2 = self.servicio()                                              # «se vuelve a abrir el programa»
        self.assertEqual(s2.info_recuperacion["trabajos_pausados"], [])  # apagar() ya lo dejó en pausa ordenadamente
        fila = s2.resumen_trabajos()[0]
        self.assertEqual(fila["estado"], L.T_PAUSADO)
        s2.base._con.execute("UPDATE trabajos SET opciones=? WHERE id=?", ('{"espera": 0}', tid))
        self.assertTrue(s2.reanudar(tid))
        self.assertEqual(self.esperar(s2, tid, (L.T_TERMINADO,)), L.T_TERMINADO)
        self.assertEqual(s2.resumen_trabajos()[0]["contadores"]["ok"], 6)

    def test_configurar_procesos_y_memoria(self):
        s = self.servicio()
        s.configurar(trabajadores=1, presupuesto_mb=2000)
        self.assertEqual(s.motor.cfg["trabajadores"], 1)
        self.assertEqual(s.motor.cfg["presupuesto_mb"], 2000)
        self.assertEqual(s.motor.cfg["limite_proceso_mb"], 2000,
                         "con 1 proceso, el tope por proceso se recalcula a partir de la memoria elegida")
        s.configurar(trabajadores=2, presupuesto_mb=2400)
        self.assertEqual(s.motor.cfg["limite_proceso_mb"], 1200)          # reparto entre los procesos
        s.configurar(trabajadores=4, presupuesto_mb=600)
        self.assertEqual(s.motor.cfg["limite_proceso_mb"], 512)           # mínimo razonable por proceso
        s.configurar(trabajadores=4, presupuesto_mb=400)
        self.assertEqual(s.motor.cfg["limite_proceso_mb"], 400)           # nunca más que el presupuesto
        s.configurar(trabajadores=2, limite_proceso_mb=900)
        self.assertEqual(s.motor.cfg["limite_proceso_mb"], 900, "un tope indicado a mano no se pisa")
        with self.assertRaises(V.ErrorServicio):
            s.configurar(trabajadores=0)


class PruebasAyudas(unittest.TestCase):
    def test_tipos_de_archivo_para_los_filtros(self):
        self.assertEqual(V.extensiones_para(["pdf"]), [".pdf"])
        self.assertIn(".docx", V.extensiones_para(["word"]))
        self.assertIn(".xlsx", V.extensiones_para(["excel"]))
        self.assertIn(".png", V.extensiones_para(["imagenes"]))
        self.assertIsNone(V.extensiones_para(["todos"]))                  # sin filtro por extensión
        self.assertEqual(V.extensiones_para(["pdf", "pdf"]), [".pdf"])

    def test_cada_operacion_tiene_titulo_y_tipos_por_defecto(self):
        claves = [o["clave"] for o in V.OPERACIONES_UI]
        self.assertEqual(claves, ["comprimir", "proteger", "desbloquear", "ocr", "dividir", "reparar", "convertir",
                                  "unir", "organizar"])
        for o in V.OPERACIONES_UI:
            self.assertTrue(o["titulo"] and o["descripcion"] and o["tipos"])

    def test_el_catalogo_no_carga_sqlite_ni_la_base_de_trabajos(self):
        """La pestaña necesita el catálogo (operaciones, validaciones) al construirse; SQLite solo debe cargarse
        cuando el usuario realmente usa los lotes."""
        import subprocess
        import sys
        from _comun import CODIGO
        codigo = ("import sys; sys.path.insert(0, %r); import lotes_catalogo as K; "
                  "assert K.OPERACIONES_UI and K.validar_opciones; "
                  "malos = [m for m in ('sqlite3', 'lotes_db', 'lotes_cola', 'lotes_servicio') if m in sys.modules]; "
                  "assert not malos, malos" % CODIGO)
        r = subprocess.run([sys.executable, "-I", "-c", codigo], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])

    def test_la_carpeta_de_datos_es_local_no_de_itinerancia(self):
        env = {"LOCALAPPDATA": r"C:\Users\Ana\AppData\Local", "APPDATA": r"C:\Users\Ana\AppData\Roaming"}
        ruta = V.carpeta_datos_defecto(env, nt=True)
        self.assertIn("Local", ruta)
        self.assertNotIn("Roaming", ruta)
        self.assertTrue(ruta.endswith(os.path.join("UnificadorPDF", "lotes")) or "UnificadorPDF" in ruta)


if __name__ == "__main__":
    unittest.main()
