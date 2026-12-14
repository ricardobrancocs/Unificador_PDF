"""
Catálogo del motor masivo: las operaciones que ofrece la pestaña Lotes y las comprobaciones que protegen al usuario
ANTES de empezar (carpeta de resultados fuera del origen, opciones válidas, tipos de archivo).

Es un módulo LIGERO a propósito: no importa SQLite ni el motor. La pestaña lo carga al construirse; la base de trabajos
solo se abre cuando el usuario de verdad usa los lotes (así las herramientas individuales no dependen de ella).
"""
import os
import tempfile

import lotes_operaciones as O

NOMBRE_CARPETA = "UnificadorPDF"

OPERACIONES_UI = [
    {"clave": "comprimir", "titulo": "Comprimir PDF", "tipos": ["pdf"],
     "descripcion": "Reduce el peso de cada PDF. Crea copias nuevas; los originales no se tocan."},
    {"clave": "proteger", "titulo": "Proteger con contraseña", "tipos": ["pdf"],
     "descripcion": "Pone la misma contraseña a cada PDF (cifrado AES-256). La contraseña no se guarda en el disco."},
    {"clave": "desbloquear", "titulo": "Quitar la contraseña", "tipos": ["pdf"],
     "descripcion": "Crea copias sin contraseña de los PDF protegidos, si conoces la clave."},
    {"clave": "ocr", "titulo": "Reconocer texto (OCR)", "tipos": ["pdf"],
     "descripcion": "Hace buscables y copiables los PDF escaneados. Es lo que más tarda y más memoria usa."},
    {"clave": "dividir", "titulo": "Dividir PDF", "tipos": ["pdf"],
     "descripcion": "Parte cada PDF en varios (cada N páginas, por tamaño, por marcadores…)."},
    {"clave": "reparar", "titulo": "Reparar PDF", "tipos": ["pdf"],
     "descripcion": "Intenta recuperar PDF dañados en copias nuevas."},
    {"clave": "convertir", "titulo": "Convertir a PDF", "tipos": ["word", "excel", "powerpoint", "imagenes"],
     "descripcion": "Convierte Word, Excel, PowerPoint e imágenes a PDF (uno por archivo). Los PDF se omiten."},
    {"clave": "unir", "titulo": "Unir en bloques", "tipos": ["pdf", "word", "excel", "powerpoint", "imagenes"],
     "descripcion": "Junta los documentos, en orden, en PDF de hasta N archivos cada uno. Si uno falla, "
                    "ese bloque no se crea a medias."},
    {"clave": "organizar", "titulo": "Organizar / renombrar copias", "tipos": ["todos"],
     "descripcion": "Copia los archivos a carpetas y nombres nuevos según una plantilla. Los originales no se mueven."},
]
CLAVES_OPERACIONES = [o["clave"] for o in OPERACIONES_UI]
MODOS_DIVIDIR = ("cada_pagina", "cada_n", "despues_de", "rangos", "extraer", "marcadores", "tamano")
IDIOMAS_OCR = ("spa+eng", "spa", "eng")
PRECISIONES_OCR = ("alta", "rapida")
MAX_UNIR = 5000
DEFECTO_UNIR_MAX_ARCHIVOS = 500


MOTIVOS_DESCARTE = {"extension": "por su tipo", "tamano_min": "por ser más pequeños que el mínimo",
                    "tamano_max": "por ser más grandes que el máximo", "fecha": "por su fecha",
                    "nombre": "por su nombre", "oculto": "por estar ocultos", "temporal": "por ser temporales",
                    "nube": "por estar solo en la nube"}


def texto_descartes(descartados):
    """«12 por su tipo, 3 por su fecha»: qué se dejó fuera y por qué (vacío si no se descartó nada)."""
    return ", ".join(f"{n} {MOTIVOS_DESCARTE.get(k, k)}" for k, n in sorted(descartados.items()) if n)


class ErrorServicio(Exception):
    """Algo que el usuario puede corregir; el mensaje está listo para mostrarse."""


class ImportacionCancelada(ErrorServicio):
    pass


# ---------------------------------------------------------------------------- ayudas
def carpeta_datos_defecto(env=None, nt=None):
    """Carpeta LOCAL del equipo (no la de itinerancia): cada instalación tiene su propia base de trabajos."""
    env = os.environ if env is None else env
    nt = (os.name == "nt") if nt is None else nt
    if nt:
        base = env.get("LOCALAPPDATA") or env.get("APPDATA") or os.path.expanduser("~")
    else:
        base = env.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, NOMBRE_CARPETA, "lotes")


def extensiones_para(tipos):
    """Extensiones de los tipos elegidos ('pdf', 'word', 'excel', 'powerpoint', 'imagenes'). None = sin filtro."""
    if "todos" in tipos:
        return None
    import motor_pdf as m
    por_tipo = {"pdf": m.EXT_PDF, "word": m.EXT_WORD, "excel": m.EXT_EXCEL, "powerpoint": m.EXT_PPT,
                "imagenes": m.EXT_IMAGEN}
    extensiones = set()
    for t in tipos:
        if t not in por_tipo:
            raise ErrorServicio(f"Tipo de archivo desconocido: {t}.")
        extensiones |= por_tipo[t]
    return sorted(extensiones)


def _dentro_de(ruta, carpeta):
    a = os.path.normcase(os.path.abspath(ruta))
    b = os.path.normcase(os.path.abspath(carpeta)).rstrip(os.sep)
    return a == b or a.startswith(b + os.sep)


def validar_destino(carpeta_salida, origenes, subcarpetas=True):
    """Lanza ErrorServicio si la carpeta de resultados no sirve. Si es válida y no existe, la crea."""
    if not carpeta_salida or not str(carpeta_salida).strip():
        raise ErrorServicio("Elige la carpeta donde se guardarán los resultados.")
    salida = os.path.abspath(carpeta_salida)
    for o in origenes:
        if os.path.isdir(o) and (_dentro_de(salida, o) if subcarpetas else os.path.normcase(salida) ==
                                 os.path.normcase(os.path.abspath(o))):
            raise ErrorServicio("La carpeta de resultados debe estar FUERA de las carpetas de origen; si no, el "
                                "programa volvería a procesar sus propios resultados. Elige otra carpeta.")
    if os.path.exists(salida) and not os.path.isdir(salida):
        raise ErrorServicio("La ruta de resultados existe pero no es una carpeta.")
    try:
        os.makedirs(salida, exist_ok=True)
        with tempfile.TemporaryFile(dir=salida):
            pass
    except OSError as e:
        raise ErrorServicio(f"No se puede escribir en la carpeta de resultados: {e.strerror or e}.") from None
    return salida


def validar_opciones(operacion, opciones, secretos=None, extra=()):
    """Comprueba las opciones de una operación. Lanza ErrorServicio con un mensaje claro.
    `extra`: nombres de operaciones adicionales que se aceptan sin más comprobaciones (solo para pruebas)."""
    secretos = secretos or {}
    if operacion in extra:
        return
    if operacion not in CLAVES_OPERACIONES:
        raise ErrorServicio(f"La operación «{operacion}» no existe.")
    politica = opciones.get("politica", "numerar")
    if politica not in ("numerar", "omitir"):
        raise ErrorServicio("Elige qué hacer si ya existe un archivo con ese nombre: numerarlo u omitirlo.")
    if operacion == "comprimir":
        import motor_pdf as m
        if opciones.get("nivel", "baja") not in m.NIVELES_COMPRESION:
            raise ErrorServicio(f"El nivel de compresión «{opciones.get('nivel')}» no existe.")
    elif operacion == "proteger":
        if not secretos.get("clave"):
            raise ErrorServicio("Escribe la contraseña con la que se protegerán los PDF.")
    elif operacion == "ocr":
        if opciones.get("idioma", "spa+eng") not in IDIOMAS_OCR:
            raise ErrorServicio("El idioma del reconocimiento de texto no es válido.")
        if opciones.get("precision", "alta") not in PRECISIONES_OCR:
            raise ErrorServicio("La precisión del reconocimiento de texto no es válida.")
    elif operacion == "dividir":
        _validar_dividir(opciones.get("modo", "cada_n"), opciones.get("valor", "1"))
    elif operacion == "unir":
        if not str(opciones.get("prefijo", "")).strip():
            raise ErrorServicio("Escribe el nombre base de los PDF resultantes (por ejemplo «Unido»).")
        try:
            n = int(opciones.get("max_archivos", DEFECTO_UNIR_MAX_ARCHIVOS))
        except (TypeError, ValueError):
            n = 0
        if not 2 <= n <= MAX_UNIR:
            raise ErrorServicio(f"Cada bloque debe tener entre 2 y {MAX_UNIR} archivos.")
    elif operacion in ("organizar", "renombrar"):
        try:
            O.validar_plantilla(opciones.get("plantilla_carpeta", "") or "")
            O.validar_plantilla(opciones.get("plantilla_nombre", "{nombre}") or "{nombre}")
        except ValueError as e:
            raise ErrorServicio(str(e)) from None


def _validar_dividir(modo, valor):
    if modo not in MODOS_DIVIDIR:
        raise ErrorServicio(f"El modo de dividir «{modo}» no existe.")
    import motor_pdf as m
    try:
        if modo == "tamano":
            if float(str(valor).replace(",", ".")) <= 0:
                raise ValueError("El tamaño máximo debe ser mayor que 0.")
        else:
            m.planificar_division(100, modo, valor, [[1, "Capítulo", 1]])
    except ValueError as e:
        texto = str(e)
        raise ErrorServicio(texto if modo != "tamano" or "MB" in texto or "mayor" in texto
                            else "Escribe el tamaño máximo en MB, por ejemplo: 10") from None
