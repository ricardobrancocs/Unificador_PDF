"""
Operaciones por lote: lo que hace UN trabajador con UNA tarea (un archivo, o un grupo de archivos para «unir»).

Cada operación recibe un Contexto y escribe SOLO dentro de `ctx.prep` (la carpeta de preparación). Devuelve
{"salidas": [rutas relativas a la preparación], "avisos": [...]}. Si no puede hacer su trabajo lanza ErrorOperacion
(o una excepción normal, que `traducir_excepcion` convierte en un mensaje claro). No toca los originales.

Las operaciones de documentos reutilizan el código de las herramientas individuales de la v3.3.1 (motor_pdf), sin
cambiarlo: aquí solo se adaptan a «un archivo de entrada → archivos nuevos en la carpeta de preparación».

Se pueden registrar operaciones nuevas con `registrar(nombre, funcion)`; así el motor masivo crece sin tocar las
herramientas actuales (y las pruebas pueden añadir operaciones propias).
"""
import os
import re
import time

OPERACIONES = {}
SIN_VERIFICAR_PDF = set()          # operaciones cuyas salidas no son PDF nuevos (p. ej. copiar archivos)


def registrar(nombre, funcion, verificar_pdf=True):
    OPERACIONES[nombre] = funcion
    if not verificar_pdf:
        SIN_VERIFICAR_PDF.add(nombre)


class ErrorOperacion(Exception):
    """Un problema con este documento (no un fallo del programa)."""

    def __init__(self, mensaje, codigo="error", estado="error"):
        super().__init__(mensaje)
        self.mensaje, self.codigo, self.estado = mensaje, codigo, estado


def motor():
    import motor_pdf
    return motor_pdf


class Contexto:
    def __init__(self, id, archivos, opciones, prep, indice, trabajo, progreso):
        self.id, self.archivos, self.opciones = id, archivos, opciones
        self.prep, self.indice, self.trabajo = prep, indice, trabajo
        self._progreso = progreso

    def progreso(self, fraccion, texto=None):
        self._progreso(fraccion, texto)


def relativas(prep, rutas):
    base = os.path.abspath(prep)
    salida = []
    for r in rutas:
        r = os.path.abspath(r)
        if not r.startswith(base + os.sep):
            raise ErrorOperacion("una herramienta escribió fuera de la carpeta de preparación", "resultado_invalido")
        salida.append(os.path.relpath(r, base))
    return salida


def ejecutar(nombre, ctx):
    funcion = OPERACIONES.get(nombre)
    if funcion is None:
        raise ErrorOperacion(f"La operación «{nombre}» no existe.", "operacion_desconocida")
    for a in ctx.archivos:
        if not os.path.isfile(a["ruta"]):
            raise ErrorOperacion("el archivo ya no existe o fue movido", "no_existe")
    return funcion(ctx)


def traducir_excepcion(e):
    """(código, mensaje corto en español) para cualquier excepción. El mensaje no incluye contenido del documento."""
    import errno
    if isinstance(e, ErrorOperacion):
        return e.codigo, e.mensaje
    m = motor()
    if isinstance(e, m.ArchivoInvalido):
        texto = str(e)
        return ("con_clave" if "contraseña" in texto or "clave" in texto else "invalido"), texto
    if isinstance(e, MemoryError):
        return "memoria", "se quedó sin memoria al procesar este documento"
    if isinstance(e, ValueError):
        return "opciones", str(e)[:300]
    if isinstance(e, OSError):
        win, num = getattr(e, "winerror", None), getattr(e, "errno", None)
        if win in (32, 33) or num == errno.EBUSY:
            return "bloqueado", "el archivo está abierto en otro programa; ciérralo e inténtalo de nuevo"
        if win == 112 or num == errno.ENOSPC:
            return "disco_lleno", "no hay espacio suficiente en el disco"
        texto = m.explicar_error(e)
        if texto:
            return "sistema_archivos", texto
    return "inesperado", f"error inesperado ({type(e).__name__}): {str(e)[:200]}"


def verificar_pdf(ruta):
    """None si el PDF generado abre y tiene páginas (uno protegido con clave se da por bueno); si no, el problema."""
    pymupdf = motor().pymupdf
    try:
        d = pymupdf.open(ruta)
    except Exception:
        return f"«{os.path.basename(ruta)}» no se puede abrir como PDF"
    try:
        if d.needs_pass:
            return None
        if d.page_count < 1:
            return f"«{os.path.basename(ruta)}» no tiene páginas"
        return None
    finally:
        d.close()


# ---------------------------------------------------------------------------- adaptadores de las herramientas actuales
def _herramienta(nombre):
    def operacion(ctx):
        m = motor()
        opciones = dict(ctx.opciones)
        opciones.update(herramienta=nombre, rutas=[ctx.archivos[0]["ruta"]], destino=ctx.prep, reemplazar=False)
        try:
            m.ejecutar_herramienta(opciones, ctx.trabajo)
        except m.ArchivoInvalido:
            if ctx.trabajo.errores:                       # el motivo real, no el genérico «no se pudo procesar ninguno»
                raise m.ArchivoInvalido(ctx.trabajo.errores[-1][1]) from None
            raise
        return {"salidas": relativas(ctx.prep, ctx.trabajo.salidas), "avisos": []}
    return operacion


def _dividir(ctx):
    m = motor()
    m.dividir_pdf(ctx.archivos[0]["ruta"], ctx.opciones.get("modo", "cada_n"), ctx.opciones.get("valor", "1"),
                  ctx.prep, ctx.trabajo, reemplazar=False)
    if not ctx.trabajo.salidas:
        raise ErrorOperacion("no se generó ninguna parte", "sin_resultado")
    return {"salidas": relativas(ctx.prep, ctx.trabajo.salidas), "avisos": []}


def _unir(ctx):
    m = motor()
    prefijo = m.nombre_seguro(ctx.opciones.get("prefijo", "Unido"), 60) or "Unido"
    destino = os.path.join(ctx.prep, f"{prefijo}_{ctx.indice:04d}.pdf")
    m.unir_pdfs([a["ruta"] for a in ctx.archivos], destino, ctx.trabajo,
                marcadores=ctx.opciones.get("marcadores", True))
    if ctx.trabajo.errores and not ctx.opciones.get("tolerar_errores", False):
        ruta, motivo = ctx.trabajo.errores[0]
        mas = f" (y {len(ctx.trabajo.errores) - 1} más)" if len(ctx.trabajo.errores) > 1 else ""
        raise ErrorOperacion(f"no se pudo incluir «{os.path.basename(ruta)}»: {motivo}{mas}. "
                             "El grupo no se une a medias.", "invalido")
    return {"salidas": [os.path.basename(destino)], "avisos": []}


def _convertir(ctx):
    m = motor()
    ruta = ctx.archivos[0]["ruta"]
    nombre, ext = os.path.splitext(os.path.basename(ruta))
    if ext.lower() in m.EXT_PDF:
        raise ErrorOperacion("ya es un PDF", "ya_es_pdf", estado="omitido")
    doc, _ = m.abrir_como_pdf(ruta)
    try:
        destino = os.path.join(ctx.prep, (m.nombre_seguro(nombre, 80) or "documento") + ".pdf")
        doc.save(destino, garbage=2, deflate=True)
    finally:
        doc.close()
    return {"salidas": [os.path.basename(destino)], "avisos": []}


# ---------------------------------------------------------------------------- renombrar y organizar (copias)
MARCAS = ("nombre", "ext", "n", "fecha", "anio", "mes", "dia", "carpeta")
_RESERVADOS = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


def validar_plantilla(plantilla):
    """Lanza ValueError si la plantilla usa una marca que no existe."""
    for marca in re.findall(r"\{([^{}]*)\}", plantilla or ""):
        if marca not in MARCAS:
            raise ValueError(f"La marca {{{marca}}} no existe. Marcas disponibles: "
                             + ", ".join("{" + x + "}" for x in MARCAS) + ".")
    resto = re.sub(r"\{[^{}]*\}", "", plantilla or "")
    if "{" in resto or "}" in resto:
        raise ValueError("La plantilla tiene una llave { o } sin cerrar.")


def limpiar_componente(texto, maximo=120):
    """Nombre de archivo o carpeta válido en Windows: sin caracteres prohibidos, sin puntos o espacios al final."""
    texto = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", texto)
    texto = texto.rstrip(" .")
    if texto in ("", ".", ".."):
        texto = "_"
    if texto.split(".")[0].upper() in _RESERVADOS:
        texto = "_" + texto
    return texto[:maximo].rstrip(" .") or "_"


def _valores(ctx, archivo):
    ruta = archivo["ruta"]
    nombre, ext = os.path.splitext(os.path.basename(ruta))
    f = time.localtime(archivo["mtime_ns"] / 1e9)
    relleno = int(ctx.opciones.get("relleno", 4))
    return {"nombre": nombre, "ext": ext.lstrip(".").lower(), "n": f"{ctx.indice:0{relleno}d}",
            "fecha": time.strftime("%Y-%m-%d", f), "anio": time.strftime("%Y", f), "mes": time.strftime("%m", f),
            "dia": time.strftime("%d", f), "carpeta": os.path.basename(os.path.dirname(ruta))}


def _aplicar(plantilla, valores):
    return re.sub(r"\{([^{}]*)\}", lambda mo: valores[mo.group(1)], plantilla)


def _copiar(origen, destino, ctx):
    """Copia por bloques de 1 MB (nunca todo el archivo en memoria) y se puede cancelar a mitad."""
    total = os.path.getsize(origen)
    hecho = 0
    with open(origen, "rb") as src, open(destino, "wb") as dst:
        while True:
            ctx.trabajo.revisar()
            bloque = src.read(1 << 20)
            if not bloque:
                break
            dst.write(bloque)
            hecho += len(bloque)
            ctx.progreso(hecho / total if total else 1.0, None)
    if os.path.getsize(destino) != total:
        raise ErrorOperacion("la copia no quedó completa", "resultado_invalido")
    st = os.stat(origen)
    os.utime(destino, ns=(st.st_atime_ns, st.st_mtime_ns))


def _organizar(ctx):
    plantilla_carpeta = ctx.opciones.get("plantilla_carpeta", "") or ""
    plantilla_nombre = ctx.opciones.get("plantilla_nombre", "{nombre}") or "{nombre}"
    try:
        validar_plantilla(plantilla_carpeta)
        validar_plantilla(plantilla_nombre)
    except ValueError as e:
        raise ErrorOperacion(str(e), "plantilla")
    archivo = ctx.archivos[0]
    valores = _valores(ctx, archivo)
    ext = os.path.splitext(archivo["ruta"])[1]
    carpetas = [limpiar_componente(c) for c in re.split(r"[\\/]", _aplicar(plantilla_carpeta, valores)) if c.strip()]
    nombre = limpiar_componente(_aplicar(plantilla_nombre, valores), 120 - len(ext)) + ext
    rel = os.path.join(*carpetas, nombre) if carpetas else nombre
    destino = os.path.join(ctx.prep, rel)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    _copiar(archivo["ruta"], destino, ctx)
    return {"salidas": [rel], "avisos": []}


for _h in ("comprimir", "proteger", "desbloquear", "ocr", "reparar"):
    registrar(_h, _herramienta(_h))
registrar("dividir", _dividir)
registrar("unir", _unir)
registrar("convertir", _convertir)
registrar("organizar", _organizar, verificar_pdf=False)
registrar("renombrar", _organizar, verificar_pdf=False)       # «renombrar» = organizar sin plantilla de carpeta
