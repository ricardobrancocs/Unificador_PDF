"""
Diferencias entre sistemas (Windows / Linux) en un solo lugar: dónde se guardan los datos del programa, cómo se
envían archivos a la papelera y cómo se enlaza la rueda del ratón.

Todo lo que depende del sistema recibe el entorno (env), el sistema y la carpeta personal como parámetros opcionales
para poder probarse sin tocar el equipo real. En Windows el comportamiento es el de siempre.
"""
import os
import shutil
import sys
import time
from urllib.parse import quote_from_bytes

NOMBRE_CARPETA = "UnificadorPDF"


def es_windows(sistema=None):
    return (sistema or sys.platform).startswith("win")


def clase_de_ventana(sistema=None):
    """Clase (WM_CLASS) que Tk anuncia al escritorio para la ventana principal. Windows: la de siempre («Tk», sin
    cambios). Linux: «Unificador_pdf», que es lo que declara StartupWMClass en la entrada de menú del paquete; así el
    escritorio une la ventana con su ícono y su nombre en lugar de mezclarla con cualquier otra aplicación Tk."""
    return "Tk" if es_windows(sistema) else "Unificador_pdf"


def _abs(valor):
    """Las variables XDG solo valen si son rutas absolutas (lo dice el estándar); vacías o relativas se ignoran."""
    return valor if valor and os.path.isabs(valor) else None


# ---------------------------------------------------------------------------- carpetas de datos
def carpeta_config(env=None, sistema=None, home=None):
    """Configuración, registro de errores y recuperación del editor.
    Windows: %APPDATA%\\UnificadorPDF (como siempre). Linux: $XDG_CONFIG_HOME o ~/.config, sin ensuciar la carpeta personal."""
    env = os.environ if env is None else env
    home = home or os.path.expanduser("~")
    if es_windows(sistema):
        return os.path.join(env.get("APPDATA") or home, NOMBRE_CARPETA)
    return os.path.join(_abs(env.get("XDG_CONFIG_HOME")) or os.path.join(home, ".config"), NOMBRE_CARPETA)


def carpeta_datos_local(env=None, sistema=None, home=None):
    """Base de los datos pesados (modelos de traducción, base de lotes).
    Windows: %LOCALAPPDATA%. Linux: $XDG_DATA_HOME o ~/.local/share."""
    env = os.environ if env is None else env
    home = home or os.path.expanduser("~")
    por_defecto = os.path.join(home, ".local", "share")
    if es_windows(sistema):
        return env.get("LOCALAPPDATA") or por_defecto
    return _abs(env.get("XDG_DATA_HOME")) or por_defecto


# ---------------------------------------------------------------------------- papelera (freedesktop.org Trash 1.0)
def _dispositivo(ruta):
    """Sistema de archivos de una ruta, o el de su ancestro más cercano que exista."""
    ruta = os.path.abspath(ruta)
    while True:
        try:
            return os.lstat(ruta).st_dev
        except OSError:
            padre = os.path.dirname(ruta)
            if padre == ruta:
                raise
            ruta = padre


def _punto_de_montaje(ruta):
    ruta = os.path.realpath(os.path.dirname(os.path.abspath(ruta)))
    while not os.path.ismount(ruta):
        padre = os.path.dirname(ruta)
        if padre == ruta:
            break
        ruta = padre
    return ruta


def _preparar_papelera(raiz):
    for sub in ("files", "info"):
        os.makedirs(os.path.join(raiz, sub), mode=0o700, exist_ok=True)
    return os.path.join(raiz, "files"), os.path.join(raiz, "info")


def _reservar_nombre(carpeta_files, carpeta_info, base, texto_info):
    """Crea la ficha .trashinfo con un nombre libre (O_EXCL: nunca pisa nada) y devuelve ese nombre."""
    n = 1
    while True:
        nombre = base if n == 1 else f"{base}.{n}"
        destino = os.path.join(carpeta_files, nombre)
        if not os.path.lexists(destino):
            try:
                fd = os.open(os.path.join(carpeta_info, nombre + ".trashinfo"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                fd = None
            if fd is not None:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(texto_info)
                return nombre
        n += 1


def _enviar_uno(ruta, raiz_personal, uid, ahora):
    fecha = time.strftime("%Y-%m-%dT%H:%M:%S", ahora)
    mismo_disco = _dispositivo(raiz_personal) == os.lstat(ruta).st_dev
    raiz, ruta_en_ficha = raiz_personal, ruta
    if not mismo_disco:
        # un archivo de otro disco va a la papelera DE ESE disco (así no se copian gigas); si no se puede, a la personal
        punto = _punto_de_montaje(ruta)
        candidata = os.path.join(punto, f".Trash-{uid}")
        try:
            _preparar_papelera(candidata)
            raiz = candidata
            ruta_en_ficha = os.path.relpath(os.path.realpath(os.path.dirname(ruta)), punto)
            ruta_en_ficha = os.path.normpath(os.path.join(ruta_en_ficha, os.path.basename(ruta)))
        except OSError:
            raiz = raiz_personal
    carpeta_files, carpeta_info = _preparar_papelera(raiz)
    codificada = quote_from_bytes(os.fsencode(ruta_en_ficha), safe="/")
    nombre = _reservar_nombre(carpeta_files, carpeta_info, os.path.basename(ruta),
                              f"[Trash Info]\nPath={codificada}\nDeletionDate={fecha}\n")
    ficha = os.path.join(carpeta_info, nombre + ".trashinfo")
    try:
        destino = os.path.join(carpeta_files, nombre)
        if os.lstat(ruta).st_dev == os.lstat(carpeta_files).st_dev:
            os.rename(ruta, destino)
        else:
            shutil.move(ruta, destino)          # último recurso: copia y luego quita el original (nunca al revés)
    except BaseException:
        try:
            os.remove(ficha)
        except OSError:
            pass
        raise


def enviar_a_papelera_linux(rutas, env=None, home=None, ahora=None):
    """Envía archivos o carpetas a la Papelera siguiendo el estándar freedesktop.org (se pueden restaurar desde el
    administrador de archivos). Devuelve cuántos se enviaron. Si algo no se puede enviar, ESE archivo se queda donde
    estaba: jamás se borra definitivamente."""
    env = os.environ if env is None else env
    raiz_personal = os.path.join(carpeta_datos_local(env, "linux", home), "Trash")
    ahora = ahora or time.localtime()
    enviados = 0
    for r in rutas:
        if not r:
            continue
        r = os.path.abspath(r)
        if not os.path.lexists(r):
            continue
        try:
            _enviar_uno(r, raiz_personal, os.getuid(), ahora)
            enviados += 1
        except OSError:
            pass
    return enviados


def aviso_papelera(enviados, total, que=""):
    """Texto honesto para el usuario tras enviar archivos a la Papelera: (tipo, texto), tipo = «info» o «aviso».
    Si algo no se pudo enviar, se dice y se aclara que sigue donde estaba (jamás se borra por su cuenta)."""
    if enviados >= total:
        return "info", f"Listo: {enviados} archivo(s) {que + ' ' if que else ''}enviados a la Papelera."
    if enviados == 0:
        return "aviso", ("No se pudo enviar ninguno a la Papelera; siguen donde estaban. "
                         "Revisa los permisos de la carpeta o del disco.")
    return "aviso", (f"Se enviaron {enviados} de {total} a la Papelera. Los demás siguen donde estaban porque no se "
                     "pudo usar la Papelera con ellos (permisos o disco de solo lectura).")


# ---------------------------------------------------------------------------- rueda del ratón
def enlazar_rueda(widget, accion, todo=False, sistema=None):
    """Enlaza la rueda del ratón: accion(pasos) con pasos > 0 hacia abajo y < 0 hacia arriba.
    Windows y macOS entregan <MouseWheel> con un delta; Linux (X11) entrega los botones 4 (arriba) y 5 (abajo)."""
    enlazar = widget.bind_all if todo else widget.bind

    def con_delta(e):
        accion(-(e.delta // 120) or (-1 if e.delta > 0 else 1))

    enlazar("<MouseWheel>", con_delta)
    if not es_windows(sistema):
        enlazar("<Button-4>", lambda e: accion(-1))
        enlazar("<Button-5>", lambda e: accion(1))


# ---------------------------------------------------------------------------- tipografías
# La interfaz está diseñada con fuentes de Windows. En Linux no existen: se usa la más parecida que esté instalada
# (ordenadas de la más cercana a «Segoe UI» a la más ancha). En Windows no se cambia nada.
_SANS = ("Noto Sans", "Open Sans", "Ubuntu", "Cantarell", "Liberation Sans", "DejaVu Sans")
_PREFERIDAS = {
    "Segoe UI": _SANS,
    "Segoe UI Semibold": _SANS,
    "Segoe UI Symbol": ("Noto Sans Symbols2", "DejaVu Sans"),
    "Consolas": ("Noto Sans Mono", "DejaVu Sans Mono", "Liberation Mono", "Ubuntu Mono"),
}
_estado_fuentes = {"disponibles": None, "defecto": "sans-serif", "fijo": "monospace"}


def elegir_fuente(nombre, tam, estilo, disponibles, defecto, fijo, sistema=None):
    """(familia, tamaño[, estilos]) para Tk. `disponibles` = familias instaladas (None = aún no se consultaron)."""
    estilo = tuple(estilo)
    if es_windows(sistema) or disponibles is None or nombre not in _PREFERIDAS:
        return (nombre, tam, *estilo)
    instaladas = {d.lower(): d for d in disponibles}
    semibold = nombre == "Segoe UI Semibold"
    candidatas = (nombre, *(("Segoe UI",) if semibold else ()), *_PREFERIDAS[nombre])
    familia = next((instaladas[c.lower()] for c in candidatas if c.lower() in instaladas), None)
    if familia is None:
        familia = fijo if nombre == "Consolas" else defecto
    if semibold and familia.lower() != nombre.lower() and "bold" not in estilo:
        estilo += ("bold",)                       # Tk solo distingue normal y negrita
    return (familia, tam, *estilo)


def iniciar_fuentes(raiz, sistema=None):
    """Consulta qué familias hay instaladas (una sola vez, con la ventana principal ya creada). None = olvidar."""
    if raiz is None or es_windows(sistema):
        _estado_fuentes.update(disponibles=None)
        return
    import tkinter.font as tkf
    _estado_fuentes.update(disponibles=set(tkf.families(raiz)),
                           defecto=tkf.nametofont("TkDefaultFont", root=raiz).actual("family"),
                           fijo=tkf.nametofont("TkFixedFont", root=raiz).actual("family"))


def fuente(nombre, tam, *estilo, sistema=None):
    """Úsala en lugar de escribir ("Segoe UI", 9) a mano: fuente("Segoe UI", 9)."""
    e = _estado_fuentes
    return elegir_fuente(nombre, tam, estilo, e["disponibles"], e["defecto"], e["fijo"], sistema)


# ---------------------------------------------------------------------------- términos que dependen del sistema
def nombre_papelera(sistema=None):
    return "Papelera de reciclaje" if es_windows(sistema) else "Papelera"


def nombre_explorador(sistema=None):
    return "el Explorador" if es_windows(sistema) else "el gestor de archivos"


# ---------------------------------------------------------------------------------------------------- escala de pantalla (4.2.1)
# Windows con «escala 125 %/150 %» hace que Tk use 120/144 puntos por pulgada: las letras crecen solas, pero los tamaños en
# píxeles (ventana mínima, alto de fila, ancho de columnas) no. Todo se calcula en píxeles «lógicos» y se multiplica por la escala.
def escala_de_pantalla(raiz):
    """1.0 = 96 ppp (100 %), 1.25 = 120 ppp, 1.5 = 144 ppp… Nunca menos de 1 ni más de 3; si no se puede saber, 1."""
    try:
        e = float(raiz.winfo_fpixels("1i")) / 96.0
    except Exception:
        return 1.0
    if not e == e:                                   # NaN
        return 1.0
    return max(1.0, min(3.0, round(e, 2)))


def geometria_inicial(pantalla_w, pantalla_h, escala=1.0):
    """Tamaño inicial, tamaño mínimo y posición de la ventana, en píxeles reales. A 100 % da lo mismo que siempre; a otras
    escalas lo multiplica, sin salirse de la pantalla ni tapar la barra de tareas (~60 px)."""
    e = max(1.0, float(escala))
    tope_alto = max(300, pantalla_h - 60)
    ancho = min(round(1240 * e), max(round(940 * e), int(pantalla_w * 0.85)), pantalla_w)
    alto = min(round(860 * e), max(round(600 * e), pantalla_h - 110), tope_alto)
    min_ancho = min(round(900 * e), ancho)
    min_alto = min(round(600 * e), alto)
    return {"ancho": int(ancho), "alto": int(alto), "min_ancho": int(min_ancho), "min_alto": int(min_alto),
            "x": int(max(0, (pantalla_w - ancho) // 2)), "y": int(max(0, (pantalla_h - alto - 60) // 2))}


# Barra de pestañas: del aspecto de siempre al más compacto (menos relleno, letra de 9 y sin el número «N · »)
NIVELES_PESTANAS = [
    {"padx": 11, "pady": 5, "puntos": 10, "corto": False},
    {"padx": 6, "pady": 5, "puntos": 10, "corto": False},
    {"padx": 4, "pady": 4, "puntos": 9, "corto": False},
    {"padx": 3, "pady": 4, "puntos": 9, "corto": True},
]


def elegir_nivel_pestanas(disponible, medir):
    """El primer nivel (el menos compacto) cuyo ancho necesario —medir(nivel)— cabe en lo disponible; si ninguno, el último."""
    for n in range(len(NIVELES_PESTANAS)):
        if medir(n) <= disponible:
            return n
    return len(NIVELES_PESTANAS) - 1


def texto_de_pestana(texto, corto):
    """«  7 · Recientes  » → « Recientes » cuando hay que ganar sitio."""
    if not corto:
        return texto
    import re as _re
    m = _re.match(r"^\d+\s*·\s*(.*)$", texto.strip())
    return f" {m.group(1)} " if m else texto
