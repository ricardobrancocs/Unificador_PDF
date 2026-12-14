"""Pruebas de la base de estado de trabajos (SQLite local). Primero las pruebas, después el código."""
import os
import threading
import unittest

from _comun import ConCarpeta
import lotes_db as L


def filas(n, base="C:/datos"):
    return [(f"{base}/doc_{i:05d}.pdf", 1000 + i, 1_700_000_000_000_000_000 + i) for i in range(n)]


class PruebasBase(ConCarpeta):
    def abrir(self, nombre="lotes.db"):
        b = L.BaseLotes(self.ruta(nombre))
        self.addCleanup(b.cerrar)
        return b

    def trabajo(self, b, n=5, operacion="comprimir"):
        t = b.crear_trabajo("Prueba", operacion, {"nivel": 2}, self.ruta("salida"))
        b.agregar_archivos(t, filas(n))
        b.crear_tareas(t)
        return t

    # ---------------------------------------------------------------- esquema
    def test_crea_el_esquema_en_modo_wal(self):
        b = self.abrir()
        self.assertEqual(b.version_esquema(), L.VERSION_ESQUEMA)
        self.assertEqual(b.modo_diario().lower(), "wal")

    def test_los_datos_persisten_al_reabrir(self):
        b = self.abrir()
        t = self.trabajo(b, 3)
        b.cerrar()
        b2 = L.BaseLotes(self.ruta("lotes.db"))
        self.addCleanup(b2.cerrar)
        d = b2.trabajo(t)
        self.assertEqual((d["nombre"], d["operacion"], d["opciones"]), ("Prueba", "comprimir", {"nivel": 2}))
        self.assertEqual(b2.contadores(t)["pendiente"], 3)

    # ---------------------------------------------------------------- trabajos y archivos
    def test_un_trabajo_nuevo_empieza_preparando(self):
        b = self.abrir()
        t = b.crear_trabajo("X", "ocr", {}, self.ruta("s"))
        self.assertEqual(b.trabajo(t)["estado"], L.T_PREPARANDO)

    def test_agregar_archivos_cuenta_nuevos_y_repetidos(self):
        b = self.abrir()
        t = b.crear_trabajo("X", "comprimir", {}, self.ruta("s"))
        self.assertEqual(b.agregar_archivos(t, filas(10)), (10, 0))
        self.assertEqual(b.agregar_archivos(t, filas(15)), (5, 10))   # los 10 primeros ya estaban
        self.assertEqual(b.total_archivos(t), 15)

    def test_el_mismo_archivo_puede_estar_en_dos_trabajos(self):
        b = self.abrir()
        t1 = b.crear_trabajo("A", "comprimir", {}, self.ruta("s"))
        t2 = b.crear_trabajo("B", "ocr", {}, self.ruta("s"))
        self.assertEqual(b.agregar_archivos(t1, filas(3)), (3, 0))
        self.assertEqual(b.agregar_archivos(t2, filas(3)), (3, 0))

    # ---------------------------------------------------------------- tareas
    def test_crear_tareas_es_idempotente(self):
        b = self.abrir()
        t = self.trabajo(b, 4)
        b.crear_tareas(t)
        self.assertEqual(b.contadores(t)["pendiente"], 4)

    def test_reservar_pasa_a_en_curso_sin_repetir_tareas(self):
        b = self.abrir()
        t = self.trabajo(b, 5)
        a = b.reservar_tareas(t, 3)
        c = b.reservar_tareas(t, 3)
        self.assertEqual([x["id"] for x in a] + [x["id"] for x in c],
                         sorted(x["id"] for x in a + c))            # orden estable, sin repetidos
        self.assertEqual((len(a), len(c)), (3, 2))
        self.assertEqual(b.contadores(t)["en_curso"], 5)
        self.assertTrue(all(x["intentos"] == 1 for x in a + c))
        self.assertEqual(a[0]["archivos"][0]["ruta"], "C:/datos/doc_00000.pdf")

    def test_terminar_tarea_actualiza_contadores(self):
        b = self.abrir()
        t = self.trabajo(b, 4)
        x = b.reservar_tareas(t, 4)
        b.terminar_tarea(x[0]["id"], L.K_OK, salidas=[{"ruta": "s/a.pdf", "bytes": 10}], ms=120)
        b.terminar_tarea(x[1]["id"], L.K_ERROR, error="no se pudo abrir", codigo="dañado")
        b.terminar_tarea(x[2]["id"], L.K_OMITIDO, error="solo en la nube", codigo="nube")
        c = b.contadores(t)
        self.assertEqual((c["ok"], c["error"], c["omitido"], c["en_curso"]), (1, 1, 1, 1))
        d = b.tarea(x[0]["id"])
        self.assertEqual(d["salidas"], [{"ruta": "s/a.pdf", "bytes": 10}])
        self.assertEqual(b.tarea(x[1]["id"])["codigo"], "dañado")

    def test_reintentar_errores_vuelve_a_pendiente_y_conserva_los_intentos(self):
        b = self.abrir()
        t = self.trabajo(b, 3)
        x = b.reservar_tareas(t, 3)
        b.terminar_tarea(x[0]["id"], L.K_OK)
        b.terminar_tarea(x[1]["id"], L.K_ERROR, error="x")
        b.terminar_tarea(x[2]["id"], L.K_CANCELADO)
        self.assertEqual(b.reintentar(t), 2)                       # el error y el cancelado
        c = b.contadores(t)
        self.assertEqual((c["ok"], c["pendiente"], c["error"], c["cancelado"]), (1, 2, 0, 0))
        y = b.reservar_tareas(t, 5)
        self.assertEqual(sorted(z["intentos"] for z in y), [2, 2])

    def test_cancelar_pendientes_los_marca_cancelado(self):
        b = self.abrir()
        t = self.trabajo(b, 4)
        b.reservar_tareas(t, 1)
        self.assertEqual(b.cancelar_pendientes(t), 3)
        c = b.contadores(t)
        self.assertEqual((c["pendiente"], c["cancelado"], c["en_curso"]), (0, 3, 1))


    # ---------------------------------------------------------------- orden y grupos
    def test_el_orden_de_las_tareas_es_secuencial_por_trabajo_y_continua_al_agregar(self):
        b = self.abrir()
        t1 = self.trabajo(b, 3)
        t2 = self.trabajo(b, 2)
        self.assertEqual([x["orden"] for x in b.lista_tareas(t1)], [1, 2, 3])
        self.assertEqual([x["orden"] for x in b.lista_tareas(t2)], [1, 2])
        b.agregar_archivos(t1, filas(2, base="C:/mas"))
        b.crear_tareas(t1)
        self.assertEqual([x["orden"] for x in b.lista_tareas(t1)], [1, 2, 3, 4, 5])

    def test_tareas_agrupadas_por_cantidad_de_archivos(self):
        b = self.abrir()
        t = b.crear_trabajo("U", "unir", {}, self.ruta("s"))
        b.agregar_archivos(t, filas(7))
        self.assertEqual(b.crear_tareas_agrupadas(t, max_archivos=3), 3)
        ts = b.lista_tareas(t)
        self.assertEqual([x["orden"] for x in ts], [1, 2, 3])
        self.assertEqual([len(x["archivos"]) for x in ts], [3, 3, 1])
        self.assertEqual([a["ruta"] for a in ts[1]["archivos"]],
                         ["C:/datos/doc_00003.pdf", "C:/datos/doc_00004.pdf", "C:/datos/doc_00005.pdf"])
        self.assertEqual(b.crear_tareas_agrupadas(t, max_archivos=3), 0)      # idempotente

    def test_tareas_agrupadas_por_peso_y_un_archivo_enorme_va_solo(self):
        b = self.abrir()
        t = b.crear_trabajo("U", "unir", {}, self.ruta("s"))
        b.agregar_archivos(t, [("C:/a1.pdf", 400, 1), ("C:/a2.pdf", 400, 2), ("C:/a3.pdf", 400, 3),
                               ("C:/enorme.pdf", 9000, 4), ("C:/a5.pdf", 100, 5)])
        b.crear_tareas_agrupadas(t, max_archivos=10, max_bytes=1000)
        self.assertEqual([[a["ruta"] for a in x["archivos"]] for x in b.lista_tareas(t)],
                         [["C:/a1.pdf", "C:/a2.pdf"], ["C:/a3.pdf"], ["C:/enorme.pdf"], ["C:/a5.pdf"]])


    # ---------------------------------------------------------------- vista para el supervisor
    def test_pendientes_resumen_da_peso_y_extensiones_sin_reservar(self):
        b = self.abrir()
        t = b.crear_trabajo("U", "unir", {}, self.ruta("s"))
        b.agregar_archivos(t, [("C:/a.pdf", 100, 1), ("C:/b.DOCX", 250, 2), ("C:/c.pdf", 50, 3)])
        b.crear_tareas_agrupadas(t, max_archivos=2)
        r = b.pendientes_resumen(t, 5)
        self.assertEqual([(x["bytes"], x["extensiones"], x["archivos"]) for x in r],
                         [(350, {".pdf", ".docx"}, 2), (50, {".pdf"}, 1)])
        self.assertEqual(b.contadores(t)["pendiente"], 2)                    # solo mira, no reserva

    def test_reservar_ids_solo_toma_las_que_siguen_pendientes(self):
        b = self.abrir()
        t = self.trabajo(b, 4)
        ids = [x["id"] for x in b.lista_tareas(t)]
        primera = b.reservar_ids(t, [ids[2], ids[0]])
        self.assertEqual([x["id"] for x in primera], [ids[0], ids[2]])
        segunda = b.reservar_ids(t, [ids[0], ids[1]])                         # la 0 ya estaba reservada
        self.assertEqual([x["id"] for x in segunda], [ids[1]])
        self.assertEqual(b.contadores(t)["en_curso"], 3)

    def test_devolver_a_pendiente_puede_contar_o_no_el_intento(self):
        b = self.abrir()
        t = self.trabajo(b, 2)
        a, c = b.reservar_tareas(t, 2)
        b.devolver_a_pendiente(a["id"])                                       # pausa: no cuenta
        b.devolver_a_pendiente(c["id"], contar_intento=True)                  # fallo del proceso: sí cuenta
        self.assertEqual((b.tarea(a["id"])["intentos"], b.tarea(c["id"])["intentos"]), (0, 1))
        self.assertEqual(b.contadores(t)["pendiente"], 2)

    # ---------------------------------------------------------------- recuperación
    def test_recuperar_devuelve_en_curso_a_pendiente_y_pausa_el_trabajo(self):
        b = self.abrir()
        t = self.trabajo(b, 4)
        b.cambiar_estado(t, L.T_EN_CURSO)
        x = b.reservar_tareas(t, 2)
        b.terminar_tarea(x[0]["id"], L.K_OK)
        b.cerrar()                                                  # «cierre brusco» con una tarea en curso
        b2 = L.BaseLotes(self.ruta("lotes.db"))
        self.addCleanup(b2.cerrar)
        info = b2.recuperar()
        self.assertEqual(info["tareas_devueltas"], 1)
        self.assertEqual(info["trabajos_pausados"], [t])
        c = b2.contadores(t)
        self.assertEqual((c["ok"], c["en_curso"], c["pendiente"]), (1, 0, 3))
        self.assertEqual(b2.trabajo(t)["estado"], L.T_PAUSADO)

    def test_recuperar_no_toca_trabajos_terminados(self):
        b = self.abrir()
        t = self.trabajo(b, 1)
        x = b.reservar_tareas(t, 1)
        b.terminar_tarea(x[0]["id"], L.K_OK)
        b.cambiar_estado(t, L.T_TERMINADO)
        info = b.recuperar()
        self.assertEqual(info["trabajos_pausados"], [])
        self.assertEqual(b.trabajo(t)["estado"], L.T_TERMINADO)

    def test_recuperar_lista_las_carpetas_de_preparacion_a_limpiar(self):
        b = self.abrir()
        t = self.trabajo(b, 2)
        b.cambiar_estado(t, L.T_EN_CURSO)
        x = b.reservar_tareas(t, 1)
        b.anotar_preparacion(x[0]["id"], self.ruta("salida", "~prep", "1"))
        info = b.recuperar()
        self.assertEqual(info["preparaciones"], [self.ruta("salida", "~prep", "1")])

    # ---------------------------------------------------------------- robustez
    def test_base_corrupta_se_aparta_y_se_crea_una_nueva(self):
        ruta = self.ruta("lotes.db")
        with open(ruta, "wb") as f:
            f.write(b"esto no es una base de datos sqlite" * 50)
        b = L.BaseLotes(ruta)
        self.addCleanup(b.cerrar)
        self.assertIsNotNone(b.apartada)                           # ruta de la copia apartada
        self.assertTrue(os.path.isfile(b.apartada))
        self.assertEqual(b.trabajos(), [])

    def test_rechaza_una_base_en_carpeta_de_red(self):
        with self.assertRaises(L.ErrorBase):
            L.BaseLotes("\\\\servidor\\recurso\\lotes.db")

    def test_leer_mientras_se_escribe_no_da_base_bloqueada(self):
        b = self.abrir()
        t = b.crear_trabajo("X", "comprimir", {}, self.ruta("s"))
        errores = []

        def escribir():
            try:
                for k in range(20):
                    b.agregar_archivos(t, filas(100, base=f"C:/lote{k}"))
            except Exception as e:      # pragma: no cover
                errores.append(e)

        h = threading.Thread(target=escribir)
        h.start()
        lector = b.lector()
        try:
            while h.is_alive():
                lector.execute("SELECT COUNT(*) FROM archivos").fetchone()
        finally:
            lector.close()
        h.join()
        self.assertEqual(errores, [])
        self.assertEqual(b.total_archivos(t), 2000)

    def test_no_guarda_contenido_de_documentos(self):
        """La base solo tiene metadatos: ninguna columna es un BLOB ni contiene bytes del documento."""
        b = self.abrir()
        tipos = {fila[2].upper() for tabla in ("trabajos", "archivos", "tareas", "tarea_archivos", "eventos")
                 for fila in b._con.execute(f"PRAGMA table_info({tabla})").fetchall()}
        self.assertNotIn("BLOB", tipos)

    def test_borrar_historial_quita_trabajos_terminados_pero_no_los_activos(self):
        b = self.abrir()
        t1 = self.trabajo(b, 2)
        t2 = self.trabajo(b, 2)
        b.cambiar_estado(t1, L.T_TERMINADO)
        b.cambiar_estado(t2, L.T_PAUSADO)
        self.assertEqual(b.borrar_historial(), 1)
        self.assertEqual([x["id"] for x in b.trabajos()], [t2])
        self.assertEqual(b.total_archivos(t1), 0)

    # ---------------------------------------------------------------- privacidad
    def test_las_contrasenas_no_se_guardan_en_las_opciones_de_un_trabajo(self):
        b = self.abrir()
        for clave in ("clave", "clave_duenio", "password", "contrasena"):
            with self.assertRaises(L.ErrorBase) as cm:
                b.crear_trabajo("Proteger", "proteger", {"nivel": 1, clave: "CLAVE-SECRETA-123"}, self.ruta("salida"))
            self.assertIn("contraseña", str(cm.exception).lower())
            self.assertNotIn("CLAVE-SECRETA-123", str(cm.exception))        # ni el mensaje la repite
        self.assertEqual(b.trabajos(), [])                                    # y no se creó nada

    def test_borrar_historial_tambien_quita_la_bitacora_de_esos_trabajos(self):
        b = self.abrir()
        t = self.trabajo(b)
        b.evento(t, "info", "mencionó un archivo")
        b.cambiar_estado(t, L.T_TERMINADO)
        self.assertEqual(b.borrar_historial(), 1)
        self.assertEqual(b._uno("SELECT COUNT(*) FROM eventos")[0], 0, "la bitácora de un trabajo borrado no debe quedar")

    # ---------------------------------------------------------------- borrar un trabajo
    def test_borrar_trabajo_quita_todo_lo_suyo_y_nada_de_otros(self):
        b = self.abrir()
        a = self.trabajo(b, n=4)
        otro = self.trabajo(b, n=3)
        b.evento(a, "info", "hola")
        b.borrar_trabajo(a)
        self.assertIsNone(b.trabajo(a))
        self.assertEqual(b.total_archivos(a), 0)
        self.assertEqual(b.contadores(a)["total"], 0)
        self.assertEqual(b._uno("SELECT COUNT(*) FROM eventos WHERE trabajo_id=?", (a,))[0], 0)
        self.assertEqual(b._uno("SELECT COUNT(*) FROM tarea_archivos")[0], 3)          # las de «otro» siguen
        self.assertEqual(b.total_archivos(otro), 3)

    def test_no_se_puede_borrar_un_trabajo_en_marcha(self):
        b = self.abrir()
        t = self.trabajo(b)
        b.cambiar_estado(t, L.T_EN_CURSO)
        with self.assertRaises(L.ErrorBase):
            b.borrar_trabajo(t)
        self.assertIsNotNone(b.trabajo(t))

    # ---------------------------------------------------------------- privacidad: lo quitado no debe quedar en el archivo
    def _bytes_de_la_base(self, nombre="lotes.db"):
        datos = b""
        for sufijo in ("", "-wal"):
            ruta = self.ruta(nombre) + sufijo
            if os.path.exists(ruta):
                with open(ruta, "rb") as f:
                    datos += f.read()
        return datos

    def test_al_quitar_un_trabajo_sus_rutas_no_quedan_en_el_archivo(self):
        marca = "CARPETA_CONFIDENCIAL_Q7X9/nomina_de_juan_perez"
        b = L.BaseLotes(self.ruta("lotes.db"))
        t = b.crear_trabajo("Prueba", "comprimir", {"nivel": 2}, self.ruta("salida"))
        b.agregar_archivos(t, filas(50, base="C:/" + marca))
        b.crear_tareas(t)
        b.cambiar_estado(t, L.T_LISTO)
        self.assertIn(marca.encode("utf-8"), self._bytes_de_la_base(), "control: antes de quitar, la ruta SÍ está en el archivo")
        b.borrar_trabajo(t)
        b.cerrar()
        self.assertNotIn(marca.encode("utf-8"), self._bytes_de_la_base(),
                         "la ruta de un trabajo quitado sigue legible dentro de lotes.db / lotes.db-wal")

    def test_borrar_historial_tampoco_deja_rutas_legibles(self):
        marca = "CARPETA_CONFIDENCIAL_H4K2/contrato_reservado"
        b = L.BaseLotes(self.ruta("lotes.db"))
        t = b.crear_trabajo("Prueba", "comprimir", {"nivel": 2}, self.ruta("salida"))
        b.agregar_archivos(t, filas(50, base="C:/" + marca))
        b.cambiar_estado(t, L.T_LISTO)
        b.cambiar_estado(t, L.T_CANCELADO)
        self.assertIn(marca.encode("utf-8"), self._bytes_de_la_base())
        self.assertEqual(b.borrar_historial(), 1)
        b.cerrar()
        self.assertNotIn(marca.encode("utf-8"), self._bytes_de_la_base())


if __name__ == "__main__":
    unittest.main()
