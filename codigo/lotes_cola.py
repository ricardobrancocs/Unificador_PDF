"""
SUPERVISOR del motor masivo: cola persistente de trabajos, pool de procesos trabajadores y recuperación.

Qué hace (todo en UN hilo, el único que escribe en la base de datos):
  · Toma las tareas pendientes de la base, de a pocas, y las reparte entre procesos trabajadores
    (lotes_trabajador.py) respetando los límites: número de procesos, memoria estimada (`Admision`), una sola
    conversión de LibreOffice a la vez, tiempo máximo por tarea y memoria máxima por proceso.
  · Cada resultado se escribe primero en una carpeta de preparación y solo después de verificarlo se mueve a su
    destino SIN pisar nada (lotes_salida). Si algo falla antes, la carpeta del usuario queda como estaba.
  · Pausar / reanudar / cancelar / reintentar: el estado vive en SQLite, así que sobrevive a un cierre del programa.
  · Si un trabajador muere (o lo detiene el vigilante por tiempo o memoria) la tarea se reintenta o termina en error
    con un motivo claro; un documento que mata siempre al proceso no puede quedar en bucle.
  · Al abrir el programa, `recuperar()` devuelve a la cola lo que quedó a medias, completa las confirmaciones que
    se interrumpieron y limpia las carpetas de preparación.

Uso:
    motor = Motor(base, config, al_evento=callback)      # no lanza nada todavía
    motor.recuperar()                                    # solo al abrir el programa
    motor.iniciar()                                      # arranca el hilo supervisor
    motor.encolar(trabajo_id); motor.pausar(...); motor.cancelar(...); motor.reintentar(...)
    motor.detener()                                      # cierra procesos; lo que estaba en curso queda en pausa

`al_evento(dict)` se llama desde el hilo supervisor: la interfaz debe limitarse a encolar el dato y mostrarlo en su
propio hilo. Un error dentro del callback nunca detiene el motor.
"""
import collections
import errno
import json
import os
import queue
import subprocess
import sys
import threading
import time

import lotes_db as L
import lotes_recursos as R
import lotes_salida as S
from lotes_catalogo import DEFECTO_UNIR_MAX_ARCHIVOS

CARPETA = os.path.dirname(os.path.abspath(__file__))
TICK = 0.2                          # cada cuánto despierta el supervisor aunque no pase nada (vigilancia)
VENTANA_CANDIDATAS = 12             # cuántas tareas pendientes mira para elegir la que cabe
MUESTREO_MEMORIA_S = 0.25
ARRANQUE_MAX_S = 60                 # un trabajador que no avisa «listo» en este tiempo se considera caído
CIERRE_MAX_S = 5                    # un trabajador al que se pidió salir y no sale, se detiene
SIN_OFICINA = {"organizar", "renombrar"}    # solo copian archivos: no usan LibreOffice
MAX_PIDS_GUARDADOS = 200


# Contraseñas que acepta cada operación (True = obligatoria). Viven SOLO en memoria: nunca se escriben en la base.
SECRETOS_POR_OPERACION = {
    "proteger": {"clave": True, "clave_duenio": False},
    "desbloquear": {"clave": False},
}


class _Respuesta:
    def __init__(self):
        self.evento = threading.Event()
        self.valor = None
        self.error = None


class _EnCurso:
    """Lo que el supervisor sabe de la tarea que tiene un trabajador."""
    __slots__ = ("id", "trabajo_id", "prep", "estimado_mb", "oficina", "inicio_m", "fraccion", "texto", "archivo",
                 "cancelada_m", "politica")

    def __init__(self, tarea, prep, estimado_mb, oficina, archivo, politica):
        self.id, self.trabajo_id, self.prep = tarea["id"], tarea["trabajo_id"], prep
        self.estimado_mb, self.oficina, self.archivo, self.politica = estimado_mb, oficina, archivo, politica
        self.inicio_m = None            # se fija cuando el trabajador está listo (el arranque no cuenta)
        self.fraccion, self.texto, self.cancelada_m = 0.0, "", None


class _Trabajador:
    def __init__(self, proc, numero):
        self.proc, self.pid, self.numero = proc, proc.pid, numero
        self.estado = "arrancando"      # arrancando | libre | ocupado | cerrando | muerto
        self.listo = False
        self.tarea = None
        self.hechas = 0
        self.creado_m = time.monotonic()
        self.cierre_m = None


class Motor:
    def __init__(self, base, config=None, al_evento=None, extra_modulo=None, extra_ruta=None, python=None,
                 ruta_logs=None, secretos_extra=None):
        self.base = base
        self._declarados = {**SECRETOS_POR_OPERACION, **(secretos_extra or {})}
        self._secretos = {}                             # trabajo_id -> {nombre: contraseña}; solo en memoria
        self.cfg = {**R.configuracion_por_defecto(), **(config or {})}
        self._al_evento = al_evento
        self._extra_modulo, self._extra_ruta = extra_modulo, extra_ruta
        self._python = python or sys.executable
        self._ruta_logs = ruta_logs
        self._buzon = queue.Queue()
        self._hilo = None
        self._cerrojo = threading.Lock()                # protege la lista de trabajadores y el estado visible
        self._trabajadores = []
        self._numero = 0
        self._cola_trabajos = collections.deque()
        self._activo = None
        self._modo = None                               # corriendo | pausando | cancelando
        self._trabajo = None
        self._admision = R.Admision(self.cfg["presupuesto_mb"], self.cfg["margen_libre_mb"])
        self._oficina = 0
        self._job = None
        self._ultimo_emit = 0.0
        self._sucio = False
        self._ultimo_muestreo = 0.0
        self._ultimas = {}                              # trabajo_id -> último evento emitido
        self.estadisticas = {"tareas_enviadas": 0, "max_simultaneas": 0, "max_oficina": 0,
                             "trabajadores_reemplazados": 0, "trabajadores_reciclados": 0, "pids_detenidos": [],
                             "pico_memoria_total_mb": 0.0, "errores_internos": 0}

    # ------------------------------------------------------------------ API pública
    def iniciar(self):
        if self._hilo is not None and self._hilo.is_alive():
            return
        self._job = R.crear_job(self.cfg["limite_proceso_mb"])
        self._hilo = threading.Thread(target=self._bucle, name="supervisor-lotes", daemon=True)
        self._hilo.start()

    LIMITES = {"trabajadores": (1, int), "presupuesto_mb": (50, int), "limite_proceso_mb": (50, int),
               "margen_libre_mb": (0, int), "tiempo_max_s": (1, float), "max_intentos": (1, int),
               "reciclar_cada": (1, int), "gracia_cancelar_s": (0, float)}

    def configurar(self, **cambios):
        """Cambia límites con el motor en marcha (surten efecto en las tareas que se repartan desde ahora)."""
        validos = {}
        for clave, valor in cambios.items():
            if clave not in self.LIMITES:
                raise ValueError(f"Opción desconocida: {clave!r}.")
            minimo, tipo = self.LIMITES[clave]
            try:
                valor = tipo(valor)
            except (TypeError, ValueError):
                raise ValueError(f"«{clave}» debe ser un número.") from None
            if valor < minimo:
                raise ValueError(f"«{clave}» no puede ser menor que {minimo}.")
            validos[clave] = valor
        self.cfg.update(validos)
        self._admision.presupuesto_mb = self.cfg["presupuesto_mb"]
        self._admision.margen_libre_mb = self.cfg["margen_libre_mb"]

    def definir_secretos(self, trabajo_id, secretos):
        """Entrega al motor las contraseñas de un trabajo. Solo quedan en memoria y se olvidan al terminar o cancelar."""
        t = self.base.trabajo(trabajo_id)
        if t is None:
            raise ValueError(f"No existe el trabajo {trabajo_id}.")
        declarados = self._declarados.get(t["operacion"], {})
        sobran = [k for k in secretos if k not in declarados]
        if sobran:
            raise ValueError(f"La operación «{t['operacion']}» no usa la opción {sobran[0]!r}.")
        self._secretos.setdefault(trabajo_id, {}).update({k: v for k, v in secretos.items() if v})

    def secretos_faltantes(self, trabajo_id):
        """Contraseñas obligatorias que todavía no se entregaron (la interfaz las pide antes de empezar)."""
        t = self.base.trabajo(trabajo_id)
        if t is None:
            return []
        puestos = self._secretos.get(trabajo_id, {})
        return [k for k, obligatoria in self._declarados.get(t["operacion"], {}).items()
                if obligatoria and not puestos.get(k)]

    def _exigir_secretos(self, trabajo_id):
        faltan = self.secretos_faltantes(trabajo_id)
        if faltan:
            raise ValueError("Este trabajo necesita su contraseña. Por seguridad no se guarda en el disco: "
                             "vuelve a escribirla para continuar.")

    def encolar(self, trabajo_id):
        """Crea las tareas del trabajo (si faltan) y lo pone en la cola: empieza cuando no haya otro en marcha."""
        return self._pedir("encolar", trabajo_id)

    def pausar(self, trabajo_id):
        """Deja de repartir tareas; las que ya están en un proceso terminan (no se pierde nada)."""
        return self._pedir("pausar", trabajo_id)

    def reanudar(self, trabajo_id):
        return self._pedir("reanudar", trabajo_id)

    def cancelar(self, trabajo_id):
        """Cancela lo pendiente y pide detenerse a lo que está en curso. No queda ningún resultado a medias."""
        return self._pedir("cancelar", trabajo_id)

    def reintentar(self, trabajo_id, incluir_omitidos=False):
        """Los errores y las tareas canceladas vuelven a la cola. Devuelve cuántas."""
        return self._pedir("reintentar", trabajo_id, incluir_omitidos)

    def detener(self):
        """Cierra el motor: mata a los trabajadores y deja en pausa lo que estaba en curso. Se puede llamar varias veces."""
        hilo = self._hilo
        if hilo is not None and hilo.is_alive():
            if threading.current_thread() is hilo:
                self._parar_solicitado = True
                return
            self._buzon.put(("detener",))
            hilo.join(40)
        self._liberar_job()

    def esperar(self, trabajo_id, timeout=None, estados=(L.T_TERMINADO, L.T_PAUSADO, L.T_CANCELADO)):
        """Espera a que el trabajo llegue a uno de esos estados. Devuelve el estado (o None si venció el tiempo)."""
        fin = None if timeout is None else time.monotonic() + timeout
        while True:
            t = self.base.trabajo(trabajo_id)
            if t is not None and t["estado"] in estados:
                return t["estado"]
            if fin is not None and time.monotonic() >= fin:
                return None
            time.sleep(0.05)

    def pids_trabajadores(self):
        with self._cerrojo:
            return [w.pid for w in self._trabajadores if w.estado != "muerto"]

    def estado(self, trabajo_id=None):
        """Último evento emitido (de un trabajo o de todos). Pensado para refrescar la interfaz."""
        with self._cerrojo:
            if trabajo_id is None:
                return dict(self._ultimas)
            return self._ultimas.get(trabajo_id)

    # ------------------------------------------------------------------ recuperación (al abrir el programa)
    def recuperar(self):
        """Pone en orden lo que dejó un cierre brusco. Solo antes de `iniciar()`."""
        if self._hilo is not None and self._hilo.is_alive():
            raise RuntimeError("`recuperar` se llama al abrir el programa, antes de iniciar el motor.")
        info = self.base.recuperar()
        completadas = perdidas = limpiadas = 0
        for t in info["confirmando"]:
            trabajo = self.base.trabajo(t["trabajo_id"])
            plan = t["salidas"]
            try:
                final = S.confirmar(plan)
            except (S.ResultadoPerdido, OSError) as e:
                S.revertir(plan)                                       # nada de resultados a medias
                self.base.terminar_tarea(t["id"], L.K_ERROR, codigo="resultado_perdido",
                                         error=f"Un cierre inesperado interrumpió el guardado: {e}")
                perdidas += 1
            else:
                self.base.terminar_tarea(t["id"], L.K_OK, salidas=[{"ruta": e["destino"], "bytes": e["bytes"]}
                                                                    for e in final])
                completadas += 1
            limpiadas += self._limpiar(S.ruta_preparacion(trabajo["carpeta_salida"], t["trabajo_id"], t["id"]))
        for ruta in info["preparaciones"]:
            limpiadas += self._limpiar(ruta)
        for trabajo in self.base.trabajos():                           # restos que no llegaron a anotarse
            if trabajo["estado"] in L.ESTADOS_FINALES:
                continue
            raiz = os.path.join(trabajo["carpeta_salida"], S.PREFIJO)
            try:
                nombres = os.listdir(raiz)
            except OSError:
                continue
            for nombre in nombres:
                if nombre.startswith(f"t{trabajo['id']}_"):
                    limpiadas += self._limpiar(os.path.join(raiz, nombre))
        for tid in info["trabajos_pausados"]:
            self._log(tid, "aviso", "El programa se cerró mientras este trabajo estaba en marcha; quedó en pausa.")
        return {"tareas_devueltas": info["tareas_devueltas"], "trabajos_pausados": info["trabajos_pausados"],
                "preparaciones_limpiadas": limpiadas, "confirmaciones_completadas": completadas,
                "confirmaciones_perdidas": perdidas}

    @staticmethod
    def _limpiar(ruta):
        if not ruta or not os.path.isdir(ruta):
            return 0
        try:
            S.limpiar_preparacion(ruta)
            return 1
        except (ValueError, OSError):
            return 0

    # ------------------------------------------------------------------ comunicación con el hilo supervisor
    def _pedir(self, nombre, *args):
        if self._hilo is None or not self._hilo.is_alive():
            raise RuntimeError("El motor no está iniciado.")
        if threading.current_thread() is self._hilo:                   # desde un callback: sin esperar a nadie
            return getattr(self, "_cmd_" + nombre)(*args)
        r = _Respuesta()
        self._buzon.put(("cmd", nombre, args, r))
        if not r.evento.wait(120):
            raise TimeoutError("El motor no respondió.")
        if r.error is not None:
            raise r.error
        return r.valor

    def _bucle(self):
        self._parar_solicitado = False
        while True:
            try:
                msg = self._buzon.get(timeout=TICK)
            except queue.Empty:
                msg = None
            try:
                if msg is not None:
                    if msg[0] == "detener":
                        break
                    self._manejar(msg)
                self._vigilar()
                self._avanzar()
                self._emitir()
            except Exception as e:                                     # el supervisor nunca debe morir
                self._interno(e)
                time.sleep(0.05)
            if self._parar_solicitado:
                break
        try:
            self._cerrar()
        except Exception as e:
            self._interno(e)

    def _manejar(self, msg):
        tipo = msg[0]
        if tipo == "cmd":
            _, nombre, args, r = msg
            try:
                r.valor = getattr(self, "_cmd_" + nombre)(*args)
            except Exception as e:
                r.error = e
            finally:
                r.evento.set()
        elif tipo == "ev":
            self._evento_trabajador(msg[1], msg[2])
        elif tipo == "eof":
            self._eof(msg[1])

    def _interno(self, excepcion):
        self.estadisticas["errores_internos"] += 1
        if self._activo is not None:
            self._log(self._activo, "error", f"Error interno del motor: {type(excepcion).__name__}: {excepcion}")

    def _log(self, trabajo_id, nivel, texto):
        try:
            self.base.evento(trabajo_id, nivel, texto)
        except Exception:
            pass

    # ------------------------------------------------------------------ órdenes (se ejecutan en el hilo supervisor)
    def _poner_en_cola(self, tid):
        t = self.base.trabajo(tid)
        if t["operacion"] == "unir":
            self.base.crear_tareas_agrupadas(tid, int(t["opciones"].get("max_archivos", DEFECTO_UNIR_MAX_ARCHIVOS)),
                                             t["opciones"].get("max_bytes"))
        else:
            self.base.crear_tareas(tid)
        self.base.cambiar_estado(tid, L.T_LISTO)
        self._cola_trabajos.append(tid)
        self._emitir_trabajo(tid)

    def _cmd_encolar(self, tid):
        t = self.base.trabajo(tid)
        if t is None:
            raise ValueError(f"No existe el trabajo {tid}.")
        if tid == self._activo or tid in self._cola_trabajos:
            return False
        if t["estado"] in L.ESTADOS_FINALES:
            raise ValueError("El trabajo ya terminó o se canceló. Usa «reintentar» para repetir lo que falló.")
        if not t["importado"]:
            raise ValueError("El trabajo todavía no terminó de importar sus archivos.")
        self._exigir_secretos(tid)
        self._poner_en_cola(tid)
        return True

    def _cmd_pausar(self, tid):
        if tid == self._activo:
            if self._modo == "corriendo":
                self._modo = "pausando"
                self._emitir_trabajo(tid)
        elif tid in self._cola_trabajos:
            self._cola_trabajos.remove(tid)
            self.base.cambiar_estado(tid, L.T_PAUSADO)
            self._emitir_trabajo(tid)

    def _cmd_reanudar(self, tid):
        if tid == self._activo and self._modo == "pausando":
            self._modo = "corriendo"
            self._emitir_trabajo(tid)
            return True
        t = self.base.trabajo(tid)
        if t is None or t["estado"] != L.T_PAUSADO:
            return False
        self._cmd_encolar(tid)
        return True

    def _cmd_cancelar(self, tid):
        if tid == self._activo:
            if self._modo == "cancelando":
                return
            self._modo = "cancelando"
            self.base.cambiar_estado(tid, L.T_CANCELANDO)
            self.base.cancelar_pendientes(tid)
            ahora = time.monotonic()
            for w in self._ocupados():
                if self._enviar(w, {"cmd": "cancelar", "id": w.tarea.id}):
                    w.tarea.cancelada_m = ahora
            self._emitir_trabajo(tid)
            return
        if tid in self._cola_trabajos:
            self._cola_trabajos.remove(tid)
        t = self.base.trabajo(tid)
        if t is not None and t["estado"] not in L.ESTADOS_FINALES:
            self.base.cancelar_pendientes(tid)
            self.base.cambiar_estado(tid, L.T_CANCELADO)
            self._log(tid, "info", "Trabajo cancelado.")
            self._emitir_trabajo(tid)

    def _cmd_reintentar(self, tid, incluir_omitidos=False):
        t = self.base.trabajo(tid)
        if t is None:
            raise ValueError(f"No existe el trabajo {tid}.")
        if tid == self._activo or tid in self._cola_trabajos or t["estado"] in (L.T_EN_CURSO, L.T_CANCELANDO):
            raise ValueError("El trabajo está en marcha; espera a que termine o pausa antes de reintentar.")
        self._exigir_secretos(tid)
        n = self.base.reintentar(tid, incluir_omitidos)
        if n or self.base.contadores(tid)["pendiente"]:
            self._poner_en_cola(tid)
        return n

    # ------------------------------------------------------------------ avance del trabajo activo
    def _avanzar(self):
        if self._activo is None:
            if self._cola_trabajos:
                self._activar_siguiente()
            else:
                self._cerrar_ociosos()
            if self._activo is None:
                return
        tid = self._activo
        if self._modo == "corriendo":
            self._despachar()
        if self._ocupados():
            return
        if self._modo == "pausando":
            self._terminar_trabajo(tid, L.T_PAUSADO, "Trabajo en pausa.")
        elif self._modo == "cancelando":
            self.base.cancelar_pendientes(tid)
            self._terminar_trabajo(tid, L.T_CANCELADO, "Trabajo cancelado.")
        else:
            c = self.base.contadores(tid)
            if c["pendiente"] == 0 and c["confirmando"] == 0:
                texto = (f"Trabajo terminado: {c['ok']} correctos, {c['error']} con error, {c['omitido']} omitidos"
                         + (f", {c['cancelado']} cancelados" if c["cancelado"] else "") + ".")
                self._terminar_trabajo(tid, L.T_TERMINADO, texto)

    def _terminar_trabajo(self, tid, estado, texto):
        if estado in L.ESTADOS_FINALES:
            self._secretos.pop(tid, None)                              # la contraseña se olvida
        self.base.cambiar_estado(tid, estado)
        self._log(tid, "info", texto)
        self._activo, self._modo, self._trabajo = None, None, None
        self._emitir_trabajo(tid)

    def _activar_siguiente(self):
        while self._cola_trabajos:
            tid = self._cola_trabajos.popleft()
            t = self.base.trabajo(tid)
            if t is None or t["estado"] != L.T_LISTO:
                continue
            self._activo, self._modo, self._trabajo = tid, "corriendo", t
            self.base.cambiar_estado(tid, L.T_EN_CURSO)
            self._log(tid, "info", "Trabajo iniciado.")
            self._emitir_trabajo(tid)
            return

    # ------------------------------------------------------------------ reparto de tareas
    def _vivos(self):
        return [w for w in self._trabajadores if w.estado in ("arrancando", "libre", "ocupado")]

    def _ocupados(self):
        return [w for w in self._trabajadores if w.tarea is not None]

    def _elegir(self):
        """La próxima tarea que se puede empezar ahora, o None. Las de Office se saltan mientras haya otra conversión
        en marcha; si la primera tarea normal no cabe en la memoria, se espera (así una tarea grande no se queda
        esperando para siempre detrás de las pequeñas)."""
        t = self._trabajo
        for c in self.base.pendientes_resumen(self._activo, VENTANA_CANDIDATAS):
            oficina = t["operacion"] not in SIN_OFICINA and bool(c["extensiones"] & R.EXT_OFICINA)
            if oficina and self._oficina >= 1:
                continue
            estimado = R.estimar_memoria_mb(t["operacion"], c["bytes"])
            if not self._admision.puede(estimado):
                return None
            c["oficina"], c["estimado"] = oficina, estimado
            return c
        return None

    def _despachar(self):
        while len(self._ocupados()) < self.cfg["trabajadores"]:
            candidata = self._elegir()
            if candidata is None:
                return
            self._asignar(candidata)

    def _asignar(self, cand):
        tid, t = self._activo, self._trabajo
        tareas = self.base.reservar_ids(tid, [cand["id"]])
        if not tareas:
            return
        tarea = tareas[0]
        faltante = S.falta_espacio(t["carpeta_salida"], cand["bytes"])
        if faltante:
            self.base.terminar_tarea(tarea["id"], L.K_ERROR, error=faltante, codigo="disco_lleno")
            self._sucio = True
            return
        prep = S.ruta_preparacion(t["carpeta_salida"], tid, tarea["id"])
        try:
            self.base.anotar_preparacion(tarea["id"], prep)            # primero se anota; así un cierre no deja restos
            S.preparar(t["carpeta_salida"], tid, tarea["id"])
        except OSError as e:
            self.base.terminar_tarea(tarea["id"], L.K_ERROR, codigo="sistema_archivos",
                                     error=f"No se pudo preparar la carpeta de resultados: {e}")
            self._sucio = True
            return
        w = self._trabajador_libre()
        if w is None:
            try:
                w = self._lanzar()
            except OSError as e:
                self._limpiar(prep)
                self.base.terminar_tarea(tarea["id"], L.K_ERROR, codigo="no_arranca",
                                         error=f"No se pudo iniciar el proceso auxiliar: {e}")
                self._sucio = True
                return
        en_curso = _EnCurso(tarea, prep, cand["estimado"], cand["oficina"],
                            os.path.basename(tarea["archivos"][0]["ruta"]) if tarea["archivos"] else "",
                            t["opciones"].get("politica", "numerar"))
        w.tarea, w.estado = en_curso, "ocupado"
        if w.listo:
            en_curso.inicio_m = time.monotonic()
        self._admision.reservar(tarea["id"], cand["estimado"])
        if cand["oficina"]:
            self._oficina += 1
        self.estadisticas["tareas_enviadas"] += 1
        self.estadisticas["max_simultaneas"] = max(self.estadisticas["max_simultaneas"], len(self._ocupados()))
        self.estadisticas["max_oficina"] = max(self.estadisticas["max_oficina"], self._oficina)
        mensaje = {"cmd": "tarea", "id": tarea["id"], "op": t["operacion"],
                   "opciones": {**t["opciones"], **self._secretos.get(tid, {})},
                   "archivos": [{"ruta": a["ruta"], "tam": a["tam"], "mtime_ns": a["mtime_ns"]}
                                for a in tarea["archivos"]],
                   "preparacion": prep, "indice": tarea["orden"]}
        if not self._enviar(w, mensaje):
            self._trabajador_cayo(w)
        self._sucio = True

    # ------------------------------------------------------------------ procesos trabajadores
    def _trabajador_libre(self):
        for w in self._trabajadores:
            if w.estado == "libre":
                return w
        for w in self._trabajadores:
            if w.estado == "arrancando" and w.tarea is None:
                return w
        return None

    def _lanzar(self):
        if len(self._vivos()) >= self.cfg["trabajadores"]:
            raise OSError("ya hay el máximo de procesos permitido")
        self._numero += 1
        orden = [self._python, "-I", "-X", "utf8", os.path.join(CARPETA, "lotes_trabajador.py")]
        if self._extra_modulo:
            orden += ["--extra-modulo", self._extra_modulo]
            if self._extra_ruta:
                orden += ["--extra-ruta", self._extra_ruta]
        if self._ruta_logs:
            os.makedirs(self._ruta_logs, exist_ok=True)
            orden += ["--log", os.path.join(self._ruta_logs, f"trabajador_{self._numero}.log")]
        extra = {}
        if os.name == "nt":
            extra["creationflags"] = 0x08000000 | 0x00004000           # sin ventana de consola, prioridad «por debajo»
        proc = subprocess.Popen(orden, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, encoding="utf-8", bufsize=1, cwd=CARPETA, **extra)
        if self._job:
            R.asignar_job(self._job, proc)
        w = _Trabajador(proc, self._numero)
        with self._cerrojo:
            self._trabajadores.append(w)
        threading.Thread(target=self._leer, args=(w,), daemon=True, name=f"lector-{w.numero}").start()
        return w

    def _leer(self, w):
        try:
            for linea in w.proc.stdout:
                try:
                    msg = json.loads(linea)
                except ValueError:
                    continue
                self._buzon.put(("ev", w, msg))
        except (OSError, ValueError):
            pass
        finally:
            try:
                w.proc.stdout.close()
            except OSError:
                pass
            self._buzon.put(("eof", w, None))

    def _enviar(self, w, obj):
        try:
            w.proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
            w.proc.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def _quitar(self, w):
        with self._cerrojo:
            if w in self._trabajadores:
                self._trabajadores.remove(w)
        try:
            w.proc.stdin.close()                                       # siempre se cierra el canal de entrada
        except (OSError, ValueError):
            pass

    def _matar(self, w):
        """Detiene el proceso ya mismo y lo saca del grupo. NO decide qué pasa con su tarea."""
        w.estado = "muerto"
        try:
            w.proc.kill()
        except OSError:
            pass
        try:
            w.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        try:
            w.proc.stdin.close()
        except (OSError, ValueError):
            pass
        pids = self.estadisticas["pids_detenidos"]
        pids.append(w.pid)
        del pids[:-MAX_PIDS_GUARDADOS]
        self._quitar(w)

    def _liberar(self, w):
        """Cierra la contabilidad de la tarea del trabajador (memoria reservada, Office, preparación)."""
        t = w.tarea
        if t is None:
            return
        self._admision.liberar(t.id)
        if t.oficina:
            self._oficina -= 1
        self._limpiar(t.prep)
        w.tarea = None
        self._sucio = True

    def _cerrar_ociosos(self):
        """Sin trabajo que hacer, los procesos libres se cierran para devolver su memoria."""
        for w in list(self._trabajadores):
            if w.tarea is None and w.estado in ("libre", "arrancando"):
                self._pedir_salida(w)

    def _pedir_salida(self, w):
        w.estado, w.cierre_m = "cerrando", time.monotonic()
        self._enviar(w, {"cmd": "salir"})

    # ------------------------------------------------------------------ mensajes de los trabajadores
    def _evento_trabajador(self, w, msg):
        ev = msg.get("ev")
        if ev == "listo":
            w.listo = True
            if w.estado == "arrancando":
                w.estado = "ocupado" if w.tarea is not None else "libre"
            if w.tarea is not None and w.tarea.inicio_m is None:
                w.tarea.inicio_m = time.monotonic()
        elif ev == "progreso":
            t = w.tarea
            if t is not None and msg.get("id") == t.id:
                t.fraccion = float(msg.get("f", 0.0))
                t.texto = msg.get("txt", "")
                self._sucio = True
        elif ev == "fin":
            self._fin_tarea(w, msg)

    def _fin_tarea(self, w, msg):
        t = w.tarea
        if t is None or msg.get("id") != t.id:
            return                                                     # mensaje tardío de una tarea ya resuelta
        estado, ms = msg.get("estado"), msg.get("ms")
        try:
            if estado == "ok":
                self._resolver_ok(t, msg)
            elif estado == "omitido":
                self.base.terminar_tarea(t.id, L.K_OMITIDO, error=msg.get("mensaje"), codigo=msg.get("codigo"), ms=ms)
            elif estado == "cancelado":
                self.base.terminar_tarea(t.id, L.K_CANCELADO, ms=ms)
            else:
                self.base.terminar_tarea(t.id, L.K_ERROR, error=msg.get("mensaje") or "Error sin descripción.",
                                         codigo=msg.get("codigo") or "inesperado", ms=ms)
            for aviso in (msg.get("avisos") or [])[:2]:
                self._log(t.trabajo_id, "aviso", f"{t.archivo}: {aviso}")
        except Exception as e:
            self._interno(e)
            try:
                self.base.terminar_tarea(t.id, L.K_ERROR, codigo="inesperado",
                                         error=f"Error interno al terminar la tarea: {type(e).__name__}")
            except Exception:
                pass
        finally:
            self._liberar(w)
        w.hechas += 1
        if w.estado == "ocupado":
            w.estado = "libre"
        if w.hechas >= self.cfg["reciclar_cada"] and w.estado == "libre":
            self.estadisticas["trabajadores_reciclados"] += 1
            self._pedir_salida(w)                                      # se reemplaza solo cuando haga falta

    def _resolver_ok(self, t, msg):
        """El trabajador terminó bien: planificar nombres finales, anotar el diario y mover sin pisar."""
        salida = self._trabajo["carpeta_salida"] if self._trabajo and self._trabajo.get("id") == t.trabajo_id \
            else self.base.trabajo(t.trabajo_id)["carpeta_salida"]
        plan, motivo = S.planificar(salida, t.prep, msg.get("salidas") or [], t.politica)
        if plan is None:
            self.base.terminar_tarea(t.id, L.K_OMITIDO, error=motivo, codigo="ya_existe", ms=msg.get("ms"))
            return
        self.base.anotar_confirmacion(t.id, plan)
        try:
            final = S.confirmar(plan)
        except S.ResultadoPerdido as e:
            S.revertir(plan)
            self.base.terminar_tarea(t.id, L.K_ERROR, codigo="resultado_perdido", error=str(e), ms=msg.get("ms"))
        except OSError as e:
            S.revertir(plan)
            codigo = "disco_lleno" if e.errno == errno.ENOSPC else "sistema_archivos"
            self.base.terminar_tarea(t.id, L.K_ERROR, codigo=codigo, ms=msg.get("ms"),
                                     error=f"No se pudo guardar el resultado en la carpeta de destino: {e}")
        else:
            self.base.terminar_tarea(t.id, L.K_OK, ms=msg.get("ms"),
                                     salidas=[{"ruta": e["destino"], "bytes": e["bytes"]} for e in final])

    def _eof(self, w):
        if w.estado == "muerto":
            return                                                     # ya lo habíamos detenido nosotros
        try:
            w.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        if w.estado == "cerrando" and w.tarea is None:
            w.estado = "muerto"
            self._quitar(w)
            return
        self._trabajador_cayo(w)

    def _trabajador_cayo(self, w):
        """El proceso terminó por su cuenta (o no se le pudo escribir) con una tarea en curso: se reintenta o se da
        por fallida, nunca se queda en bucle."""
        t = w.tarea
        self._matar(w)
        self.estadisticas["trabajadores_reemplazados"] += 1
        if t is None:
            return
        w.tarea = t
        try:
            if self._modo == "cancelando" and t.trabajo_id == self._activo:
                self.base.terminar_tarea(t.id, L.K_CANCELADO)
            else:
                intentos = self.base.tarea(t.id)["intentos"]
                if intentos < self.cfg["max_intentos"]:
                    self.base.devolver_a_pendiente(t.id, contar_intento=True)
                    self._log(t.trabajo_id, "aviso",
                              f"El proceso auxiliar se cerró al procesar «{t.archivo}»; se reintenta.")
                else:
                    self.base.terminar_tarea(
                        t.id, L.K_ERROR, codigo="proceso_cerrado",
                        error=f"El proceso auxiliar se cerró de forma inesperada al procesar este documento "
                              f"({intentos} intentos).")
        finally:
            self._liberar(w)

    # ------------------------------------------------------------------ vigilancia
    def _vigilar(self):
        ahora = time.monotonic()
        muestrear = ahora - self._ultimo_muestreo >= MUESTREO_MEMORIA_S
        if muestrear:
            self._ultimo_muestreo = ahora
        total = 0.0
        for w in list(self._trabajadores):
            if w.estado == "cerrando":
                if w.cierre_m is not None and ahora - w.cierre_m > CIERRE_MAX_S:
                    self._matar(w)
                continue
            if w.estado == "arrancando" and ahora - w.creado_m > ARRANQUE_MAX_S:
                self._trabajador_cayo(w)
                continue
            t = w.tarea
            if t is None:
                continue
            if t.cancelada_m is not None and ahora - t.cancelada_m > self.cfg["gracia_cancelar_s"]:
                self._detener_tarea(w, L.K_CANCELADO, None, "La tarea no respondió a la cancelación y se detuvo.")
                continue
            if t.inicio_m is not None and ahora - t.inicio_m > self.cfg["tiempo_max_s"]:
                self._detener_tarea(
                    w, L.K_ERROR, "tiempo_agotado",
                    f"La operación superó el tiempo máximo permitido ({self.cfg['tiempo_max_s']:g} s) y se detuvo.")
                continue
            if muestrear:
                mb = R.memoria_proceso_mb(w.pid)
                if mb is not None:
                    total += mb
                    if mb > self.cfg["limite_proceso_mb"]:
                        self._detener_tarea(
                            w, L.K_ERROR, "memoria",
                            f"El documento necesita más memoria de la permitida ({self.cfg['limite_proceso_mb']:g} MB "
                            f"por proceso). Prueba con menos procesos en paralelo o con otro equipo.")
        if muestrear:
            self.estadisticas["pico_memoria_total_mb"] = max(self.estadisticas["pico_memoria_total_mb"], total)

    def _detener_tarea(self, w, estado, codigo, mensaje):
        t = w.tarea
        self._matar(w)
        self.base.terminar_tarea(t.id, estado, error=mensaje if estado != L.K_CANCELADO else None, codigo=codigo)
        self._liberar(w)
        self._log(t.trabajo_id, "aviso", f"«{t.archivo}»: {mensaje}")

    # ------------------------------------------------------------------ información para la interfaz
    def _instantanea(self, tid):
        t = self.base.trabajo(tid)
        if t is None:
            return None
        c = self.base.contadores(tid)
        hechas = c[L.K_OK] + c[L.K_ERROR] + c[L.K_OMITIDO] + c[L.K_CANCELADO]
        en_curso = []
        parcial = 0.0
        if tid == self._activo:
            for w in self._ocupados():
                parcial += w.tarea.fraccion
                en_curso.append({"tarea": w.tarea.id, "archivo": w.tarea.archivo, "f": w.tarea.fraccion,
                                 "txt": w.tarea.texto, "pid": w.pid})
        if c["total"]:
            fraccion = min(1.0, (hechas + parcial) / c["total"])
        else:
            fraccion = 1.0 if t["estado"] in L.ESTADOS_FINALES else 0.0
        return {"trabajo_id": tid, "estado": t["estado"], "contadores": c, "fraccion": fraccion,
                "en_curso": en_curso, "pausando": tid == self._activo and self._modo == "pausando",
                "trabajadores": len(self._vivos()), "memoria_reservada_mb": self._admision.en_uso()}

    def _publicar(self, ev):
        with self._cerrojo:
            self._ultimas[ev["trabajo_id"]] = ev
        if self._al_evento is not None:
            try:
                self._al_evento(ev)
            except Exception:
                pass                                                   # un error de la pantalla no detiene el motor

    def _emitir_trabajo(self, tid):
        ev = self._instantanea(tid)
        if ev is not None:
            self._publicar(ev)
        self._ultimo_emit = time.monotonic()
        self._sucio = False

    def _emitir(self):
        if self._activo is None or not self._sucio:
            return
        if time.monotonic() - self._ultimo_emit >= 0.25:
            self._emitir_trabajo(self._activo)

    # ------------------------------------------------------------------ cierre
    def _cerrar(self):
        """Detiene todo. Lo que estaba en curso vuelve a la cola sin contar intento y el trabajo queda en pausa."""
        tid, modo = self._activo, self._modo
        for w in list(self._trabajadores):
            t = w.tarea
            self._matar(w)
            if t is None:
                continue
            w.tarea = t
            try:
                if modo == "cancelando":
                    self.base.terminar_tarea(t.id, L.K_CANCELADO)
                else:
                    self.base.devolver_a_pendiente(t.id)
            finally:
                self._liberar(w)
        if tid is not None:
            if modo == "cancelando":
                self.base.cancelar_pendientes(tid)
                self._terminar_trabajo(tid, L.T_CANCELADO, "Trabajo cancelado.")
            else:
                self._terminar_trabajo(tid, L.T_PAUSADO, "El motor se detuvo; el trabajo quedó en pausa.")
        self._secretos.clear()
        self._liberar_job()

    def _liberar_job(self):
        if self._job:
            R.cerrar_job(self._job)
            self._job = None
