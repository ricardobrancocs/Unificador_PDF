"""Recientes, copias de seguridad antes de reemplazar y trabajo sin guardar de Unificador PDF.

Todo es local: una carpeta en los datos del usuario (por defecto <datos locales>/UnificadorPDF/recuperacion;
la variable de entorno UNIFICADOR_RECUPERACION la cambia). No usa la red ni Tk.

    <carpeta>/ajustes.json             límites y interruptores
    <carpeta>/recientes.json           últimos documentos con los que se trabajó
    <carpeta>/versiones/<id>/archivo   copia exacta de lo que había antes de reemplazarlo
    <carpeta>/versiones/<id>/meta.json quién es, cuándo, cuánto pesa, huella SHA-256 y por qué se copió
    <carpeta>/trabajo/<hash>.json      trabajo del editor sin guardar (una ranura por documento)

Cada copia es su propia carpeta, sin un índice común: varios hilos o procesos (Lotes) pueden copiar a la vez sin pisarse.
Las operaciones «pasivas» (anotar, copiar antes de reemplazar, guardar el trabajo) nunca lanzan OSError: si la carpeta no
se puede usar devuelven False/None y dejan el motivo en un texto; lo que el usuario está haciendo no se interrumpe.
"""
import hashlib
import itertools
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import time
import unicodedata
import uuid

import plataforma as _plataforma

MB = 1024 * 1024
DIA = 86400.0
VARIABLE_CARPETA = "UNIFICADOR_RECUPERACION"
ESPERA_RESTOS = 3600.0          # una copia a medias de hace más de una hora es un resto de un cierre brusco
ESPERA_RESTOS_EXTERNOS = 600.0  # un «.restaurando-*.tmp» de hace más de 10 minutos quedó de un cierre brusco
POSIX = os.name == "posix"      # permisos 0700/0600; en Windows manda la ACL de la carpeta del usuario
NOMBRES_DE_NUBE = ("onedrive", "dropbox", "google drive", "googledrive", "icloud", "nextcloud", "owncloud", "mega",
                   "pcloud", "box sync", "yandexdisk", "sync.com")
_PREFIJO_RESTAURANDO = ".restaurando-"

AJUSTES_INICIALES = {
    "copias": True,             # copiar antes de reemplazar un archivo
    "recordar": True,           # lista de recientes
    "max_versiones": 5,         # por archivo
    "dias": 30,
    "max_mb_total": 2048,
    "max_mb_archivo": 300,
    "max_recientes": 100,
    "si_falla_copia": "continuar",   # si no se pudo guardar la versión anterior: continuar | preguntar | detener
}
VALORES_SI_FALLA = ("continuar", "preguntar", "detener")
MAX_FALLOS_RECORDADOS = 500          # el registro de fallos de la sesión no crece sin límite (10.000 archivos)
_LIMITES = {"max_versiones": (1, 1000), "dias": (1, 3650), "max_mb_total": (1, 10_000_000),
            "max_mb_archivo": (1, 10_000_000), "max_recientes": (1, 1000)}
_ID_VALIDO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

_CANDADO = threading.RLock()
_CONTADOR = itertools.count(1)


class CopiaDanada(Exception):
    """La copia guardada ya no coincide con su huella (se dañó en el disco): no se usa."""


class NoSePuedeConservarElActual(Exception):
    """Antes de restaurar hay que guardar lo que hay ahora; no se pudo, así que no se toca nada."""


# ---------------------------------------------------------------------------------------------------- utilidades
def carpeta_por_defecto(env=None, sistema=None, home=None):
    env = os.environ if env is None else env
    forzada = env.get(VARIABLE_CARPETA)
    if forzada:
        return forzada
    base = _plataforma.carpeta_datos_local(env=env, sistema=sistema, home=home)
    return os.path.join(base, _plataforma.NOMBRE_CARPETA, "recuperacion")


def _clave(ruta):
    return os.path.normcase(os.path.abspath(ruta))


def _es_ruta_de_red(ruta):
    """UNC (\\\\servidor\\recurso o //servidor/recurso) o, en Windows, unidad de red asignada."""
    ruta = str(ruta)
    if ruta.startswith(("\\\\", "//")):
        return True
    if os.name == "nt" and len(ruta) >= 2 and ruta[1] == ":":
        try:
            import ctypes
            return ctypes.windll.kernel32.GetDriveTypeW(ruta[:3]) == 4      # DRIVE_REMOTE
        except Exception:
            return False
    return False


def _es_ruta_absoluta(ruta):
    return isinstance(ruta, str) and bool(ruta) and os.path.isabs(ruta)


def _entero(valor, defecto, minimo, maximo):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor != valor:
        return defecto
    try:
        valor = int(valor)
    except (OverflowError, ValueError):
        return defecto
    return max(minimo, min(maximo, valor))


def _normalizar_ajustes(datos):
    datos = datos if isinstance(datos, dict) else {}
    salida = {}
    for clave, defecto in AJUSTES_INICIALES.items():
        valor = datos.get(clave, defecto)
        if isinstance(defecto, bool):
            salida[clave] = valor if isinstance(valor, bool) else defecto
        elif isinstance(defecto, str):
            salida[clave] = valor if isinstance(valor, str) and valor in VALORES_SI_FALLA else defecto
        else:
            minimo, maximo = _LIMITES[clave]
            salida[clave] = _entero(valor, defecto, minimo, maximo)
    return salida


def _leer_json(ruta):
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _modo(ruta):
    try:
        return stat.S_IMODE(os.lstat(ruta).st_mode)
    except OSError:
        return None


def _asegurar_carpeta(ruta):
    """Crea la carpeta (si falta) con permisos 0700 y corrige los de la carpeta en sí si estaban abiertos."""
    os.makedirs(ruta, mode=0o700, exist_ok=True)
    if POSIX and _modo(ruta) not in (None, 0o700):
        try:
            os.chmod(ruta, 0o700)
        except OSError:
            pass


def _abrir_privado(ruta, texto=False):
    """Abre un archivo NUEVO para escribir con permisos 0600, sea cual sea el umask (en Windows, el normal)."""
    fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
    return os.fdopen(fd, "w", encoding="utf-8") if texto else os.fdopen(fd, "wb")


def _escribir_json_atomico(ruta, datos):
    carpeta = os.path.dirname(ruta)
    _asegurar_carpeta(carpeta)
    fd, tmp = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=carpeta)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(datos, ensure_ascii=False))       # dumps usa el codificador en C (dump, el de Python: 5 veces más lento)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ruta)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _copiar_con_huella(origen, destino, privado=False):
    """Copia por bloques y devuelve (sha256, bytes) de lo realmente escrito. privado=True: el archivo nuevo sale 0600
    (lo que se guarda en el almacén); si no, con los permisos normales del sistema (lo que se devuelve al usuario)."""
    h = hashlib.sha256()
    total = 0
    with open(origen, "rb") as fin, (_abrir_privado(destino) if privado else open(destino, "wb")) as fout:
        while True:
            bloque = fin.read(1024 * 1024)
            if not bloque:
                break
            h.update(bloque)
            fout.write(bloque)
            total += len(bloque)
        fout.flush()
        os.fsync(fout.fileno())
    return h.hexdigest(), total


def _huella(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


def _quitar_si_existe(ruta):
    try:
        os.remove(ruta)
    except OSError:
        pass


def fecha_legible(ts, ahora=None):
    """«hoy 14:20», «ayer 09:05», «08/12 17:30» (este año) o «03/02/2025 10:00»."""
    ahora = time.time() if ahora is None else ahora
    t, hoy = time.localtime(ts), time.localtime(ahora)
    hora = f"{t.tm_hour:02d}:{t.tm_min:02d}"
    dia = (t.tm_year, t.tm_yday)
    if dia == (hoy.tm_year, hoy.tm_yday):
        return f"hoy {hora}"
    ayer = time.localtime(ahora - 86400)
    if dia == (ayer.tm_year, ayer.tm_yday):
        return f"ayer {hora}"
    if t.tm_year == hoy.tm_year:
        return f"{t.tm_mday:02d}/{t.tm_mon:02d} {hora}"
    return f"{t.tm_mday:02d}/{t.tm_mon:02d}/{t.tm_year} {hora}"


# ---------------------------------------------------------------------------------------------------- almacén
class Almacen:
    def __init__(self, carpeta, ahora=time.time):
        self.carpeta = carpeta
        self.ahora = ahora
        self.ultima_omision = ""        # por qué la última llamada a guardar_version no guardó nada
        self.ultimo_codigo = ""         # ok | igual | grande | apagado | no_existe | error
        self.ultimo_error = ""          # último fallo de una operación pasiva
        self._uso_estimado = None       # bytes en copias tras la última revisión completa (+ lo copiado desde entonces)
        self._ultima_revision = None
        self._fallos = {}               # (tipo, clave de ruta) -> aviso; solo en memoria, nunca se escribe a disco
        self._fallos_total = 0

    # ------------------------------------------------------------------ avisos de la sesión (solo en memoria)
    def registrar_fallo(self, tipo, ruta, codigo, texto, cantidad=0):
        """Anota que una operación pasiva (copia previa, trabajo sin guardar) falló, para que la interfaz lo muestre.
        El mismo archivo repetido es UNA entrada con contador. Nada de esto se escribe a disco."""
        with _CANDADO:
            clave = (tipo, _clave(ruta) if _es_ruta_absoluta(ruta) else str(ruta))
            ya = self._fallos.pop(clave, None)
            if ya is None:
                self._fallos_total += 1
                ya = {"tipo": tipo, "ruta": str(ruta), "nombre": os.path.basename(str(ruta)) or str(ruta), "veces": 0}
            ya.update(codigo=codigo, texto=str(texto), fecha=self.ahora(), visto=False, veces=ya["veces"] + 1,
                      accion="pendiente", cantidad=int(cantidad or 0))
            self._fallos[clave] = ya                      # reinsertado al final: el dict conserva el orden de llegada
            while len(self._fallos) > MAX_FALLOS_RECORDADOS:
                self._fallos.pop(next(iter(self._fallos)))

    def resolver_fallo(self, tipo, ruta, accion):
        """Anota qué pasó con la operación que tuvo el fallo: «continuo» (se guardó sin copia) o «detenido»."""
        with _CANDADO:
            f = self._fallos.get((tipo, _clave(ruta) if _es_ruta_absoluta(ruta) else str(ruta)))
            if f is not None:
                f["accion"] = accion

    def quitar_fallo(self, tipo, ruta):
        with _CANDADO:
            self._fallos.pop((tipo, _clave(ruta) if _es_ruta_absoluta(ruta) else str(ruta)), None)

    def fallos(self):
        with _CANDADO:
            return [dict(f) for f in reversed(list(self._fallos.values()))]      # lo más nuevo primero

    def fallos_sin_ver(self):
        return [f for f in self.fallos() if not f["visto"]]

    def fallos_total(self):
        return self._fallos_total

    def marcar_fallos_vistos(self, tipo=None):
        with _CANDADO:
            for f in self._fallos.values():
                if tipo is None or f["tipo"] == tipo:
                    f["visto"] = True

    def olvidar_fallos(self):
        with _CANDADO:
            self._fallos.clear()
            self._fallos_total = 0

    # ------------------------------------------------------------------ rutas internas
    def _en(self, *partes):
        return os.path.join(self.carpeta, *partes)

    def _carpeta_versiones(self):
        return self._en("versiones")

    def _carpeta_version(self, id_):
        if not isinstance(id_, str) or not _ID_VALIDO.match(id_) or id_.startswith(".."):
            raise KeyError(id_)
        return os.path.join(self._carpeta_versiones(), id_)

    # ------------------------------------------------------------------ ajustes
    def ajustes(self):
        return _normalizar_ajustes(_leer_json(self._en("ajustes.json")))

    def guardar_ajustes(self, cambios):
        """Actualiza solo lo indicado; lo absurdo se corrige. Lanza OSError si no se puede escribir (lo pidió el usuario)."""
        with _CANDADO:
            nuevos = dict(self.ajustes())
            for clave, valor in (cambios or {}).items():
                if clave in AJUSTES_INICIALES:
                    nuevos[clave] = valor
            nuevos = _normalizar_ajustes(nuevos)
            _escribir_json_atomico(self._en("ajustes.json"), nuevos)
            return nuevos

    # ------------------------------------------------------------------ recientes
    def _leer_recientes(self):
        datos = _leer_json(self._en("recientes.json"))
        if not isinstance(datos, list):
            return []
        return [d for d in datos if isinstance(d, dict) and _es_ruta_absoluta(d.get("ruta"))
                and isinstance(d.get("fecha"), (int, float))]

    def anotar_reciente(self, ruta, accion):
        """True si quedó anotado."""
        try:
            ajustes = self.ajustes()
            if not ajustes["recordar"] or not _es_ruta_absoluta(ruta):
                return False
            with _CANDADO:
                clave = _clave(ruta)
                lista = [d for d in self._leer_recientes() if _clave(d["ruta"]) != clave]
                lista.insert(0, {"ruta": os.path.abspath(ruta), "accion": str(accion or ""), "fecha": self.ahora()})
                _escribir_json_atomico(self._en("recientes.json"), lista[:ajustes["max_recientes"]])
            return True
        except OSError as e:
            self.ultimo_error = f"No se pudo anotar en recientes: {e}"
            return False

    def recientes(self):
        """Cada documento con su tamaño y si cabe en el límite por documento (None si el archivo ya no existe)."""
        salida = []
        aj = self.ajustes()
        limite = aj["max_mb_archivo"] * MB
        for d in self._leer_recientes()[:aj["max_recientes"]]:
            ruta = d["ruta"]
            try:
                tam = os.path.getsize(ruta) if os.path.isfile(ruta) else None
            except OSError:
                tam = None
            salida.append({"ruta": ruta, "nombre": os.path.basename(ruta), "carpeta": os.path.dirname(ruta),
                           "accion": str(d.get("accion", "")), "fecha": d["fecha"], "existe": tam is not None,
                           "tamano": tam, "respaldable": None if tam is None else tam <= limite})
        return salida

    def condiciones(self):
        """Las reglas con las que se guardan (o no) las copias, en palabras claras: lista de {id, nivel (ok|aviso|info), texto}.
        Se muestra en «7 · Recientes» → Ajustes → «Condiciones de recuperación»."""
        aj = self.ajustes()
        c = []
        if aj["copias"]:
            c.append({"id": "copias", "nivel": "ok", "texto": "Antes de reemplazar un archivo (rotar, unir, comprimir…) se guarda "
                      "una copia de la versión anterior, para poder volver atrás."})
        else:
            c.append({"id": "copias", "nivel": "aviso", "texto": "Las copias de seguridad están desactivadas: al reemplazar un archivo "
                      "no se guarda la versión anterior y no habrá a qué volver."})
        limite = (f"Solo se guarda copia de documentos de hasta {aj['max_mb_archivo']} MB; con uno más grande el trabajo sigue, "
                  "pero queda sin copia de seguridad (se avisa).")
        nivel = "ok"
        if aj["max_mb_archivo"] > aj["max_mb_total"]:
            nivel = "aviso"
            limite += (f" Ojo: ese límite es mayor que el espacio total para copias ({aj['max_mb_total']} MB), así que un documento "
                       "grande se guardaría y se borraría enseguida.")
        c.append({"id": "limite", "nivel": nivel, "texto": limite})
        c.append({"id": "versiones", "nivel": "ok", "texto": f"De cada archivo se conservan hasta {aj['max_versiones']} versiones, "
                  f"durante {aj['dias']} días y sin pasar de {aj['max_mb_total']} MB en total; lo más viejo se borra primero."})
        si_falla = {
            "continuar": ("info", "Si no se puede guardar la copia de la versión anterior, la operación continúa y el programa te avisa "
                                  "de que ese archivo quedó sin copia de seguridad."),
            "preguntar": ("info", "Si no se puede guardar la copia de la versión anterior, el programa te pregunta si quieres "
                                  "continuar sin ella o detener la operación."),
            "detener": ("ok", "Si no se puede guardar la copia de la versión anterior, la operación se detiene y el archivo "
                              "original no se toca."),
        }[aj["si_falla_copia"]]
        c.append({"id": "si_falla", "nivel": si_falla[0], "texto": si_falla[1]})
        c.append({"id": "censura", "nivel": "ok", "texto": "Censurar y Tapar nunca guardan copia de lo que ocultan. Si ya existían "
                  "copias de ese documento hechas antes, el programa te lo avisa y te ofrece borrarlas."})
        c.append({"id": "lotes", "nivel": "ok", "texto": "Lotes trabaja siempre con archivos nuevos: no cambia los originales y por eso "
                  "no necesita copias de seguridad."})
        c.append({"id": "trabajo", "nivel": "ok", "texto": "Los cambios del editor se guardan solos mientras trabajas; si se va la luz "
                  "o el programa se cierra, al abrirlo puedes recuperarlos."})
        c.append({"id": "recientes", "nivel": "ok", "texto": (
            f"Se recuerdan los últimos {aj['max_recientes']} documentos con los que trabajaste." if aj["recordar"]
            else "No se recuerdan los documentos recientes (puedes activarlo en Ajustes).")})
        c.append({"id": "local", "nivel": "ok", "texto": "Todo se guarda solo en esta computadora; nunca se envía por la red ni se "
                  "comparte con otras computadoras."})
        return c

    def quitar_reciente(self, ruta):
        with _CANDADO:
            clave = _clave(ruta)
            lista = [d for d in self._leer_recientes() if _clave(d["ruta"]) != clave]
            _escribir_json_atomico(self._en("recientes.json"), lista)

    def vaciar_recientes(self):
        with _CANDADO:
            _escribir_json_atomico(self._en("recientes.json"), [])

    # ------------------------------------------------------------------ versiones
    @staticmethod
    def _prefijo(ruta):
        return hashlib.sha256(_clave(ruta).encode("utf-8", "surrogatepass")).hexdigest()[:16] + "-"

    def _nuevo_id(self, ruta):
        return f"{self._prefijo(ruta)}{int(self.ahora() * 1000):013d}-{next(_CONTADOR):06d}-{uuid.uuid4().hex[:6]}"

    def _meta_valida(self, carpeta_id):
        meta = _leer_json(os.path.join(carpeta_id, "meta.json"))
        if not isinstance(meta, dict):
            return None
        if meta.get("id") != os.path.basename(carpeta_id) or not _es_ruta_absoluta(meta.get("ruta")):
            return None
        if not all(isinstance(meta.get(k), (int, float)) for k in ("fecha", "tamano")):
            return None
        if not isinstance(meta.get("sha256"), str) or not os.path.isfile(os.path.join(carpeta_id, "archivo")):
            return None
        meta.setdefault("nombre", os.path.basename(meta["ruta"]))
        meta.setdefault("motivo", "")
        return meta

    def versiones(self, ruta=None):
        base = self._carpeta_versiones()
        try:
            nombres = os.listdir(base)
        except OSError:
            return []
        clave = _clave(ruta) if ruta else None
        prefijo = self._prefijo(ruta) if ruta else None
        salida = []
        for nombre in nombres:
            if nombre.startswith(".") or (prefijo is not None and not nombre.startswith(prefijo)):
                continue
            meta = self._meta_valida(os.path.join(base, nombre))
            if meta is None or (clave is not None and _clave(meta["ruta"]) != clave):
                continue
            salida.append(meta)
        salida.sort(key=lambda m: (m["fecha"], m["id"]), reverse=True)
        return salida

    def ruta_de_version(self, id_):
        carpeta_id = self._carpeta_version(id_)
        if self._meta_valida(carpeta_id) is None:
            raise KeyError(id_)
        return os.path.join(carpeta_id, "archivo")

    def uso_bytes(self):
        total = 0
        for meta in self.versiones():
            try:
                total += os.path.getsize(os.path.join(self._carpeta_version(meta["id"]), "archivo"))
            except OSError:
                pass
        return total

    def borrar_version(self, id_):
        try:
            carpeta_id = self._carpeta_version(id_)
        except KeyError:
            return
        shutil.rmtree(carpeta_id, ignore_errors=True)

    def vaciar_versiones(self):
        base = self._carpeta_versiones()
        _asegurar_carpeta(base)
        for nombre in os.listdir(base):
            ruta = os.path.join(base, nombre)
            if os.path.isdir(ruta) and not os.path.islink(ruta):
                shutil.rmtree(ruta, ignore_errors=True)
            else:
                _quitar_si_existe(ruta)

    def _copiar_a_version(self, ruta, motivo, ignorar_apagado):
        """Devuelve (meta, codigo, texto). codigo: 'ok', 'igual', 'grande', 'apagado', 'no_existe' o 'error'."""
        ajustes = self.ajustes()
        if not ignorar_apagado and not ajustes["copias"]:
            return None, "apagado", "Las copias de seguridad están desactivadas."
        if not isinstance(ruta, str) or not os.path.isfile(ruta):
            return None, "no_existe", "No hay un archivo que copiar."
        try:
            tam = os.path.getsize(ruta)
            limite = ajustes["max_mb_archivo"] * MB
            if tam > limite:
                return None, "grande", (f"El archivo es demasiado grande para guardarle copias ({tam / MB:.0f} MB; "
                                        f"el límite es {ajustes['max_mb_archivo']} MB).")
            id_ = self._nuevo_id(ruta)
            base = self._carpeta_versiones()
            _asegurar_carpeta(self.carpeta)
            _asegurar_carpeta(base)
            tmp = os.path.join(base, ".tmp-" + id_)
            os.makedirs(tmp, mode=0o700)
            try:
                sha, copiados = _copiar_con_huella(ruta, os.path.join(tmp, "archivo"), privado=True)
                anteriores = self.versiones(ruta)
                if anteriores and anteriores[0]["sha256"] == sha:
                    return None, "igual", "Ya existe una copia igual a lo que hay ahora; no se guarda otra repetida."
                meta = {"id": id_, "ruta": os.path.abspath(ruta), "nombre": os.path.basename(ruta),
                        "fecha": self.ahora(), "tamano": copiados, "sha256": sha, "motivo": str(motivo or "")}
                with _abrir_privado(os.path.join(tmp, "meta.json"), texto=True) as f:
                    json.dump(meta, f, ensure_ascii=False)
                    f.flush()
                    os.fsync(f.fileno())
                os.rename(tmp, os.path.join(base, id_))
                tmp = None
                return meta, "ok", ""
            finally:
                if tmp is not None:
                    shutil.rmtree(tmp, ignore_errors=True)
        except OSError as e:
            return None, "error", f"No se pudo guardar la copia de seguridad: {e}"

    def guardar_version(self, ruta, motivo):
        """Copia el archivo tal como está. Devuelve el meta o None (la razón queda en ultima_omision). No lanza OSError."""
        meta, codigo, texto = self._copiar_a_version(ruta, motivo, ignorar_apagado=False)
        self.ultima_omision = texto
        self.ultimo_codigo = codigo
        if codigo in ("grande", "error"):
            self.registrar_fallo("copia", ruta, codigo, texto)
        if meta is not None:
            try:
                self._aplicar_politica_tras_guardar(meta)
            except OSError as e:
                self.ultimo_error = f"No se pudo aplicar el límite de copias: {e}"
        return meta

    # ------------------------------------------------------------------ política de conservación
    def _aplicar_politica_tras_guardar(self, meta):
        """Tras cada copia: se poda ese archivo (barato) y la revisión de todo el almacén solo se hace cuando
        hace falta (la primera vez, cada hora o cuando lo copiado ya pasaría del espacio total), para que
        copiar miles de archivos en Lotes no vaya leyendo todas las copias anteriores cada vez."""
        ajustes = self.ajustes()
        with _CANDADO:
            self._podar(self.versiones(meta["ruta"]), ajustes, protegida=meta["id"])
            ahora = self.ahora()
            if (self._uso_estimado is None or self._ultima_revision is None or ahora - self._ultima_revision >= 3600
                    or self._uso_estimado + meta["tamano"] > ajustes["max_mb_total"] * MB):
                self.limpiar(protegida=meta["id"])
            else:
                self._uso_estimado += meta["tamano"]

    def _podar(self, vivas, ajustes, protegida=None):
        """Días y versiones por archivo sobre una lista (más nuevas primero). Devuelve los id borrados."""
        limite_edad = self.ahora() - ajustes["dias"] * DIA
        borradas = []
        por_archivo = {}
        for m in vivas:
            clave = _clave(m["ruta"])
            n = por_archivo.get(clave, 0)
            if m["id"] != protegida and (m["fecha"] < limite_edad or n >= ajustes["max_versiones"]):
                self.borrar_version(m["id"])
                borradas.append(m["id"])
                continue
            por_archivo[clave] = n + 1
        return borradas

    def limpiar(self, protegida=None):
        """Aplica: días máximos, versiones por archivo y espacio total, borrando primero lo más antiguo."""
        try:
            ajustes = self.ajustes()
            self._quitar_restos_viejos()
            with _CANDADO:
                vivas = self.versiones()                      # más nuevas primero
                a_borrar = set(self._podar(vivas, ajustes, protegida))
                restantes = [m for m in vivas if m["id"] not in a_borrar]
                tamanos = {}
                for m in restantes:
                    try:
                        tamanos[m["id"]] = os.path.getsize(os.path.join(self._carpeta_version(m["id"]), "archivo"))
                    except OSError:
                        tamanos[m["id"]] = 0
                uso = sum(tamanos.values())
                presupuesto = ajustes["max_mb_total"] * MB
                for m in reversed(restantes):                 # las más antiguas primero
                    if uso <= presupuesto:
                        break
                    if m["id"] == protegida:
                        continue
                    a_borrar.add(m["id"])
                    uso -= tamanos[m["id"]]
                for id_ in a_borrar:
                    self.borrar_version(id_)
                self._uso_estimado = uso
                self._ultima_revision = self.ahora()
        except OSError as e:
            self.ultimo_error = f"No se pudo limpiar las copias antiguas: {e}"

    def _quitar_restos_viejos(self):
        self.limpiar_temporales()

    # ------------------------------------------------------------------ censurar / tapar frente a las copias
    def marcar_anteriores_a_censura(self, ruta, operacion):
        """Las copias que YA existían de este archivo contienen lo que Censurar/Tapar acaban de ocultar. Se marcan
        (anterior_a_censura) para avisar y para poder borrarlas con consentimiento. Devuelve todas las copias de ese
        archivo (las ya marcadas antes conservan su marca original)."""
        with _CANDADO:
            ahora = self.ahora()
            for meta in self.versiones(ruta):
                if "anterior_a_censura" in meta:
                    continue
                nuevo = dict(meta, anterior_a_censura=ahora, censura_motivo=str(operacion))
                _escribir_json_atomico(os.path.join(self._carpeta_version(meta["id"]), "meta.json"), nuevo)
            return self.versiones(ruta)

    def borrar_versiones_de(self, ruta, solo_anteriores_a_censura=False):
        """Borra las copias de ESE archivo (o solo las marcadas como anteriores a un censurado). Devuelve cuántas."""
        n = 0
        with _CANDADO:
            for meta in self.versiones(ruta):
                if solo_anteriores_a_censura and "anterior_a_censura" not in meta:
                    continue
                self.borrar_version(meta["id"])
                n += 1
        return n

    @staticmethod
    def _normalizar_busqueda(texto):
        base = unicodedata.normalize("NFKD", str(texto)).casefold()
        return " ".join("".join(c for c in base if not unicodedata.combining(c)).split())

    def _contiene(self, ruta, textos):
        try:
            with open(ruta, "rb") as f:
                crudo = f.read()
        except OSError:
            return False
        candidatos = [crudo.decode("utf-8", "ignore"), crudo.decode("latin-1")]
        if crudo[:5] == b"%PDF-":
            try:
                import pymupdf
                doc = pymupdf.open(ruta)
                try:
                    candidatos.append(" ".join(p.get_text() for p in doc))
                finally:
                    doc.close()
            except Exception:
                pass                                     # un PDF ilegible se mira como bytes
        norm = [self._normalizar_busqueda(c) for c in candidatos]
        return any(t in c for t in textos for c in norm)

    def auditar_contenido(self, textos, ruta=None):
        """Comprueba dónde, dentro de la carpeta de recuperación, sigue apareciendo alguno de estos textos: en las copias,
        en el trabajo sin guardar y en temporales huérfanos. ruta=... limita a las copias y al trabajo de ese archivo.
        Mayúsculas y tildes no importan. Devuelve {copias: [id], trabajos: [ruta de documento], temporales: [ruta]}."""
        textos = [self._normalizar_busqueda(t) for t in (textos or []) if t and str(t).strip()]
        salida = {"copias": [], "trabajos": [], "temporales": []}
        if not textos:
            return salida
        for meta in self.versiones(ruta):
            if self._contiene(os.path.join(self._carpeta_version(meta["id"]), "archivo"), textos):
                salida["copias"].append(meta["id"])
        carpeta_trabajo = self._en("trabajo")
        try:
            slots = sorted(os.listdir(carpeta_trabajo))
        except OSError:
            slots = []
        for nombre in slots:
            if nombre.startswith(".") or not nombre.endswith(".json"):
                continue
            ruta_slot = os.path.join(carpeta_trabajo, nombre)
            if ruta is not None and ruta_slot != self._ranura(ruta):
                continue
            if self._contiene(ruta_slot, textos):
                datos = _leer_json(ruta_slot)
                salida["trabajos"].append(datos["ruta"] if isinstance(datos, dict) and "ruta" in datos else ruta_slot)
        for carpeta in (self.carpeta, carpeta_trabajo, self._carpeta_versiones()):
            try:
                nombres = os.listdir(carpeta)
            except OSError:
                continue
            for nombre in nombres:
                ruta_tmp = os.path.join(carpeta, nombre)
                if nombre.startswith(".") and nombre.endswith(".tmp") and os.path.isfile(ruta_tmp) and self._contiene(ruta_tmp, textos):
                    salida["temporales"].append(ruta_tmp)
        return salida

    # ------------------------------------------------------------------ temporales, permisos y revisión de privacidad
    def _ruta_diario(self):
        return self._en("temporales_externos.json")

    @staticmethod
    def _es_temporal_de_restaurar(ruta):
        return (isinstance(ruta, str) and os.path.isabs(ruta) and os.path.basename(ruta).startswith(_PREFIJO_RESTAURANDO)
                and ruta.endswith(".tmp"))

    def temporales_pendientes(self):
        datos = _leer_json(self._ruta_diario())
        return [d for d in datos if self._es_temporal_de_restaurar(d)] if isinstance(datos, list) else []

    def _guardar_diario(self, lista):
        if lista:
            _escribir_json_atomico(self._ruta_diario(), lista)
        else:
            _quitar_si_existe(self._ruta_diario())

    def _apuntar_temporal(self, ruta):
        """Apunta un temporal que se crea FUERA del almacén (junto al documento), para poder borrarlo si el programa muere."""
        try:
            with _CANDADO:
                lista = self.temporales_pendientes()
                if ruta not in lista:
                    self._guardar_diario(lista + [ruta])
        except OSError:
            pass                                          # sin diario sigue funcionando; solo no podría limpiarse luego

    def _soltar_temporal(self, ruta):
        try:
            with _CANDADO:
                lista = self.temporales_pendientes()
                if ruta in lista:
                    self._guardar_diario([d for d in lista if d != ruta])
        except OSError:
            pass

    def limpiar_temporales(self, edad_minima=ESPERA_RESTOS):
        """Borra lo que un cierre brusco dejó a medias dentro del almacén (los «.xxxx.tmp» de las escrituras atómicas y
        las carpetas «.tmp-…» de copias). Lo reciente no se toca: otra ventana podría estar escribiendo."""
        borrados = 0
        limite = time.time() - edad_minima
        for carpeta in (self.carpeta, self._en("trabajo"), self._carpeta_versiones()):
            try:
                nombres = os.listdir(carpeta)
            except OSError:
                continue
            for nombre in nombres:
                if not nombre.startswith("."):
                    continue
                es_json_tmp = nombre.endswith(".tmp")
                es_copia_tmp = nombre.startswith(".tmp-") and carpeta == self._carpeta_versiones()
                if not (es_json_tmp or es_copia_tmp):
                    continue
                ruta = os.path.join(carpeta, nombre)
                try:
                    if os.path.getmtime(ruta) >= limite:
                        continue
                    if os.path.isdir(ruta) and not os.path.islink(ruta):
                        shutil.rmtree(ruta, ignore_errors=True)
                    else:
                        os.remove(ruta)
                    borrados += 1
                except OSError:
                    pass
        return {"borrados": borrados}

    def _limpiar_temporales_externos(self, edad_minima=ESPERA_RESTOS_EXTERNOS):
        """Los «.restaurando-*.tmp» del diario que quedaron de un cierre brusco. Solo se borra lo que SE PARECE a uno
        de esos temporales: un diario dañado o manipulado nunca puede llevar a borrar un documento."""
        borrados = 0
        with _CANDADO:
            quedan = []
            limite = time.time() - edad_minima
            for ruta in self.temporales_pendientes():
                try:
                    if os.path.isfile(ruta) and not os.path.islink(ruta):
                        if os.path.getmtime(ruta) >= limite:
                            quedan.append(ruta)
                            continue
                        os.remove(ruta)
                        borrados += 1
                except OSError:
                    quedan.append(ruta)
            try:
                self._guardar_diario(quedan)
            except OSError:
                pass
        return borrados

    def proteger(self):
        """Linux/macOS: deja las carpetas del almacén en 0700 y sus archivos en 0600 (corrige lo que otra versión dejó
        abierto). No sigue enlaces simbólicos. Devuelve cuántas carpetas y archivos corrigió. En Windows no hace nada."""
        arreglados = {"carpetas": 0, "archivos": 0}
        if not POSIX or not os.path.isdir(self.carpeta):
            return arreglados
        for raiz, carpetas, archivos in os.walk(self.carpeta, followlinks=False):
            for nombre, esperado, clave in [(raiz, 0o700, "carpetas")] + [(os.path.join(raiz, a), 0o600, "archivos") for a in archivos]:
                actual = _modo(nombre)
                if actual is None or os.path.islink(nombre) or actual == esperado:
                    continue
                try:
                    os.chmod(nombre, esperado)
                    arreglados[clave] += 1
                except OSError:
                    pass
            carpetas[:] = [c for c in carpetas if not os.path.islink(os.path.join(raiz, c))]
        return arreglados

    def mantenimiento(self):
        """Lo que conviene hacer al abrir el programa: permisos y temporales huérfanos. Nunca lanza OSError."""
        try:
            corregidos = self.proteger()
            dentro = self.limpiar_temporales()["borrados"]
            fuera = self._limpiar_temporales_externos()
        except OSError as e:
            self.ultimo_error = f"No se pudo hacer el mantenimiento de la carpeta de recuperación: {e}"
            return {"permisos_corregidos": 0, "temporales_borrados": 0}
        return {"permisos_corregidos": corregidos["carpetas"] + corregidos["archivos"], "temporales_borrados": dentro + fuera}

    def revisar_privacidad(self):
        """Qué hay que saber de la confidencialidad de esta carpeta: lista de {id, nivel (ok|aviso|info), texto}.
        No cifra nada (a propósito: un cifrado casero da falsa seguridad); recomienda el cifrado del sistema."""
        h = []
        # ---- dónde está
        piezas, nivel = [], "ok"
        if _es_ruta_de_red(self.carpeta):
            piezas.append("está en una unidad de red: otras personas o equipos podrían llegar a las copias")
            nivel = "aviso"
        partes = [p.lower() for p in re.split(r"[\\/]+", os.path.abspath(self.carpeta)) if p]
        if any(p.startswith(n) for p in partes for n in NOMBRES_DE_NUBE):
            piezas.append("parece estar en una carpeta sincronizada con la nube: las copias se subirían a un servicio externo")
            nivel = "aviso"
        forzada = os.environ.get(VARIABLE_CARPETA)
        if forzada and _clave(forzada) == _clave(self.carpeta):
            piezas.append(f"la carpeta se eligió con la variable {VARIABLE_CARPETA}; comprueba quién tiene acceso a ella")
            nivel = nivel if nivel == "aviso" else "info"
        texto = "Carpeta de recuperación: " + ("; ".join(piezas) + "." if piezas else
                                                 "en tu perfil de usuario, en esta computadora.")
        h.append({"id": "ubicacion", "nivel": nivel, "texto": texto})
        # ---- permisos
        if POSIX:
            abiertos = 0
            if os.path.isdir(self.carpeta):
                for raiz, carpetas, archivos in os.walk(self.carpeta, followlinks=False):
                    for nombre, esperado in [(raiz, 0o700)] + [(os.path.join(raiz, a), 0o600) for a in archivos]:
                        actual = _modo(nombre)
                        if actual is not None and not os.path.islink(nombre) and actual != esperado:
                            abiertos += 1
                    carpetas[:] = [c for c in carpetas if not os.path.islink(os.path.join(raiz, c))]
            if abiertos:
                h.append({"id": "permisos", "nivel": "aviso", "texto": f"{abiertos} archivo(s) o carpeta(s) se pueden leer desde otras "
                          "cuentas de este equipo. Se corrigen solos al abrir el programa."})
            else:
                h.append({"id": "permisos", "nivel": "ok", "texto": "Solo tu cuenta puede leer esta carpeta y sus archivos."})
        else:
            h.append({"id": "permisos", "nivel": "info", "texto": "En Windows la carpeta hereda los permisos de tu perfil de usuario; "
                      "el programa no los cambia."})
        # ---- qué rutas hay
        rutas = {_clave(d["ruta"]) for d in self._leer_recientes()} | {_clave(v["ruta"]) for v in self.versiones()} | \
                {_clave(t["ruta"]) for t in self.trabajos()}
        if rutas:
            h.append({"id": "rutas", "nivel": "info", "texto": f"Se guardan las rutas completas de {len(rutas)} documento(s) "
                      "(hacen falta para devolver cada copia a su sitio). «Borrar todo» las elimina."})
        else:
            h.append({"id": "rutas", "nivel": "info", "texto": "No hay ninguna ruta de documento guardada."})
        # ---- cifrado
        h.append({"id": "cifrado", "nivel": "info", "texto": "El programa no cifra las copias (un cifrado casero daría falsa "
                  "seguridad). Si necesitas protegerlas ante un robo o una pérdida del equipo, usa el cifrado del disco del "
                  "sistema: BitLocker en Windows, LUKS o el cifrado de la carpeta personal en Linux."})
        return h

    def borrar_todo(self):
        """Quita todo lo que el módulo guardó: copias, lista de recientes, trabajo sin guardar, diario y temporales
        pendientes y los avisos de la sesión. Los ajustes y los documentos del usuario no se tocan."""
        with _CANDADO:
            cuenta = {"copias": len(self.versiones()), "recientes": len(self._leer_recientes()), "trabajos": len(self.trabajos())}
            self._limpiar_temporales_externos(edad_minima=0)
            self.vaciar_versiones()
            for nombre in ("recientes.json", "temporales_externos.json"):
                _quitar_si_existe(self._en(nombre))
            carpeta_trabajo = self._en("trabajo")
            if os.path.isdir(carpeta_trabajo):
                for n in os.listdir(carpeta_trabajo):
                    _quitar_si_existe(os.path.join(carpeta_trabajo, n))
            self.limpiar_temporales(edad_minima=0)
            self.olvidar_fallos()
        return cuenta

    # ------------------------------------------------------------------ restaurar
    def _verificar(self, id_):
        meta_ruta = self.ruta_de_version(id_)                 # KeyError si no existe
        meta = self._meta_valida(os.path.dirname(meta_ruta))
        if _huella(meta_ruta) != meta["sha256"]:
            raise CopiaDanada("La copia guardada está dañada y no se puede usar.")
        return meta, meta_ruta

    def _copiar_atomico(self, origen, destino, huella_esperada):
        """Copia a un temporal junto al destino, comprueba la huella y recién entonces reemplaza. El temporal se apunta
        en un diario (si el programa muere a mitad, el siguiente arranque lo borra) y el resultado conserva los
        permisos del archivo que reemplaza (o los normales del sistema si es nuevo)."""
        carpeta = os.path.dirname(destino) or "."
        tmp = os.path.join(carpeta, f"{_PREFIJO_RESTAURANDO}{uuid.uuid4().hex[:10]}.tmp")
        self._apuntar_temporal(tmp)
        sobrante = tmp
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o666)
            os.close(fd)
            sha, _ = _copiar_con_huella(origen, tmp)
            if sha != huella_esperada:
                raise CopiaDanada("La copia guardada cambió mientras se copiaba; no se usó.")
            if os.path.isfile(destino):
                try:
                    shutil.copymode(destino, tmp)
                except OSError:
                    pass
            os.replace(tmp, destino)
            sobrante = None
        finally:
            if sobrante is not None:
                _quitar_si_existe(sobrante)
            self._soltar_temporal(tmp)

    def restaurar(self, id_, forzar=False):
        """Devuelve la versión al lugar original. Antes guarda lo que hay ahora (para poder deshacer).
        CopiaDanada si la copia ya no es fiable; NoSePuedeConservarElActual si no se pudo guardar lo actual
        (salvo forzar=True); FileNotFoundError si la carpeta original ya no existe."""
        meta, copia = self._verificar(id_)
        destino = meta["ruta"]
        if not os.path.isdir(os.path.dirname(destino)):
            raise FileNotFoundError(f"La carpeta original ya no existe: {os.path.dirname(destino)}")
        respaldo = None
        if os.path.isfile(destino):
            fecha = time.strftime("%d/%m/%Y %H:%M", time.localtime(meta["fecha"]))
            respaldo, codigo, texto = self._copiar_a_version(destino, f"Antes de restaurar la copia del {fecha}",
                                                             ignorar_apagado=True)
            if codigo in ("grande", "error") and not forzar:
                raise NoSePuedeConservarElActual(texto)
        self._copiar_atomico(copia, destino, meta["sha256"])
        if respaldo is not None:
            # recién ahora: antes podría borrar la copia que se está usando. Y sin revisar TODA la carpeta cada vez
            # (con 20.000 copias eso tardaba ~1,7 s): solo se agregó una copia, la misma regla que al guardar.
            try:
                self._aplicar_politica_tras_guardar(respaldo)
            except OSError as e:
                self.ultimo_error = f"No se pudo aplicar el límite de copias: {e}"
        return destino

    def copiar_version_a(self, id_, destino, sobrescribir=False):
        """Guarda una copia de esa versión en otro sitio sin tocar el archivo actual ni crear versiones."""
        meta, copia = self._verificar(id_)
        if os.path.exists(destino) and not sobrescribir:
            raise FileExistsError(destino)
        self._copiar_atomico(copia, destino, meta["sha256"])
        return destino

    # ------------------------------------------------------------------ trabajo sin guardar
    def _ranura(self, ruta):
        nombre = hashlib.sha256(_clave(ruta).encode("utf-8", "surrogatepass")).hexdigest()[:32] + ".json"
        return self._en("trabajo", nombre)

    def guardar_trabajo(self, ruta, ediciones, pagina=0, fecha=None):
        """Guarda las ediciones sin guardar de un documento (una ranura por documento). Sin ediciones, quita la ranura."""
        if not _es_ruta_absoluta(ruta):
            return False
        if not ediciones:
            self.quitar_trabajo(ruta)
            return True
        try:
            try:
                st = os.stat(ruta)
                firma = {"tam": st.st_size, "mtime_ns": st.st_mtime_ns}
            except OSError:
                firma = {"tam": None, "mtime_ns": None}
            datos = {"version": 1, "ruta": os.path.abspath(ruta), "pagina": int(pagina or 0), "ediciones": ediciones,
                     "fecha": self.ahora() if fecha is None else fecha, **firma}
            with _CANDADO:
                _escribir_json_atomico(self._ranura(ruta), datos)
            return True
        except (OSError, TypeError, ValueError) as e:
            self.ultimo_error = f"No se pudo guardar el trabajo para recuperarlo: {e}"
            self.registrar_fallo("trabajo", ruta, "error", self.ultimo_error)
            return False

    def quitar_trabajo(self, ruta):
        if _es_ruta_absoluta(ruta):
            _quitar_si_existe(self._ranura(ruta))

    def trabajos(self):
        base = self._en("trabajo")
        try:
            nombres = sorted(os.listdir(base))
        except OSError:
            return []
        salida = []
        for nombre in nombres:
            if nombre.startswith(".") or not nombre.endswith(".json"):
                continue
            d = _leer_json(os.path.join(base, nombre))
            if (not isinstance(d, dict) or not _es_ruta_absoluta(d.get("ruta")) or not isinstance(d.get("ediciones"), list)
                    or not d["ediciones"] or not isinstance(d.get("fecha"), (int, float))):
                continue
            ruta = d["ruta"]
            existe = os.path.isfile(ruta)
            cambio = False
            if existe and d.get("tam") is not None:
                st = os.stat(ruta)
                cambio = st.st_size != d.get("tam") or st.st_mtime_ns != d.get("mtime_ns")
            salida.append({"ruta": ruta, "nombre": os.path.basename(ruta), "carpeta": os.path.dirname(ruta),
                           "pagina": d["pagina"] if isinstance(d.get("pagina"), int) else 0, "ediciones": d["ediciones"],
                           "fecha": d["fecha"], "existe": existe, "cambio_el_pdf": cambio})
        salida.sort(key=lambda t: t["fecha"], reverse=True)
        return salida

    def importar_recuperacion_antigua(self, archivo_json):
        """Pasa la ranura única de versiones anteriores (recuperacion_editor.json) a una ranura por documento."""
        if not os.path.isfile(archivo_json):
            return False
        datos = _leer_json(archivo_json)
        try:
            fecha = os.path.getmtime(archivo_json)
        except OSError:
            fecha = None
        importado = False
        if (isinstance(datos, dict) and _es_ruta_absoluta(datos.get("ruta")) and isinstance(datos.get("ediciones"), list)
                and datos["ediciones"]):
            pagina = datos.get("pagina")
            importado = self.guardar_trabajo(datos["ruta"], datos["ediciones"], pagina if isinstance(pagina, int) else 0,
                                             fecha=fecha)
        _quitar_si_existe(archivo_json)                  # se importó o no servía: en ambos casos ya no hace falta
        return importado


# ---------------------------------------------------------------------------------------------------- instancia común
_instancias = {}


def almacen(carpeta=None):
    """El almacén de este usuario (o de la carpeta indicada), uno por carpeta y por proceso."""
    carpeta = carpeta or carpeta_por_defecto()
    with _CANDADO:
        if carpeta not in _instancias:
            _instancias[carpeta] = Almacen(carpeta)
        return _instancias[carpeta]
