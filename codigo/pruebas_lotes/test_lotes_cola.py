"""Pruebas del supervisor (cola persistente, trabajadores, pausa, cancelación, caídas, memoria, tiempo)."""
import os
import threading
import time
import unittest
from unittest import mock

from _comun import AQUI, ConCarpeta, crear_pdf, paginas_de, proceso_vivo, sha
import lotes_cola as C
import lotes_db as L
import lotes_importar as I
import lotes_salida as S

SECRETOS_PRUEBA = {"eco_secreto": {"clave": True}}
BASE_CFG = dict(trabajadores=2, presupuesto_mb=4000, limite_proceso_mb=1500, margen_libre_mb=0, tiempo_max_s=60,
                max_intentos=2, reciclar_cada=200, gracia_cancelar_s=5)


class BaseCola(ConCarpeta):
    def setUp(self):
        super().setUp()
        self.base = L.BaseLotes(self.ruta("lotes.db"))
        self.addCleanup(self.base.cerrar)
        self.origen = self.ruta("origen")
        self.salida = self.ruta("salida")
        os.makedirs(self.salida)
        self.eventos = []

    def motor(self, **cfg):
        m = C.Motor(self.base, dict(BASE_CFG, **cfg), al_evento=self.eventos.append,
                    extra_modulo="ops_prueba", extra_ruta=AQUI, secretos_extra=SECRETOS_PRUEBA)
        self.addCleanup(m.detener)
        m.iniciar()
        return m

    def job(self, op="escribir", n=10, opciones=None, ext=".pdf", carpetas=1, nombre_fijo=None, pdf=False):
        for i in range(n):
            ruta = os.path.join(self.origen, f"c{i % carpetas}", nombre_fijo or f"doc_{i:03d}{ext}")
            if pdf:
                crear_pdf(ruta, 2, f"doc {i}")
            else:
                os.makedirs(os.path.dirname(ruta), exist_ok=True)
                with open(ruta, "wb") as f:
                    f.write(b"x" * 100)
        tid = self.base.crear_trabajo("Trabajo", op, opciones or {}, self.salida)
        I.importar(self.base, tid, [self.origen], I.normalizar_filtros({}))
        return tid

    def esperar(self, tid, estados=(L.T_TERMINADO, L.T_PAUSADO, L.T_CANCELADO), timeout=90):
        fin = time.time() + timeout
        while time.time() < fin:
            if self.base.trabajo(tid)["estado"] in estados:
                return self.base.trabajo(tid)["estado"]
            time.sleep(0.05)
        self.fail(f"el trabajo no llegó a {estados}; estado {self.base.trabajo(tid)['estado']} "
                  f"contadores {self.base.contadores(tid)}")

    def esperar_en_curso(self, tid, minimo=1, timeout=30):
        fin = time.time() + timeout
        while time.time() < fin:
            if self.base.contadores(tid)["en_curso"] >= minimo:
                return
            time.sleep(0.02)
        self.fail("ninguna tarea llegó a estar en curso")

    def esperar_ok(self, tid, minimo, timeout=60):
        fin = time.time() + timeout
        while time.time() < fin:
            if self.base.contadores(tid)["ok"] >= minimo:
                return
            time.sleep(0.02)
        self.fail(f"no se alcanzaron {minimo} tareas ok: {self.base.contadores(tid)}")

    def salidas(self):
        return sorted(f for f in os.listdir(self.salida) if not f.startswith(S.PREFIJO))

    def sin_preparacion(self):
        self.assertFalse(os.path.exists(os.path.join(self.salida, S.PREFIJO)),
                         "quedó la carpeta de preparación en la carpeta del usuario")


class PruebasCola(BaseCola):
    def test_un_trabajo_completo_con_varios_trabajadores(self):
        tid = self.job(n=20)
        m = self.motor()
        m.encolar(tid)
        self.assertEqual(self.esperar(tid), L.T_TERMINADO)
        c = self.base.contadores(tid)
        self.assertEqual((c["ok"], c["error"], c["pendiente"], c["en_curso"]), (20, 0, 0, 0))
        self.assertEqual(self.salidas(), [f"doc_{i:03d}.out" for i in range(20)])
        self.sin_preparacion()
        self.assertEqual(self.base.tarea(self.base.lista_tareas(tid)[0]["id"])["salidas"][0]["ruta"],
                         os.path.join(self.salida, "doc_000.out"))

    def test_documentos_reales_y_los_originales_no_cambian(self):
        tid = self.job("comprimir", n=6, pdf=True)
        originales = {os.path.join(r, f): sha(os.path.join(r, f)) for r, _, fs in os.walk(self.origen) for f in fs}
        m = self.motor()
        m.encolar(tid)
        self.assertEqual(self.esperar(tid), L.T_TERMINADO)
        self.assertEqual(self.base.contadores(tid)["ok"], 6)
        for f in self.salidas():
            self.assertEqual(paginas_de(os.path.join(self.salida, f)), 2)
        self.assertEqual({k: sha(k) for k in originales}, originales)
        self.sin_preparacion()

    def test_pausar_y_reanudar_no_pierde_ni_repite_nada(self):
        tid = self.job(n=14, opciones={"espera": 0.25})
        m = self.motor()
        m.encolar(tid)
        self.esperar_ok(tid, 3)
        m.pausar(tid)
        self.assertEqual(self.esperar(tid, (L.T_PAUSADO, L.T_TERMINADO)), L.T_PAUSADO)
        c = self.base.contadores(tid)
        self.assertEqual(c["en_curso"], 0)
        self.assertTrue(3 <= c["ok"] < 14, c)
        hechas = c["ok"]
        time.sleep(0.6)
        self.assertEqual(self.base.contadores(tid)["ok"], hechas)            # en pausa no avanza
        m.reanudar(tid)
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,)), L.T_TERMINADO)
        self.assertEqual(self.base.contadores(tid)["ok"], 14)
        self.assertEqual(self.salidas(), [f"doc_{i:03d}.out" for i in range(14)])      # ni faltan ni sobran
        self.sin_preparacion()

    def test_cancelar_deja_todo_limpio_y_se_puede_reintentar(self):
        tid = self.job(n=8, opciones={"espera": 30})
        m = self.motor()
        m.encolar(tid)
        fin = time.time() + 30
        while self.base.contadores(tid)["en_curso"] < 2 and time.time() < fin:
            time.sleep(0.02)
        t0 = time.time()
        m.cancelar(tid)
        self.assertEqual(self.esperar(tid, (L.T_CANCELADO,), 30), L.T_CANCELADO)
        self.assertLess(time.time() - t0, 3, "la cancelación debe ser cooperativa, no esperar a la parada forzosa")
        c = self.base.contadores(tid)
        self.assertEqual((c["cancelado"], c["en_curso"], c["pendiente"], c["ok"]), (8, 0, 0, 0))
        self.assertEqual(self.salidas(), [])                                  # ningún resultado parcial
        self.sin_preparacion()
        self.base._con.execute("UPDATE trabajos SET opciones=? WHERE id=?", ('{"espera": 0}', tid))
        m.reintentar(tid)
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,)), L.T_TERMINADO)
        self.assertEqual(self.base.contadores(tid)["ok"], 8)

    def test_reintentar_errores_despues_de_arreglar_la_causa(self):
        marca = self.ruta("marca")
        open(marca, "w").close()
        tid = self.job("fallar_si_marca", n=5, opciones={"marca": marca})
        m = self.motor()
        m.encolar(tid)
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,)), L.T_TERMINADO)
        c = self.base.contadores(tid)
        self.assertEqual((c["ok"], c["error"]), (0, 5))
        tarea = self.base.lista_tareas(tid)[0]
        self.assertEqual(tarea["codigo"], "inesperado")
        os.remove(marca)
        m.reintentar(tid)
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,)), L.T_TERMINADO)
        self.assertEqual(self.base.contadores(tid)["ok"], 5)
        self.assertEqual(self.salidas(), [f"doc_{i:03d}.out" for i in range(5)])

    # ---------------------------------------------------------------- nunca pisar nada
    def test_un_nombre_ya_ocupado_se_numera_y_lo_existente_queda_igual(self):
        with open(os.path.join(self.salida, "doc_000.out"), "wb") as f:
            f.write(b"ARCHIVO DEL USUARIO")
        tid = self.job(n=2)
        m = self.motor()
        m.encolar(tid)
        self.esperar(tid)
        self.assertEqual(self.salidas(), ["doc_000 (1).out", "doc_000.out", "doc_001.out"])
        with open(os.path.join(self.salida, "doc_000.out"), "rb") as f:
            self.assertEqual(f.read(), b"ARCHIVO DEL USUARIO")

    def test_con_la_politica_omitir_lo_existente_se_salta(self):
        with open(os.path.join(self.salida, "doc_000.out"), "wb") as f:
            f.write(b"EXISTENTE")
        tid = self.job(n=2, opciones={"politica": "omitir"})
        m = self.motor()
        m.encolar(tid)
        self.esperar(tid)
        c = self.base.contadores(tid)
        self.assertEqual((c["ok"], c["omitido"]), (1, 1))
        self.assertEqual(self.salidas(), ["doc_000.out", "doc_001.out"])
        with open(os.path.join(self.salida, "doc_000.out"), "rb") as f:
            self.assertEqual(f.read(), b"EXISTENTE")

    def test_muchos_archivos_con_el_mismo_nombre_en_paralelo_no_se_pisan(self):
        tid = self.job(n=24, carpetas=24, nombre_fijo="x.pdf", opciones={"espera": 0.05})
        m = self.motor(trabajadores=2)
        m.encolar(tid)
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,)), L.T_TERMINADO)
        esperados = sorted(["x.out"] + [f"x ({k}).out" for k in range(1, 24)])
        self.assertEqual(self.salidas(), esperados)

    # ---------------------------------------------------------------- fallos de procesos
    def test_un_trabajador_que_muere_una_vez_se_reemplaza_y_la_tarea_se_reintenta(self):
        marca = self.ruta("marca")
        open(marca, "w").close()
        tid = self.job("morir_una_vez", n=1, opciones={"marca": marca})
        m = self.motor(trabajadores=1)
        m.encolar(tid)
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,)), L.T_TERMINADO)
        c = self.base.contadores(tid)
        self.assertEqual((c["ok"], c["error"]), (1, 1 - 1))
        self.assertEqual(self.base.lista_tareas(tid)[0]["intentos"], 2)
        self.assertGreaterEqual(m.estadisticas["trabajadores_reemplazados"], 1)

    def test_un_documento_que_siempre_mata_al_trabajador_termina_en_error_sin_bucle(self):
        marca = self.ruta("marca")
        open(marca, "w").close()
        tid = self.job("morir_si_marca", n=3, opciones={"marca": marca})
        m = self.motor(trabajadores=2)
        t0 = time.time()
        m.encolar(tid)
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,), 60), L.T_TERMINADO)
        c = self.base.contadores(tid)
        self.assertEqual((c["error"], c["ok"], c["pendiente"]), (3, 0, 0))
        for t in self.base.lista_tareas(tid):
            self.assertEqual((t["codigo"], t["intentos"]), ("proceso_cerrado", 2))
        self.assertLess(time.time() - t0, 40)
        self.sin_preparacion()

    def test_una_tarea_que_se_cuelga_se_detiene_por_tiempo(self):
        tid = self.job("colgar", n=1)
        m = self.motor(trabajadores=1, tiempo_max_s=1.5)
        m.encolar(tid)
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,), 30), L.T_TERMINADO)
        t = self.base.lista_tareas(tid)[0]
        self.assertEqual((t["estado"], t["codigo"]), (L.K_ERROR, "tiempo_agotado"))
        for pid in m.estadisticas["pids_detenidos"]:
            time.sleep(0.2)
            self.assertFalse(proceso_vivo(pid))

    def test_un_trabajador_que_pasa_su_limite_de_memoria_se_detiene(self):
        tid = self.job("comer_memoria", n=1, opciones={"mb": 500, "segundos": 30})
        m = self.motor(trabajadores=1, limite_proceso_mb=200)
        m.encolar(tid)
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,), 40), L.T_TERMINADO)
        t = self.base.lista_tareas(tid)[0]
        self.assertEqual((t["estado"], t["codigo"]), (L.K_ERROR, "memoria"))
        self.assertIn("200", t["error"])
        for pid in m.estadisticas["pids_detenidos"]:
            self.assertFalse(proceso_vivo(pid))

    def test_sin_espacio_en_disco_ni_se_empieza(self):
        tid = self.job(n=3)
        m = self.motor()
        with mock.patch.object(C.S, "falta_espacio", lambda carpeta, necesario: "no hay espacio suficiente en el disco"):
            m.encolar(tid)
            self.esperar(tid)
        c = self.base.contadores(tid)
        self.assertEqual(c["error"], 3)
        self.assertEqual(self.base.lista_tareas(tid)[0]["codigo"], "disco_lleno")
        self.assertEqual(m.estadisticas["tareas_enviadas"], 0)

    def test_un_documento_danado_es_un_error_y_el_resto_sigue(self):
        tid = self.job("comprimir", n=4, pdf=True)
        malo = os.path.join(self.origen, "c0", "doc_001.pdf")
        with open(malo, "wb") as f:
            f.write(b"no soy un pdf")
        tid2 = self.base.crear_trabajo("T2", "comprimir", {}, self.salida)
        I.importar(self.base, tid2, [self.origen], I.normalizar_filtros({}))
        m = self.motor()
        m.encolar(tid2)
        self.assertEqual(self.esperar(tid2, (L.T_TERMINADO,)), L.T_TERMINADO)
        c = self.base.contadores(tid2)
        self.assertEqual((c["ok"], c["error"]), (3, 1))
        err = [t for t in self.base.lista_tareas(tid2) if t["estado"] == L.K_ERROR][0]
        self.assertEqual(err["codigo"], "invalido")
        self.assertEqual(err["archivos"][0]["ruta"], malo)

    # ---------------------------------------------------------------- recursos y orden
    def test_la_memoria_disponible_limita_cuantas_tareas_corren_a_la_vez(self):
        tid = self.job(n=8, opciones={"espera": 0.2})
        m = self.motor(trabajadores=4, presupuesto_mb=50)                    # cada tarea estima más que eso: de a una
        m.encolar(tid)
        self.esperar(tid, (L.T_TERMINADO,))
        self.assertEqual(m.estadisticas["max_simultaneas"], 1)

    def test_con_memoria_de_sobra_trabajan_varias_a_la_vez(self):
        tid = self.job(n=10, opciones={"espera": 0.3})
        m = self.motor(trabajadores=3)
        m.encolar(tid)
        self.esperar(tid, (L.T_TERMINADO,))
        self.assertGreaterEqual(m.estadisticas["max_simultaneas"], 2)
        self.assertLessEqual(m.estadisticas["max_simultaneas"], 3)

    def test_los_documentos_de_oficina_se_convierten_de_a_uno_pero_no_frenan_a_los_demas(self):
        for i in range(6):
            for ext in (".docx", ".pdf"):
                ruta = os.path.join(self.origen, f"mix_{i}{ext}")
                os.makedirs(self.origen, exist_ok=True)
                with open(ruta, "wb") as f:
                    f.write(b"x")
        tid = self.base.crear_trabajo("Mixto", "escribir", {"espera": 0.25}, self.salida)
        I.importar(self.base, tid, [self.origen], I.normalizar_filtros({}))
        m = self.motor(trabajadores=4)
        m.encolar(tid)
        self.esperar(tid, (L.T_TERMINADO,))
        self.assertEqual(self.base.contadores(tid)["ok"], 12)
        self.assertEqual(m.estadisticas["max_oficina"], 1)
        self.assertGreaterEqual(m.estadisticas["max_simultaneas"], 2)

    def test_unir_en_bloques_crea_un_pdf_por_grupo(self):
        self.job("escribir", n=0)
        for i in range(7):
            crear_pdf(os.path.join(self.origen, f"f_{i:02d}.pdf"), 2, f"f{i}")
        tid = self.base.crear_trabajo("Unir", "unir", {"prefijo": "Bloque", "max_archivos": 3}, self.salida)
        I.importar(self.base, tid, [self.origen], I.normalizar_filtros({}))
        m = self.motor()
        m.encolar(tid)
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,)), L.T_TERMINADO)
        self.assertEqual(self.salidas(), ["Bloque_0001.pdf", "Bloque_0002.pdf", "Bloque_0003.pdf"])
        self.assertEqual([paginas_de(os.path.join(self.salida, f)) for f in self.salidas()], [6, 6, 2])

    # ---------------------------------------------------------------- información y limpieza
    def test_el_progreso_llega_a_la_interfaz_y_termina_en_100(self):
        tid = self.job(n=6, opciones={"espera": 0.2})
        m = self.motor()
        m.encolar(tid)
        self.esperar(tid, (L.T_TERMINADO,))
        time.sleep(0.5)
        propios = [e for e in self.eventos if e["trabajo_id"] == tid]
        self.assertTrue(propios)
        self.assertEqual(propios[-1]["estado"], L.T_TERMINADO)
        self.assertEqual(propios[-1]["contadores"]["ok"], 6)
        self.assertEqual(propios[-1]["fraccion"], 1.0)
        fr = [e["fraccion"] for e in propios]
        self.assertEqual(fr, sorted(fr))

    def test_un_error_en_la_funcion_de_avisos_no_detiene_el_motor(self):
        tid = self.job(n=3)
        m = C.Motor(self.base, BASE_CFG, al_evento=lambda e: 1 / 0, extra_modulo="ops_prueba", extra_ruta=AQUI)
        self.addCleanup(m.detener)
        m.iniciar()
        m.encolar(tid)
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,)), L.T_TERMINADO)

    def test_detener_cierra_a_todos_los_trabajadores(self):
        tid = self.job(n=4, opciones={"espera": 30})
        m = self.motor()
        m.encolar(tid)
        fin = time.time() + 20
        while self.base.contadores(tid)["en_curso"] < 2 and time.time() < fin:
            time.sleep(0.02)
        fin = time.time() + 20
        while len(m.pids_trabajadores()) < 2 and time.time() < fin:      # el proceso se registra unos ms después
            time.sleep(0.02)
        pids = list(m.pids_trabajadores())
        self.assertEqual(len(pids), 2)
        m.detener()
        time.sleep(0.3)
        self.assertFalse(any(proceso_vivo(p) for p in pids))
        self.assertEqual(self.base.trabajo(tid)["estado"], L.T_PAUSADO)       # detener = pausa, nada se pierde
        self.assertEqual(self.base.contadores(tid)["en_curso"], 0)
        self.assertEqual([t["intentos"] for t in self.base.lista_tareas(tid)], [0, 0, 0, 0],
                         "una pausa no debe gastar intentos de los documentos")
        self.sin_preparacion()

    def test_un_trabajador_se_recicla_despues_de_cierto_numero_de_tareas(self):
        tid = self.job(n=12)
        m = self.motor(trabajadores=1, reciclar_cada=4)
        m.encolar(tid)
        self.esperar(tid, (L.T_TERMINADO,))
        self.assertEqual(self.base.contadores(tid)["ok"], 12)
        self.assertGreaterEqual(m.estadisticas["trabajadores_reciclados"], 2)

    def test_reciclar_trabajadores_cierra_sus_canales_sin_avisos_de_recursos(self):
        import gc
        import sys
        import warnings
        avisos = []
        anterior = sys.unraisablehook
        sys.unraisablehook = lambda u: avisos.append(str(u.exc_value))
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", ResourceWarning)
                tid = self.job(n=10)
                m = self.motor(trabajadores=1, reciclar_cada=2)
                m.encolar(tid)
                self.esperar(tid, (L.T_TERMINADO,))
                m.detener()
                gc.collect()
                time.sleep(0.3)
                gc.collect()
        finally:
            sys.unraisablehook = anterior
        self.assertGreaterEqual(m.estadisticas["trabajadores_reciclados"], 4)
        self.assertEqual(avisos, [], "un canal de trabajador quedó sin cerrar")

    def test_los_limites_se_pueden_cambiar_con_el_motor_en_marcha(self):
        tid = self.job(n=8, opciones={"espera": 0.2})
        m = self.motor(trabajadores=4)
        m.configurar(trabajadores=1)
        m.encolar(tid)
        self.esperar(tid, (L.T_TERMINADO,))
        self.assertEqual(m.estadisticas["max_simultaneas"], 1)
        with self.assertRaises(ValueError):
            m.configurar(trabajadores=0)
        with self.assertRaises(ValueError):
            m.configurar(inventado=1)


class PruebasSecretos(BaseCola):
    """Las contraseñas viven solo en memoria: nunca en la base ni en archivos del programa."""

    def test_la_clave_llega_al_trabajador_pero_no_queda_en_la_base(self):
        tid = self.job("eco_secreto", n=3)
        m = self.motor()
        m.definir_secretos(tid, {"clave": "CLAVE-SECRETA-123"})
        m.encolar(tid)
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,)), L.T_TERMINADO)
        c = self.base.contadores(tid)
        self.assertEqual((c["ok"], c["error"]), (3, 0), "la clave no llegó al trabajador")
        self.base._con.execute("PRAGMA wal_checkpoint(PASSIVE)")
        for archivo in (self.ruta("lotes.db"), self.ruta("lotes.db-wal"), self.ruta("lotes.db-shm")):
            if os.path.exists(archivo):
                with open(archivo, "rb") as f:
                    self.assertNotIn(b"CLAVE-SECRETA-123", f.read(), f"la clave quedó escrita en {archivo}")
        self.assertNotIn("clave", self.base.trabajo(tid)["opciones"])

    def test_sin_la_clave_obligatoria_el_trabajo_no_empieza(self):
        tid = self.job("eco_secreto", n=2)
        m = self.motor()
        self.assertEqual(m.secretos_faltantes(tid), ["clave"])
        with self.assertRaises(ValueError) as cm:
            m.encolar(tid)
        self.assertIn("contraseña", str(cm.exception).lower())
        self.assertEqual(self.base.trabajo(tid)["estado"], L.T_PREPARANDO)     # nada cambió
        self.assertEqual(m.estadisticas["tareas_enviadas"], 0)

    def test_al_reabrir_el_programa_se_vuelve_a_pedir_la_clave(self):
        tid = self.job("eco_secreto", n=4, opciones={"espera": 5})
        m = self.motor(trabajadores=1)
        m.definir_secretos(tid, {"clave": "CLAVE-SECRETA-123"})
        m.encolar(tid)
        self.esperar_en_curso(tid)
        m.detener()                                                           # «se cierra el programa»
        m2 = self.motor()                                                     # «se vuelve a abrir»: memoria vacía
        with self.assertRaises(ValueError):
            m2.reanudar(tid)
        m2.definir_secretos(tid, {"clave": "CLAVE-SECRETA-123"})
        self.base._con.execute("UPDATE trabajos SET opciones=? WHERE id=?", ('{"espera": 0}', tid))
        self.assertTrue(m2.reanudar(tid))
        self.assertEqual(self.esperar(tid, (L.T_TERMINADO,)), L.T_TERMINADO)
        self.assertEqual(self.base.contadores(tid)["ok"], 4)

    def test_al_terminar_el_trabajo_la_clave_se_olvida(self):
        tid = self.job("eco_secreto", n=1)
        m = self.motor()
        m.definir_secretos(tid, {"clave": "CLAVE-SECRETA-123"})
        m.encolar(tid)
        self.esperar(tid, (L.T_TERMINADO,))
        time.sleep(0.2)
        self.assertEqual(m.secretos_faltantes(tid), ["clave"])

    def test_solo_se_aceptan_las_claves_que_la_operacion_declara(self):
        tid = self.job("eco_secreto", n=1)
        m = self.motor()
        with self.assertRaises(ValueError):
            m.definir_secretos(tid, {"otra_cosa": "x"})

    def test_las_operaciones_reales_declaran_sus_claves(self):
        self.assertEqual(C.SECRETOS_POR_OPERACION["proteger"]["clave"], True)          # obligatoria
        self.assertEqual(C.SECRETOS_POR_OPERACION["proteger"]["clave_duenio"], False)  # opcional
        self.assertEqual(C.SECRETOS_POR_OPERACION["desbloquear"]["clave"], False)      # puede no tener


class PruebasRecuperacionDeConfirmacion(BaseCola):
    def test_una_confirmacion_a_medias_se_completa_al_reabrir(self):
        tid = self.job(n=2)
        self.base.crear_tareas(tid)
        a, b = self.base.reservar_tareas(tid, 2)
        prep = S.preparar(self.salida, tid, a["id"])
        for nombre in ("uno.out", "dos.out"):
            with open(os.path.join(prep, nombre), "wb") as f:
                f.write(b"resultado " + nombre.encode())
        plan, _ = S.planificar(self.salida, prep, ["uno.out", "dos.out"], "numerar")
        self.base.anotar_confirmacion(a["id"], plan)
        S.mover_sin_pisar(plan[0]["origen"], plan[0]["destino"])            # el programa se cerró tras mover el primero
        self.base.devolver_a_pendiente(b["id"])
        self.base.cambiar_estado(tid, L.T_EN_CURSO)
        self.base.cerrar()
        base2 = L.BaseLotes(self.ruta("lotes.db"))
        self.addCleanup(base2.cerrar)
        m = C.Motor(base2, BASE_CFG, al_evento=lambda e: None, extra_modulo="ops_prueba", extra_ruta=AQUI)
        self.addCleanup(m.detener)
        info = m.recuperar()
        self.assertEqual(info["confirmaciones_completadas"], 1)
        self.assertEqual(self.salidas(), ["dos.out", "uno.out"])
        self.assertEqual(base2.tarea(a["id"])["estado"], L.K_OK)
        self.assertEqual(base2.trabajo(tid)["estado"], L.T_PAUSADO)
        self.sin_preparacion()

    def test_un_resultado_perdido_se_marca_como_error_para_reintentar(self):
        tid = self.job(n=1)
        self.base.crear_tareas(tid)
        a = self.base.reservar_tareas(tid, 1)[0]
        prep = S.preparar(self.salida, tid, a["id"])
        with open(os.path.join(prep, "x.out"), "wb") as f:
            f.write(b"datos")
        plan, _ = S.planificar(self.salida, prep, ["x.out"], "numerar")
        self.base.anotar_confirmacion(a["id"], plan)
        os.remove(plan[0]["origen"])                                         # ni en preparación ni en destino
        m = C.Motor(self.base, BASE_CFG, al_evento=lambda e: None, extra_modulo="ops_prueba", extra_ruta=AQUI)
        self.addCleanup(m.detener)
        info = m.recuperar()
        self.assertEqual(info["confirmaciones_perdidas"], 1)
        t = self.base.tarea(a["id"])
        self.assertEqual((t["estado"], t["codigo"]), (L.K_ERROR, "resultado_perdido"))


if __name__ == "__main__":
    unittest.main()
