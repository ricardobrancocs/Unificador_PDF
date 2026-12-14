"""Pruebas de la pantalla «Lotes» en una pantalla virtual (Xvfb). Hay dos tipos:
  · de punta a punta, con el servicio y el motor REALES y PDFs reales;
  · de lógica de botones, con un servicio simulado (para controlar estados que serían lentos o raros de provocar).
Se omiten si no hay pantalla disponible (DISPLAY)."""
import gc
import hashlib
import json
import os
import threading
import time
import unittest
from unittest import mock

from _comun import ConCarpeta, crear_pdf
import lotes_catalogo as C

try:
    import tkinter as tk
    from tkinter import ttk
    _RAIZ_PRUEBA = tk.Tk()
    _RAIZ_PRUEBA.destroy()
    HAY_PANTALLA = True
except Exception:          # sin DISPLAY, sin tkinter...
    HAY_PANTALLA = False

if HAY_PANTALLA:
    import lotes_pestana as P

CFG = dict(trabajadores=2, presupuesto_mb=4000, limite_proceso_mb=1500, margen_libre_mb=0, tiempo_max_s=60)


class AppFalsa:
    """Lo mínimo que la pestaña necesita de la aplicación."""

    def __init__(self, raiz):
        self.raiz = raiz
        self.cfg = {}
        self.ayudas = []
        self.drops = []
        self.errores = []

    def ayuda(self, widget, texto):
        self.ayudas.append((widget, texto))

    def registrar_drop(self, widgets, funcion):
        self.drops.append((widgets, funcion))

    def _registrar_error(self, texto):
        self.errores.append(texto)


class CajasFalsas:
    """Sustituye a messagebox / simpledialog / filedialog: registra lo que se mostró y responde lo programado."""

    def __init__(self):
        self.avisos, self.errores, self.preguntas, self.claves = [], [], [], []
        self.responde_si = True
        self.respuestas_clave = []

    def showwarning(self, titulo, texto, **kw):
        self.avisos.append(texto)

    def showerror(self, titulo, texto, **kw):
        self.errores.append(texto)

    def showinfo(self, titulo, texto, **kw):
        self.avisos.append(texto)

    def askyesno(self, titulo, texto, **kw):
        self.preguntas.append(texto)
        return self.responde_si

    def askstring(self, titulo, texto, **kw):
        self.claves.append((texto, kw.get("show")))
        return self.respuestas_clave.pop(0) if self.respuestas_clave else None


class ServicioFalso:
    """Un servicio simulado: devuelve las filas que se le programan y anota lo que se le pide."""

    def __init__(self):
        self.filas = []
        self.llamadas = []
        self.faltantes = []
        self.lista_errores = []
        self.config = {"trabajadores": 2, "presupuesto_mb": 4000, "limite_proceso_mb": 1500}
        self.info_recuperacion = {}
        self.apagado = False
        self.bloqueo_crear = None
        self.agrega_fila_al_crear = False
        self.en_marcha = False

    def iniciar(self):
        return self.info_recuperacion

    def apagar(self):
        self.apagado = True

    def hay_trabajo_en_marcha(self):
        return self.en_marcha

    def resumen_trabajos(self):
        return [dict(f) for f in self.filas]

    def estado_recursos(self):
        return {"nucleos": 4, "memoria_libre_mb": 8000, "config": dict(self.config)}

    def configurar(self, **cambios):
        self.llamadas.append(("configurar", cambios))
        if cambios.get("trabajadores", 1) > 4:
            raise C.ErrorServicio("«trabajadores» no puede ser mayor que 4 en este equipo.")
        self.config.update(cambios)

    def secretos_faltantes(self, tid):
        return list(self.faltantes)

    def definir_secretos(self, tid, secretos):
        self.llamadas.append(("secretos", tid, dict(secretos)))

    def errores(self, tid, cuantas=200):
        return self.lista_errores

    def analizar(self, origenes, filtros=None, cancelar=None, emitir=None):
        self.llamadas.append(("analizar", list(origenes), filtros))
        return {"aceptados": 7, "bytes": 2048, "carpetas": 1, "descartados": {"extension": 2}, "n_sin_acceso": 0,
                "cancelado": False}

    def crear_trabajo(self, nombre, operacion, opciones, carpeta_salida, origenes, filtros=None, secretos=None,
                      cancelar=None, emitir=None, empezar=True):
        self.llamadas.append(("crear", nombre, operacion, opciones, carpeta_salida, list(origenes), filtros,
                              dict(secretos or {})))
        if self.bloqueo_crear:
            while not cancelar.is_set():
                time.sleep(0.01)
            raise C.ImportacionCancelada("Se canceló la importación; no se creó ningún trabajo.")
        if self.agrega_fila_al_crear:
            self.filas.append(fila(id=1, nombre=nombre or "Nuevo", operacion=operacion, estado="listo", total=3))
        return {"trabajo_id": 1, "importados": 3, "repetidos": 0, "resumen": {}}

    def pausar(self, tid):
        self.llamadas.append(("pausar", tid))

    def reanudar(self, tid):
        self.llamadas.append(("reanudar", tid))

    def cancelar(self, tid):
        self.llamadas.append(("cancelar", tid))

    def reintentar(self, tid, incluir_omitidos=False):
        self.llamadas.append(("reintentar", tid))

    def quitar_trabajo(self, tid):
        self.llamadas.append(("quitar", tid))



def fila(id=1, estado="en_curso", ok=0, error=0, omitido=0, cancelado=0, total=10, fraccion=0.0, pausando=False,
         operacion="comprimir", nombre="Trabajo de prueba", salida="/tmp/no_existe_xyz"):
    return {"id": id, "nombre": nombre, "operacion": operacion, "estado": estado, "fraccion": fraccion,
            "pausando": pausando, "carpeta_salida": salida, "creado": "", "terminado": "", "en_curso": [],
            "contadores": {"ok": ok, "error": error, "omitido": omitido, "cancelado": cancelado,
                           "pendiente": total - ok - error - omitido - cancelado, "en_curso": 0, "confirmando": 0,
                           "total": total}}


@unittest.skipUnless(HAY_PANTALLA, "no hay pantalla (DISPLAY) para probar la interfaz")
class BasePantalla(ConCarpeta):
    def setUp(self):
        super().setUp()
        self.raiz = tk.Tk()
        self.addCleanup(self._cerrar_raiz)
        self.marco = ttk.Frame(self.raiz)
        self.marco.pack(fill="both", expand=True)
        self.app = AppFalsa(self.raiz)
        self.cajas = CajasFalsas()
        for nombre in ("messagebox", "simpledialog"):
            p = mock.patch.object(P, nombre, self.cajas)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(P, "INTERVALO_MS", 40)
        p.start()
        self.addCleanup(p.stop)
        self.pestanas = []
        self.raiz.update()

    def _cerrar_raiz(self):
        for t in self.pestanas:
            try:
                t.cerrar()
            except Exception:
                pass
        try:
            self.raiz.destroy()
        except tk.TclError:
            pass
        # Las variables de Tk deben liberarse en el hilo principal: se sueltan las referencias y se recoge la basura
        # aquí, para que no lo haga otro hilo (el recolector podría hacerlo desde un hilo del motor).
        self.pestanas, self.marco, self.app, self.cajas, self.raiz = [], None, None, None, None
        gc.collect()

    def pestana(self, servicio=None, fabrica=None):
        if fabrica is None:
            fabrica = (lambda: servicio) if servicio is not None else None
        t = P.PestanaLotes(self.app, self.marco, fabrica_servicio=fabrica)
        self.pestanas.append(t)
        self.raiz.update()
        return t

    def bombear(self, condicion, limite=60):
        """Procesa eventos de la ventana hasta que la condición se cumpla (o se acabe el tiempo)."""
        t0 = time.monotonic()
        while time.monotonic() - t0 < limite:
            self.raiz.update()
            if condicion():
                return True
            time.sleep(0.02)
        return False

    @staticmethod
    def sha(ruta):
        with open(ruta, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()


class PruebasConstruccion(BasePantalla):
    def test_construir_la_pestana_no_crea_el_servicio_ni_la_base(self):
        llamadas = []
        t = self.pestana(fabrica=lambda: llamadas.append(1) or ServicioFalso())
        self.assertIsNone(t.servicio)
        self.assertEqual(llamadas, [])
        t.al_mostrar()
        t.al_mostrar()
        self.assertEqual(llamadas, [1], "el servicio se crea una sola vez, al mostrarse")
        self.assertIsNotNone(t.servicio)

    def test_cerrar_cancela_la_actualizacion_periodica_de_la_tabla(self):
        t = self.pestana(ServicioFalso())
        programadas = self.raiz.tk.splitlist(self.raiz.tk.call("after", "info"))
        self.assertIn(t._tic_id, programadas, "mientras la pestaña vive, la tabla se actualiza sola")
        t.cerrar()
        programadas = self.raiz.tk.splitlist(self.raiz.tk.call("after", "info"))
        self.assertNotIn(t._tic_id, programadas, "al cerrar ya no queda nada programado en Tk")

    def test_si_el_motor_no_arranca_se_explica_y_no_se_reintenta_sin_fin(self):
        intentos = []

        def fabrica():
            intentos.append(1)
            raise RuntimeError("no hay permiso en la carpeta de datos")
        t = self.pestana(fabrica=fabrica)
        t.al_mostrar()
        t.al_mostrar()
        self.assertEqual(len(intentos), 1)
        self.assertIn("No se pudo iniciar el motor de lotes", t.var_estado.get())
        self.assertIn("no hay permiso", t.var_estado.get())
        self.assertTrue(any("no hay permiso" in e for e in self.app.errores), "queda en el registro de errores")
        t.agregar_origen(self.dir)
        t.crear_trabajo()
        self.assertTrue(self.cajas.avisos and "no está disponible" in self.cajas.avisos[-1])
        self.assertTrue(all(b.instate(["disabled"]) for b in t.botones.values()))

    def test_si_arranca_tras_un_cierre_brusco_avisa_de_lo_recuperado(self):
        s = ServicioFalso()
        s.info_recuperacion = {"trabajos_pausados": 1, "confirmaciones_completadas": 2, "confirmaciones_perdidas": 0}
        t = self.pestana(s)
        t.al_mostrar()
        self.assertIn("1 trabajo(s) se interrumpieron y quedaron en pausa", t.var_estado.get())
        self.assertIn("2 resultado(s)", t.var_estado.get())
        self.assertIn("originales no se tocaron", t.var_estado.get())

    def test_cada_operacion_construye_sus_campos_y_las_contrasenas_van_ocultas(self):
        t = self.pestana(ServicioFalso())
        for op in C.OPERACIONES_UI:
            t.var_op.set(op["titulo"])
            t._cambiar_operacion()
            self.assertEqual(set(t._vars_campos), {c["clave"] for c in P.OPERACIONES_FORMULARIO[op["clave"]]}, op)
        t.var_op.set("Proteger con contraseña")
        t._cambiar_operacion()
        for k in ("clave", "clave2", "clave_duenio"):
            self.assertEqual(str(getattr(t, f"campo_{k}").cget("show")), "•")
        self.assertEqual(t.app.cfg["lotes"]["operacion"], "proteger")

    def test_los_tipos_de_archivo_dependen_de_la_operacion(self):
        t = self.pestana(ServicioFalso())
        t.var_op.set("Comprimir PDF")
        t._cambiar_operacion()
        self.assertEqual([k for k, v in t.var_tipos.items() if v.get()], ["pdf"])
        self.assertTrue(t.chk_tipos["word"].instate(["disabled"]))
        t.var_op.set("Convertir a PDF")
        t._cambiar_operacion()
        self.assertEqual([k for k, v in t.var_tipos.items() if v.get()], ["word", "excel", "powerpoint", "imagenes"])
        t.var_op.set("Organizar / renombrar copias")
        t._cambiar_operacion()
        self.assertTrue(t.var_todos.get())
        self.assertTrue(t.chk_tipos["pdf"].instate(["disabled"]))
        t.var_todos.set(False)
        t._tipos_estado()
        self.assertFalse(t.chk_tipos["pdf"].instate(["disabled"]))

    def test_dividir_cambia_el_valor_y_lo_bloquea_si_no_hace_falta(self):
        t = self.pestana(ServicioFalso())
        t.var_op.set("Dividir PDF")
        t._cambiar_operacion()
        self.assertEqual(t.valores_formulario()["valor"], "5")
        t._vars_campos["modo"].set("Partes de un tamaño máximo")
        t._modo_dividir_cambio(cambio=True)
        self.assertEqual((t.valores_formulario()["modo"], t.valores_formulario()["valor"]), ("tamano", "10"))
        t._vars_campos["modo"].set("Una página por archivo")
        t._modo_dividir_cambio(cambio=True)
        self.assertEqual(str(t.campo_valor.cget("state")), "disabled")

    def test_agregar_y_quitar_documentos_sin_repetir(self):
        t = self.pestana(ServicioFalso())
        carpeta = self.ruta("docs")
        os.makedirs(carpeta)
        self.assertTrue(t.agregar_origen(carpeta))
        self.assertFalse(t.agregar_origen(carpeta), "la misma carpeta no se agrega dos veces")
        self.assertFalse(t.agregar_origen(self.ruta("no_existe")))
        self.assertEqual(len(t.origenes), 1)
        t.lista.selection_set(0)
        t.quitar_origenes()
        self.assertEqual((t.origenes, t.lista.size()), ([], 0))

    def test_se_puede_arrastrar_y_soltar_sobre_la_lista(self):
        t = self.pestana(ServicioFalso())
        self.assertEqual(len(self.app.drops), 1)
        widgets, funcion = self.app.drops[0]
        self.assertIn(t.lista, widgets)
        a = self.ruta("a.pdf")
        crear_pdf(a, 1)
        funcion(mock.Mock(data="{" + a + "}"))
        self.assertEqual(t.origenes, [a])


class PruebasBotones(BasePantalla):
    def con_fila(self, **kw):
        s = ServicioFalso()
        s.filas = [fila(**kw)]
        t = self.pestana(s)
        t.al_mostrar()
        t.arbol.selection_set("1")
        self.raiz.update()
        t._actualizar_botones()
        return t, s

    def activos(self, t):
        return {k for k, b in t.botones.items() if not b.instate(["disabled"])}

    def test_que_botones_estan_activos_segun_el_estado(self):
        casos = [
            (dict(estado="en_curso"), {"pausar", "cancelar", "abrir"}),
            (dict(estado="en_curso", pausando=True), {"reanudar", "cancelar", "abrir"}),
            (dict(estado="listo"), {"pausar", "cancelar", "abrir"}),
            (dict(estado="pausado", error=2), {"reanudar", "cancelar", "reintentar", "errores", "abrir"}),
            (dict(estado="terminado", ok=10), {"abrir", "quitar", "quitar_fin"}),
            (dict(estado="terminado", ok=8, error=2), {"reintentar", "errores", "abrir", "quitar", "quitar_fin"}),
            (dict(estado="cancelado", ok=3, error=1), {"reintentar", "errores", "abrir", "quitar", "quitar_fin"}),
            (dict(estado="cancelando"), {"abrir"}),
        ]
        for kw, esperado in casos:
            with self.subTest(kw):
                t, _ = self.con_fila(**kw)
                self.assertEqual(self.activos(t), esperado)
                self.pestanas.remove(t)
                t.cerrar()
                t.padre.winfo_children()
                for w in self.marco.winfo_children():
                    w.destroy()

    def test_sin_seleccion_solo_queda_quitar_terminados(self):
        s = ServicioFalso()
        s.filas = [fila(estado="terminado", ok=10)]
        t = self.pestana(s)
        t.al_mostrar()
        self.assertEqual(self.activos(t), {"quitar_fin"})

    def test_la_tabla_muestra_estado_progreso_y_conteos(self):
        s = ServicioFalso()
        s.filas = [fila(id=4, estado="en_curso", ok=3, error=1, omitido=2, total=1500, fraccion=0.376,
                        nombre="Facturas 2025")]
        t = self.pestana(s)
        t.al_mostrar()
        self.assertEqual(t.arbol.item("4", "values"), ("Facturas 2025", "Comprimir PDF", "En curso", "37 %",
                                                       "6 de 1.500", "1", "2"))

    def test_pausar_y_cancelar_llaman_al_servicio_con_el_trabajo_elegido(self):
        t, s = self.con_fila(estado="en_curso")
        t.pausar()
        self.assertIn(("pausar", 1), s.llamadas)
        self.cajas.responde_si = False
        t.cancelar()
        self.assertNotIn(("cancelar", 1), s.llamadas, "si el usuario dice que no, no se cancela")
        self.assertTrue(self.cajas.preguntas)
        self.cajas.responde_si = True
        t.cancelar()
        self.assertIn(("cancelar", 1), s.llamadas)

    def test_reanudar_pide_la_contrasena_si_el_motor_la_olvido(self):
        t, s = self.con_fila(estado="pausado", operacion="desbloquear")
        s.faltantes = ["clave"]
        self.cajas.respuestas_clave = ["abc123"]
        t.reanudar()
        self.assertEqual(self.cajas.claves[0][1], "•", "la contraseña se escribe oculta")
        self.assertIn(("secretos", 1, {"clave": "abc123"}), s.llamadas)
        self.assertIn(("reanudar", 1), s.llamadas)
        self.assertLess(s.llamadas.index(("secretos", 1, {"clave": "abc123"})), s.llamadas.index(("reanudar", 1)))

    def test_si_el_usuario_no_da_la_contrasena_no_se_reanuda(self):
        t, s = self.con_fila(estado="pausado", operacion="desbloquear")
        s.faltantes = ["clave"]
        t.reanudar()                       # askstring devuelve None
        self.assertFalse([x for x in s.llamadas if x[0] in ("reanudar", "secretos")])

    def test_proteger_pide_la_contrasena_dos_veces_y_exige_que_coincidan(self):
        t, s = self.con_fila(estado="pausado", operacion="proteger")
        s.faltantes = ["clave"]
        self.cajas.respuestas_clave = ["uno", "otra"]
        t.reanudar()
        self.assertEqual(len(self.cajas.claves), 2)
        self.assertTrue(self.cajas.avisos and "no coinciden" in self.cajas.avisos[-1])
        self.assertFalse([x for x in s.llamadas if x[0] in ("reanudar", "secretos")])
        self.cajas.respuestas_clave = ["uno", "uno"]
        t.reanudar()
        self.assertIn(("reanudar", 1), s.llamadas)

    def test_reintentar_y_quitar(self):
        t, s = self.con_fila(estado="terminado", ok=8, error=2)
        t.reintentar()
        self.assertIn(("reintentar", 1), s.llamadas)
        t.quitar()
        self.assertIn(("quitar", 1), s.llamadas)
        self.assertIn("No se borró ningún documento", t.var_estado.get())

    def test_quitar_terminados_solo_quita_los_finalizados(self):
        s = ServicioFalso()
        s.filas = [fila(id=1, estado="terminado", ok=1), fila(id=2, estado="en_curso"),
                   fila(id=3, estado="cancelado")]
        t = self.pestana(s)
        t.al_mostrar()
        t.quitar_terminados()
        quitados = sorted(x[1] for x in s.llamadas if x[0] == "quitar")
        self.assertEqual(quitados, [1, 3])

    def test_un_error_del_servicio_se_muestra_como_aviso(self):
        t, s = self.con_fila(estado="pausado", error=1)

        def falla(tid, *a):
            raise C.ErrorServicio("Este trabajo necesita su contraseña.")
        s.reanudar = falla
        t.reanudar()
        self.assertIn("necesita su contraseña", self.cajas.avisos[-1])

    def test_ver_errores_abre_una_ventana_con_los_archivos_y_el_motivo(self):
        t, s = self.con_fila(estado="terminado", ok=8, error=2)
        s.lista_errores = [{"tarea": 5, "rutas": ["/x/a.pdf"], "archivos": ["a.pdf"], "codigo": "con_clave",
                            "mensaje": "tiene contraseña", "intentos": 1},
                           {"tarea": 6, "rutas": ["/x/b.pdf"], "archivos": ["b.pdf"], "codigo": "invalido",
                            "mensaje": "dañado", "intentos": 2}]
        t.ver_errores()
        self.raiz.update()
        ventana = t._ventana_errores
        arboles = [w for w in ventana.winfo_children() if isinstance(w, ttk.Treeview)]
        filas = [arboles[0].item(i, "values") for i in arboles[0].get_children()]
        self.assertEqual(filas, [("a.pdf", "tiene contraseña", "1"), ("b.pdf", "dañado", "2")])
        ventana.destroy()

    def test_abrir_resultados_avisa_si_la_carpeta_no_existe_y_abre_si_existe(self):
        t, s = self.con_fila(estado="terminado", ok=1, salida=self.ruta("no_hay"))
        with mock.patch.object(P, "_abrir") as abrir:
            t.abrir_resultados()
            abrir.assert_not_called()
            self.assertIn("Todavía no existe", self.cajas.avisos[-1])
            os.makedirs(self.ruta("hay"))
            s.filas[0]["carpeta_salida"] = self.ruta("hay")
            t._refrescar()
            t.abrir_resultados()
            abrir.assert_called_once_with(self.ruta("hay"))


class PruebasRecursos(BasePantalla):
    def test_se_muestran_los_valores_del_motor_y_los_cambios_se_aplican_y_recuerdan(self):
        s = ServicioFalso()
        t = self.pestana(s)
        t.al_mostrar()
        self.assertEqual((t.var_procesos.get(), t.var_memoria.get()), ("2", "4000"))
        t.var_procesos.set("3")
        t.var_memoria.set("6000")
        t._aplicar_recursos()
        self.assertEqual(s.llamadas[-1], ("configurar", {"trabajadores": 3, "presupuesto_mb": 6000}))
        self.assertEqual((self.app.cfg["lotes"]["trabajadores"], self.app.cfg["lotes"]["memoria_mb"]), (3, 6000))

    def test_un_valor_rechazado_por_el_motor_se_restaura_con_un_mensaje(self):
        s = ServicioFalso()
        t = self.pestana(s)
        t.al_mostrar()
        t.var_procesos.set("9")
        t._aplicar_recursos()
        self.assertEqual(t.var_procesos.get(), "2")
        self.assertIn("no puede ser mayor", t.var_estado.get())
        t.var_procesos.set("abc")
        t._aplicar_recursos()
        self.assertEqual(t.var_procesos.get(), "2")
        self.assertIn("números enteros", t.var_estado.get())

    def test_lo_recordado_se_aplica_la_primera_vez_que_arranca_el_motor(self):
        self.app.cfg["lotes"] = {"trabajadores": 3, "memoria_mb": 5000}
        s = ServicioFalso()
        t = self.pestana(s)
        t.al_mostrar()
        self.assertEqual(s.llamadas[0], ("configurar", {"trabajadores": 3, "presupuesto_mb": 5000}))


class PruebasCreacion(BasePantalla):
    def preparar(self, s=None, op="Comprimir PDF"):
        s = s or ServicioFalso()
        t = self.pestana(s)
        t.al_mostrar()
        t.var_op.set(op)
        t._cambiar_operacion()
        self.origen = self.ruta("origen")
        os.makedirs(self.origen, exist_ok=True)
        t.agregar_origen(self.origen)
        t.var_salida.set(self.ruta("salida"))
        return t, s

    def test_sin_documentos_o_con_filtros_malos_avisa_y_no_crea_nada(self):
        s = ServicioFalso()
        t = self.pestana(s)
        t.al_mostrar()
        t.var_salida.set(self.ruta("salida"))
        t.crear_trabajo()
        self.assertIn("al menos una carpeta o archivo", self.cajas.avisos[-1])
        t.agregar_origen(self.dir)
        t.var_tam_min.set("abc")
        t.crear_trabajo()
        self.assertIn("tamaño", self.cajas.avisos[-1].lower())
        t.var_tam_min.set("")
        t.var_desde.set("ayer")
        t.crear_trabajo()
        self.assertIn("fecha", self.cajas.avisos[-1].lower())
        self.assertFalse([x for x in s.llamadas if x[0] == "crear"])

    def test_proteger_con_claves_distintas_avisa_y_no_crea(self):
        t, s = self.preparar(op="Proteger con contraseña")
        t._vars_campos["clave"].set("uno")
        t._vars_campos["clave2"].set("dos")
        t.crear_trabajo()
        self.assertIn("no coinciden", self.cajas.avisos[-1])
        self.assertFalse([x for x in s.llamadas if x[0] == "crear"])

    def test_se_envian_al_servicio_filtros_opciones_y_secretos_por_separado(self):
        t, s = self.preparar(op="Proteger con contraseña")
        t._vars_campos["clave"].set("secreto123")
        t._vars_campos["clave2"].set("secreto123")
        t.var_tam_max.set("20")
        t.var_incluir.set("factura")
        t.var_nombre.set("Mi trabajo")
        t.crear_trabajo()
        self.assertTrue(self.bombear(lambda: any(x[0] == "crear" for x in s.llamadas)))
        _, nombre, op, opciones, salida, origenes, filtros, secretos = [x for x in s.llamadas if x[0] == "crear"][0]
        self.assertEqual((nombre, op, salida, origenes), ("Mi trabajo", "proteger", self.ruta("salida"),
                                                          [self.origen]))
        self.assertEqual(secretos, {"clave": "secreto123"})
        self.assertNotIn("secreto123", json.dumps(opciones))
        self.assertEqual((filtros["extensiones"], filtros["tam_max"], filtros["incluir"]),
                         ([".pdf"], 20 * 1024 * 1024, ["*factura*"]))
        self.assertNotIn("secreto123", json.dumps(self.app.cfg), "la contraseña no se recuerda en la configuración")
        self.assertTrue(self.bombear(lambda: t._ocupado is None))
        self.assertEqual((t._vars_campos["clave"].get(), t._vars_campos["clave2"].get()), ("", ""),
                         "tras crear el trabajo los campos de contraseña se vacían")
        self.assertIn("Trabajo creado con 3 archivos", t.var_estado.get())

    def test_el_trabajo_nuevo_aparece_en_la_tabla_y_queda_seleccionado(self):
        s = ServicioFalso()
        s.agrega_fila_al_crear = True
        s.filas = [fila(id=7, nombre="Otro trabajo", estado="terminado", ok=2, total=2)]
        t, _ = self.preparar(s)
        t.var_nombre.set("Recién creado")
        t.crear_trabajo()
        self.assertTrue(self.bombear(lambda: t._ocupado is None and "1" in t.arbol.get_children()))
        self.assertEqual(t.arbol.selection(), ("1",))
        self.assertEqual(t.arbol.item("1", "values")[:3], ("Recién creado", "Comprimir PDF", "En cola"))
        self.assertEqual(t.var_nombre.get(), "", "el nombre se vacía para el próximo trabajo")

    def test_se_recuerdan_carpeta_de_resultados_y_politica_pero_no_los_documentos(self):
        t, s = self.preparar()
        t.var_politica.set("omitir")
        t.crear_trabajo()
        self.assertTrue(self.bombear(lambda: t._ocupado is None))
        self.assertEqual((self.app.cfg["lotes"]["salida"], self.app.cfg["lotes"]["politica"]),
                         (self.ruta("salida"), "omitir"))
        self.assertNotIn(self.origen, json.dumps(self.app.cfg))

    def test_mientras_importa_se_puede_cancelar_y_no_queda_ningun_trabajo(self):
        s = ServicioFalso()
        s.bloqueo_crear = True
        t, _ = self.preparar(s)
        t.crear_trabajo()
        self.assertEqual(t._ocupado, "importando")
        self.assertTrue(self.bombear(lambda: t.btn_cancelar_import.winfo_ismapped()))
        self.assertTrue(t.btn_analizar.instate(["disabled"]))
        n = len(s.llamadas)
        t.crear_trabajo()                                  # un segundo clic mientras importa no hace nada
        self.assertEqual(len(s.llamadas), n)
        t.cancelar_importacion()
        self.assertTrue(self.bombear(lambda: t._ocupado is None))
        self.assertIn("Se canceló la importación", t.var_estado.get())
        self.assertFalse(t.btn_cancelar_import.winfo_ismapped())
        self.assertFalse(t.btn_analizar.instate(["disabled"]))

    def test_un_error_del_servicio_en_el_hilo_llega_como_aviso(self):
        s = ServicioFalso()

        def crear(*a, **k):
            raise C.ErrorServicio("La carpeta de resultados debe estar FUERA de las carpetas de origen.")
        s.crear_trabajo = crear
        t, _ = self.preparar(s)
        t.crear_trabajo()
        self.assertTrue(self.bombear(lambda: t._ocupado is None and self.cajas.avisos))
        self.assertIn("FUERA de las carpetas de origen", self.cajas.avisos[-1])

    def test_un_fallo_inesperado_en_el_hilo_se_registra_y_se_muestra_sin_cerrar_el_programa(self):
        s = ServicioFalso()

        def crear(*a, **k):
            raise KeyError("algo raro")
        s.crear_trabajo = crear
        t, _ = self.preparar(s)
        t.crear_trabajo()
        self.assertTrue(self.bombear(lambda: t._ocupado is None and self.cajas.errores))
        self.assertIn("algo raro", self.cajas.errores[-1])
        self.assertTrue(any("algo raro" in e for e in self.app.errores))

    def test_analizar_muestra_cuantos_archivos_se_procesarian(self):
        t, s = self.preparar()
        t.analizar()
        self.assertTrue(self.bombear(lambda: t._ocupado is None and "Se procesarían" in t.var_analisis.get()))
        self.assertEqual(t.var_analisis.get(), "Se procesarían 7 archivos (2,0 KB) en 1 carpeta. "
                                               "Descartados: 2 por su tipo.")

    def test_cerrar_apaga_el_servicio_y_cancela_lo_que_se_estaba_importando(self):
        s = ServicioFalso()
        s.bloqueo_crear = True
        t, _ = self.preparar(s)
        t.crear_trabajo()
        self.assertTrue(t.hay_trabajo_en_marcha())
        t.cerrar()
        self.assertTrue(s.apagado)
        self.assertFalse(t._hilo is not None and t._hilo.is_alive())

    def test_hay_trabajo_en_marcha_refleja_al_servicio(self):
        s = ServicioFalso()
        t = self.pestana(s)
        self.assertFalse(t.hay_trabajo_en_marcha())
        t.al_mostrar()
        s.en_marcha = True
        self.assertTrue(t.hay_trabajo_en_marcha())


class PruebasDePuntaAPunta(BasePantalla):
    """Servicio, motor y trabajadores REALES, con PDFs reales."""

    def setUp(self):
        super().setUp()
        import lotes_servicio as V
        self.V = V
        self.datos = self.ruta("datos")
        self.origen = self.ruta("origen")
        self.salida = self.ruta("salida")

    def fabrica(self):
        return lambda: self.V.Servicio(self.datos, config=CFG)

    def test_comprimir_una_carpeta_de_pdf_desde_la_pantalla(self):
        originales = {}
        for i in range(6):
            ruta = self.ruta("origen", "sub" if i % 2 else "", f"doc{i}.pdf")
            crear_pdf(ruta, 2, f"Documento {i}")
            originales[ruta] = self.sha(ruta)
        t = self.pestana(fabrica=self.fabrica())
        t.al_mostrar()
        t.var_op.set("Comprimir PDF")
        t._cambiar_operacion()
        t.agregar_origen(self.origen)
        t.var_salida.set(self.salida)
        t.var_nombre.set("Prueba real")
        t.crear_trabajo()
        self.assertTrue(self.bombear(lambda: t.arbol.get_children() and t.arbol.item(t.arbol.get_children()[0],
                                                                                     "values")[2].startswith("Terminado"),
                                     limite=120), t.var_estado.get() + str(self.cajas.avisos))
        iid = t.arbol.get_children()[0]
        valores = t.arbol.item(iid, "values")
        self.assertEqual((valores[0], valores[2], valores[3], valores[4], valores[5], valores[6]),
                         ("Prueba real", "Terminado", "100 %", "6 de 6", "0", "0"))
        salidas = []
        for raiz, dirs, archivos in os.walk(self.salida):
            self.assertFalse(any("pendiente" in d for d in dirs), "no queda carpeta de preparación")
            salidas += [os.path.join(raiz, a) for a in archivos]
        self.assertEqual(len(salidas), 6)
        self.assertEqual({self.sha(r): 1 for r in originales}.keys(), set(originales.values()),
                         "los originales quedan intactos")
        for ruta, huella in originales.items():
            self.assertEqual(self.sha(ruta), huella)
        # Los botones de un trabajo terminado
        t.arbol.selection_set(iid)
        self.raiz.update()
        t._actualizar_botones()
        self.assertFalse(t.botones["quitar"].instate(["disabled"]))
        self.assertTrue(t.botones["pausar"].instate(["disabled"]))
        t.quitar()
        self.assertEqual(t.arbol.get_children(), ())
        self.assertEqual(t.servicio.resumen_trabajos(), [])
        self.assertEqual(len([r for r in salidas if os.path.exists(r)]), 6, "quitar de la lista no borra resultados")

    def test_el_trabajo_sigue_en_la_lista_al_reabrir_el_programa(self):
        """Lo creado antes de cerrar sigue en la lista al volver a abrir (persistencia real en SQLite)."""
        for i in range(4):
            crear_pdf(self.ruta("origen", f"d{i}.pdf"), 1)
        t = self.pestana(fabrica=self.fabrica())
        t.al_mostrar()
        t.agregar_origen(self.origen)
        t.var_salida.set(self.salida)
        t.var_nombre.set("Persistente")
        t.servicio.configurar(trabajadores=1)
        t.crear_trabajo()
        self.assertTrue(self.bombear(lambda: t.arbol.get_children(), limite=60))
        t.cerrar()                      # cierra el programa (lo que esté en curso queda en pausa)
        t.servicio.apagar()
        t2 = self.pestana(fabrica=self.fabrica())
        t2.al_mostrar()
        self.assertTrue(self.bombear(lambda: t2.arbol.get_children(), limite=30))
        nombres = [t2.arbol.item(i, "values")[0] for i in t2.arbol.get_children()]
        self.assertEqual(nombres, ["Persistente"])


if __name__ == "__main__":
    unittest.main()
