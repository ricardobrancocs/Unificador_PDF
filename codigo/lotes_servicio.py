"""
Capa «servicio» del motor masivo: lo que usa la pestaña Lotes (y lo que se puede probar sin tkinter).

Une la base de datos local, la importación de archivos y el supervisor, y se encarga de las comprobaciones que
protegen al usuario ANTES de empezar:
  · la carpeta de resultados tiene que estar fuera de las carpetas de origen (si no, el programa volvería a procesar
    sus propios resultados) y debe poder escribirse;
  · las opciones de cada operación se validan con mensajes claros en español;
  · las contraseñas se entregan al motor solo en memoria (nunca se escriben en la base ni en archivos);
  · un trabajo sin archivos, o cuya importación se canceló, no deja nada a medias.
"""
import os
import time

import lotes_cola as C
import lotes_db as L
import lotes_importar as I
import lotes_recursos as R
from lotes_catalogo import (CLAVES_OPERACIONES, DEFECTO_UNIR_MAX_ARCHIVOS, IDIOMAS_OCR, MAX_UNIR, MODOS_DIVIDIR,  # noqa: F401
                            NOMBRE_CARPETA, OPERACIONES_UI, PRECISIONES_OCR, ErrorServicio, ImportacionCancelada,
                            carpeta_datos_defecto, extensiones_para, texto_descartes, validar_destino,
                            validar_opciones)

# ---------------------------------------------------------------------------- servicio
class Servicio:
    def __init__(self, carpeta_datos=None, al_evento=None, config=None, extra_modulo=None, extra_ruta=None,
                 secretos_extra=None, operaciones_extra=()):
        self._operaciones_extra = tuple(operaciones_extra)
        self.carpeta = os.path.abspath(carpeta_datos or carpeta_datos_defecto())
        os.makedirs(self.carpeta, exist_ok=True)
        self.base = L.BaseLotes(os.path.join(self.carpeta, "lotes.db"))
        self.motor = C.Motor(self.base, config, al_evento=al_evento, extra_modulo=extra_modulo,
                             extra_ruta=extra_ruta, ruta_logs=os.path.join(self.carpeta, "registros"),
                             secretos_extra=secretos_extra)
        self.info_recuperacion = None
        self._apagado = False

    def iniciar(self):
        """Pone en orden lo que dejó un cierre anterior y arranca el motor."""
        self.info_recuperacion = self.motor.recuperar()
        self.motor.iniciar()
        return self.info_recuperacion

    def apagar(self):
        """Cierra el motor (lo que estaba en curso queda en pausa) y la base. Se puede llamar varias veces."""
        if self._apagado:
            return
        self._apagado = True
        self.motor.detener()
        self.base.cerrar()

    def hay_trabajo_en_marcha(self):
        return any(t["estado"] in (L.T_EN_CURSO, L.T_CANCELANDO, L.T_LISTO) for t in self.base.trabajos())

    # ------------------------------------------------------------------ importar y crear
    def analizar(self, origenes, filtros=None, cancelar=None, emitir=None):
        """Cuenta lo que se importaría, sin guardar nada."""
        return I.analizar(origenes, I.normalizar_filtros(filtros or {}), cancelar, emitir)

    def crear_trabajo(self, nombre, operacion, opciones, carpeta_salida, origenes, filtros=None, secretos=None,
                      cancelar=None, emitir=None, empezar=True):
        """Valida, crea el trabajo, importa los archivos (se puede cancelar) y, si se pide, lo pone en la cola."""
        filtros = I.normalizar_filtros(filtros or {})
        origenes = [o for o in origenes if o]
        if not origenes:
            raise ErrorServicio("Agrega al menos una carpeta o archivo.")
        faltan = [o for o in origenes if not os.path.exists(o)]
        if faltan:
            raise ErrorServicio(f"No se encuentra: {faltan[0]}")
        validar_opciones(operacion, opciones, secretos, self._operaciones_extra)
        salida = validar_destino(carpeta_salida, origenes, filtros["subcarpetas"])
        tid = self.base.crear_trabajo(nombre or self._nombre_automatico(operacion), operacion, opciones, salida)
        try:
            resumen = I.importar(self.base, tid, origenes, filtros, cancelar, emitir)
            if resumen["cancelado"]:
                raise ImportacionCancelada("Se canceló la importación; no se creó ningún trabajo.")
            if resumen["nuevos"] == 0:
                raise ErrorServicio(self._mensaje_sin_archivos(resumen))
            if secretos:
                self.motor.definir_secretos(tid, secretos)
            if empezar:
                self.motor.encolar(tid)
        except BaseException:
            try:
                self.base.borrar_trabajo(tid)
            except L.ErrorBase:
                pass
            raise
        return {"trabajo_id": tid, "importados": resumen["nuevos"], "repetidos": resumen["repetidos"],
                "resumen": resumen}

    @staticmethod
    def _nombre_automatico(operacion):
        titulo = next((o["titulo"] for o in OPERACIONES_UI if o["clave"] == operacion), operacion)
        return f"{titulo} · {time.strftime('%Y-%m-%d %H:%M')}"

    @staticmethod
    def _mensaje_sin_archivos(resumen):
        texto = "No se encontró ningún archivo que cumpla los filtros."
        if any(resumen["descartados"].values()):
            texto += " Se descartaron: " + texto_descartes(resumen["descartados"]) + "."
        if resumen["n_sin_acceso"]:
            texto += f" No se pudo leer {resumen['n_sin_acceso']} carpeta(s) o archivo(s)."
        return texto

    # ------------------------------------------------------------------ control
    def pausar(self, tid):
        return self.motor.pausar(tid)

    def reanudar(self, tid):
        return self._traducir(self.motor.reanudar, tid)

    def cancelar(self, tid):
        return self.motor.cancelar(tid)

    def reintentar(self, tid, incluir_omitidos=False):
        return self._traducir(self.motor.reintentar, tid, incluir_omitidos)

    def definir_secretos(self, tid, secretos):
        try:
            self.motor.definir_secretos(tid, secretos)
        except ValueError as e:
            raise ErrorServicio(str(e)) from None

    def secretos_faltantes(self, tid):
        return self.motor.secretos_faltantes(tid)

    def quitar_trabajo(self, tid):
        try:
            self.base.borrar_trabajo(tid)
        except L.ErrorBase as e:
            raise ErrorServicio(str(e)) from None

    def borrar_historial(self):
        return self.base.borrar_historial()

    def configurar(self, **cambios):
        """Cambia procesos en paralelo, memoria, etc. El tope por proceso se recalcula solo (reparto de la memoria
        entre los procesos, mínimo 512 MB y nunca más que el total) salvo que se indique."""
        try:
            if ("trabajadores" in cambios or "presupuesto_mb" in cambios) and "limite_proceso_mb" not in cambios:
                n = int(cambios.get("trabajadores", self.motor.cfg["trabajadores"]))
                total = int(cambios.get("presupuesto_mb", self.motor.cfg["presupuesto_mb"]))
                if n >= 1:
                    cambios["limite_proceso_mb"] = min(total, max(512, total // n))
            self.motor.configurar(**cambios)
        except ValueError as e:
            raise ErrorServicio(str(e)) from None

    @staticmethod
    def _traducir(funcion, *args):
        try:
            return funcion(*args)
        except ValueError as e:
            raise ErrorServicio(str(e)) from None

    # ------------------------------------------------------------------ consulta
    def resumen_trabajos(self):
        filas = []
        for t in self.base.trabajos():
            c = self.base.contadores(t["id"])
            vivo = self.motor.estado(t["id"])
            hechas = c[L.K_OK] + c[L.K_ERROR] + c[L.K_OMITIDO] + c[L.K_CANCELADO]
            if vivo is not None and t["estado"] == vivo["estado"]:
                fraccion = vivo["fraccion"]
            else:
                fraccion = (hechas / c["total"]) if c["total"] else (1.0 if t["estado"] in L.ESTADOS_FINALES else 0.0)
            filas.append({"id": t["id"], "nombre": t["nombre"], "operacion": t["operacion"], "estado": t["estado"],
                          "contadores": c, "fraccion": fraccion, "carpeta_salida": t["carpeta_salida"],
                          "creado": t["creado"], "terminado": t["terminado"],
                          "pausando": bool(vivo and vivo.get("pausando")),
                          "en_curso": (vivo or {}).get("en_curso", []) if t["estado"] == L.T_EN_CURSO else []})
        return filas

    def errores(self, tid, cuantas=200):
        """Las tareas con error de un trabajo: qué archivos, qué código y qué mensaje."""
        salida = []
        for t in self.base.lista_tareas(tid, L.K_ERROR, 0, cuantas):
            rutas = [a["ruta"] for a in t["archivos"]]
            salida.append({"tarea": t["id"], "rutas": rutas, "archivos": [os.path.basename(r) for r in rutas],
                           "codigo": t["codigo"], "mensaje": t["error"] or "", "intentos": t["intentos"]})
        return salida

    def estado_recursos(self):
        return {"nucleos": R.nucleos(), "memoria_libre_mb": R.memoria_libre_mb(), "config": dict(self.motor.cfg)}
