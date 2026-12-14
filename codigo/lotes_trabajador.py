"""
Proceso TRABAJADOR del motor masivo. Lo lanza el supervisor (lotes_cola) y ejecuta tareas de una en una.

    python -I -X utf8 lotes_trabajador.py [--log ARCHIVO] [--extra-modulo NOMBRE --extra-ruta CARPETA]

Conversación (una línea JSON por mensaje; el trabajador NUNCA abre la base de datos):
  supervisor → trabajador   {"cmd":"tarea","id":N,"op":"comprimir","archivos":[...],"opciones":{...},
                             "preparacion":"ruta","indice":K}
                            {"cmd":"cancelar","id":N}      {"cmd":"salir"}
  trabajador → supervisor   {"ev":"listo","pid":P}
                            {"ev":"progreso","id":N,"f":0.4,"txt":"..."}
                            {"ev":"fin","id":N,"estado":"ok|error|omitido|cancelado","salidas":[...],"avisos":[...],
                             "codigo":"...","mensaje":"...","ms":T}

Cuidados:
  · El canal de mensajes es una COPIA del descriptor 1; los descriptores 1 y 2 reales se desvían a un archivo de registro
    (o al vacío), así que ningún `print`, advertencia de MuPDF o programa externo puede estropear el protocolo.
  · Si el supervisor desaparece (se cierra la tubería de entrada) el trabajador cancela lo que esté haciendo y termina:
    no quedan procesos huérfanos.
  · Entre tarea y tarea libera la memoria de caché de MuPDF; el supervisor además reinicia al trabajador cada cierto número
    de tareas.
"""
import gc
import json
import os
import queue
import sys
import threading
import time
import traceback

CARPETA = os.path.dirname(os.path.abspath(__file__))


def _leer_argumentos(argv):
    a = {"log": None, "extra_modulo": None, "extra_ruta": None}
    i = 0
    while i < len(argv):
        clave = argv[i]
        if clave in ("--log", "--extra-modulo", "--extra-ruta") and i + 1 < len(argv):
            a[clave[2:].replace("-", "_")] = argv[i + 1]
            i += 2
        else:
            i += 1
    return a


def main(argv=None):
    args = _leer_argumentos(sys.argv[1:] if argv is None else argv)
    if CARPETA not in sys.path:
        sys.path.insert(0, CARPETA)
    try:
        canal = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n", buffering=1)
        entrada = os.fdopen(os.dup(0), "r", encoding="utf-8")
    except OSError:
        return 3
    nulo = os.open(os.devnull, os.O_RDWR)
    os.dup2(nulo, 0)
    os.dup2(nulo, 1)
    if args["log"]:
        try:
            os.dup2(os.open(args["log"], os.O_WRONLY | os.O_CREAT | os.O_APPEND), 2)
        except OSError:
            os.dup2(nulo, 2)
    else:
        os.dup2(nulo, 2)
    sys.stdout = open(1, "w", encoding="utf-8", closefd=False)
    sys.stderr = open(2, "w", encoding="utf-8", closefd=False)
    if os.name != "nt":
        try:
            os.nice(5)                      # prioridad baja: el equipo sigue usable mientras se procesa
        except OSError:
            pass

    candado_envio = threading.Lock()

    def enviar(obj):
        linea = json.dumps(obj, ensure_ascii=False)
        with candado_envio:
            try:
                canal.write(linea + "\n")
                canal.flush()
            except (OSError, ValueError):
                os._exit(0)                 # el supervisor ya no escucha

    import lotes_operaciones as O
    import lotes_salida as S
    if args["extra_modulo"]:
        if args["extra_ruta"]:
            sys.path.insert(0, args["extra_ruta"])
        __import__(args["extra_modulo"]).registrar(O)

    cola = queue.Queue()
    cancelados, eventos = set(), {}
    candado_cancel = threading.Lock()

    def lector():
        try:
            for linea in entrada:
                try:
                    msg = json.loads(linea)
                except ValueError:
                    continue
                orden = msg.get("cmd")
                if orden == "tarea":
                    cola.put(msg)
                elif orden == "cancelar":
                    with candado_cancel:
                        cancelados.add(msg.get("id"))
                        ev = eventos.get(msg.get("id"))
                        if ev is not None:
                            ev.set()
                elif orden == "salir":
                    cola.put(None)
        except (OSError, ValueError):
            pass
        with candado_cancel:                # tubería cerrada: el supervisor ya no está
            for ev in eventos.values():
                ev.set()
        cola.put(None)

    threading.Thread(target=lector, daemon=True).start()
    enviar({"ev": "listo", "pid": os.getpid()})

    while True:
        msg = cola.get()
        if msg is None:
            break
        _ejecutar_tarea(msg, O, S, enviar, cancelados, eventos, candado_cancel)
    return 0


def _ejecutar_tarea(msg, O, S, enviar, cancelados, eventos, candado_cancel):
    tid = msg["id"]
    t0 = time.monotonic()
    evento = threading.Event()
    with candado_cancel:
        eventos[tid] = evento
        if tid in cancelados:
            evento.set()
    avisos = []
    ultimo = [0.0]

    def progreso(fraccion, texto=None):
        ahora = time.monotonic()
        if ahora - ultimo[0] >= 0.2 or fraccion >= 1.0:
            ultimo[0] = ahora
            enviar({"ev": "progreso", "id": tid, "f": round(max(0.0, min(1.0, fraccion)), 4),
                    "txt": (texto or "")[:120]})

    def emitir(ev):
        if ev[0] == "progreso":
            progreso(ev[1], ev[2])
        elif ev[0] == "log" and ev[2] in ("aviso", "error") and len(avisos) < 5:
            avisos.append(str(ev[1])[:300])

    respuesta = {"ev": "fin", "id": tid}
    m = None
    try:
        m = O.motor()
        trabajo = m.Trabajo(emitir, evento)
        trabajo.revisar()
        ctx = O.Contexto(tid, msg["archivos"], msg.get("opciones", {}), msg["preparacion"], msg.get("indice", 1),
                         trabajo, progreso)
        resultado = O.ejecutar(msg["op"], ctx)
        salidas = resultado["salidas"]
        problemas = S.verificar_salidas(msg["preparacion"], salidas)
        if not problemas and msg["op"] not in O.SIN_VERIFICAR_PDF:
            for rel in salidas:
                if rel.lower().endswith(".pdf"):
                    p = O.verificar_pdf(os.path.join(msg["preparacion"], rel))
                    if p:
                        problemas.append(p)
        if problemas:
            raise O.ErrorOperacion("; ".join(problemas)[:300], "resultado_invalido")
        respuesta.update(estado="ok", salidas=salidas, avisos=(resultado.get("avisos") or []) + avisos)
    except BaseException as e:
        if m is not None and isinstance(e, m.Cancelado):
            respuesta.update(estado="cancelado")
        elif isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        else:
            try:
                codigo, mensaje = O.traducir_excepcion(e)
            except BaseException:
                codigo, mensaje = "inesperado", "error inesperado"
            if codigo == "inesperado":
                traceback.print_exc()       # va al registro del trabajador, no al protocolo
            estado = e.estado if isinstance(e, O.ErrorOperacion) else "error"
            respuesta.update(estado=estado, codigo=codigo, mensaje=mensaje, avisos=avisos)
    finally:
        with candado_cancel:
            eventos.pop(tid, None)
            cancelados.discard(tid)
    respuesta["ms"] = int((time.monotonic() - t0) * 1000)
    enviar(respuesta)
    gc.collect()
    try:
        if m is not None:
            m.pymupdf.TOOLS.store_shrink(100)       # libera la caché de MuPDF entre tareas
    except Exception:
        pass


if __name__ == "__main__":
    sys.exit(main())
