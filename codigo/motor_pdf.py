# -*- coding: utf-8 -*-
"""
Motor del Unificador PDF (sin interfaz gráfica).
Unir, convertir (Word/Excel), reorganizar, dividir, extraer, alternar y rotar páginas.
Todas las funciones largas reciben un objeto Trabajo para informar avance y poder cancelarse.
"""

import logging
import os
import re
import tempfile
import threading
import time
import warnings
from collections import OrderedDict
from contextlib import contextmanager

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning)

try:
    import pymupdf
except ImportError:  # versiones antiguas de PyMuPDF
    try:
        import fitz as pymupdf
    except ImportError:
        pymupdf = None

EXT_PDF = {".pdf"}
EXT_IMAGEN = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".gif", ".webp"}
# Documentos de oficina: se convierten a PDF (LibreOffice > Microsoft Office > conversión básica)
EXT_WORD = {".doc", ".docx", ".docm", ".dot", ".dotx", ".odt", ".ott", ".rtf", ".wpd"}
EXT_EXCEL = {".xls", ".xlsx", ".xlsm", ".xlsb", ".ods", ".ots", ".csv"}
EXT_PPT = {".ppt", ".pptx", ".pptm", ".pps", ".ppsx", ".odp", ".otp"}
EXT_DIBUJO = {".odg", ".otg", ".vsd", ".vsdx", ".pub"}
EXT_OFFICE = EXT_WORD | EXT_EXCEL | EXT_PPT | EXT_DIBUJO
# Formatos que PyMuPDF abre directamente
EXT_MUPDF = {".xps", ".oxps", ".epub", ".mobi", ".fb2", ".cbz", ".svg", ".txt", ".htm", ".html", ".xhtml"}
EXT_SOPORTADAS = EXT_PDF | EXT_IMAGEN | EXT_OFFICE | EXT_MUPDF

# PyMuPDF no admite uso simultáneo desde varios hilos: todo acceso pasa por este candado.
CANDADO_PDF = threading.RLock()

# Tamaño de lote al unir: cada cierto volumen se vuelca a disco para no llenar la RAM.
LOTE_BYTES = 150 * 1024 * 1024
LOTE_ARCHIVOS = 300

EXCEL_MAX_FILAS = 1_048_576
EXCEL_MAX_TEXTO = 32_767


# ============================================================================
#  UTILIDADES
# ============================================================================
def clave_natural(texto):
    """Orden 'humano': archivo2 va antes que archivo10."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", texto)]


def tamano_legible(n):
    for unidad in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidad == "GB":
            return f"{n:.0f} {unidad}" if unidad == "B" else f"{n:.1f} {unidad}"
        n /= 1024
    return f"{n:.1f} TB"


def tiempo_legible(segundos):
    segundos = int(max(0, segundos))
    h, r = divmod(segundos, 3600)
    m, s = divmod(r, 60)
    if h:
        return f"{h} h {m:02d} min"
    if m:
        return f"{m} min {s:02d} s"
    return f"{s} s"


def ruta_unica(ruta, usadas=None):
    """Si la ruta ya existe (o ya se usó en este trabajo) agrega ' (1)', ' (2)'..."""
    usadas = usadas if usadas is not None else set()
    base, ext = os.path.splitext(ruta)
    candidata, i = ruta, 1
    while os.path.exists(candidata) or os.path.normcase(candidata) in usadas:
        candidata = f"{base} ({i}){ext}"
        i += 1
    usadas.add(os.path.normcase(candidata))
    return candidata


# ---------------------------------------------------------------------------- copia de seguridad antes de reemplazar
# Cada hilo lleva su propio contexto: el motor corre en un hilo aparte de la interfaz y varios trabajos no se mezclan.
_CONTEXTO_COPIA = threading.local()
MOTIVO_COPIA_GENERICO = "Reemplazado"


@contextmanager
def sin_copia_de_seguridad():
    """Dentro de este bloque, reemplazar un archivo NO guarda copia de lo que había. Se usa donde la copia iría
    contra el propósito de la operación (Censurar y Tapar existen para que cierto texto desaparezca)."""
    antes = getattr(_CONTEXTO_COPIA, "sin_copia", 0)
    _CONTEXTO_COPIA.sin_copia = antes + 1
    try:
        yield
    finally:
        _CONTEXTO_COPIA.sin_copia = antes


class CopiaPreviaNoGuardada(Exception):
    """No se pudo guardar la versión anterior y la configuración (o la respuesta del usuario) es detener: el archivo
    original no se tocó."""


@contextmanager
def motivo_de_copia(motivo, trabajo=None):
    """Qué operación está reemplazando archivos (se anota en cada copia) y dónde avisar si una copia no se pudo hacer.
    También recuerda, para esta operación, lo que el usuario contestó si se le preguntó qué hacer sin copia."""
    antes = (getattr(_CONTEXTO_COPIA, "motivo", None), getattr(_CONTEXTO_COPIA, "trabajo", None),
             getattr(_CONTEXTO_COPIA, "decision", None))
    _CONTEXTO_COPIA.motivo, _CONTEXTO_COPIA.trabajo, _CONTEXTO_COPIA.decision = motivo, trabajo, None
    try:
        yield
    finally:
        _CONTEXTO_COPIA.motivo, _CONTEXTO_COPIA.trabajo, _CONTEXTO_COPIA.decision = antes


def _texto_sin_copia(nombre, detalle, detenido):
    if detenido:
        return (f"No se guardó «{nombre}»: no se pudo hacer antes una copia de seguridad de la versión anterior y "
                f"tu configuración dice que en ese caso no se continúe. {detalle} El archivo original no se tocó. "
                "Puedes cambiarlo en la pestaña «7 · Recientes» → Ajustes (política de copias y límite por documento).")
    return f"⚠ «{nombre}»: no se guardó copia de seguridad de la versión anterior. {detalle}"


def _copia_previa(destino):
    """Guarda lo que hay en «destino» antes de reemplazarlo. Si no se puede, se avisa (registro de la sesión, que la
    interfaz muestra) y se hace lo que el usuario configuró: continuar (por defecto), preguntar o detener. Detener
    levanta CopiaPreviaNoGuardada antes de tocar el original."""
    if getattr(_CONTEXTO_COPIA, "sin_copia", 0) or not os.path.isfile(destino):
        return
    trabajo = getattr(_CONTEXTO_COPIA, "trabajo", None)
    nombre = os.path.basename(destino)
    almacen = None
    try:
        import recuperacion_pdf
        almacen = recuperacion_pdf.almacen()
        meta = almacen.guardar_version(destino, getattr(_CONTEXTO_COPIA, "motivo", None) or MOTIVO_COPIA_GENERICO)
        if meta is not None or almacen.ultimo_codigo not in ("grande", "error"):
            return
        detalle = almacen.ultima_omision
    except Exception as e:                       # la copia es un extra: un fallo raro tampoco debe pasar desapercibido
        detalle = f"No se pudo guardar la copia de seguridad ({type(e).__name__})."
        try:
            if almacen is not None:
                almacen.registrar_fallo("copia", destino, "error", detalle)
        except Exception:
            pass
    try:
        politica = almacen.ajustes()["si_falla_copia"] if almacen is not None else "continuar"
    except Exception:
        politica = "continuar"
    if politica == "preguntar":
        politica = getattr(_CONTEXTO_COPIA, "decision", None)
        if politica is None:
            politica = "detener"
            preguntar = getattr(trabajo, "decidir_sin_copia", None)
            if callable(preguntar):
                try:
                    politica = "continuar" if preguntar(nombre, detalle) == "continuar" else "detener"
                except Exception:
                    politica = "detener"             # sin respuesta, lo seguro es no tocar el original
            if trabajo is not None:
                _CONTEXTO_COPIA.decision = politica  # vale para el resto de esta operación
    try:
        if almacen is not None:
            almacen.resolver_fallo("copia", destino, "detenido" if politica == "detener" else "continuo")
    except Exception:
        pass
    if politica == "detener":
        raise CopiaPreviaNoGuardada(_texto_sin_copia(nombre, detalle, True))
    if trabajo is not None:
        try:
            trabajo.log(_texto_sin_copia(nombre, detalle, False), "aviso")
        except Exception:
            pass


def _avisar_respaldos_previos(destino, operacion, terminos=None, trabajo=None):
    """Tras Censurar/Tapar sobre «destino»: las copias de seguridad que otras operaciones hicieron antes de ese archivo
    siguen guardadas con lo que se ocultó. Se marcan, se anotan en el registro de la sesión (la interfaz ofrece
    borrarlas, con consentimiento) y se avisa en el registro. Nunca impide ni deshace lo que la persona pidió."""
    if getattr(_CONTEXTO_COPIA, "previa", False):
        return
    try:
        import recuperacion_pdf
        almacen = recuperacion_pdf.almacen()
        previas = almacen.marcar_anteriores_a_censura(destino, operacion)
        if not previas:
            return
        nombre, n = os.path.basename(destino), len(previas)
        texto = (f"Hay {n} copia(s) de seguridad anterior(es) de «{nombre}», hechas antes de {operacion.lower()}, que siguen "
                 "guardadas en la carpeta de recuperación.")
        if terminos:
            k = len(almacen.auditar_contenido(terminos, ruta=destino)["copias"])
            texto += (f" {k} de ellas todavía contienen lo que buscaste («{terminos[0].strip()}»)." if k else
                      " Ninguna contiene ya los textos que indicaste.")
        else:
            texto += " Pueden contener lo que acabas de tapar."
        almacen.registrar_fallo("censura", destino, "respaldos_previos", texto, cantidad=n)
        trabajo = trabajo or getattr(_CONTEXTO_COPIA, "trabajo", None)
        if trabajo is not None:
            trabajo.log("⚠ " + texto, "aviso")
    except Exception:
        pass


def reemplazar_archivo(tmp, destino):
    """Mueve el archivo temporal a su destino final, con un mensaje claro si está abierto.
    Si el destino ya existía, antes guarda una copia de seguridad (ver _copia_previa)."""
    try:
        _copia_previa(destino)
    except CopiaPreviaNoGuardada:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    for intento in range(3):
        try:
            os.replace(tmp, destino)
            return
        except PermissionError:
            if intento == 2:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise PermissionError(
                    f"No se pudo guardar «{os.path.basename(destino)}» porque está abierto en otro "
                    "programa (Word, Excel o un lector de PDF). Ciérralo e inténtalo de nuevo."
                )
            time.sleep(1)


def borrar_silencioso(ruta):
    try:
        if ruta and os.path.exists(ruta):
            os.remove(ruta)
    except OSError:
        pass


def cerrar_libro(libro):
    """Cierra las hojas de un libro de Excel en modo escritura. Al cancelar (o fallar) a mitad, las hojas quedan
    abiertas y, al descartarse, openpyxl/lxml escribían ~120 líneas de errores técnicos en el registro.
    Si el libro ya se guardó no hace nada."""
    try:
        for hoja in list(libro.worksheets):
            try:
                hoja.close()
            except Exception:
                pass
    except Exception:
        pass


# ============================================================================
#  MOTOR (sin interfaz): unir y convertir
# ============================================================================
class Cancelado(Exception):
    pass


class ArchivoInvalido(Exception):
    pass


class Trabajo:
    """Contexto de un trabajo: informa el progreso, registra errores y permite cancelar."""

    def __init__(self, emitir, evento_cancelar):
        self._emitir = emitir
        self._cancelar = evento_cancelar
        self._ini, self._fin = 0.0, 1.0
        self.errores = []      # [(ruta, motivo)]
        self.salidas = []      # rutas generadas
        self.procesados = 0

    def revisar(self):
        if self._cancelar.is_set():
            raise Cancelado()

    @contextmanager
    def tramo(self, a, b):
        """Hace que el progreso de un sub-paso ocupe la fracción [a, b] del paso actual."""
        viejo = (self._ini, self._fin)
        ancho = self._fin - self._ini
        self._ini, self._fin = viejo[0] + ancho * a, viejo[0] + ancho * b
        try:
            yield
        finally:
            self._ini, self._fin = viejo

    def progreso(self, fraccion, texto=None):
        f = self._ini + (self._fin - self._ini) * max(0.0, min(1.0, fraccion))
        self._emitir(("progreso", f, texto))

    def log(self, texto, nivel="info"):
        self._emitir(("log", texto, nivel))

    def error(self, ruta, motivo):
        self.errores.append((ruta, motivo))
        self.log(f"✗ {os.path.basename(ruta)}: {motivo}", "error")


# ---------------------------------------------------------------------------- DOCUMENTOS DE OFICINA
CARPETA_CONVERSIONES = os.path.join(tempfile.gettempdir(), "UnificadorPDF_conversiones")
_metodos_conversion = {}   # ruta normalizada -> "libreoffice" | "office" | "basica"
_SIN_VENTANA = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW: no abrir consolas negras


def _clave_archivo(ruta):
    import hashlib
    st = os.stat(ruta)
    texto = f"{os.path.abspath(ruta)}|{st.st_size}|{st.st_mtime_ns}|{PROGRAMA_OFICINA}"
    return hashlib.sha1(texto.encode("utf-8", "surrogatepass")).hexdigest()[:24]


# Preferencias (las fija la interfaz): qué programa usar para convertir documentos de oficina
PROGRAMA_OFICINA = "auto"          # "auto" | "libreoffice" | "office" | "basico"
RUTA_LIBREOFFICE_MANUAL = None     # si el usuario indica dónde está soffice.exe


def configurar_oficina(programa="auto", ruta_libreoffice=None):
    global PROGRAMA_OFICINA, RUTA_LIBREOFFICE_MANUAL
    PROGRAMA_OFICINA = programa if programa in ("auto", "libreoffice", "office", "basico") else "auto"
    RUTA_LIBREOFFICE_MANUAL = ruta_libreoffice or None


def buscar_libreoffice():
    """Ruta de soffice(.exe) si LibreOffice está instalado; si no, None."""
    import shutil
    candidatos = [RUTA_LIBREOFFICE_MANUAL] if RUTA_LIBREOFFICE_MANUAL else []
    if os.name == "nt":
        try:
            import winreg
            for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                for sub in (r"SOFTWARE\LibreOffice\UNO\InstallPath",
                            r"SOFTWARE\WOW6432Node\LibreOffice\UNO\InstallPath"):
                    try:
                        with winreg.OpenKey(raiz, sub) as k:
                            candidatos.append(os.path.join(winreg.QueryValue(k, None), "soffice.exe"))
                    except OSError:
                        pass
        except ImportError:
            pass
        for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(var)
            if base:
                candidatos.append(os.path.join(base, "LibreOffice", "program", "soffice.exe"))
                candidatos.append(os.path.join(base, "Programs", "LibreOffice", "program", "soffice.exe"))
    for nombre in ("soffice", "libreoffice"):
        encontrado = shutil.which(nombre)
        if encontrado:
            candidatos.append(encontrado)
    return next((c for c in candidatos if c and os.path.isfile(c)), None)


def version_libreoffice(soffice):
    """Texto corto con la versión (para mostrarla); None si no se puede saber."""
    carpeta = os.path.dirname(soffice)
    for archivo in ("version.ini", "versionrc"):
        try:
            with open(os.path.join(carpeta, archivo), encoding="utf-8", errors="ignore") as f:
                for linea in f:
                    if linea.startswith("MsiProductVersion=") or linea.startswith("ProductVersion="):
                        return linea.split("=", 1)[1].strip()
        except OSError:
            pass
    return None


def hay_microsoft_office(app="Word"):
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{app}.Application\CLSID"):
            return True
    except OSError:
        return False


def detectar_programas():
    """{"libreoffice": ruta o None, "version": str, "word": bool, "excel": bool, "powerpoint": bool}"""
    lo = buscar_libreoffice()
    return {"libreoffice": lo, "version": version_libreoffice(lo) if lo else None,
            "word": hay_microsoft_office("Word"), "excel": hay_microsoft_office("Excel"),
            "powerpoint": hay_microsoft_office("PowerPoint")}


def rotar_registro(ruta, maximo=512 * 1024):
    """El registro de errores no crece sin límite: al pasar de «maximo» se guarda como «.1» y se empieza otro."""
    try:
        if os.path.getsize(ruta) > maximo:
            os.replace(ruta, ruta + ".1")
    except OSError:
        pass


def limpiar_conversiones(horas=12):
    """Las copias en PDF de tus Word/Excel/PowerPoint (se usan para la vista previa) no se quedan para siempre
    en la carpeta temporal: al abrir el programa se borran las de más de «horas» horas."""
    import shutil
    try:
        limite = time.time() - horas * 3600
        for nombre in os.listdir(CARPETA_CONVERSIONES):
            if nombre == "perfil_libreoffice":
                continue
            ruta = os.path.join(CARPETA_CONVERSIONES, nombre)
            if os.path.getmtime(ruta) < limite:
                if os.path.isdir(ruta):
                    shutil.rmtree(ruta, ignore_errors=True)
                else:
                    os.remove(ruta)
    except OSError:
        pass


def explicar_error(e):
    """Texto claro, en español, para los problemas más comunes al leer o guardar (disco lleno, sin permiso,
    archivo abierto en otro programa, ruta demasiado larga…). Devuelve None si el error no se reconoce."""
    import errno
    texto = str(e).lower()
    codigo, win = getattr(e, "errno", None), getattr(e, "winerror", None)
    if codigo == errno.ENOSPC or win == 112 or "no space left" in texto or "not enough space" in texto:
        return "no hay espacio suficiente en el disco"
    if win in (32, 33) or codigo == errno.EBUSY or "being used by another process" in texto:
        return "el archivo está abierto en otro programa; ciérralo e inténtalo de nuevo"
    if codigo in (errno.EACCES, errno.EPERM) or win == 5 or "permission denied" in texto or "access is denied" in texto:
        return "no tienes permiso para guardar ahí; elige otra carpeta"
    if (codigo == errno.ENAMETOOLONG or win == 206 or "file name too long" in texto
            or "filename or extension is too long" in texto):
        return "la ruta del archivo es demasiado larga; acórtala o usa una carpeta más cercana a la raíz"
    if (codigo in (errno.ENOENT, errno.ENOTDIR) or win in (2, 3, 267) or "no such file" in texto
            or "cannot find the path" in texto or "not a directory" in texto):
        return "no se encontró el archivo o la carpeta (¿se movió o se borró?)"
    return None


ULTIMO_FALLO_EXTERNO = {"texto": ""}   # último error de LibreOffice/Office (para explicarlo al usuario)


class ResultadoProceso:
    """
    Resultado de un programa externo. Vale «verdadero» SOLO si terminó con código 0 y a tiempo; así un
    programa que falla nunca se confunde con un éxito. «error» trae el final de su mensaje de error (sin
    contenido de tus documentos: solo lo que el programa dice de sí mismo).
    """
    __slots__ = ("codigo", "agotado", "error")

    def __init__(self, codigo, agotado=False, error=""):
        self.codigo, self.agotado, self.error = codigo, agotado, error

    def __bool__(self):
        return self.codigo == 0 and not self.agotado

    def resumen(self):
        if self.agotado:
            return "tardó demasiado y se detuvo"
        texto = f"terminó con error (código {self.codigo})"
        return texto + (f": {self.error}" if self.error else "")


def _matar_arbol(proc):
    """Detiene el programa y todo lo que haya abierto (soffice.com abre soffice.bin, por ejemplo)."""
    import subprocess
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=15,
                           creationflags=_SIN_VENTANA)
        else:
            proc.kill()
    except Exception:
        pass
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.wait(timeout=10)
    except Exception:
        pass


def _ejecutar(cmd, trabajo=None, timeout=600, env=None):
    """
    Ejecuta un programa externo sin ventana y devuelve un ResultadoProceso.
      · «cmd» es SIEMPRE una lista de argumentos (nunca pasa por una consola: no hay inyección de comandos).
      · Se comprueba el código de salida; si el programa tarda más de «timeout» segundos se detiene.
      · Si el usuario cancela, se detiene el programa y todo lo que haya abierto.
    """
    import subprocess
    if isinstance(cmd, (str, bytes)) or not all(isinstance(x, str) for x in cmd):
        raise TypeError("el programa externo debe indicarse como una lista de textos")
    with tempfile.TemporaryFile() as errores:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errores, env=env,
                                creationflags=_SIN_VENTANA, shell=False)
        inicio = time.time()
        agotado = False
        try:
            while proc.poll() is None:
                if trabajo is not None and trabajo._cancelar.is_set():
                    _matar_arbol(proc)
                    raise Cancelado()
                if time.time() - inicio > timeout:
                    _matar_arbol(proc)
                    agotado = True
                    break
                time.sleep(0.2)
        except BaseException:
            if proc.poll() is None:
                _matar_arbol(proc)
            raise
        try:
            errores.seek(0, os.SEEK_END)
            errores.seek(max(0, errores.tell() - 400))
            cola = errores.read().decode("utf-8", "replace")
        except OSError:
            cola = ""
    cola = re.sub(r"[\x00-\x08\x0b-\x1f]", " ", cola).strip()
    return ResultadoProceso(proc.returncode if proc.returncode is not None else -1, agotado, cola[-300:])


def host_es_privado(host):
    """True si el nombre o dirección apunta a tu propio equipo o a una red interna (127.x, 192.168.x, 10.x…)."""
    import ipaddress
    import socket
    try:
        infos = socket.getaddrinfo(host, None)
    except (OSError, UnicodeError):
        return False          # no se puede resolver: la descarga fallará sola
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
        except ValueError:
            continue
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
                or ip.is_unspecified):
            return True
    return False


def abridor_web(solo_https=False, bloquear_privados=False):
    """
    Abridor de direcciones web restringido: SOLO http/https (nunca file://, ftp:// ni data:), y las
    redirecciones también deben cumplir lo mismo. Con «bloquear_privados» no entra a tu red interna.
    Se usa para todo lo que el programa descarga.
    """
    import urllib.error
    import urllib.parse
    import urllib.request
    esquemas = ("https",) if solo_https else ("http", "https")

    class _Redireccion(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            destino = urllib.parse.urlparse(newurl)
            if destino.scheme.lower() not in esquemas:
                raise urllib.error.URLError("la página redirige a un destino no permitido")
            if bloquear_privados and destino.hostname and host_es_privado(destino.hostname):
                raise urllib.error.URLError("la página redirige a una red interna")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    abridor = urllib.request.OpenerDirector()
    for manejador in (urllib.request.ProxyHandler(), urllib.request.HTTPHandler(), urllib.request.HTTPSHandler(),
                      _Redireccion(), urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor(),
                      urllib.request.UnknownHandler()):
        abridor.add_handler(manejador)
    return abridor


def _esperar_archivo(ruta, segundos=60):
    """En Windows soffice.exe a veces termina antes de escribir el archivo: esperamos a que aparezca."""
    fin = time.time() + segundos
    anterior = -1
    while time.time() < fin:
        if os.path.isfile(ruta):
            tam = os.path.getsize(ruta)
            if tam > 0 and tam == anterior:
                return True
            anterior = tam
        time.sleep(0.5)
    return os.path.isfile(ruta) and os.path.getsize(ruta) > 0


def _perfil_libreoffice():
    """Perfil propio de LibreOffice (para no chocar si lo tienes abierto) con TUS ajustes copiados,
    para que la conversión salga igual que cuando abres el documento en tu LibreOffice."""
    import pathlib
    import shutil
    carpeta = os.path.join(CARPETA_CONVERSIONES, "perfil_libreoffice")
    destino = os.path.join(carpeta, "user", "registrymodifications.xcu")
    if os.name == "nt" and os.environ.get("APPDATA"):
        tuyo = os.path.join(os.environ["APPDATA"], "LibreOffice", "4", "user", "registrymodifications.xcu")
    else:
        tuyo = os.path.expanduser("~/.config/libreoffice/4/user/registrymodifications.xcu")
    try:
        if os.path.isfile(tuyo) and (not os.path.isfile(destino) or os.path.getmtime(tuyo) > os.path.getmtime(destino)):
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            shutil.copy2(tuyo, destino)
    except OSError:
        pass
    return pathlib.Path(carpeta).as_uri()


def _soffice_consola(soffice):
    """En Windows soffice.com espera a que termine la conversión (soffice.exe puede no esperar)."""
    if os.name == "nt":
        com = os.path.splitext(soffice)[0] + ".com"
        if os.path.isfile(com):
            return com
    return soffice


def _libreoffice_convertir(ruta, carpeta_salida, formato, filtro_entrada=None, trabajo=None):
    """Llama a LibreOffice sin ventana. Devuelve la ruta del archivo creado o None."""
    soffice = buscar_libreoffice()
    if not soffice:
        return None
    ext_salida = formato.split(":")[0]
    salida = os.path.join(carpeta_salida, os.path.splitext(os.path.basename(ruta))[0] + "." + ext_salida)
    borrar_silencioso(salida)
    cmd = [_soffice_consola(soffice), "--headless", "--invisible", "--norestore", "--nolockcheck", "--nologo",
           "--nodefault", f"-env:UserInstallation={_perfil_libreoffice()}"]
    if filtro_entrada:
        cmd.append(f"--infilter={filtro_entrada}")
    cmd += ["--convert-to", formato, "--outdir", carpeta_salida, ruta]
    try:
        resultado = _ejecutar(cmd, trabajo, timeout=900)
    except OSError:
        return None
    if not resultado:
        ULTIMO_FALLO_EXTERNO["texto"] = f"LibreOffice {resultado.resumen()}"
        if trabajo is not None:
            trabajo.log(f"⚠ LibreOffice {resultado.resumen()}.", "aviso")
        borrar_silencioso(salida)      # nunca se da por buena una conversión a medias
        return None
    return salida if _esperar_archivo(salida, 60) else None


def _con_libreoffice(ruta, destino):
    import json
    import shutil
    if PROGRAMA_OFICINA in ("office", "basico"):
        return False
    ext = os.path.splitext(ruta)[1].lower()
    filtro = ("calc_pdf_Export" if ext in EXT_EXCEL else "impress_pdf_Export" if ext in EXT_PPT
              else "draw_pdf_Export" if ext in EXT_DIBUJO else "writer_pdf_Export")
    # Máxima calidad: sin compresión con pérdida y sin reducir la resolución de las imágenes
    calidad = json.dumps({"UseLosslessCompression": {"type": "boolean", "value": "true"},
                          "ReduceImageResolution": {"type": "boolean", "value": "false"},
                          "Quality": {"type": "long", "value": "100"}})
    with tempfile.TemporaryDirectory(prefix="updf_lo_") as tmp:
        for formato in (f"pdf:{filtro}:{calidad}", "pdf"):   # LibreOffice antiguo no entiende las opciones
            salida = _libreoffice_convertir(ruta, tmp, formato)
            if salida:
                shutil.move(salida, destino)
                return True
    return False


_SCRIPT_OFFICE = r"""
$ErrorActionPreference = 'Stop'
$src = $env:UPDF_ORIGEN; $dst = $env:UPDF_DESTINO; $tipo = $env:UPDF_TIPO
if ($tipo -eq 'word') {
  $app = New-Object -ComObject Word.Application; $app.Visible = $false; $app.DisplayAlerts = 0
  try { $d = $app.Documents.Open($src, $false, $true, $false); $d.ExportAsFixedFormat($dst, 17, $false, 0); $d.Close(0) }
  finally { $app.Quit() }
} elseif ($tipo -eq 'pdf2word') {
  $app = New-Object -ComObject Word.Application; $app.Visible = $false; $app.DisplayAlerts = 0
  try { $d = $app.Documents.Open($src, $false, $true, $false); $d.SaveAs2($dst, 16); $d.Close(0) }
  finally { $app.Quit() }
} elseif ($tipo -eq 'excel') {
  $app = New-Object -ComObject Excel.Application; $app.Visible = $false; $app.DisplayAlerts = $false
  try { $b = $app.Workbooks.Open($src, 0, $true); $b.ExportAsFixedFormat(0, $dst, 0); $b.Close($false) }
  finally { $app.Quit() }
} elseif ($tipo -eq 'powerpoint') {
  $app = New-Object -ComObject PowerPoint.Application
  try { $p = $app.Presentations.Open($src, -1, 0, 0); $p.SaveAs($dst, 32); $p.Close() }
  finally { $app.Quit() }
} else { exit 2 }
"""


def _office_ejecutar(tipo, ruta, destino, trabajo=None):
    if os.name != "nt":
        return False
    entorno = dict(os.environ, UPDF_ORIGEN=os.path.abspath(ruta), UPDF_DESTINO=os.path.abspath(destino),
                   UPDF_TIPO=tipo)
    try:
        # Las rutas viajan en variables de entorno, NO dentro del texto del script: un nombre de archivo con
        # comillas, «$» o «;» no puede convertirse en un comando.
        resultado = _ejecutar(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                               "-Command", _SCRIPT_OFFICE], trabajo, timeout=600, env=entorno)
    except OSError:
        return False
    if not resultado:
        ULTIMO_FALLO_EXTERNO["texto"] = f"Microsoft Office {resultado.resumen()}"
        if trabajo is not None:
            trabajo.log(f"⚠ Microsoft Office {resultado.resumen()}.", "aviso")
        borrar_silencioso(destino)
        return False
    return os.path.isfile(destino) and os.path.getsize(destino) > 0


def _con_office(ruta, destino):
    """Microsoft Office instalado en Windows (Word / Excel / PowerPoint) mediante PowerShell."""
    if PROGRAMA_OFICINA in ("libreoffice", "basico"):
        return False
    ext = os.path.splitext(ruta)[1].lower()
    tipo = "word" if ext in EXT_WORD else "excel" if ext in EXT_EXCEL else "powerpoint" if ext in EXT_PPT else None
    return bool(tipo) and _office_ejecutar(tipo, ruta, destino)


def _con_mupdf(ruta, destino):
    """Conversión básica incluida (solo .docx, .xlsx, .pptx y .csv): el diseño puede variar."""
    ext = os.path.splitext(ruta)[1].lower()
    if ext not in {".docx", ".xlsx", ".pptx", ".csv"}:
        return False
    doc = pymupdf.open(ruta, filetype="txt") if ext == ".csv" else pymupdf.open(ruta)
    try:
        datos = doc.convert_to_pdf()
    finally:
        doc.close()
    with open(destino, "wb") as f:
        f.write(datos)
    return True


def pdf_equivalente(ruta):
    """Para Word/Excel/PowerPoint/LibreOffice devuelve un PDF con su contenido (se convierte una sola
    vez y se guarda en caché). Para cualquier otro archivo devuelve la misma ruta."""
    ext = os.path.splitext(ruta)[1].lower()
    if ext not in EXT_OFFICE:
        return ruta
    with CANDADO_PDF:
        clave = _clave_archivo(ruta)
        os.makedirs(CARPETA_CONVERSIONES, exist_ok=True)
        destino = os.path.join(CARPETA_CONVERSIONES, clave + ".pdf")
        marca = destino + ".metodo"
        if os.path.isfile(destino) and os.path.getsize(destino) > 0:
            if _clave_ruta(ruta) not in _metodos_conversion:
                try:
                    with open(marca, encoding="utf-8") as f:
                        _metodos_conversion[_clave_ruta(ruta)] = f.read().strip()
                except OSError:
                    pass
            return destino
        borrar_silencioso(destino)
        ULTIMO_FALLO_EXTERNO["texto"] = ""
        orden = [("libreoffice", _con_libreoffice), ("office", _con_office), ("basica", _con_mupdf)]
        if PROGRAMA_OFICINA == "office":
            orden = [orden[1], orden[0], orden[2]]
        for nombre, metodo in orden:
            try:
                if metodo(ruta, destino):
                    _metodos_conversion[_clave_ruta(ruta)] = nombre
                    try:
                        with open(marca, "w", encoding="utf-8") as f:
                            f.write(nombre)
                    except OSError:
                        pass
                    return destino
            except Exception:
                borrar_silencioso(destino)
        detalle = ULTIMO_FALLO_EXTERNO["texto"]
        raise ArchivoInvalido("no se pudo convertir a PDF. Para este tipo de documento instala LibreOffice "
                              "(gratis, libreoffice.org) o Microsoft Office"
                              + (f" ({detalle})" if detalle else ""))


def _clave_ruta(ruta):
    return os.path.normcase(os.path.abspath(ruta))


def metodo_conversion(ruta):
    """"libreoffice" | "office" | "basica" para documentos convertidos; None para los demás."""
    return _metodos_conversion.get(_clave_ruta(ruta))


def abrir_como_pdf(ruta):
    """Abre un PDF, imagen u otro documento y devuelve (documento PDF, es_pdf_original_sin_cambios)."""
    if not os.path.isfile(ruta):
        raise ArchivoInvalido("el archivo ya no existe o fue movido")
    ext = os.path.splitext(ruta)[1].lower()
    if ext in EXT_IMAGEN:
        return _imagen_a_pdf(ruta), False
    convertido = ext in EXT_OFFICE
    abrir = pdf_equivalente(ruta) if convertido else ruta
    try:
        doc = pymupdf.open(abrir)
    except Exception:
        raise ArchivoInvalido("no se pudo abrir (archivo dañado o formato no compatible)")
    original = not convertido
    if doc.needs_pass:
        if not doc.authenticate(""):
            doc.close()
            raise ArchivoInvalido("está protegido con contraseña")
        original = False
    if not doc.is_pdf:
        try:
            datos = doc.convert_to_pdf()
        finally:
            doc.close()
        doc, original = pymupdf.open("pdf", datos), False
    if doc.page_count == 0:
        doc.close()
        raise ArchivoInvalido("no tiene páginas")
    return doc, original


# Cómo se colocan las imágenes sueltas (JPG, PNG…) al convertirlas en página PDF:
#   "a4"       -> centrada en una hoja A4 con margen (vertical u horizontal según la foto)
#   "original" -> la hoja mide exactamente lo que la imagen, sin márgenes
# En ambos casos la imagen se guarda con sus píxeles originales, sin recomprimir.
HOJA_IMAGENES = "original"


def fijar_hoja_imagenes(modo):
    global HOJA_IMAGENES
    HOJA_IMAGENES = "original" if modo == "original" else "a4"


def _imagen_a_pdf(ruta):
    """Convierte una imagen en una página PDF sin perder calidad (se inserta tal cual)."""
    try:
        img = pymupdf.open(ruta)
    except Exception:
        raise ArchivoInvalido("no se pudo abrir la imagen (dañada o formato no soportado)")
    try:
        if img.page_count > 1:  # TIFF de varias páginas
            return pymupdf.open("pdf", img.convert_to_pdf())
        ancho, alto = img[0].rect.width, img[0].rect.height
    finally:
        img.close()
    if HOJA_IMAGENES == "original":
        pdf = pymupdf.open()
        pagina = pdf.new_page(width=ancho, height=alto)
        try:
            pagina.insert_image(pagina.rect, filename=ruta)
        except Exception:
            pdf.close()
            raise ArchivoInvalido("no se pudo insertar la imagen (formato no soportado)")
        return pdf
    hoja = pymupdf.paper_rect("a4")
    if ancho > alto:
        hoja = pymupdf.Rect(0, 0, hoja.height, hoja.width)
    margen = 20
    area = hoja + (margen, margen, -margen, -margen)
    escala = min(area.width / ancho, area.height / alto, 1.0) if ancho and alto else 1.0
    w, h = ancho * escala, alto * escala
    x0 = area.x0 + (area.width - w) / 2
    y0 = area.y0 + (area.height - h) / 2
    pdf = pymupdf.open()
    pagina = pdf.new_page(width=hoja.width, height=hoja.height)
    try:
        pagina.insert_image(pymupdf.Rect(x0, y0, x0 + w, y0 + h), filename=ruta)
    except Exception:
        pdf.close()
        raise ArchivoInvalido("no se pudo insertar la imagen (formato no soportado)")
    return pdf


def calidad_pagina(pagina):
    """
    Describe la nitidez de una página:
      {"tipo": "vectorial"}                                  -> texto/gráficos: nítidos a cualquier tamaño
      {"tipo": "imagen", "px": (ancho, alto), "ppp": 300}    -> depende de la resolución de la imagen
    Se toma la imagen grande (≥ 25 % de la hoja) con menor resolución.
    """
    area_hoja = abs(pagina.rect) or 1
    peor = None
    try:
        imagenes = pagina.get_image_info()
    except Exception:
        imagenes = []
    for info in imagenes:
        caja = pymupdf.Rect(info.get("bbox", (0, 0, 0, 0))) & pagina.rect
        if caja.is_empty or abs(caja) < 0.25 * area_hoja or not info.get("width"):
            continue
        lado_largo_pts = max(caja.width, caja.height)
        lado_largo_px = max(info["width"], info["height"])
        ppp = lado_largo_px / (lado_largo_pts / 72)
        if peor is None or ppp < peor["ppp"]:
            peor = {"tipo": "imagen", "px": (info["width"], info["height"]), "ppp": ppp}
    return peor or {"tipo": "vectorial"}


def contar_paginas(ruta):
    """Devuelve el número de páginas, o un texto corto si hay un problema."""
    ext = os.path.splitext(ruta)[1].lower()
    if ext in EXT_OFFICE or ext in EXT_MUPDF:
        try:
            pdf_equivalente(ruta)            # convierte (una sola vez) si hace falta
            with CANDADO_PDF:
                doc, _ = abrir_como_pdf(ruta)
                try:
                    return doc.page_count
                finally:
                    doc.close()
        except ArchivoInvalido as e:
            return "no convertible" if "convertir" in str(e) else "dañado"
    with CANDADO_PDF:
        try:
            doc = pymupdf.open(ruta)
        except Exception:
            return "dañado"
        try:
            if doc.needs_pass and not doc.authenticate(""):
                return "con clave"
            if ext in EXT_IMAGEN:
                return max(1, doc.page_count)
            return doc.page_count
        finally:
            doc.close()


def info_pdf(ruta):
    """(número de páginas, índice/marcadores) de un PDF o imagen."""
    with CANDADO_PDF:
        doc, _ = abrir_como_pdf(ruta)
        try:
            try:
                toc = doc.get_toc(simple=True)
            except Exception:
                toc = []
            return doc.page_count, toc
        finally:
            doc.close()


# ---------------------------------------------------------------------------- PDF
def _toc_valido(entradas):
    """Corrige niveles del índice para que PyMuPDF lo acepte (sin saltos de nivel)."""
    salida, previo = [], 0
    for nivel, titulo, pagina in entradas:
        nivel = max(1, min(int(nivel), previo + 1))
        salida.append([nivel, titulo, pagina])
        previo = nivel
    return salida


def nombre_seguro(texto, maximo=80):
    """Convierte un texto en un nombre de archivo válido en Windows."""
    texto = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(texto)).strip(" .")
    return texto[:maximo].rstrip(" .") or "sin_nombre"


def elegir_salida(ruta, reemplazar, usadas):
    """Decide la ruta final: reemplaza si se pidió, si no agrega ' (1)', ' (2)'…"""
    if reemplazar and os.path.normcase(ruta) not in usadas:
        usadas.add(os.path.normcase(ruta))
        return ruta
    return ruta_unica(ruta, usadas)


class EscritorPDF:
    """Arma un PDF grande por lotes: cada cierto volumen lo vuelca a disco y libera la memoria."""

    def __init__(self, destino):
        self.destino = destino
        self.parcial = destino + ".parcial.tmp"
        self.final_tmp = destino + ".tmp"
        borrar_silencioso(self.parcial)
        self.doc = pymupdf.open()
        self.en_disco = False
        self._bytes = self._piezas = 0

    @property
    def paginas(self):
        return self.doc.page_count

    def agregar(self, src, desde=0, hasta=None):
        """Copia páginas de src; devuelve el índice (base 0) donde quedó la primera."""
        inicio = self.doc.page_count
        hasta = src.page_count - 1 if hasta is None else hasta
        try:
            self.doc.insert_pdf(src, from_page=desde, to_page=hasta)
        except Exception:
            if self.doc.page_count > inicio:  # deshacer páginas a medio copiar
                self.doc.delete_pages(inicio, self.doc.page_count - 1)
            raise
        return inicio

    def sumar(self, nbytes):
        """Registra lo copiado; si el lote se llenó, lo vuelca a disco."""
        self._bytes += max(0, nbytes)
        self._piezas += 1
        if self._bytes >= LOTE_BYTES or self._piezas >= LOTE_ARCHIVOS:
            self.volcar()

    def volcar(self):
        if self.doc.page_count == 0:
            return
        if self.en_disco:
            self.doc.saveIncr()
        else:
            self.doc.save(self.parcial)
            self.en_disco = True
        self.doc.close()
        self.doc = pymupdf.open(self.parcial)
        self._bytes = self._piezas = 0

    def guardar(self, indice=None, optimizar=True, adjuntos=None, metadatos_de=None):
        if adjuntos:
            copiar_adjuntos(adjuntos, self.doc)
        if metadatos_de is not None:
            copiar_metadatos(metadatos_de, self.doc)
        if indice:
            try:
                self.doc.set_toc(_toc_valido(indice))
            except Exception:
                try:  # si el índice interno de algún PDF está roto, dejamos solo los nombres
                    self.doc.set_toc([e for e in indice if e[0] == 1])
                except Exception:
                    pass
        self.doc.save(self.final_tmp, **opciones_guardado(optimizar))
        self.doc.close()
        self.doc = None
        reemplazar_archivo(self.final_tmp, self.destino)

    def cerrar(self):
        if self.doc is not None:
            try:
                self.doc.close()
            except Exception:
                pass
            self.doc = None
        borrar_silencioso(self.parcial)
        borrar_silencioso(self.final_tmp)


def _admite_objstms():
    try:
        import inspect
        return "use_objstms" in inspect.signature(pymupdf.Document.save).parameters
    except Exception:
        return False


_OBJSTMS = pymupdf is not None and _admite_objstms()


# ---------------------------------------------------------------------------- CONSERVAR INFORMACIÓN
def adjuntos_de(doc):
    """Archivos adjuntos del documento: [(nombre, datos, info)]."""
    salida = []
    try:
        for nombre in doc.embfile_names():
            try:
                salida.append((nombre, doc.embfile_get(nombre), doc.embfile_info(nombre)))
            except Exception:
                pass
    except Exception:
        pass
    return salida


def copiar_adjuntos(adjuntos, destino):
    """Agrega adjuntos a «destino» sin pisar los que ya tenga (si el nombre se repite, se numera)."""
    for nombre, datos, info in adjuntos:
        try:
            existentes = set(destino.embfile_names())
            final, k = nombre, 2
            while final in existentes:
                if destino.embfile_get(final) == datos:
                    break
                base, ext = os.path.splitext(nombre)
                final, k = f"{base} ({k}){ext}", k + 1
            else:
                destino.embfile_add(final, datos, filename=info.get("filename") or nombre,
                                    ufilename=info.get("ufilename") or nombre, desc=info.get("description") or "")
        except Exception:
            pass


def copiar_metadatos(origen, destino):
    try:
        datos = {k: v for k, v in (origen.metadata or {}).items()
                 if v and k in ("title", "author", "subject", "keywords", "creator", "producer", "creationDate",
                                "modDate")}
        if datos:
            destino.set_metadata(datos)
    except Exception:
        pass


def toc_reubicado(toc, mapa):
    """Marcadores de un documento llevados a otras posiciones. mapa: página_vieja(base0) -> página_nueva(base0).
    Si una página aparece varias veces se usa la primera. Los niveles se corrigen para que sean válidos."""
    entradas = []
    for orden, (nivel, titulo, pagina) in enumerate(toc):
        nueva = mapa.get(pagina - 1)
        if nueva is not None:
            entradas.append((nueva, orden, nivel, titulo))
    entradas.sort()
    resultado, anterior = [], 0
    for nueva, _, nivel, titulo in entradas:
        nivel = max(1, min(nivel, anterior + 1))
        resultado.append([nivel, titulo, nueva + 1])
        anterior = nivel
    return resultado


def opciones_guardado(optimizar=True):
    # garbage=3 (deduplicar) es muy lento con miles de páginas; 2 + flujos de objetos es rápido y compacto.
    if not optimizar:
        return dict(garbage=1)
    opciones = dict(garbage=2, deflate=True)
    if _OBJSTMS:  # versiones antiguas de PyMuPDF no tienen esta opción
        opciones["use_objstms"] = 1
    return opciones


def _peso(ruta):
    try:
        return os.path.getsize(ruta)
    except OSError:
        return 0


def unir_pdfs(rutas, destino, trabajo, marcadores=True, optimizar=True, mensaje="Uniendo"):
    """Une todos los archivos en 'destino' (con índice opcional por archivo)."""
    total = len(rutas)
    escritor = EscritorPDF(destino)
    indice, correctos, adjuntos = [], 0, []
    try:
        for i, ruta in enumerate(rutas):
            trabajo.revisar()
            nombre = os.path.basename(ruta)
            trabajo.progreso(i / total, f"{mensaje} {i + 1} de {total}: {nombre}")
            try:
                doc, _ = abrir_como_pdf(ruta)
            except ArchivoInvalido as e:
                trabajo.error(ruta, str(e))
                continue
            try:
                inicio = escritor.agregar(doc)
                adjuntos += adjuntos_de(doc)
                if marcadores:
                    indice.append([1, os.path.splitext(nombre)[0], inicio + 1])
                try:   # los marcadores propios de cada archivo se conservan siempre
                    for nivel, titulo, pag in doc.get_toc(simple=True):
                        if 1 <= pag <= doc.page_count:
                            indice.append([nivel + (1 if marcadores else 0), titulo, pag + inicio])
                except Exception:
                    pass
                correctos += 1
            except Exception as e:
                trabajo.error(ruta, f"no se pudo copiar ({e})")
            finally:
                doc.close()
            escritor.sumar(_peso(ruta))

        if correctos == 0:
            raise ArchivoInvalido("Ninguno de los archivos se pudo procesar.")
        trabajo.revisar()
        trabajo.progreso(0.995, "Escribiendo el archivo final… (puede tardar con archivos grandes)")
        escritor.guardar(indice or None, optimizar, adjuntos=adjuntos)
        trabajo.progreso(1.0, "PDF listo")
        return correctos
    finally:
        escritor.cerrar()


# ---------------------------------------------------------------------------- ORGANIZAR PÁGINAS
def exportar_paginas(paginas, fuentes, destino, trabajo, optimizar=True):
    """
    Guarda una selección/reordenamiento de páginas.
    paginas: lista de (id_fuente, num_pagina_base0, rotacion_extra); fuentes: lista de rutas.
    Cada archivo se copia UNA vez a un PDF base y luego se reordena con select(): así las
    fuentes tipográficas y logos compartidos no se duplican aunque se intercalen páginas.
    """
    if not paginas:
        raise ArchivoInvalido("No hay páginas para guardar.")
    usadas = sorted({p[0] for p in paginas})
    carpeta_tmp = tempfile.mkdtemp(prefix="unificador_")
    base_ruta = os.path.join(carpeta_tmp, "base.pdf")
    tmp_final = destino + ".tmp"
    ubicacion = {}  # id_fuente -> (primera página en la base, cantidad de páginas)
    extras = {}     # id_fuente -> (marcadores, adjuntos, metadatos)
    try:
        with trabajo.tramo(0.0, 0.6):
            escritor = EscritorPDF(base_ruta)
            try:
                for k, fid in enumerate(usadas):
                    trabajo.revisar()
                    ruta = fuentes[fid]
                    trabajo.progreso(k / len(usadas),
                                     f"Preparando {k + 1} de {len(usadas)}: {os.path.basename(ruta)}")
                    try:
                        doc, _ = abrir_como_pdf(ruta)
                    except ArchivoInvalido as e:
                        trabajo.error(ruta, str(e))
                        continue
                    try:
                        ubicacion[fid] = (escritor.agregar(doc), doc.page_count)
                        extras[fid] = (doc.get_toc(simple=True), adjuntos_de(doc), dict(doc.metadata or {}))
                    except Exception as e:
                        trabajo.error(ruta, f"no se pudo copiar ({e})")
                    finally:
                        doc.close()
                    escritor.sumar(_peso(ruta))
                if not ubicacion:
                    raise ArchivoInvalido("Ninguno de los archivos se pudo abrir.")
                escritor.guardar(None, optimizar=False)
            finally:
                escritor.cerrar()

        trabajo.revisar()
        trabajo.progreso(0.62, "Ordenando páginas…")
        secuencia, rotaciones, origen_de = [], [], []
        for fid, num, rot in paginas:
            if fid in ubicacion and 0 <= num < ubicacion[fid][1]:
                secuencia.append(ubicacion[fid][0] + num)
                rotaciones.append(int(rot) % 360)
                origen_de.append((fid, num))
        if not secuencia:
            raise ArchivoInvalido("No quedó ninguna página válida para guardar.")

        doc = pymupdf.open(base_ruta)
        try:
            doc.select(secuencia)
            # Las páginas repetidas comparten objeto: se separan para poder rotarlas por su cuenta.
            if len(set(secuencia)) != len(secuencia):
                vistos = set()
                for i in range(doc.page_count):
                    if doc[i].xref in vistos:
                        doc.fullcopy_page(i, i)
                        doc.delete_page(i + 1)
                    vistos.add(doc[i].xref)
            n = len(rotaciones)
            for i, rot in enumerate(rotaciones):
                if rot:
                    pagina = doc[i]
                    pagina.set_rotation((pagina.rotation + rot) % 360)
                if i % 400 == 0:
                    trabajo.revisar()
                    trabajo.progreso(0.65 + 0.2 * i / n, "Aplicando cambios…")
            # marcadores de cada fuente llevados a su nueva posición; adjuntos y metadatos
            toc = []
            for fid in usadas:
                if fid not in extras:
                    continue
                mapa = {}
                for nueva, (f, num) in enumerate(origen_de):
                    if f == fid and num not in mapa:
                        mapa[num] = nueva
                toc += toc_reubicado(extras[fid][0], mapa)
                copiar_adjuntos(extras[fid][1], doc)
            if toc:
                try:
                    doc.set_toc(toc_reubicado([[n, t, p] for n, t, p in sorted(toc, key=lambda e: e[2])],
                                              {i: i for i in range(doc.page_count)}))
                except Exception:
                    pass
            primera = next((extras[f][2] for f, _ in origen_de if f in extras and
                            not os.path.basename(fuentes[f]).startswith("en_blanco_")), None)   # (las hojas en blanco no cuentan)
            if primera:
                try:
                    doc.set_metadata({k: v for k, v in primera.items() if v and k in
                                      ("title", "author", "subject", "keywords", "creator", "producer",
                                       "creationDate", "modDate")})
                except Exception:
                    pass
            trabajo.progreso(0.9, "Escribiendo el archivo final…")
            doc.save(tmp_final, **opciones_guardado(optimizar))
        finally:
            doc.close()
        reemplazar_archivo(tmp_final, destino)
        trabajo.progreso(1.0, "Listo")
        return len(secuencia)
    finally:
        borrar_silencioso(tmp_final)
        import shutil
        shutil.rmtree(carpeta_tmp, ignore_errors=True)


# ---------------------------------------------------------------------------- DIVIDIR / EXTRAER
def parsear_paginas(texto, total):
    """'1-3, 5, 8-' -> [(0, 2), (4, 4), (7, total-1)] en base 0. Lanza ValueError con un mensaje claro."""
    limpio = (texto or "").replace(" ", "").replace(";", ",").replace("–", "-")
    if not limpio.strip(","):
        raise ValueError("Escribe las páginas, por ejemplo: 1-3, 5, 8-10")
    tramos = []
    for parte in limpio.split(","):
        if not parte:
            continue
        m = re.fullmatch(r"(\d+)|(\d*)-(\d*)", parte)
        if not m or parte == "-":
            raise ValueError(f"No entiendo «{parte}». Usa números y guiones, por ejemplo: 1-3, 5, 8-10")
        if m.group(1):
            a = b = int(m.group(1))
        else:
            a = int(m.group(2)) if m.group(2) else 1
            b = int(m.group(3)) if m.group(3) else total
        if a < 1 or b < 1:
            raise ValueError("Las páginas empiezan en 1.")
        if a > total:
            raise ValueError(f"La página {a} no existe: el PDF tiene {total} páginas.")
        if a > b:
            raise ValueError(f"El rango «{parte}» está al revés (escribe el número menor primero).")
        tramos.append((a - 1, min(b, total) - 1))
    return tramos


def _ancho(n):
    return max(2, len(str(n)))


def planificar_division(total, modo, valor, toc=None):
    """
    Devuelve [(sufijo_del_nombre, [(desde, hasta), ...]), ...] en base 0.
    Modos: cada_pagina, cada_n, despues_de, rangos, extraer, marcadores. (tamano se decide al dividir)
    """
    if total <= 0:
        return []
    if modo == "cada_pagina":
        w = _ancho(total)
        return [(f"pag_{i + 1:0{w}d}", [(i, i)]) for i in range(total)]
    if modo == "cada_n":
        try:
            n = int(str(valor).strip())
        except ValueError:
            raise ValueError("Escribe cuántas páginas debe tener cada parte (un número).")
        if n < 1:
            raise ValueError("Cada parte debe tener al menos 1 página.")
        partes = [(a, min(a + n - 1, total - 1)) for a in range(0, total, n)]
        w = _ancho(len(partes))
        return [(f"parte_{k + 1:0{w}d}", [t]) for k, t in enumerate(partes)]
    if modo == "despues_de":
        cortes = set()
        for a, b in parsear_paginas(valor, total):
            cortes.update(range(a, b + 1))
        cortes = sorted(c for c in cortes if c < total - 1)
        inicio, partes = 0, []
        for c in cortes:
            partes.append((inicio, c))
            inicio = c + 1
        partes.append((inicio, total - 1))
        w = _ancho(len(partes))
        return [(f"parte_{k + 1:0{w}d}", [t]) for k, t in enumerate(partes)]
    if modo == "rangos":
        tramos = parsear_paginas(valor, total)
        w = _ancho(len(tramos))
        return [(f"parte_{k + 1:0{w}d}_" + (f"pags_{a + 1}-{b + 1}" if a != b else f"pag_{a + 1}"), [(a, b)])
                for k, (a, b) in enumerate(tramos)]
    if modo == "extraer":
        return [("extracto", parsear_paginas(valor, total))]
    if modo == "marcadores":
        try:
            nivel = int(str(valor).strip() or 1)
        except ValueError:
            nivel = 1
        entradas, vistas = [], set()
        for niv, titulo, pag in sorted((e for e in (toc or []) if e[0] == nivel and 1 <= e[2] <= total),
                                       key=lambda e: e[2]):
            if pag not in vistas:
                vistas.add(pag)
                entradas.append((titulo, pag - 1))
        if not entradas:
            raise ValueError(f"Este PDF no tiene marcadores (índice) de nivel {nivel}.")
        partes = []
        if entradas[0][1] > 0:
            partes.append(("Inicio", (0, entradas[0][1] - 1)))
        for k, (titulo, inicio) in enumerate(entradas):
            fin = entradas[k + 1][1] - 1 if k + 1 < len(entradas) else total - 1
            partes.append((titulo, (inicio, fin)))
        w = _ancho(len(partes))
        return [(f"{k + 1:0{w}d} - {nombre_seguro(t, 60)}", [r]) for k, (t, r) in enumerate(partes)]
    raise ValueError("Modo de división desconocido.")


def _pdf_de_tramos(src, tramos):
    nuevo = pymupdf.open()
    mapa = {}
    for a, b in tramos:
        for p in range(a, b + 1):
            mapa.setdefault(p, nuevo.page_count + p - a)
        nuevo.insert_pdf(src, from_page=a, to_page=b)
    try:
        toc = toc_reubicado(src.get_toc(simple=True), mapa)
        if toc:
            nuevo.set_toc(toc)
    except Exception:
        pass
    copiar_adjuntos(adjuntos_de(src), nuevo)
    copiar_metadatos(src, nuevo)
    return nuevo


def _guardar_bytes(datos, destino):
    tmp = destino + ".tmp"
    with open(tmp, "wb") as f:
        f.write(datos)
    reemplazar_archivo(tmp, destino)


def dividir_pdf(ruta, modo, valor, carpeta, trabajo, reemplazar=False):
    doc, _ = abrir_como_pdf(ruta)
    base = nombre_seguro(os.path.splitext(os.path.basename(ruta))[0], 60)
    usadas = set()
    try:
        total = doc.page_count
        if modo == "tamano":
            return _dividir_por_tamano(doc, ruta, base, valor, carpeta, trabajo, reemplazar, usadas)
        plan = planificar_division(total, modo, valor, doc.get_toc(simple=True))
        for k, (sufijo, tramos) in enumerate(plan):
            trabajo.revisar()
            trabajo.progreso(k / len(plan), f"Creando archivo {k + 1} de {len(plan)}…")
            destino = elegir_salida(os.path.join(carpeta, f"{base}_{sufijo}.pdf"), reemplazar, usadas)
            parte = _pdf_de_tramos(doc, tramos)
            try:
                datos = parte.tobytes(**opciones_guardado(True))
            finally:
                parte.close()
            _guardar_bytes(datos, destino)
            trabajo.salidas.append(destino)
        trabajo.progreso(1.0, "Listo")
    finally:
        doc.close()


def _dividir_por_tamano(doc, ruta, base, valor, carpeta, trabajo, reemplazar, usadas):
    try:
        mb = float(str(valor).replace(",", "."))
    except ValueError:
        raise ValueError("Escribe el tamaño máximo en MB, por ejemplo: 10")
    if mb <= 0:
        raise ValueError("El tamaño máximo debe ser mayor que 0.")
    limite = mb * 1024 * 1024
    total = doc.page_count
    por_pagina = max(_peso(ruta) / max(total, 1), 1)
    paso = max(1, int(limite * 0.9 / por_pagina))
    pendientes = [(a, min(a + paso - 1, total - 1)) for a in range(0, total, paso)]
    k = 0
    while pendientes:
        trabajo.revisar()
        a, b = pendientes.pop(0)
        trabajo.progreso(a / total, f"Creando parte {k + 1} (páginas {a + 1} a {b + 1})…")
        parte = _pdf_de_tramos(doc, [(a, b)])
        try:
            datos = parte.tobytes(**opciones_guardado(True))
        finally:
            parte.close()
        if len(datos) > limite and b > a:  # se pasó: lo partimos en proporción y reintentamos
            n = max(1, min(b - a, int((b - a + 1) * limite * 0.9 / len(datos))))
            pendientes[0:0] = [(a, a + n - 1), (a + n, b)]
            continue
        k += 1
        destino = elegir_salida(os.path.join(carpeta, f"{base}_parte_{k:03d}.pdf"), reemplazar, usadas)
        _guardar_bytes(datos, destino)
        trabajo.salidas.append(destino)
        if len(datos) > limite:
            trabajo.log(f"⚠ La página {a + 1} sola ya pesa {tamano_legible(len(datos))} "
                        f"(más que el límite); quedó en su propio archivo.", "aviso")
    trabajo.progreso(1.0, "Listo")


# ---------------------------------------------------------------------------- ALTERNAR Y ROTAR
def secuencia_alternada(n_a, n_b, invertir_b=False):
    """A1, B1, A2, B2… (B al revés si se escaneó la otra cara empezando por el final)."""
    orden_b = list(range(n_b - 1, -1, -1)) if invertir_b else list(range(n_b))
    secuencia = []
    for i in range(max(n_a, n_b)):
        if i < n_a:
            secuencia.append((0, i, 0))
        if i < n_b:
            secuencia.append((1, orden_b[i], 0))
    return secuencia


def alternar_pdfs(ruta_a, ruta_b, destino, trabajo, invertir_b=False):
    cuentas = []
    for ruta in (ruta_a, ruta_b):
        doc, _ = abrir_como_pdf(ruta)
        cuentas.append(doc.page_count)
        doc.close()
    paginas = secuencia_alternada(cuentas[0], cuentas[1], invertir_b)
    exportar_paginas(paginas, [ruta_a, ruta_b], destino, trabajo)
    trabajo.salidas.append(destino)


def rotar_pdfs(rutas, carpeta, angulo, cuales, trabajo, reemplazar=False):
    """Rota las páginas (todas / impares / pares) de cada archivo y guarda una copia '_rotado'."""
    usadas = set()
    total = len(rutas)
    for i, ruta in enumerate(rutas):
        trabajo.revisar()
        trabajo.progreso(i / total, f"Rotando {i + 1} de {total}: {os.path.basename(ruta)}")
        try:
            doc, _ = abrir_como_pdf(ruta)
        except ArchivoInvalido as e:
            trabajo.error(ruta, str(e))
            continue
        base = os.path.splitext(os.path.basename(ruta))[0]
        destino = elegir_salida(os.path.join(carpeta, f"{base}_rotado.pdf"), reemplazar, usadas)
        tmp = destino + ".tmp"
        try:
            for n in range(doc.page_count):
                if (cuales == "impares" and n % 2 == 1) or (cuales == "pares" and n % 2 == 0):
                    continue
                pagina = doc[n]
                pagina.set_rotation((pagina.rotation + angulo) % 360)
            doc.save(tmp, garbage=1, deflate=True)
        except Exception as e:
            trabajo.error(ruta, f"no se pudo rotar ({e})")
            borrar_silencioso(tmp)
            continue
        finally:
            doc.close()
        try:
            reemplazar_archivo(tmp, destino)
            trabajo.salidas.append(destino)
        except PermissionError as e:
            trabajo.error(ruta, str(e))
    if not trabajo.salidas:
        raise ArchivoInvalido("Ninguno de los archivos se pudo rotar.")
    trabajo.progreso(1.0, "Listo")


# ---------------------------------------------------------------------------- WORD
class _ProgresoPdf2Docx(logging.Handler):
    """Lee los mensajes de pdf2docx para mostrar avance por página y permitir cancelar."""

    # Fracción del avance de cada etapa de pdf2docx: (inicio, peso)
    ETAPAS = {"Analizando": (0.0, 0.3), "Leyendo": (0.3, 0.5), "Escribiendo": (0.8, 0.2)}

    def __init__(self, trabajo, nombre):
        super().__init__(level=logging.INFO)
        self.trabajo, self.nombre = trabajo, nombre
        self.fase = "Analizando"

    def avance(self, actual, total):
        base, peso = self.ETAPAS[self.fase]
        self.trabajo.progreso(base + peso * (actual - 1) / max(total, 1),
                              f"{self.fase} página {actual} de {total} — {self.nombre}")
        # Lanzar la excepción aquí detiene pdf2docx entre página y página.
        if self.trabajo._cancelar.is_set():
            raise Cancelado()

    def emit(self, record):
        try:
            msg = record.getMessage()
        except Exception:
            return
        if "Parsing pages" in msg:
            self.fase = "Leyendo"
        elif "Creating pages" in msg:
            self.fase = "Escribiendo"
        elif record.levelno >= logging.ERROR:
            self.trabajo.log(f"⚠ {self.nombre}: se omitió una página con problemas", "aviso")
        m = re.match(r"\((\d+)/(\d+)\) Page", msg)
        if m:
            self.avance(int(m.group(1)), int(m.group(2)))
        elif self.trabajo._cancelar.is_set():
            raise Cancelado()


_progreso_word_actual = None


def _enganchar_analisis_pdf2docx():
    """pdf2docx no informa avance al 'analizar' el documento; lo añadimos (si su versión lo permite)."""
    try:
        from pdf2docx.page.RawPageFactory import RawPageFactory
    except Exception:
        return
    if getattr(RawPageFactory, "_enganchado_unificador", False):
        return
    original = RawPageFactory.create.__func__

    def create(cls, page_engine, *args, **kwargs):
        p = _progreso_word_actual
        if p is not None and p.fase == "Analizando":
            try:
                p.avance(page_engine.number + 1, page_engine.parent.page_count)
            except Cancelado:
                raise
            except Exception:
                pass
        return original(cls, page_engine, *args, **kwargs)

    RawPageFactory.create = classmethod(create)
    RawPageFactory._enganchado_unificador = True


# Opciones de salida que fija cada trabajo (ver ejecutar_trabajo)
OPCIONES_SALIDA = {"modo_word": "auto", "ext_word": ".docx", "diseno_excel": "documento"}


def _copiar_a_destino(origen, destino):
    """Copia (aunque esté en otro disco) a un temporal junto al destino y lo reemplaza."""
    import shutil
    tmp = destino + ".tmp"
    shutil.copyfile(origen, tmp)
    reemplazar_archivo(tmp, destino)


_VML_FORMA = re.compile(r'(<v:(?:shape|rect|line|oval|polyline|roundrect|group|image)\b[^>]*?\sstyle=")([^"]*)(")')


def _vml_respecto_a_pagina(x):
    """Las formas VML sueltas (rayas, bordes y fondos de celdas de formularios) vienen en coordenadas de
    página pero sin decirlo, y se leían respecto al margen (1 cm corridas). Además quedaban DELANTE de
    los cuadros de texto (un fondo gris tapaba la letra): se mandan detrás, conservando su orden.
    Las que están dentro de un grupo se miden dentro del grupo: solo se corrige la etiqueta del grupo."""
    orden = [0]

    def _vml_a_pagina(coincidencia):
        estilo = coincidencia.group(2)
        if "position:absolute" in estilo:
            if "mso-position-horizontal-relative" not in estilo:
                estilo += ";mso-position-horizontal-relative:page"
            if "mso-position-vertical-relative" not in estilo:
                estilo += ";mso-position-vertical-relative:page"
            if "z-index" not in estilo:
                orden[0] += 1
                estilo += f";z-index:{-251658240 + orden[0]}"   # detrás del texto, en el mismo orden
        return coincidencia.group(1) + estilo + coincidencia.group(3)

    partes, inicio = [], 0
    for g in re.finditer(r"<v:group\b.*?</v:group>", x, re.S):
        partes.append(_VML_FORMA.sub(_vml_a_pagina, x[inicio:g.start()]))
        bloque = g.group(0)
        fin_etiqueta = bloque.index(">") + 1
        partes.append(_VML_FORMA.sub(_vml_a_pagina, bloque[:fin_etiqueta]) + bloque[fin_etiqueta:])
        inicio = g.end()
    partes.append(_VML_FORMA.sub(_vml_a_pagina, x[inicio:]))
    return "".join(partes)


def _corregir_docx_libreoffice(ruta):
    """LibreOffice ubica los objetos respecto al margen pero con coordenadas de página:
    todo quedaba corrido el ancho del margen. Los referimos a la página para que nada se mueva."""
    import zipfile
    tmp = ruta + ".fix"
    with zipfile.ZipFile(ruta) as zi, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
        for item in zi.infolist():
            datos = zi.read(item.filename)
            if item.filename == "word/document.xml":
                x = datos.decode("utf-8")
                x = re.sub(r'(<wp:positionH relativeFrom=")(column|margin|character)(")', r"\1page\3", x)
                x = re.sub(r'(<wp:positionV relativeFrom=")(paragraph|margin|line)(")', r"\1page\3", x)
                x = x.replace("mso-position-horizontal-relative:text", "mso-position-horizontal-relative:page")
                x = x.replace("mso-position-vertical-relative:text", "mso-position-vertical-relative:page")
                x = _vml_respecto_a_pagina(x)
                datos = x.encode("utf-8")
            zo.writestr(item, datos)
    os.replace(tmp, ruta)


def pdf_a_word(ruta_pdf, destino, trabajo, nombre_visible=None, modo=None):
    """
    Convierte a .docx u .odt (según la extensión de «destino»). Modo:
      "fiel"  -> cada cosa en su lugar (LibreOffice; si no hay, Microsoft Word)
      "fluido"-> texto continuo, más fácil de editar (pdf2docx)
      "auto"  -> fiel si hay LibreOffice, si no Microsoft Word, si no pdf2docx
    Devuelve el método usado.
    """
    modo = modo or OPCIONES_SALIDA.get("modo_word", "auto")
    ext = os.path.splitext(destino)[1].lower()
    nombre = nombre_visible or os.path.basename(ruta_pdf)
    usar_lo = PROGRAMA_OFICINA in ("auto", "libreoffice") and buscar_libreoffice()
    if usar_lo and (ext == ".odt" or modo in ("auto", "fiel")):
        trabajo.progreso(0.1, f"Convirtiendo con LibreOffice, fiel al diseño — {nombre}")
        with tempfile.TemporaryDirectory(prefix="updf_word_") as tmp:
            formato = "odt" if ext == ".odt" else "docx:MS Word 2007 XML"
            salida = _libreoffice_convertir(ruta_pdf, tmp, formato, "writer_pdf_import", trabajo)
            if salida:
                if ext == ".docx":
                    _corregir_docx_libreoffice(salida)
                _copiar_a_destino(salida, destino)
                trabajo.progreso(1.0, f"Listo — {nombre}")
                return "libreoffice"
        trabajo.log(f"⚠ LibreOffice no pudo convertir «{nombre}»; se usa el método alternativo.", "aviso")
    if ext == ".odt":
        raise ArchivoInvalido("para guardar en .odt (LibreOffice) hace falta tener LibreOffice instalado")
    if modo in ("auto", "fiel") and PROGRAMA_OFICINA in ("auto", "office") and hay_microsoft_office("Word"):
        trabajo.progreso(0.1, f"Convirtiendo con Microsoft Word — {nombre}")
        tmp_docx = destino + ".tmp.docx"
        try:
            if _office_ejecutar("pdf2word", ruta_pdf, tmp_docx, trabajo):
                reemplazar_archivo(tmp_docx, destino)
                trabajo.progreso(1.0, f"Listo — {nombre}")
                return "word"
        finally:
            borrar_silencioso(tmp_docx)
    _word_pdf2docx(ruta_pdf, destino, trabajo, nombre)
    return "pdf2docx"


def _word_pdf2docx(ruta_pdf, destino, trabajo, nombre_visible=None):
    global _progreso_word_actual
    from pdf2docx import Converter

    _enganchar_analisis_pdf2docx()
    nombre = nombre_visible or os.path.basename(ruta_pdf)
    raiz = logging.getLogger()
    for h in list(raiz.handlers):  # pdf2docx agrega su propio manejador de consola
        raiz.removeHandler(h)
    raiz.setLevel(logging.INFO)
    manejador = _ProgresoPdf2Docx(trabajo, nombre)
    raiz.addHandler(manejador)
    _progreso_word_actual = manejador
    tmp = destino + ".tmp.docx"
    convertidor = None
    try:
        convertidor = Converter(ruta_pdf)
        convertidor.convert(tmp, multi_processing=False, clip_image_res_ratio=6.0)
        convertidor.close()
        convertidor = None
        reemplazar_archivo(tmp, destino)
    except Exception:
        # pdf2docx puede envolver nuestra señal de cancelación en su propia excepción
        if trabajo._cancelar.is_set():
            raise Cancelado()
        raise
    finally:
        _progreso_word_actual = None
        raiz.removeHandler(manejador)
        if convertidor is not None:
            try:
                convertidor.close()
            except Exception:
                pass
        borrar_silencioso(tmp)


def _preparar_para_conversion(ruta, carpeta_tmp):
    """Devuelve una ruta de PDF lista para pdf2docx (descifra o convierte imágenes si hace falta)."""
    doc, original = abrir_como_pdf(ruta)
    try:
        paginas = doc.page_count
        if original:
            return ruta, paginas
        tmp = os.path.join(carpeta_tmp, f"conv_{abs(hash(ruta))}.pdf")
        doc.save(tmp, garbage=1)
        return tmp, paginas
    finally:
        doc.close()


# ---------------------------------------------------------------------------- EXCEL
_NUM_SIMPLE = re.compile(r"^-?(?:0|[1-9]\d{0,14})(?:\.\d+)?$")
_NUM_MILES = re.compile(r"^-?[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?$")


def _valor_celda(valor, ilegales):
    if valor is None:
        return None
    texto = ilegales.sub("", str(valor)).strip()
    if not texto:
        return None
    if _NUM_SIMPLE.match(texto) or _NUM_MILES.match(texto):
        limpio = texto.replace(",", "")
        try:
            return float(limpio) if "." in limpio else int(limpio)
        except ValueError:
            pass
    return texto[:EXCEL_MAX_TEXTO]


def _texto_en_filas(pagina):
    """Convierte el texto de una página en filas; separa columnas cuando hay mucho espacio."""
    return [celdas for _, celdas in _lineas_de_palabras(pagina.get_text("words"))]


def _lineas_de_palabras(palabras):
    """Agrupa palabras en líneas -> [(y_superior, [celdas])], cortando celdas en los espacios grandes."""
    if not palabras:
        return []
    palabras.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lineas, actual, y_ref, alto_ref = [], [], None, None
    for w in palabras:
        yc, alto = (w[1] + w[3]) / 2, max(w[3] - w[1], 1)
        if actual and abs(yc - y_ref) > 0.5 * min(alto, alto_ref):
            lineas.append(actual)
            actual = []
        if not actual:
            y_ref, alto_ref = yc, alto
        actual.append(w)
    if actual:
        lineas.append(actual)

    filas = []
    for linea in lineas:
        linea.sort(key=lambda w: w[0])
        alto = sorted(w[3] - w[1] for w in linea)[len(linea) // 2]
        celdas, celda, x_fin = [], [], None
        for w in linea:
            if celda and w[0] - x_fin > 0.8 * alto:
                celdas.append(" ".join(celda))
                celda = []
            celda.append(w[4])
            x_fin = w[2]
        celdas.append(" ".join(celda))
        filas.append((min(w[1] for w in linea), celdas))
    return filas


def contenido_de_pagina(pagina, ia=False):
    """Todo el contenido en orden de lectura: [("texto", [celdas]) | ("tabla", filas)].
    El texto que está fuera de las tablas también se conserva."""
    bloques = []
    cajas_tablas = []
    for tabla in _buscar_tablas(pagina, ia):
        try:
            filas = tabla.extract()
        except Exception:
            continue
        if filas:
            caja = pymupdf.Rect(tabla.bbox)
            cajas_tablas.append(caja)
            bloques.append((caja.y0, 0, "tabla", filas))
    fuera = []
    for w in pagina.get_text("words"):
        centro = pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)
        if not any(centro in c for c in cajas_tablas):
            fuera.append(w)
    for y, celdas in _lineas_de_palabras(fuera):
        bloques.append((y, 1, "texto", celdas))
    bloques.sort(key=lambda b: (b[0], b[1]))
    return [(tipo, contenido) for _, _, tipo, contenido in bloques]


def _nombre_hoja(nombre, usados):
    base = re.sub(r"[\[\]:*?/\\]", "_", nombre)[:28] or "Hoja"
    candidato, i = base, 2
    while candidato.lower() in usados or candidato.lower() == "history":
        candidato = f"{base[:25]} ({i})"
        i += 1
    usados.add(candidato.lower())
    return candidato


def _excel_documento(rutas, destino, trabajo, ia=False):
    """Excel «parecido al documento»: una hoja por documento, con todo el texto en orden de lectura
    y las tablas con bordes; sin columnas técnicas."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    fino = Side(style="thin", color="7F8C9D")
    borde = Border(left=fino, right=fino, top=fino, bottom=fino)
    negrita = Font(bold=True)
    fondo_enc = PatternFill("solid", fgColor="DCE6F1")
    fondo_pag = PatternFill("solid", fgColor="EDEFF2")
    ajuste = Alignment(wrap_text=True, vertical="top")
    tmp = destino + ".tmp.xlsx"
    libro = Workbook(write_only=True)
    usados, hojas = set(), 0
    total = len(rutas)
    try:
        for i, ruta in enumerate(rutas):
            trabajo.revisar()
            nombre = os.path.basename(ruta)
            try:
                doc, _ = abrir_como_pdf(ruta)
            except ArchivoInvalido as e:
                trabajo.error(ruta, str(e))
                continue
            filas = []
            try:
                n = doc.page_count
                for p in range(n):
                    trabajo.revisar()
                    trabajo.progreso((i + p / n) / total, f"Leyendo {nombre}: página {p + 1} de {n}")
                    if n > 1:
                        filas.append(("pagina", [f"Página {p + 1}"]))
                    for tipo, contenido in contenido_de_pagina(doc[p], ia):
                        if tipo == "texto":
                            filas.append(("texto", contenido))
                        else:
                            for j, fila in enumerate(contenido):
                                filas.append(("encabezado" if j == 0 else "celda", fila))
                            filas.append(("vacia", []))
            except Cancelado:
                raise
            except Exception as e:
                trabajo.error(ruta, f"error al leer ({e})")
                continue
            finally:
                doc.close()
            if not any(t in ("texto", "celda", "encabezado") for t, _ in filas):
                filas.append(("texto", ["(Este documento no tiene texto: parece un escaneo o una imagen.)"]))
                trabajo.log(f"⚠ {nombre}: no se encontró texto (¿es un escaneo?)", "aviso")
            ws = libro.create_sheet(_nombre_hoja(os.path.splitext(nombre)[0], usados))
            hojas += 1
            anchos = {}
            for _, valores in filas:
                for c, v in enumerate(valores):
                    largo = max((len(x) for x in str(v or "").split("\n")), default=0)
                    anchos[c] = max(anchos.get(c, 0), min(largo, 60))
            for c, largo in anchos.items():
                ws.column_dimensions[get_column_letter(c + 1)].width = max(9, largo * 1.1 + 2)
            for k, (tipo, valores) in enumerate(filas):
                if k >= EXCEL_MAX_FILAS - 1:
                    trabajo.log(f"⚠ {nombre}: se alcanzó el límite de filas de Excel.", "aviso")
                    break
                celdas = []
                for v in valores:
                    c = WriteOnlyCell(ws, value=_valor_celda(v, ILLEGAL_CHARACTERS_RE))
                    if tipo in ("encabezado", "celda"):
                        c.border = borde
                        c.alignment = ajuste
                    if tipo == "encabezado":
                        c.font = negrita
                        c.fill = fondo_enc
                    elif tipo == "pagina":
                        c.font = Font(bold=True, color="5F6B7A")
                        c.fill = fondo_pag
                    celdas.append(c)
                ws.append(celdas)
        if hojas == 0:
            raise ArchivoInvalido("Ninguno de los archivos se pudo procesar.")
        trabajo.progreso(0.999, "Guardando el Excel…")
        libro.save(tmp)
        reemplazar_archivo(tmp, destino)
        return hojas
    finally:
        cerrar_libro(libro)
        borrar_silencioso(tmp)


def ia_tablas_disponible():
    """La detección de tablas con IA solo existe en PyMuPDF 2.x (y si su módulo de IA está instalado)."""
    try:
        import importlib.util
        import inspect
        if "use_layout" not in inspect.signature(pymupdf.Page.find_tables).parameters:
            return False
        return importlib.util.find_spec("onnxruntime") is not None
    except Exception:
        return False


def _buscar_tablas(pagina, ia=False):
    """Detección clásica (rápida) o con el modelo de IA de PyMuPDF 2.x (más precisa, más lenta)."""
    try:
        return pagina.find_tables(use_layout=ia).tables
    except TypeError:  # PyMuPDF antiguo: no tiene la opción use_layout
        pass
    except Exception:
        if ia:  # si la IA falla, probamos con el método clásico
            return _buscar_tablas(pagina, ia=False)
        return []
    try:
        return pagina.find_tables().tables
    except Exception:
        return []


def bloques_de_pagina(pagina, incluir_texto=True, ia=False):
    """Devuelve [(origen, filas, tiene_encabezado)] con las tablas (o el texto) de la página."""
    bloques = []
    tablas = _buscar_tablas(pagina, ia)
    for n, tabla in enumerate(tablas, 1):
        try:
            filas = tabla.extract()
        except Exception:
            continue
        if filas:
            bloques.append((f"Tabla {n}", filas, True))
    if not bloques and incluir_texto:
        filas = _texto_en_filas(pagina)
        if filas:
            bloques.append(("Texto", filas, False))
    return bloques


class _HojaExcel:
    """Hoja en modo 'solo escritura' (poca memoria) que continúa en otra hoja al llenarse."""

    ENCABEZADO = ["Archivo", "Página", "Origen", "Contenido →"]

    def __init__(self, libro, nombre, con_archivo):
        self.libro, self.nombre_base, self.con_archivo = libro, nombre, con_archivo
        self.parte = 1
        self._nueva_hoja()

    def _nueva_hoja(self):
        from openpyxl.cell import WriteOnlyCell
        from openpyxl.styles import Font, PatternFill

        titulo = self.nombre_base if self.parte == 1 else f"{self.nombre_base} ({self.parte})"
        self.ws = self.libro.create_sheet(title=titulo[:31])
        self.ws.freeze_panes = "A2"
        anchos = ([38] if self.con_archivo else []) + [8, 10] + [18] * 30
        from openpyxl.utils import get_column_letter
        for i, ancho in enumerate(anchos, 1):
            self.ws.column_dimensions[get_column_letter(i)].width = ancho
        cab = self.ENCABEZADO if self.con_archivo else self.ENCABEZADO[1:]
        fila = []
        for t in cab:
            c = WriteOnlyCell(self.ws, value=t)
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F4E79")
            fila.append(c)
        self.ws.append(fila)
        self.filas = 1

    def agregar(self, fila):
        if self.filas >= EXCEL_MAX_FILAS:
            self.parte += 1
            self._nueva_hoja()
        self.ws.append(fila)
        self.filas += 1


def _escribir_bloques(hoja, prefijo, num_pagina, bloques, ilegales, negrita):
    from openpyxl.cell import WriteOnlyCell

    filas_escritas = 0
    for origen, filas, con_encabezado in bloques:
        for j, fila in enumerate(filas):
            valores = [_valor_celda(v, ilegales) for v in fila]
            if all(v is None for v in valores):
                continue
            if con_encabezado and j == 0:
                valores = [WriteOnlyCell(hoja.ws, value=v) for v in valores]
                for c in valores:
                    c.font = negrita
            hoja.agregar(prefijo + [num_pagina, origen] + valores)
            filas_escritas += 1
    return filas_escritas


def pdfs_a_excel(rutas, destino, trabajo, incluir_texto=True, un_solo_libro=True, ia=False, diseno=None):
    """Extrae a Excel. diseno="documento": parecido al documento (una hoja por archivo);
    diseno="datos": una tabla para filtrar con columnas Archivo/Página + hoja Resumen."""
    if (diseno or OPCIONES_SALIDA.get("diseno_excel", "documento")) == "documento":
        return _excel_documento(rutas, destino, trabajo, ia)
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font

    negrita = Font(bold=True)
    tmp = destino + ".tmp.xlsx"
    libro = resumen = hoja = None   # el libro se crea al abrir el primer archivo válido
    filas_resumen = []
    total = len(rutas)
    correctos = 0
    try:
        for i, ruta in enumerate(rutas):
            trabajo.revisar()
            nombre = os.path.basename(ruta)
            try:
                doc, _ = abrir_como_pdf(ruta)
            except ArchivoInvalido as e:
                trabajo.error(ruta, str(e))
                continue
            if libro is None:
                libro = Workbook(write_only=True)
                hoja = _HojaExcel(libro, "Datos", con_archivo=un_solo_libro)
            tablas = filas = 0
            try:
                n_pag = doc.page_count
                for p in range(n_pag):
                    trabajo.revisar()
                    trabajo.progreso((i + p / n_pag) / total,
                                     f"Leyendo tablas: archivo {i + 1} de {total}, página {p + 1} de {n_pag} — {nombre}")
                    bloques = bloques_de_pagina(doc[p], incluir_texto, ia)
                    tablas += sum(1 for b in bloques if b[0].startswith("Tabla"))
                    prefijo = [nombre] if un_solo_libro else []
                    filas += _escribir_bloques(hoja, prefijo, p + 1, bloques, ILLEGAL_CHARACTERS_RE, negrita)
                correctos += 1
                filas_resumen.append([nombre, n_pag, tablas, filas, os.path.dirname(ruta)])
                if filas == 0:
                    trabajo.log(f"⚠ {nombre}: no se encontró texto (¿es un escaneo?)", "aviso")
            except Cancelado:
                raise
            except Exception as e:
                trabajo.error(ruta, f"error al leer ({e})")
            finally:
                doc.close()

        if correctos == 0:
            raise ArchivoInvalido("Ninguno de los archivos se pudo procesar.")

        if un_solo_libro:
            resumen = libro.create_sheet("Resumen")
            from openpyxl.cell import WriteOnlyCell
            from openpyxl.styles import PatternFill

            for col, ancho in zip("ABCDE", (45, 10, 18, 16, 60)):
                resumen.column_dimensions[col].width = ancho
            cab = []
            for t in ("Archivo", "Páginas", "Tablas encontradas", "Filas extraídas", "Carpeta de origen"):
                c = WriteOnlyCell(resumen, value=t)
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="1F4E79")
                cab.append(c)
            resumen.append(cab)
            for fila in filas_resumen:
                resumen.append(fila)

        trabajo.progreso(0.999, "Guardando el Excel…")
        libro.save(tmp)
        reemplazar_archivo(tmp, destino)
        return correctos
    finally:
        cerrar_libro(libro)
        borrar_silencioso(tmp)


# ---------------------------------------------------------------------------- HERRAMIENTAS
NIVELES_COMPRESION = {
    # nivel: (ppp por encima de los cuales se reduce, ppp final, calidad JPEG)
    "baja": (None, 0, 0),            # sin pérdida: solo limpieza y compresión de la estructura
    "recomendada": (180, 150, 80),
    "extrema": (110, 96, 55),
}


def comprimir_pdf(doc, nivel="baja"):
    """«baja» = SIN pérdida (no toca las imágenes). Las otras reducen la resolución de las fotos."""
    umbral, objetivo, calidad = NIVELES_COMPRESION.get(nivel, NIVELES_COMPRESION["baja"])
    if umbral:
        doc.rewrite_images(dpi_threshold=umbral, dpi_target=objetivo, quality=calidad, lossy=True,
                           lossless=True, bitonal=True, color=True, gray=True)
    if not doc.is_form_pdf:   # en formularios rellenables se dejan las fuentes completas (para escribir)
        try:
            doc.subset_fonts()
        except Exception:
            pass


def _posicion_en_hoja(pagina, ancho, alto, posicion, margen=24):
    """Rectángulo (en coordenadas visibles) para un texto en una de 6 posiciones."""
    r = pagina.rect
    vertical, horizontal = posicion.split("-")
    y0 = r.y1 - margen - alto if vertical == "abajo" else r.y0 + margen
    x0 = {"izquierda": r.x0 + margen, "centro": (r.width - ancho) / 2,
          "derecha": r.x1 - margen - ancho}[horizontal]
    return pymupdf.Rect(x0, y0, x0 + ancho, y0 + alto)


def _texto_visible(pagina, rect, texto, tamano, color=(0, 0, 0), fuente="helv", alineacion=1, opacidad=1.0):
    """Escribe texto en un rectángulo dado en coordenadas visibles (respeta páginas giradas)."""
    destino = rect * pagina.derotation_matrix
    destino.normalize()
    return pagina.insert_textbox(destino, texto, fontsize=tamano, fontname=fuente, color=color,
                                 align=alineacion, rotate=pagina.rotation, fill_opacity=opacidad,
                                 stroke_opacity=opacidad)


def numerar_paginas(doc, formato="Página {n} de {total}", posicion="abajo-centro", inicio=1, tamano=10,
                    omitir_primera=False):
    total = doc.page_count
    for i, pagina in enumerate(doc):
        if omitir_primera and i == 0:
            continue
        texto = formato.replace("{n}", str(i + inicio)).replace("{total}", str(total + inicio - 1))
        ancho = pymupdf.get_text_length(texto, fontname="helv", fontsize=tamano) + 6
        rect = _posicion_en_hoja(pagina, ancho, tamano * 1.6, posicion)
        _texto_visible(pagina, rect, texto, tamano, alineacion=1)


def marca_de_agua(doc, texto, tamano=60, opacidad=0.18, color=(0.75, 0.1, 0.1), diagonal=True):
    for pagina in doc:
        r = pagina.rect
        largo = pymupdf.get_text_length(texto, fontname="helv", fontsize=tamano)
        tam = tamano
        if largo > r.width * 1.2:   # que quepa en la hoja
            tam = tamano * r.width * 1.2 / largo
            largo = r.width * 1.2
        centro = pymupdf.Point(r.width / 2, r.height / 2)
        inicio = pymupdf.Point(centro.x - largo / 2, centro.y + tam / 3)
        angulo = 45 if diagonal else 0
        giro = pymupdf.Matrix(angulo)
        # coordenadas visibles -> de la página (por si está girada)
        pagina.insert_text(inicio * pagina.derotation_matrix, texto, fontsize=tam, fontname="helv", color=color,
                           fill_opacity=opacidad, stroke_opacity=opacidad, overlay=True,
                           morph=(centro * pagina.derotation_matrix, giro), rotate=pagina.rotation)


def _abrir_para_herramienta(ruta, clave=None):
    if os.path.splitext(ruta)[1].lower() == ".pdf":
        try:
            doc = pymupdf.open(ruta)
        except Exception:
            raise ArchivoInvalido("no se pudo abrir (archivo dañado o no es un PDF válido)")
        if doc.needs_pass and not doc.authenticate(clave or ""):
            doc.close()
            raise ArchivoInvalido("contraseña incorrecta" if clave else "está protegido con contraseña "
                                  "(usa «Desbloquear» con su clave)")
        return doc
    doc, _ = abrir_como_pdf(ruta)
    return doc


def _aplicar_herramienta(doc, h, opciones):
    import herramientas2_pdf as h2
    if h == "comprimir":
        comprimir_pdf(doc, opciones.get("nivel", "baja"))
    elif h == "numerar":
        h2.numerar_avanzado(doc, opciones)
    elif h == "marca":
        h2.marca_avanzada(doc, opciones)
    elif h == "recortar":
        n = h2.recortar_documento(doc, opciones)
        if not n:
            raise ArchivoInvalido("no hay nada que recortar (las páginas están en blanco o el recorte no cabe)")
    elif h == "formularios":
        modo = opciones.get("modo_form", "rellenar")
        if modo == "detectar":
            cuenta = h2.crear_campos(doc, opciones.get("resaltar", False))
            if not sum(cuenta.values()):
                raise ArchivoInvalido("no se encontraron espacios para rellenar (líneas, casillas o celdas vacías)")
        elif modo == "rellenar":
            h2.rellenar_formulario(doc, opciones.get("valores", {}))
            if opciones.get("aplanar"):
                h2.aplanar_formulario(doc)
        elif modo == "aplanar":
            if not h2.aplanar_formulario(doc):
                raise ArchivoInvalido("no tiene campos de formulario")


def imagen_original_de_pagina(pagina):
    """Si la página es un escaneo (una sola imagen que la ocupa entera, derecha, sin texto visible ni
    dibujos encima), devuelve (xref, info) de esa imagen para guardarla con sus píxeles originales.
    Si no, None (entonces se dibuja la página)."""
    try:
        if pagina.rotation % 360 or pagina.get_drawings():
            return None
        if any(sp.get("type") != 3 and sp.get("opacity", 1) > 0 for sp in pagina.get_texttrace()):
            return None   # hay texto visible encima: hay que dibujar la página para no perderlo
        infos = pagina.get_image_info(xrefs=True)
        if len(infos) != 1 or not infos[0].get("xref") or infos[0].get("has-mask"):
            return None
        info = infos[0]
        a, b, c, d = info["transform"][:4]
        if abs(b) > 1e-3 or abs(c) > 1e-3 or a <= 0 or d <= 0:
            return None
        caja, hoja = pymupdf.Rect(info["bbox"]), pagina.rect
        if caja.width < hoja.width * 0.97 or caja.height < hoja.height * 0.97:
            return None
        return info["xref"], info
    except Exception:
        return None


def nombre_salida_herramienta(h, base, opciones):
    """Nombre del archivo (o carpeta) que crea cada herramienta para un documento «base»."""
    if h == "imagenes":
        return base
    if h == "markdown":
        return base + ".md"
    if h == "resumir":
        return base + "_resumen" + opciones.get("formato_resumen", ".pdf")
    if h == "traducir":
        return f"{base}_traducido_{opciones.get('destino_idioma', 'es')}.pdf"
    if h == "html":
        return base + ".pdf"
    if h == "formularios":
        return base + {"detectar": "_formulario", "rellenar": "_rellenado",
                       "aplanar": "_aplanado"}.get(opciones.get("modo_form", "rellenar"), "_formulario") + ".pdf"
    return base + {"comprimir": "_comprimido", "proteger": "_protegido", "desbloquear": "_desbloqueado",
                   "numerar": "_numerado", "marca": "_marca_agua", "reparar": "_reparado", "ocr": "_ocr",
                   "censurar": "_censurado", "pdfa": "_pdfa", "recortar": "_recortado"}.get(h, "_resultado") + ".pdf"


def _guardar_resultado(doc, destino, h, opciones):
    tmp = destino + ".tmp"
    guardar = dict(garbage=3 if h in ("comprimir", "censurar") else 2, deflate=True,
                   clean=h in ("comprimir", "censurar"))
    if h == "comprimir":   # compresión sin pérdida de lo que esté sin comprimir
        guardar.update(deflate_images=True, deflate_fonts=True)
    if _OBJSTMS:
        guardar["use_objstms"] = 1
    if h == "proteger":
        permisos = int(pymupdf.PDF_PERM_ACCESSIBILITY)
        if opciones.get("permitir_imprimir", True):
            permisos |= int(pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ)
        if opciones.get("permitir_copiar", True):
            permisos |= int(pymupdf.PDF_PERM_COPY)
        guardar.update(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=opciones["clave"],
                       owner_pw=opciones.get("clave_duenio") or opciones["clave"], permissions=permisos)
    elif h == "desbloquear":
        guardar.update(encryption=pymupdf.PDF_ENCRYPT_NONE)
    try:
        doc.save(tmp, **guardar)
    except Exception:
        if not guardar.get("clean"):
            raise
        guardar["clean"] = False
        doc.save(tmp, **guardar)
    if h == "censurar":                      # no se guarda lo que se censuró: quedaría el dato que se quiso ocultar
        with sin_copia_de_seguridad():
            reemplazar_archivo(tmp, destino)
        _avisar_respaldos_previos(destino, "Censurar", [t for t in re.split(r"[\n;]+", opciones.get("terminos", "")) if t.strip()])
    else:
        reemplazar_archivo(tmp, destino)


def vista_previa_herramienta(opciones, destino, traductor=None):
    """Igual que _vista_previa_herramienta, sin copias de seguridad: el archivo de la vista previa es de trabajo."""
    antes = getattr(_CONTEXTO_COPIA, "previa", False)
    _CONTEXTO_COPIA.previa = True                 # una vista previa no es un censurado «de verdad»: no marca ni avisa
    try:
        with sin_copia_de_seguridad():
            return _vista_previa_herramienta(opciones, destino, traductor)
    finally:
        _CONTEXTO_COPIA.previa = antes


def _vista_previa_herramienta(opciones, destino, traductor=None):
    """
    Aplica la herramienta solo al PRIMER archivo (o a lo necesario) y guarda el resultado en «destino»,
    para mostrarlo antes de procesar todo. Devuelve un diccionario con «paginas», «antes», «despues»
    y datos propios de cada herramienta.
    """
    import herramientas_pdf as hx
    h = opciones["herramienta"]
    ruta = opciones["rutas"][0]
    with CANDADO_PDF:
        if h == "reparar":
            info = hx.reparar_pdf(ruta, destino)
            info.update(antes=_peso(ruta), despues=_peso(destino))
            return info
        if h == "html":
            import herramientas2_pdf as h2
            info = h2.html_a_pdf(ruta, destino, opciones.get("papel", "A4"), opciones.get("horizontal", False),
                                 opciones.get("margen_mm", 15))
            info.update(antes=_peso(ruta) if os.path.isfile(ruta) else 0, despues=_peso(destino))
            return info
        doc = _abrir_para_herramienta(ruta, opciones.get("clave") if h == "desbloquear" else None)
        try:
            info = {"paginas": doc.page_count, "antes": _peso(ruta)}
            if h == "pdfa":
                import herramientas2_pdf as h2
                info.update(h2.convertir_pdfa(doc, destino, opciones.get("nivel_pdfa", "auto")))
                info["despues"] = _peso(destino)
                return info
            if h == "ocr":
                escaneadas = [i for i, p in enumerate(doc) if hx.necesita_ocr(p) or
                              (opciones.get("todas") and hx.texto_danado(p.get_text()))]
                info["escaneadas"] = len(escaneadas)
                if not escaneadas:
                    info.update(paginas=0, despues=0)
                    return info
                doc.select(escaneadas[:1])   # la vista previa: solo la primera página a reconocer
                info.update(hx.ocr_documento(doc, opciones))
                info["primera"] = escaneadas[0] + 1
                info["muestra"] = " ".join(doc[0].get_text().split())[:220]
                info["paginas"] = 1
            elif h == "censurar":
                info["censurados"] = hx.censurar_documento(doc, opciones)
            elif h == "traducir":
                hasta = list(range(min(2, doc.page_count)))
                doc.select(hasta)
                info["paginas"] = len(hasta)
                info["bloques"] = hx.traducir_documento(doc, traductor, paginas=hasta)
            elif h == "resumir":
                res = hx.resumir(doc, opciones.get("longitud", "medio"))
                doc.close()
                doc = None
                hx.guardar_resumen(res, os.path.basename(ruta), destino)
                with pymupdf.open(destino) as hecho:
                    info.update(paginas=hecho.page_count, despues=_peso(destino), oraciones=len(res["oraciones"]),
                                idioma=res["idioma"])
                return info
            else:
                _aplicar_herramienta(doc, h, opciones)
                if h == "formularios":
                    info["campos"] = sum(1 for pg in doc for _ in pg.widgets())
            guardar = dict(garbage=3 if h in ("comprimir", "censurar") else 1, deflate=True,
                           clean=h in ("comprimir", "censurar"))
            if _OBJSTMS and h == "comprimir":
                guardar["use_objstms"] = 1
            doc.save(destino, **guardar)
            info["despues"] = _peso(destino)
            return info
        finally:
            if doc is not None:
                doc.close()


def ejecutar_herramienta(opciones, trabajo):
    """opciones: {herramienta, rutas, destino (carpeta), reemplazar, ...parámetros de cada herramienta}"""
    import herramientas_pdf as hx
    h = opciones["herramienta"]
    rutas, carpeta = opciones["rutas"], opciones["destino"]
    usadas = set()
    total = len(rutas)
    ahorro_antes = ahorro_despues = 0
    traductor = None
    if h == "traducir":
        trabajo.progreso(0, "Cargando el modelo de traducción…")
        traductor = hx.Traductor(opciones["origen_idioma"], opciones["destino_idioma"])
    for i, ruta in enumerate(rutas):
        trabajo.revisar()
        nombre = os.path.basename(ruta)
        if h == "html":
            import herramientas2_pdf as h2
            if h2.es_direccion_web(ruta) and not os.path.isfile(ruta):
                nombre = h2.nombre_para_web(ruta)
        trabajo.progreso(i / total, f"{i + 1} de {total}: {nombre}")
        base = os.path.splitext(nombre)[0]
        salida = os.path.join(carpeta, nombre_salida_herramienta(h, base, opciones))
        if h == "html":
            try:
                destino = elegir_salida(salida, opciones.get("reemplazar", False), usadas)
                info = h2.html_a_pdf(ruta, destino, opciones.get("papel", "A4"), opciones.get("horizontal", False),
                                     opciones.get("margen_mm", 15), trabajo)
                trabajo.salidas.append(destino)
                trabajo.log(f"✓ {nombre}: {info['paginas']} página(s).", "ok")
                if info["faltaron"]:
                    trabajo.log(f"⚠ {nombre}: {info['faltaron']} imagen(es) o estilo(s) no se pudieron bajar; "
                                "la página puede verse distinta a como la ves en el navegador.", "aviso")
                if ruta.lower().startswith(("http", "www")) or not os.path.isfile(ruta):
                    trabajo.log("• Las páginas que se arman con JavaScript (la mayoría de las aplicaciones web) "
                                "pueden salir incompletas.", "info")
            except ArchivoInvalido as e:
                trabajo.error(ruta, str(e))
            except OSError as e:
                trabajo.error(ruta, f"no se pudo leer o guardar ({e})")
            continue
        if h == "reparar":
            try:
                destino = elegir_salida(salida, opciones.get("reemplazar", False), usadas)
                info = hx.reparar_pdf(ruta, destino)
                trabajo.salidas.append(destino)
                detalle = "; ".join(info["acciones"]) or "no tenía errores graves; se guardó limpio"
                perdidas = f" Páginas que no se pudieron recuperar: {info['perdidas']}." if info["perdidas"] else ""
                trabajo.log(f"✓ {nombre}: {info['paginas']} página(s) recuperada(s) ({detalle}).{perdidas}",
                            "aviso" if info["perdidas"] else "ok")
            except ArchivoInvalido as e:
                trabajo.error(ruta, str(e))
            continue
        try:
            doc = _abrir_para_herramienta(ruta, opciones.get("clave") if h == "desbloquear" else None)
        except ArchivoInvalido as e:
            trabajo.error(ruta, str(e))
            continue
        try:
            with trabajo.tramo(i / total, (i + 1) / total):
                if h == "imagenes":
                    sub = elegir_salida(salida, opciones.get("reemplazar", False), usadas)
                    os.makedirs(sub, exist_ok=True)
                    ext = "jpg" if opciones.get("formato_imagen", "jpg") == "jpg" else "png"
                    dpi = int(opciones.get("dpi", 300))
                    calidad = int(opciones.get("calidad_jpg", 95))
                    w = max(3, len(str(doc.page_count)))
                    originales = 0
                    for k, pagina in enumerate(doc):
                        trabajo.revisar()
                        trabajo.progreso(k / doc.page_count, f"{nombre}: página {k + 1} de {doc.page_count}")
                        archivo = os.path.join(sub, f"{base}_p{k + 1:0{w}d}.{ext}")
                        escaneo = imagen_original_de_pagina(pagina)
                        if escaneo:   # escaneo: se guarda la imagen ORIGINAL, sin volver a comprimirla
                            xref, _ = escaneo
                            filtro = doc.xref_get_key(xref, "Filter")[1]
                            if ext == "jpg" and "DCTDecode" in filtro and "[" not in filtro:
                                with open(archivo, "wb") as f:
                                    f.write(doc.xref_stream_raw(xref))
                            else:
                                pix = pymupdf.Pixmap(doc, xref)
                                if pix.n - pix.alpha > 3 or pix.alpha:   # CMYK o con transparencia -> RGB
                                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                                if ext == "jpg":
                                    pix.save(archivo, jpg_quality=calidad)
                                else:
                                    pix.save(archivo)
                            originales += 1
                        else:
                            pix = pagina.get_pixmap(dpi=dpi, alpha=False)
                            if ext == "jpg":
                                pix.save(archivo, jpg_quality=calidad)
                            else:
                                pix.save(archivo)
                        trabajo.salidas.append(archivo)
                    if originales:
                        trabajo.log(f"✓ {nombre}: {originales} página(s) escaneada(s) guardada(s) con su imagen "
                                    "original (misma resolución, sin recomprimir).", "ok")
                    continue
                if h == "markdown":
                    texto = hx.pdf_a_markdown(doc, trabajo, nombre)
                    destino = elegir_salida(salida, opciones.get("reemplazar", False), usadas)
                    with open(destino + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                        f.write(texto)
                    reemplazar_archivo(destino + ".tmp", destino)
                    trabajo.salidas.append(destino)
                    if len(texto.strip()) < 20:
                        trabajo.log(f"⚠ {nombre}: casi no tiene texto (¿es un escaneo? usa antes «OCR»).", "aviso")
                    continue
                if h == "resumir":
                    trabajo.progreso(0.2, f"{nombre}: buscando las ideas principales…")
                    res = hx.resumir(doc, opciones.get("longitud", "medio"))
                    destino = elegir_salida(salida, opciones.get("reemplazar", False), usadas)
                    hx.guardar_resumen(res, nombre, destino)
                    trabajo.salidas.append(destino)
                    trabajo.log(f"✓ {nombre}: resumen de {len(res['oraciones'])} ideas principales.", "ok")
                    continue
                if h == "ocr":
                    info = hx.ocr_documento(doc, opciones, trabajo, nombre)
                    if not info["paginas_ocr"]:
                        trabajo.log(f"• {nombre}: todas sus páginas ya tenían texto; se guarda igual.", "info")
                    else:
                        extra = (f" Se enderezaron las páginas {info['enderezadas']}." if info["enderezadas"] else "")
                        trabajo.log(f"✓ {nombre}: texto reconocido en {info['paginas_ocr']} página(s), "
                                    f"{info['palabras']} palabras.{extra}", "ok")
                elif h == "censurar":
                    n = hx.censurar_documento(doc, opciones)
                    trabajo.log(f"✓ {nombre}: {n} dato(s) censurado(s)." if n else
                                f"⚠ {nombre}: no se encontró nada que censurar.", "ok" if n else "aviso")
                elif h == "traducir":
                    hx.traducir_documento(doc, traductor, trabajo, nombre)
                elif h == "pdfa":
                    import herramientas2_pdf as h2
                    destino = elegir_salida(salida, opciones.get("reemplazar", False), usadas)
                    info = h2.convertir_pdfa(doc, destino, opciones.get("nivel_pdfa", "auto"), trabajo, nombre)
                    trabajo.salidas.append(destino)
                    trabajo.log(f"✓ {nombre}: convertido a {info['nivel']} ({info['paginas']} página(s)); "
                                f"{tamano_legible(_peso(ruta))} → {tamano_legible(_peso(destino))}.",
                                "aviso" if info["avisos"] else "ok")
                    for a in info["avisos"]:
                        trabajo.log(f"   ⚠ {a}.", "aviso")
                    continue
                else:
                    _aplicar_herramienta(doc, h, opciones)
                destino = elegir_salida(salida, opciones.get("reemplazar", False), usadas)
                trabajo.progreso(0.99, f"{nombre}: guardando…")
                _guardar_resultado(doc, destino, h, opciones)
                trabajo.salidas.append(destino)
                if h == "comprimir":
                    antes, despues = _peso(ruta), _peso(destino)
                    if despues >= antes and ruta.lower().endswith(".pdf"):
                        # no se pudo achicar: se guarda una copia exacta del original (nunca más pesado)
                        tmp = destino + ".tmp"
                        shutil_copia(ruta, tmp)
                        reemplazar_archivo(tmp, destino)
                        despues = antes
                        trabajo.log(f"• {nombre}: ya estaba optimizado; se guardó igual que el original.", "info")
                    ahorro_antes += antes
                    ahorro_despues += despues
                    trabajo.log(f"✓ {nombre}: {tamano_legible(antes)} → {tamano_legible(despues)}", "ok")
        except Cancelado:
            raise
        except ArchivoInvalido as e:
            trabajo.error(ruta, str(e))
        except Exception as e:
            trabajo.error(ruta, explicar_error(e) or f"no se pudo procesar ({e})")
        finally:
            doc.close()
    if h == "comprimir" and ahorro_antes:
        menos = 100 * (1 - ahorro_despues / ahorro_antes)
        trabajo.log(f"Compresión total: {tamano_legible(ahorro_antes)} → {tamano_legible(ahorro_despues)} "
                    f"({menos:.0f} % menos)", "ok")
    if not trabajo.salidas:
        raise ArchivoInvalido("No se pudo procesar ninguno de los archivos.")
    trabajo.progreso(1.0, "Listo")


# ---------------------------------------------------------------------------- EDITOR
FUENTES_PDF = {("helv", False): "helv", ("helv", True): "hebo", ("tiro", False): "tiro", ("tiro", True): "tibo",
               ("cour", False): "cour", ("cour", True): "cobo"}


def texto_en_punto(pagina, punto):
    """Texto existente bajo un punto (coordenadas visibles): {texto, rect, tamano, color, fuente, negrita}.
    PyMuPDF da las posiciones del texto sin la rotación de la página: se convierten en ambos sentidos."""
    p = pymupdf.Point(punto) * pagina.derotation_matrix
    for bloque in pagina.get_text("dict").get("blocks", []):
        for linea in bloque.get("lines", []):
            for span in linea.get("spans", []):
                r = pymupdf.Rect(span["bbox"])
                if p in r + (-2, -2, 2, 2) and span["text"].strip():
                    r = r * pagina.rotation_matrix
                    r.normalize()
                    c = span.get("color", 0)
                    fuente = span.get("font", "").lower()
                    familia = "tiro" if ("times" in fuente or "serif" in fuente and "sans" not in fuente) else \
                              "cour" if ("courier" in fuente or "mono" in fuente) else "helv"
                    return {"texto": span["text"], "rect": tuple(r), "tamano": round(span["size"], 1),
                            "color": ((c >> 16 & 255) / 255, (c >> 8 & 255) / 255, (c & 255) / 255),
                            "fuente": familia, "negrita": bool(span.get("flags", 0) & 16) or "bold" in fuente}
    return None


def _flecha(pagina, a, b, color, grosor):
    import math
    pagina.draw_line(a, b, color=color, width=grosor, lineCap=1)
    ang = math.atan2(b.y - a.y, b.x - a.x)
    largo = max(8, grosor * 4)
    for delta in (2.6, -2.6):
        punta = pymupdf.Point(b.x + largo * math.cos(ang + delta), b.y + largo * math.sin(ang + delta))
        pagina.draw_line(b, punta, color=color, width=grosor, lineCap=1)


# ------------- borrar sin romper el formulario
_TOL_LINEA = 1.5   # puntos


def _segmentos_de_linea(dib):
    """Si el dibujo es una «línea de formulario» (bordes de tabla, recuadros, rayas horizontales o
    verticales), devuelve sus segmentos como rectángulos finos; si no (curvas, logos…), None."""
    segmentos = []
    solo_relleno = dib.get("color") is None
    for item in dib["items"]:
        if item[0] == "l":
            a, b = item[1], item[2]
            if abs(a.x - b.x) > 0.6 and abs(a.y - b.y) > 0.6:
                return None   # diagonal
            segmentos.append(pymupdf.Rect(min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y)))
        elif item[0] in ("re", "qu"):
            r = item[1] if item[0] == "re" else item[1].rect
            if item[0] == "qu" and not item[1].is_rectangular:
                return None
            if solo_relleno:   # un rectángulo relleno solo cuenta si es una raya fina (borde de celda de Word)
                if min(r.width, r.height) > 2.5:
                    return None
                segmentos.append(pymupdf.Rect(r))
            else:              # recuadro dibujado con contorno: sus 4 lados
                segmentos += [pymupdf.Rect(r.x0, r.y0, r.x1, r.y0), pymupdf.Rect(r.x0, r.y1, r.x1, r.y1),
                              pymupdf.Rect(r.x0, r.y0, r.x0, r.y1), pymupdf.Rect(r.x1, r.y0, r.x1, r.y1)]
        else:
            return None
    return segmentos or None


def _distancia(a, b):
    dx = max(0.0, a.x0 - b.x1, b.x0 - a.x1)
    dy = max(0.0, a.y0 - b.y1, b.y0 - a.y1)
    return (dx * dx + dy * dy) ** 0.5


def _redibujar(pagina, dib):
    forma = pagina.new_shape()
    for item in dib["items"]:
        if item[0] == "l":
            forma.draw_line(item[1], item[2])
        elif item[0] == "re":
            forma.draw_rect(item[1])
        elif item[0] == "qu":
            forma.draw_quad(item[1])
    tapa = dib.get("lineCap") or (0,)
    forma.finish(color=dib.get("color"), fill=dib.get("fill"), width=dib.get("width") or 0,
                 dashes=dib.get("dashes") or None, closePath=bool(dib.get("closePath")),
                 even_odd=bool(dib.get("even_odd")), lineCap=max(tapa) if isinstance(tapa, (list, tuple)) else tapa,
                 lineJoin=int(dib.get("lineJoin") or 0),
                 stroke_opacity=dib.get("stroke_opacity") if dib.get("stroke_opacity") is not None else 1,
                 fill_opacity=dib.get("fill_opacity") if dib.get("fill_opacity") is not None else 1)
    forma.commit()


def _borrar_en_pagina(pagina, borrados):
    """
    «cambiar»: quita SOLO las letras de ese texto (no pinta nada encima: fondos y líneas quedan intactos).
    «tapar»:   quita las letras que están dentro, los dibujos totalmente cubiertos y los píxeles de imagen
               cubiertos, y pinta de blanco; pero las líneas de tablas y recuadros que pasan por ahí se
               vuelven a dibujar, para no romper el formulario.
    En ambos casos se quitan solo las letras cuyo centro está dentro (MuPDF quitaría también las de la
    línea de al lado que apenas rozan el recuadro).
    """
    if not borrados:
        return
    m = pagina.derotation_matrix
    zonas_tapar, zonas_texto, rellenos_pedidos = [], [], []
    for e in borrados:
        r = pymupdf.Rect(e["rect"]) * m      # coordenadas visibles -> de la página sin girar
        r.normalize()
        zonas_texto.append(r)
        if e["tipo"] == "tapar":
            zonas_tapar.append(r)
            rellenos_pedidos.append(tuple(e["relleno"]) if e.get("relleno") else None)
    # letras a quitar: centro dentro de alguna zona (posiciones del texto: página sin girar)
    puntos = []
    for bloque in pagina.get_text("rawdict").get("blocks", []):
        for linea in bloque.get("lines", []):
            for span in linea.get("spans", []):
                for c in span.get("chars", []):
                    b = pymupdf.Rect(c["bbox"])
                    centro = pymupdf.Point((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2)
                    if any(centro in z for z in zonas_texto):
                        puntos.append(centro)
    if puntos:
        for c in puntos:
            pagina.add_redact_annot(pymupdf.Rect(c.x - 0.15, c.y - 0.15, c.x + 0.15, c.y + 0.15), fill=False)
        pagina.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                                text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    if not zonas_tapar:
        return
    # líneas de formulario que pasan por las zonas tapadas (se redibujan después)
    dibujos = pagina.get_drawings()
    lineas = [(d, _segmentos_de_linea(d)) for d in dibujos]
    lineas = [(d, segs) for d, segs in lineas if segs]
    conservar = []
    for i, (d, segs) in enumerate(lineas):
        tocadas = [z for z in zonas_tapar if any(_distancia(s, z) <= 0.01 for s in segs)]
        if not tocadas:
            continue
        cubierta = all(any(z.contains(s) for z in zonas_tapar) for s in segs)
        if not cubierta:
            conservar.append(d)        # cruza el borde del recuadro: es de la tabla o del recuadro
            continue
        # totalmente dentro: se conserva si está unida a otras líneas (rejilla de una tabla);
        # una raya suelta (por ejemplo un subrayado) sí se borra
        unida = any(j != i and any(_distancia(s, t) <= _TOL_LINEA for s in segs for t in otros)
                    for j, (_, otros) in enumerate(lineas))
        if unida:
            conservar.append(d)
    # si lo tapado está sobre un fondo de color (celda sombreada), se rellena con ese color y no de blanco
    fondos = [d for d in dibujos if d.get("fill") is not None and len(d["items"]) == 1
              and d["items"][0][0] == "re" and min(d["rect"].width, d["rect"].height) > 2.5]
    for z, pedido in zip(zonas_tapar, rellenos_pedidos):
        debajo = [d for d in fondos if d["rect"].contains(z)]
        relleno = pedido or (tuple(debajo[-1]["fill"]) if debajo else (1, 1, 1))   # negro = censurar
        pagina.add_redact_annot(z, fill=relleno)
    pagina.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                            graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                            text=pymupdf.PDF_REDACT_TEXT_NONE)
    for d in conservar:
        try:
            _redibujar(pagina, d)
        except Exception:
            pass


def pagina_con_borrados(ruta, num, borrados, destino):
    """Una sola página con lo tapado/cambiado ya borrado (para que el editor muestre exactamente
    cómo quedará el fondo)."""
    with CANDADO_PDF:
        doc, _ = abrir_como_pdf(ruta)
        try:
            doc.select([num])
            _borrar_en_pagina(doc[0], borrados)
            doc.save(destino, garbage=1, deflate=True)
        finally:
            doc.close()
    return destino


def aplicar_ediciones(ruta, ediciones, destino, trabajo=None):
    """Si hay algo que tapar no se guarda copia de lo que había (ver _aplicar_ediciones); lo demás sí."""
    if any(e.get("tipo") == "tapar" for e in ediciones):
        with sin_copia_de_seguridad():
            resultado = _aplicar_ediciones(ruta, ediciones, destino, trabajo)
        _avisar_respaldos_previos(destino, "Tapar", None, trabajo)
        return resultado
    return _aplicar_ediciones(ruta, ediciones, destino, trabajo)


def _aplicar_ediciones(ruta, ediciones, destino, trabajo=None):
    """
    Aplica las ediciones (coordenadas visibles de cada página, en puntos) y guarda en «destino».
    Tipos: texto, cambiar, marca_si, marca_no, resaltar, trazo, rect, elipse, linea, flecha, tapar, imagen.
    """
    doc, _ = abrir_como_pdf(ruta)
    tmp = destino + ".tmp"
    try:
        por_pagina = {}
        for e in ediciones:
            por_pagina.setdefault(e["pagina"], []).append(e)
        for n, (num, lista) in enumerate(sorted(por_pagina.items())):
            if trabajo:
                trabajo.revisar()
                trabajo.progreso(n / max(1, len(por_pagina)), f"Aplicando cambios en la página {num + 1}…")
            if not 0 <= num < doc.page_count:
                continue
            pagina = doc[num]
            m = pagina.derotation_matrix
            # 1) borrar de verdad lo que se tapa o se cambia (sin tocar las líneas de tablas y recuadros)
            _borrar_en_pagina(pagina, [e for e in lista if e["tipo"] in ("tapar", "cambiar")])
            # 2) dibujos y marcas; 3) textos e imágenes encima
            for e in sorted(lista, key=lambda e: e["tipo"] in ("texto", "cambiar", "imagen")):
                t = e["tipo"]
                color = tuple(e.get("color", (0, 0, 0)))
                grosor = float(e.get("grosor", 2))
                if t in ("texto", "cambiar"):
                    fuente = FUENTES_PDF.get((e.get("fuente", "helv"), bool(e.get("negrita"))), "helv")
                    r = pymupdf.Rect(e["rect"])
                    tam = float(e.get("tamano", 12))
                    texto = e.get("texto", "")
                    # si no cabe, se agranda el recuadro hacia abajo / la derecha
                    for _ in range(6):
                        if _texto_visible(pagina, r, texto, tam, color, fuente, alineacion=0) >= 0:
                            break
                        r = pymupdf.Rect(r.x0, r.y0, r.x1 + tam * 3, r.y1 + tam * 1.4)
                elif t in ("marca_si", "marca_no"):
                    r = pymupdf.Rect(e["rect"])
                    g = max(1.5, r.width / 7)
                    if t == "marca_si":
                        pts = [pymupdf.Point(r.x0 + r.width * 0.12, r.y0 + r.height * 0.55),
                               pymupdf.Point(r.x0 + r.width * 0.40, r.y0 + r.height * 0.85),
                               pymupdf.Point(r.x0 + r.width * 0.90, r.y0 + r.height * 0.15)]
                        pagina.draw_polyline([q * m for q in pts], color=color, width=g, lineCap=1, lineJoin=1)
                    else:
                        pagina.draw_line(pymupdf.Point(r.x0 + 2, r.y0 + 2) * m, pymupdf.Point(r.x1 - 2, r.y1 - 2) * m,
                                         color=color, width=g, lineCap=1)
                        pagina.draw_line(pymupdf.Point(r.x1 - 2, r.y0 + 2) * m, pymupdf.Point(r.x0 + 2, r.y1 - 2) * m,
                                         color=color, width=g, lineCap=1)
                elif t == "resaltar":
                    r = pymupdf.Rect(e["rect"]) * m
                    r.normalize()
                    pagina.draw_rect(r, color=None, fill=tuple(e.get("color", (1, 0.93, 0.2))), fill_opacity=0.38,
                                     overlay=True)
                elif t == "trazo":
                    puntos = [pymupdf.Point(x, y) * m for x, y in e["puntos"]]
                    if len(puntos) >= 2:
                        pagina.draw_polyline(puntos, color=color, width=grosor, lineCap=1, lineJoin=1)
                elif t in ("rect", "elipse"):
                    r = pymupdf.Rect(e["rect"]) * m
                    r.normalize()
                    relleno = tuple(e["relleno"]) if e.get("relleno") else None
                    if t == "rect":
                        pagina.draw_rect(r, color=color, fill=relleno, width=grosor)
                    else:
                        pagina.draw_oval(r, color=color, fill=relleno, width=grosor)
                elif t in ("linea", "flecha"):
                    a = pymupdf.Point(e["desde"]) * m
                    b = pymupdf.Point(e["hasta"]) * m
                    if t == "linea":
                        pagina.draw_line(a, b, color=color, width=grosor, lineCap=1)
                    else:
                        _flecha(pagina, a, b, color, grosor)
                elif t == "imagen":
                    r = pymupdf.Rect(e["rect"]) * m
                    r.normalize()
                    if e.get("trazos"):   # firma dibujada: vectorial, nítida a cualquier tamaño
                        for trazo in e["trazos"]:
                            pts = [pymupdf.Point(e["rect"][0] + x * (e["rect"][2] - e["rect"][0]),
                                                 e["rect"][1] + y * (e["rect"][3] - e["rect"][1])) * m for x, y in trazo]
                            if len(pts) >= 2:
                                pagina.draw_polyline(pts, color=color, width=grosor, lineCap=1, lineJoin=1)
                    else:
                        pagina.insert_image(r, filename=e["archivo"], keep_proportion=True, rotate=pagina.rotation)
        if trabajo:
            trabajo.progreso(0.95, "Guardando…")
        doc.save(tmp, **opciones_guardado(True))
        doc.close()
        doc = None
        reemplazar_archivo(tmp, destino)
    finally:
        if doc is not None:
            doc.close()
        borrar_silencioso(tmp)


# ---------------------------------------------------------------------------- ORQUESTADOR
# Funciones que se llaman (con el candado tomado) antes de cada trabajo, p. ej. para que la
# interfaz cierre los PDF que tiene abiertos para las miniaturas.
AL_INICIAR_TRABAJO = []


def shutil_copia(origen, destino):
    import shutil
    shutil.copyfile(origen, destino)


_MOTIVOS_ACCION = {"unir": "Unir", "organizar": "Organizar páginas", "dividir": "Dividir", "alternar": "Alternar páginas",
                   "rotar": "Rotar", "editar": "Editar", "copiar_resultado": "Guardar resultado", "comparar": "Comparar"}
_NOMBRES_HERRAMIENTA = {"ocr": "OCR", "pdfa": "PDF/A", "marca": "Marca de agua", "html": "Página web a PDF"}


def motivo_de_operacion(opciones):
    accion = opciones.get("accion", "unir")
    if accion == "herramienta":
        h = str(opciones.get("herramienta", ""))
        return "Herramienta: " + _NOMBRES_HERRAMIENTA.get(h, h.capitalize())
    return _MOTIVOS_ACCION.get(accion, MOTIVO_COPIA_GENERICO)


def ejecutar_trabajo(opciones, trabajo):
    """Punto de entrada único. Anota qué operación es (para el motivo de las copias de seguridad)."""
    with motivo_de_copia(motivo_de_operacion(opciones), trabajo):
        return _ejecutar_trabajo(opciones, trabajo)


def _ejecutar_trabajo(opciones, trabajo):
    """opciones['accion']: unir | organizar | dividir | alternar | rotar | herramienta | editar."""
    OPCIONES_SALIDA.update(modo_word=opciones.get("modo_word", "auto"),
                           ext_word=opciones.get("ext_word", ".docx"),
                           diseno_excel=opciones.get("diseno_excel", "documento"))
    if opciones.get("accion") == "descargar_modelo":   # no usa PDF: no bloquea las miniaturas
        import herramientas_pdf as hx
        hx.descargar_modelo(opciones["origen_idioma"], opciones["destino_idioma"], trabajo)
        trabajo.log("✓ Modelo de traducción instalado: ya se puede traducir sin internet.", "ok")
        return
    with CANDADO_PDF:
        for funcion in AL_INICIAR_TRABAJO:
            try:
                funcion()
            except Exception:
                pass
        accion = opciones.get("accion", "unir")
        if accion == "unir":
            return _trabajo_unir(opciones, trabajo)
        if accion == "organizar":
            return _trabajo_organizar(opciones, trabajo)
        if accion == "dividir":
            dividir_pdf(opciones["ruta"], opciones["modo"], opciones["valor"], opciones["destino"],
                        trabajo, opciones.get("reemplazar", False))
            if not trabajo.salidas:
                raise ArchivoInvalido("No se creó ningún archivo.")
            return
        if accion == "alternar":
            return alternar_pdfs(opciones["ruta_a"], opciones["ruta_b"], opciones["destino"], trabajo,
                                 opciones.get("invertir_b", False))
        if accion == "rotar":
            return rotar_pdfs(opciones["rutas"], opciones["destino"], opciones["angulo"],
                              opciones.get("cuales", "todas"), trabajo, opciones.get("reemplazar", False))
        if accion == "herramienta":
            return ejecutar_herramienta(opciones, trabajo)
        if accion == "copiar_resultado":   # p. ej. la comparación ya calculada en la vista previa
            destino = opciones["destino"]
            tmp = destino + ".tmp"
            shutil_copia(opciones["origen"], tmp)
            reemplazar_archivo(tmp, destino)
            trabajo.salidas.append(destino)
            trabajo.progreso(1.0, "Listo")
            return
        if accion == "comparar":
            import herramientas_pdf as hx
            info = hx.comparar_pdfs(opciones["ruta_a"], opciones["ruta_b"], opciones["destino"], trabajo)
            trabajo.salidas.append(opciones["destino"])
            trabajo.log(f"✓ Comparación: {info['cambios']} cambio(s), {info['eliminadas']} palabra(s) quitadas y "
                        f"{info['agregadas']} agregadas; páginas con cambios: {info['paginas_con_cambios']}.", "ok")
            return info
        if accion == "editar":
            aplicar_ediciones(opciones["ruta"], opciones["ediciones"], opciones["destino"], trabajo)
            trabajo.salidas.append(opciones["destino"])
            return
        raise ValueError(f"Acción desconocida: {accion}")


def _trabajo_organizar(opciones, trabajo):
    formato, destino = opciones.get("formato", "pdf"), opciones["destino"]
    if formato == "pdf":
        exportar_paginas(opciones["paginas"], opciones["fuentes"], destino, trabajo,
                         opciones.get("optimizar", True))
        trabajo.salidas.append(destino)
        return
    with tempfile.TemporaryDirectory(prefix="unificador_") as carpeta_tmp:
        pdf_tmp = os.path.join(carpeta_tmp, "organizado.pdf")
        with trabajo.tramo(0.0, 0.25):
            exportar_paginas(opciones["paginas"], opciones["fuentes"], pdf_tmp, trabajo, optimizar=False)
        with trabajo.tramo(0.25, 1.0):
            if formato == "word":
                pdf_a_word(pdf_tmp, destino, trabajo, os.path.basename(destino))
            else:
                pdfs_a_excel([pdf_tmp], destino, trabajo, opciones.get("texto_excel", True),
                             un_solo_libro=False, ia=opciones.get("ia_tablas", False))
    trabajo.salidas.append(destino)


def _trabajo_unir(opciones, trabajo):
    """
    opciones = {'rutas', 'formato': pdf|word|excel, 'modo': unir|separado, 'destino',
                'reemplazar', 'marcadores', 'optimizar', 'texto_excel', 'ia_tablas'}
    """
    rutas, formato, modo = opciones["rutas"], opciones["formato"], opciones["modo"]
    destino = opciones["destino"]
    if formato == "pdf":
        unir_pdfs(rutas, destino, trabajo, opciones["marcadores"], opciones["optimizar"])
        trabajo.salidas.append(destino)
        return

    if formato == "excel" and modo == "unir":
        pdfs_a_excel(rutas, destino, trabajo, opciones["texto_excel"], un_solo_libro=True,
                     ia=opciones.get("ia_tablas", False))
        trabajo.salidas.append(destino)
        return

    with tempfile.TemporaryDirectory(prefix="unificador_") as carpeta_tmp:
        if formato == "word" and modo == "unir":
            pdf_temporal = os.path.join(carpeta_tmp, "unificado.pdf")
            with trabajo.tramo(0.0, 0.15):
                unir_pdfs(rutas, pdf_temporal, trabajo, marcadores=False, optimizar=False,
                          mensaje="Preparando")
            with trabajo.tramo(0.15, 1.0):
                pdf_a_word(pdf_temporal, destino, trabajo, os.path.basename(destino))
            trabajo.salidas.append(destino)
            return

        # Un archivo de salida por cada archivo de entrada
        ext = OPCIONES_SALIDA.get("ext_word", ".docx") if formato == "word" else ".xlsx"
        usadas = set()
        total = len(rutas)
        for i, ruta in enumerate(rutas):
            trabajo.revisar()
            nombre = os.path.splitext(os.path.basename(ruta))[0] + ext
            salida = os.path.join(destino, nombre)
            if opciones.get("reemplazar") and os.path.normcase(salida) not in usadas:
                usadas.add(os.path.normcase(salida))
            else:
                salida = ruta_unica(salida, usadas)
            with trabajo.tramo(i / total, (i + 1) / total):
                trabajo.progreso(0, f"Archivo {i + 1} de {total}: {os.path.basename(ruta)}")
                try:
                    if formato == "word":
                        pdf_listo, _ = _preparar_para_conversion(ruta, carpeta_tmp)
                        pdf_a_word(pdf_listo, salida, trabajo,
                                   f"{os.path.basename(ruta)} ({i + 1}/{total})")
                        if pdf_listo != ruta:
                            borrar_silencioso(pdf_listo)
                    else:
                        pdfs_a_excel([ruta], salida, trabajo, opciones["texto_excel"],
                                     un_solo_libro=False, ia=opciones.get("ia_tablas", False))
                    trabajo.salidas.append(salida)
                    trabajo.log(f"✓ {os.path.basename(salida)}", "ok")
                except Cancelado:
                    raise
                except PermissionError as e:   # p. ej. el Word de salida está abierto
                    trabajo.error(ruta, str(e))
                except ArchivoInvalido as e:
                    if not any(r == ruta for r, _ in trabajo.errores):
                        trabajo.error(ruta, str(e))
                except Exception as e:
                    trabajo.error(ruta, f"no se pudo convertir ({e})")
        if not trabajo.salidas:
            raise ArchivoInvalido("Ninguno de los archivos se pudo convertir.")


