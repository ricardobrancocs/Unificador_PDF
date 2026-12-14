"""Ayudas comunes de las pruebas del motor masivo (solo biblioteca estándar)."""
import os
import shutil
import sys
import tempfile
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
# Por defecto, el código que está junto a las pruebas. Con UNIFICADOR_CODIGO se apunta a otra carpeta, p. ej. la «app» de una
# instalación hecha por el .exe: así la misma batería se ejecuta contra lo que de verdad se entrega.
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
if CODIGO not in sys.path:
    sys.path.insert(0, CODIGO)


class ConCarpeta(unittest.TestCase):
    """Cada prueba recibe una carpeta temporal propia (self.dir) que se borra al terminar."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="lotes_prueba_")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def ruta(self, *partes):
        return os.path.join(self.dir, *partes)


def leer(ruta):
    with open(ruta, "rb") as f:
        return f.read()


# ---------------------------------------------------------------------------- documentos de prueba
def crear_pdf(ruta, paginas=3, texto="Documento de prueba", clave=None):
    import pymupdf
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    d = pymupdf.open()
    for i in range(paginas):
        p = d.new_page()
        p.insert_text((72, 100), f"{texto} — página {i + 1}", fontsize=14)
    if clave:
        d.save(ruta, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=clave, owner_pw=clave)
    else:
        d.save(ruta)
    d.close()
    return ruta


def crear_png(ruta, ancho=120, alto=80):
    import pymupdf
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, ancho, alto), False)
    pix.set_rect(pix.irect, (200, 30, 30))
    pix.save(ruta)
    return ruta


def paginas_de(ruta, clave=None):
    import pymupdf
    d = pymupdf.open(ruta)
    try:
        if d.needs_pass:
            if not (clave and d.authenticate(clave)):
                return None
        return d.page_count
    finally:
        d.close()


def sha(ruta):
    import hashlib
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


# ---------------------------------------------------------------------------- proceso trabajador real
class ProcesoTrabajador:
    """Lanza lotes_trabajador.py como proceso aparte y conversa con él por JSON, igual que el supervisor."""

    def __init__(self, extra=True, log=None):
        import json
        import queue
        import subprocess
        import threading
        self._json = json
        cmd = [sys.executable, "-I", "-X", "utf8", os.path.join(CODIGO, "lotes_trabajador.py")]
        if extra:
            cmd += ["--extra-modulo", "ops_prueba", "--extra-ruta", AQUI]
        if log:
            cmd += ["--log", log]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.cola = queue.Queue()
        self.crudo = []                      # todo lo que llegó por stdout, para comprobar que cada línea es JSON

        def leer():
            for linea in self.proc.stdout:
                self.crudo.append(linea)
                try:
                    self.cola.put(json.loads(linea))
                except ValueError:
                    self.cola.put({"ev": "basura", "linea": linea})
            self.cola.put({"ev": "eof"})
        threading.Thread(target=leer, daemon=True).start()
        self.listo = self.esperar_evento("listo", 30)

    def enviar(self, msg):
        self.proc.stdin.write(self._json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def esperar_evento(self, nombre, timeout=30):
        import queue
        import time
        fin = time.time() + timeout
        while True:
            try:
                ev = self.cola.get(timeout=max(0.05, fin - time.time()))
            except queue.Empty:
                raise AssertionError(f"no llegó el evento «{nombre}» en {timeout} s")
            if ev.get("ev") == nombre:
                return ev
            if ev.get("ev") == "eof":
                raise AssertionError(f"el trabajador terminó sin enviar «{nombre}»")

    def correr(self, msg, timeout=60, alprogreso=None):
        """Envía una tarea y devuelve (eventos_de_progreso, evento_fin)."""
        import queue
        import time
        self.enviar(dict(msg, cmd="tarea"))
        progresos, limite = [], time.time() + timeout
        while True:
            try:
                ev = self.cola.get(timeout=max(0.05, limite - time.time()))
            except queue.Empty:
                raise AssertionError("la tarea no terminó a tiempo")
            if ev.get("ev") == "progreso":
                progresos.append(ev)
                if alprogreso:
                    alprogreso(ev)
            elif ev.get("ev") == "fin" and ev.get("id") == msg["id"]:
                return progresos, ev
            elif ev.get("ev") in ("eof", "basura"):
                raise AssertionError(f"el trabajador dejó de responder: {ev}")

    def cerrar(self):
        try:
            self.enviar({"cmd": "salir"})
        except (OSError, ValueError):
            pass
        try:
            self.proc.wait(timeout=15)
        except Exception:
            self.proc.kill()
            self.proc.wait()
        for f in (self.proc.stdin, self.proc.stdout):
            try:
                f.close()
            except (OSError, ValueError):
                pass


def proceso_vivo(pid):
    """True si el proceso existe y no ha terminado (en Linux, tampoco es un zombi)."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.WaitForSingleObject.restype = wintypes.DWORD
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        # SYNCHRONIZE | PROCESS_QUERY_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION
        h = k32.OpenProcess(0x100000 | 0x0400 | 0x1000, False, int(pid))
        if not h:
            return ctypes.get_last_error() == 5          # «acceso denegado»: el proceso existe aunque no podamos abrirlo
        try:
            return k32.WaitForSingleObject(h, 0) == 0x102   # WAIT_TIMEOUT: todavía no ha terminado
        finally:
            k32.CloseHandle(h)
    try:
        with open(f"/proc/{pid}/stat", "r") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def es_wine():
    """True si el Python de Windows se está ejecutando sobre Wine (que imita Windows pero no cumple todo, p. ej. el
    tope de memoria de los Job Objects). Las pruebas lo usan para saltarse, CON motivo, lo que Wine no puede comprobar."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        ctypes.WinDLL("ntdll").wine_get_version
        return True
    except (AttributeError, OSError):
        return False
