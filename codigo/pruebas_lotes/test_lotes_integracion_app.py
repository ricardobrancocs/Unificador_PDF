"""Integración de la pestaña «Lotes» con la aplicación REAL (UnificadorPDF), en pantalla virtual.
Comprueba sobre todo la INDEPENDENCIA: las herramientas de siempre no dependen del motor masivo ni de SQLite."""
import gc
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

from _comun import CODIGO, ConCarpeta, crear_pdf, proceso_vivo

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    HAY_PANTALLA = True
except Exception:
    HAY_PANTALLA = False

def leer_texto(ruta):
    with open(ruta, encoding="utf-8") as f:
        return f.read()


# Se ejecuta en un proceso aparte: arranca la aplicación real y cuenta qué módulos se cargaron.
SCRIPT_ARRANQUE = textwrap.dedent('''
    import json, os, sys
    sys.path.insert(0, {codigo!r})
    if {bloquear_sqlite!r}:
        sys.modules["sqlite3"] = None          # «import sqlite3» falla, como en una instalación sin ese módulo
    import tkinter as tk
    import unificador_pdf as u
    u.ARCHIVO_CONFIG = os.path.join({datos!r}, "config.json")
    u.ARCHIVO_REGISTRO = os.path.join({datos!r}, "errores.log")
    u.Aplicacion._ofrecer_recuperacion = lambda self: None
    u.Aplicacion._comprobar_instalacion = lambda self: None
    raiz = tk.Tk()
    raiz.withdraw()
    app = u.Aplicacion(raiz, None)
    raiz.update()
    salida = {{"pestanas": [app.cuaderno.tab(i, "text").strip() for i in range(app.cuaderno.index("end"))],
              "lotes": app.lotes is not None,
              "cargados_al_arrancar": [m for m in ("sqlite3", "lotes_db", "lotes_cola", "lotes_servicio")
                                       if sys.modules.get(m) is not None]}}
    if {abrir_lotes!r}:
        app.cuaderno.select(5)
        raiz.update()
        salida["boton"] = app.btn_accion.cget("text")
        salida["error_motor"] = app.lotes.error_motor
        salida["servicio"] = app.lotes.servicio is not None
        app.cuaderno.select(4)                  # las otras pestañas siguen funcionando
        raiz.update()
        salida["pestana_actual"] = app.cuaderno.index("current")
        salida["boton_herramientas"] = app.btn_accion.cget("text")
    print("RESULTADO:" + json.dumps(salida))
    raiz.destroy()
''')


@unittest.skipUnless(HAY_PANTALLA, "no hay pantalla (DISPLAY) para probar la aplicación")
class PruebasIndependencia(ConCarpeta):
    def ejecutar(self, bloquear_sqlite, abrir_lotes):
        env = dict(os.environ, XDG_DATA_HOME=self.ruta("xdg"), LOCALAPPDATA=self.ruta("xdg"))
        codigo = SCRIPT_ARRANQUE.format(codigo=CODIGO, datos=self.dir, bloquear_sqlite=bloquear_sqlite,
                                        abrir_lotes=abrir_lotes)
        r = subprocess.run([sys.executable, "-B", "-c", codigo], capture_output=True, text=True, timeout=120, env=env,
                           cwd=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        linea = [x for x in r.stdout.splitlines() if x.startswith("RESULTADO:")]
        self.assertTrue(linea, r.stdout[-800:] + r.stderr[-800:])
        return json.loads(linea[0][len("RESULTADO:"):]), r

    def test_la_aplicacion_arranca_sin_cargar_sqlite_ni_el_motor_si_no_se_usa_lotes(self):
        res, _ = self.ejecutar(bloquear_sqlite=False, abrir_lotes=False)
        # 4.2.0: «7 · Recientes» va después de Lotes; Lotes sigue siendo la sexta
        self.assertEqual(res["pestanas"][5], "6 · Lotes")
        self.assertEqual(res["pestanas"][-1], "7 · Recientes")
        self.assertEqual(len(res["pestanas"]), 7)
        self.assertTrue(res["lotes"])
        self.assertEqual(res["cargados_al_arrancar"], [], "SQLite y el motor solo se cargan al abrir la pestaña")
        self.assertFalse(os.path.exists(self.ruta("xdg", "UnificadorPDF", "lotes", "lotes.db")),
                         "no se crea la base de datos si nadie usa Lotes")

    def test_al_abrir_la_pestana_se_crea_el_motor_y_cambia_el_boton_principal(self):
        res, _ = self.ejecutar(bloquear_sqlite=False, abrir_lotes=True)
        self.assertTrue(res["servicio"])
        self.assertIsNone(res["error_motor"])
        self.assertEqual(res["boton"], "▶  Crear y empezar trabajo")
        self.assertEqual(res["boton_herramientas"], "▶  Aplicar y guardar")
        self.assertEqual(res["pestana_actual"], 4)

    def test_sin_sqlite_todo_arranca_igual_y_lotes_explica_que_no_esta_disponible(self):
        res, r = self.ejecutar(bloquear_sqlite=True, abrir_lotes=True)
        self.assertEqual(len(res["pestanas"]), 7, "las siete pestañas (Lotes y Recientes incluidas) se construyen aunque falte SQLite")
        self.assertFalse(res["servicio"])
        self.assertIn("sqlite3", res["error_motor"])
        self.assertEqual(res["pestana_actual"], 4, "las demás pestañas siguen funcionando")
        self.assertEqual(res["boton_herramientas"], "▶  Aplicar y guardar")
        log = self.ruta("errores.log")
        self.assertTrue(os.path.exists(log))
        self.assertIn("No se pudo iniciar el motor de lotes", leer_texto(log))


@unittest.skipUnless(HAY_PANTALLA, "no hay pantalla (DISPLAY) para probar la aplicación")
class PruebasConLaAplicacionReal(ConCarpeta):
    def setUp(self):
        super().setUp()
        import unificador_pdf as u
        self.u = u
        for nombre, valor in (("ARCHIVO_CONFIG", self.ruta("config.json")), ("ARCHIVO_REGISTRO", self.ruta("err.log"))):
            p = mock.patch.object(u, nombre, valor)
            p.start()
            self.addCleanup(p.stop)
        for nombre in ("_ofrecer_recuperacion", "_comprobar_instalacion"):
            p = mock.patch.object(u.Aplicacion, nombre, lambda self: None)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {"XDG_DATA_HOME": self.ruta("xdg"), "LOCALAPPDATA": self.ruta("xdg")})
        p.start()
        self.addCleanup(p.stop)
        self.raiz = tk.Tk()
        self.raiz.withdraw()
        self.addCleanup(self._cerrar)
        self.app = None

    def crear_app(self):
        self.app = self.u.Aplicacion(self.raiz, None)
        self.raiz.update()
        return self.app

    def _cerrar(self):
        try:
            if getattr(self.app, "lotes", None) is not None:
                self.app.lotes.cerrar()
            for pendiente in self.raiz.tk.splitlist(self.raiz.tk.call("after", "info")):
                self.raiz.after_cancel(pendiente)          # nada se dispara después de destruir la ventana
            self.raiz.destroy()
        except tk.TclError:
            pass                                           # ya la cerró la propia prueba
        self.app, self.raiz = None, None
        gc.collect()                                       # variables de Tk: se liberan aquí, en el hilo principal

    def test_cerrar_con_trabajos_en_marcha_pregunta_y_al_aceptar_apaga_los_procesos(self):
        import time
        self.crear_app()
        for i in range(150):
            crear_pdf(self.ruta("origen", f"d{i:03d}.pdf"), 3, "Texto " * 5)
        self.app.cuaderno.select(5)
        self.raiz.update()
        t = self.app.lotes
        t.servicio.configurar(trabajadores=1)
        t.agregar_origen(self.ruta("origen"))
        t.var_salida.set(self.ruta("salida"))
        t.crear_trabajo()
        limite = time.monotonic() + 60
        while time.monotonic() < limite and not (t.servicio and t.servicio.motor.pids_trabajadores()):
            self.raiz.update()
            time.sleep(0.02)
        pids = t.servicio.motor.pids_trabajadores()
        self.assertTrue(pids, "debería haber un proceso trabajando")
        self.assertTrue(t.hay_trabajo_en_marcha())
        with mock.patch.object(self.u.messagebox, "askyesno", return_value=False) as pregunta:
            self.app._al_cerrar()
            pregunta.assert_called_once()
            self.assertIn("Lotes", pregunta.call_args[0][1])
        self.assertTrue(self.raiz.winfo_exists(), "si el usuario dice que no, el programa sigue abierto")
        self.assertTrue(t.servicio.motor.pids_trabajadores(), "y el trabajo sigue su curso")
        with mock.patch.object(self.u.messagebox, "askyesno", return_value=True):
            self.app._al_cerrar()
        with self.assertRaises(tk.TclError):
            self.raiz.winfo_exists()                        # la ventana ya no existe (Tk lo notifica con TclError)
        limite = time.monotonic() + 15
        while time.monotonic() < limite and any(proceso_vivo(p) for p in pids):
            time.sleep(0.1)
        self.assertEqual([p for p in pids if proceso_vivo(p)], [], "al salir no queda ningún proceso trabajador")
        # lo que quedó guardado: el trabajo está en pausa, a medias, y se puede reanudar
        import lotes_servicio as V
        s2 = V.Servicio(self.ruta("xdg", "UnificadorPDF", "lotes"))
        self.addCleanup(s2.apagar)
        filas = s2.resumen_trabajos()
        self.assertEqual([f["estado"] for f in filas], ["pausado"])
        c = filas[0]["contadores"]
        self.assertEqual(c["total"], 150)
        self.assertLess(c["ok"], 150, "el trabajo estaba a medias, no terminado")
        self.assertEqual((c["en_curso"], c["confirmando"]), (0, 0))

    def test_si_la_pestana_falla_al_construirse_el_resto_del_programa_sigue_igual(self):
        import lotes_pestana
        with mock.patch.object(lotes_pestana, "PestanaLotes", side_effect=RuntimeError("se rompió la pestaña")):
            app = self.crear_app()
        self.assertIsNone(app.lotes)
        self.assertEqual(app.cuaderno.index("end"), 6, "las cinco pestañas de siempre siguen ahí, más «Recientes» (4.2.0)")
        self.assertEqual(app.cuaderno.tab(5, "text").strip(), "7 · Recientes", "y la que ocupa el sitio de Lotes no es otra cosa")
        self.assertIn("No se pudo construir la pestaña Lotes", leer_texto(self.ruta("err.log")))
        self.assertIn("se rompió la pestaña", leer_texto(self.ruta("err.log")))
        for i in range(5):
            app.cuaderno.select(i)
            self.raiz.update()
        app._al_cerrar()                         # y cerrar funciona sin el motor de lotes
        with self.assertRaises(tk.TclError):
            self.raiz.winfo_exists()

    def test_el_boton_principal_de_la_ventana_crea_y_ejecuta_el_trabajo_de_lotes(self):
        """El camino real del usuario: pestaña Lotes, carpeta, operación, botón de abajo, y ver el resultado."""
        import time
        for i in range(4):
            crear_pdf(self.ruta("origen", f"doc{i}.pdf"), 2, f"Documento {i}")
        app = self.crear_app()
        app.cuaderno.select(5)
        self.raiz.update()
        t = app.lotes
        t.var_op.set("Comprimir PDF")
        t._cambiar_operacion()
        t.agregar_origen(self.ruta("origen"))
        t.var_salida.set(self.ruta("salida"))
        self.assertEqual(app.btn_accion.cget("text"), "▶  Crear y empezar trabajo")
        app.btn_accion.invoke()
        limite = time.monotonic() + 90
        estado = ""
        while time.monotonic() < limite:
            self.raiz.update()
            filas = t.arbol.get_children()
            if filas:
                estado = t.arbol.item(filas[0], "values")[2]
                if estado.startswith("Terminado"):
                    break
            time.sleep(0.02)
        self.assertEqual(estado, "Terminado", t.var_estado.get())
        self.assertEqual(t.arbol.item(t.arbol.get_children()[0], "values")[4], "4 de 4")
        resultados = [f for _, _, fs in os.walk(self.ruta("salida")) for f in fs]
        self.assertEqual(len(resultados), 4)

    def test_si_se_cierra_tras_cancelar_otro_proceso_tambien_se_apaga_el_motor_de_lotes(self):
        import time
        app = self.crear_app()
        app.cuaderno.select(5)
        self.raiz.update()
        self.assertIsNotNone(app.lotes.servicio)
        app.cerrar_al_terminar = True               # el usuario eligió «cancelar y salir» mientras otra herramienta corría
        app.inicio_trabajo = time.time()
        with mock.patch.object(app.lotes, "cerrar", wraps=app.lotes.cerrar) as cerrar:
            app._terminar({"salidas": [], "errores": [], "opciones": {}, "estado": "ok"})
            cerrar.assert_called_once()
        with self.assertRaises(tk.TclError):
            self.raiz.winfo_exists()
        self.assertTrue(app.lotes.servicio._apagado)

    def test_la_configuracion_de_lotes_se_guarda_sin_contrasenas_ni_rutas_de_documentos(self):
        self.crear_app()
        self.app.cuaderno.select(5)
        self.raiz.update()
        t = self.app.lotes
        t.var_op.set("Proteger con contraseña")
        t._cambiar_operacion()
        os.makedirs(self.ruta("origen_secreto"))
        t.agregar_origen(self.ruta("origen_secreto"))
        t._vars_campos["clave"].set("ClaveMuySecreta9")
        t._vars_campos["clave2"].set("ClaveMuySecreta9")
        t.var_salida.set(self.ruta("salida"))
        t.var_procesos.set("1")
        t._aplicar_recursos()
        self.app._al_cerrar()                       # guarda la configuración (no hay trabajos en marcha)
        texto = leer_texto(self.ruta("config.json"))
        self.assertIn('"lotes"', texto)
        self.assertNotIn("ClaveMuySecreta9", texto)
        self.assertNotIn("origen_secreto", texto)
        self.assertEqual(json.loads(texto)["lotes"]["operacion"], "proteger")


if __name__ == "__main__":
    unittest.main()
