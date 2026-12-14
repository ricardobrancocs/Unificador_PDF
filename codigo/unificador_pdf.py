# -*- coding: utf-8 -*-
"""
Unificador PDF  —  unir, organizar, dividir, editar y convertir PDF
=================================================================
Pestañas:
  1. Unir y convertir   : junta muchos documentos en un PDF, o los pasa a Word / Excel.
  2. Organizar páginas  : miniaturas de todas las páginas; arrastrar para mover, rotar, eliminar,
                          duplicar, deshacer y ver en grande antes de guardar.
  3. Dividir / Extraer  : por páginas, cada N, por rangos, por capítulos o por tamaño, con vista previa.
  4. Editar y marcar    : escribir, marcar ✓/✗, resaltar, dibujar, tapar, cambiar textos y firmar.
  5. Herramientas       : comprimir, reparar, OCR, contraseñas, censurar, firmar, comparar, numerar,
                          marca de agua, rotar, alternar, PDF a imágenes / Markdown, resumir, traducir.

Se abre con «Iniciar_Unificador_PDF.bat», que instala lo necesario la primera vez.
"""

import os
import sys

APP_NOMBRE = "Unificador PDF"
APP_VERSION = "4.2.1"
CARPETA_APP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, CARPETA_APP)
import plataforma as _plataforma                # diferencias Windows / Linux (carpetas de datos, papelera, rueda del ratón)
from recuperacion_pdf import fecha_legible        # recientes y recuperación (4.2.0); sin Tk ni red
_fuente = _plataforma.fuente                    # tipografías (en Linux se sustituyen las de Windows)
DATA_DIR = _plataforma.carpeta_config()         # Windows: %APPDATA%\UnificadorPDF · Linux: ~/.config/UnificadorPDF
os.makedirs(DATA_DIR, exist_ok=True)
ARCHIVO_CONFIG = os.path.join(DATA_DIR, "config.json")
ARCHIVO_REGISTRO = os.path.join(DATA_DIR, "registro.log")
ARCHIVO_RECUPERACION = os.path.join(DATA_DIR, "recuperacion_editor.json")

import compilacion_pdf as _compilacion        # identificador de compilación y comprobación de la instalación (3.3.1)
import motor_pdf as _motor_inicio
_motor_inicio.rotar_registro(ARCHIVO_REGISTRO)       # el registro de errores no crece sin límite

# Con pythonw.exe no hay consola: los mensajes técnicos van a un archivo.
if sys.stderr is None or sys.stdout is None:
    try:
        _log_file = open(ARCHIVO_REGISTRO, "a", encoding="utf-8", buffering=1)
    except OSError:
        _log_file = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = _log_file
    if sys.stdout is None:
        sys.stdout = _log_file

sys.path.insert(0, CARPETA_APP)

# Versión .exe: el Python incluido trae Tcl/Tk en «Library\lib». Se indica su ubicación real
# (el paquete puede estar en cualquier carpeta del usuario).
if sys.platform.startswith("win"):
    _base_py = os.path.dirname(sys.executable)
    for _var, _sub in (("TCL_LIBRARY", "tcl8.6"), ("TK_LIBRARY", "tk8.6")):
        _ruta = os.path.join(_base_py, "Library", "lib", _sub)
        if os.path.isdir(_ruta):
            os.environ[_var] = _ruta

import datetime
import json
import math
import queue
import secrets
import shutil
import tempfile
import threading
import time
import traceback
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

import herramientas2_pdf as h2
import motor_pdf as m
from motor_pdf import (EXT_EXCEL, EXT_IMAGEN, EXT_PPT, EXT_SOPORTADAS, EXT_WORD, ArchivoInvalido, Cancelado, Trabajo, clave_natural,
                       tamano_legible, tiempo_legible)

def titulo_ventana():
    """«Unificador PDF  v<versión>»; en una instalación del .exe se añade «·  compilación <8 caracteres>» para saber
    exactamente qué compilación se está usando (3.3.1)."""
    base = f"{APP_NOMBRE}  v{APP_VERSION}"
    try:
        if _compilacion.es_instalacion(os.path.dirname(CARPETA_APP)):
            return f"{base}  ·  compilación {_compilacion.cargar_manifiesto(CARPETA_APP)['compilacion'][:8]}"
    except Exception:
        pass
    return base


def comprobar_instalacion():
    """Comprueba (modo rápido) que lo instalado sea EXACTAMENTE la compilación declarada en app\\compilacion.json.
    Devuelve None si todo está bien, si se está usando el código fuente o si la comprobación misma falló; si no, el texto
    del aviso para el usuario. El detalle completo se anota siempre en registro.log. Nunca lanza una excepción."""
    try:
        res = _compilacion.verificar(CARPETA_APP, version_esperada=APP_VERSION)
        if res.estado in ("ok", "fuente"):
            return None
        try:
            with open(ARCHIVO_REGISTRO, "a", encoding="utf-8") as f:
                f.write(f"\n[{datetime.datetime.now()}] Comprobación de la instalación: {res.estado} · versión {res.version} · "
                        f"compilación {res.compilacion}\n" + "".join(f"  - {d}\n" for d in res.diferencias))
        except OSError:
            pass
        if res.estado == "error":
            return None
        principales = "\n".join(f"  · {d}" for d in res.diferencias[:5])
        mas = f"\n  · … y {len(res.diferencias) - 5} más" if len(res.diferencias) > 5 else ""
        return (f"La instalación de {APP_NOMBRE} no coincide con su compilación ({res.version}, {(res.compilacion or '')[:8]}).\n\n"
                f"{principales}{mas}\n\n"
                "Puede haber quedado incompleta, o un antivirus pudo cambiar algún archivo. El programa puede seguir "
                "funcionando, pero conviene repararlo: ciérralo, quítalo desde «Aplicaciones instaladas» de Windows "
                "(se conservan tus ajustes y no se tocan tus documentos) y vuelve a abrir "
                f"UnificadorPDF_{APP_VERSION}.exe.\n\nEl detalle completo está en registro.log.")
    except Exception:
        return None


COLOR_PRIMARIO = "#1F4E79"
COLOR_ACENTO = "#2E7D32"
COLOR_ACENTO_HOVER = "#256628"
COLOR_FONDO = "#F4F6F9"
COLOR_TEXTO_SUAVE = "#5F6B7A"
COLOR_ERROR = "#B00020"

FORMATOS = {
    "pdf": ("PDF unificado", "un solo PDF", ".pdf"),
    "word": ("Word", "texto editable", ".docx"),
    "excel": ("Excel (.xlsx)", "tablas y datos", ".xlsx"),
}
TIPOS_DIALOGO = {".pdf": [("PDF", "*.pdf")], ".docx": [("Documento de Word", "*.docx")],
                 ".odt": [("Documento de LibreOffice Writer", "*.odt")], ".xlsx": [("Libro de Excel", "*.xlsx")]}
FORMATO_POR_NOMBRE = {"PDF": "pdf", "Word": "word", "Excel": "excel"}
MODOS_WORD = {"Fiel al original (recomendado)": "fiel", "Texto continuo (fácil de reescribir)": "fluido"}
EXTENSIONES_WORD = {"Word (.docx)": ".docx", "LibreOffice Writer (.odt)": ".odt"}
DISENOS_EXCEL = {"Parecido al documento": "documento", "Tabla de datos (para filtrar)": "datos"}
PROGRAMAS_OFICINA = [
    ("auto", "Automático (recomendado): LibreOffice si está instalado; si no, Microsoft Office"),
    ("libreoffice", "Usar siempre LibreOffice"),
    ("office", "Usar siempre Microsoft Office (Word, Excel, PowerPoint)"),
    ("basico", "Solo la conversión incluida (no usa otros programas; menos fiel)"),
]
CARPETA_PREVIAS = os.path.join(tempfile.gettempdir(), "UnificadorPDF_previas")
HERRAMIENTAS_PDF = [   # de dos en dos: así se muestran en la pestaña
    ("comprimir", "⇊  Comprimir", "Reduce el peso del PDF para enviarlo por correo o subirlo a una página web, "
                                  "manteniendo la mejor calidad posible."),
    ("reparar", "⚒  Reparar", "Recupera PDF dañados o que no abren bien (descargas cortadas, archivos corruptos) y "
                              "guarda una copia sana con todo lo que se pudo rescatar."),
    ("ocr", "Ⓣ  OCR (escaneos)", "Convierte PDF escaneados o fotos de documentos en PDF con texto que se puede "
                                       "buscar, seleccionar y copiar. Se ven exactamente igual que antes."),
    ("imagenes", "▧  PDF a imágenes", "Guarda cada página como una imagen JPG o PNG, en una carpeta por documento."),
    ("proteger", "⊠  Proteger", "El PDF pedirá una contraseña para abrirse (cifrado AES de 256 bits). Opcional: "
                                "impedir que lo impriman o copien su texto."),
    ("desbloquear", "⊡  Desbloquear", "Guarda una copia sin contraseña ni restricciones (necesitas saber la clave "
                                      "si pide una para abrirse)."),
    ("censurar", "■  Censurar", "Elimina de verdad datos sensibles (nombres, DNI, correos, teléfonos, cuentas…) y los "
                                "cubre con recuadros del color que elijas (negro, blanco…). No se pueden recuperar "
                                "copiando ni seleccionando."),
    ("firmar", "✍  Firmar", "Pon tu firma (dibujada con el mouse o una imagen escaneada) donde quieras del documento."),
    ("comparar", "⇋  Comparar", "Compara dos versiones de un documento y te muestra lado a lado qué se quitó (rojo) y "
                                "qué se agregó (verde)."),
    ("alternar", "⇄  Alternar dos PDF", "Intercala A1, B1, A2, B2… Ideal cuando escaneas por separado las caras "
                                        "delanteras y las traseras de unas hojas."),
    ("numerar", "#  Numerar páginas", "Escribe el número de página en cada hoja: tú eliges el formato, la posición, "
                                      "el margen, la tipografía y el color."),
    ("marca", "≋  Marca de agua", "Pon un texto o una imagen (logo, sello) semitransparente en las páginas: eliges "
                                  "tipografía, posición, giro, transparencia y si va encima o debajo."),
    ("rotar", "↻  Rotar varios", "Gira las páginas de muchos archivos a la vez (todas, solo pares o solo impares). "
                                 "Para páginas sueltas usa la pestaña 2."),
    ("markdown", "Ⓜ  PDF a Markdown", "Convierte el PDF a Markdown (.md) conservando títulos, tablas, listas y enlaces. "
                                     "Ideal para notas, documentación o para dárselo a una IA."),
    ("resumir", "☰  Resumir", "Hace un resumen con las ideas principales del documento y sus temas clave "
                              "(sin internet: elige las frases más importantes, tal como están escritas)."),
    ("traducir", "⇆  Traducir", "Traduce entre español e inglés conservando el diseño de las páginas: cada texto queda "
                                "en su lugar, con su tamaño y color. Funciona sin internet."),
    ("pdfa", "◈  PDF a PDF/A", "Convierte el PDF al formato de archivo de largo plazo (PDF/A) que piden bancos, "
                               "juzgados y archivos digitales: fuentes incluidas y colores estándar. Se comprueba que "
                               "no se pierda nada."),
    ("recortar", "⌗  Recortar", "Quita los márgenes en blanco de las hojas (automático) o recorta los milímetros "
                                "que tú indiques. No se borra nada: solo se oculta lo que queda fuera."),
    ("formularios", "☑  Formularios", "Rellena los campos de un formulario PDF, convierte un formulario «de papel» "
                                      "(con rayas y casillas) en uno rellenable en pantalla, o deja un formulario "
                                      "ya rellenado como página fija."),
    ("html", "‹›  HTML a PDF", "Convierte una página web (su dirección) o archivos .html guardados en tu equipo en un "
                               "PDF con enlaces."),
]
CON_DOS_ARCHIVOS = ("alternar", "comparar")
IDIOMAS_OCR = {"Español + inglés": "spa+eng", "Español": "spa", "Inglés": "eng"}
FORMATOS_RESUMEN = {"PDF": ".pdf", "Word (.docx)": ".docx", "Texto (.txt)": ".txt"}
POSICIONES_NUMERO = {"Abajo, al centro": "abajo-centro", "Abajo, a la derecha": "abajo-derecha",
                     "Abajo, a la izquierda": "abajo-izquierda", "Arriba, al centro": "arriba-centro",
                     "Arriba, a la derecha": "arriba-derecha", "Arriba, a la izquierda": "arriba-izquierda"}
FORMATOS_NUMERO = ["Página {n} de {total}", "{n}", "{n} / {total}", "- {n} -", "Pág. {n}"]
COLORES_MARCA = {"Rojo": (0.75, 0.1, 0.1), "Gris": (0.45, 0.45, 0.45), "Azul": (0.12, 0.3, 0.7),
                 "Negro": (0, 0, 0), "Verde": (0.1, 0.5, 0.2), "Naranja": (0.9, 0.45, 0.05), "Blanco": (1, 1, 1)}
POSICIONES_MARCA = {"Centro": "centro-centro", "Arriba, a la izquierda": "arriba-izquierda",
                    "Arriba, al centro": "arriba-centro", "Arriba, a la derecha": "arriba-derecha",
                    "Al medio, a la izquierda": "centro-izquierda", "Al medio, a la derecha": "centro-derecha",
                    "Abajo, a la izquierda": "abajo-izquierda", "Abajo, al centro": "abajo-centro",
                    "Abajo, a la derecha": "abajo-derecha", "Mosaico (repetida por toda la hoja)": "mosaico"}
PAPELES_HTML = ["A4", "Carta", "Oficio", "A3"]
NIVELES_PDFA = {"Automático (recomendado)": "auto", "PDF/A-1b (el más antiguo y estricto)": "1",
                "PDF/A-2b (el más usado)": "2", "PDF/A-3b (permite archivos adjuntos)": "3"}


def cargar_config():
    try:
        with open(ARCHIVO_CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def guardar_config(cfg):
    try:
        with open(ARCHIVO_CONFIG, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def abrir_con_sistema(ruta):
    try:
        if hasattr(os, "startfile"):
            os.startfile(ruta)
        else:
            import subprocess
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", ruta])
    except Exception as e:
        messagebox.showerror(APP_NOMBRE, f"No se pudo abrir:\n{ruta}\n\n{e}")


def mostrar_en_carpeta(ruta):
    if sys.platform.startswith("win"):
        import subprocess
        subprocess.Popen(["explorer", "/select,", os.path.normpath(ruta)])
    else:
        abrir_con_sistema(os.path.dirname(ruta))


def enviar_a_papelera(rutas):
    """Envía archivos a la Papelera de reciclaje (se pueden recuperar). Devuelve cuántos se enviaron."""
    rutas = [os.path.abspath(r) for r in rutas if r and os.path.exists(r)]
    if not rutas:
        return 0
    if sys.platform.startswith("win"):
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                        ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16),
                        ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                        ("lpszProgressTitle", wintypes.LPCWSTR)]

        lista = ctypes.create_unicode_buffer("\0".join(rutas) + "\0\0")
        op = SHFILEOPSTRUCTW(None, 3, ctypes.cast(lista, wintypes.LPCWSTR), None,
                             0x40 | 0x10 | 0x04 | 0x400, False, None, None)  # papelera, sin preguntas
        ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return sum(1 for r in rutas if not os.path.exists(r))
    return _plataforma.enviar_a_papelera_linux(rutas)       # Linux: Papelera estándar; jamás borra para siempre


def describir_tramos(tramos):
    partes = [f"{a + 1}" if a == b else f"{a + 1}–{b + 1}" for a, b in tramos[:6]]
    texto = ", ".join(partes) + ("…" if len(tramos) > 6 else "")
    total = sum(b - a + 1 for a, b in tramos)
    return f"{'pág.' if total == 1 else 'págs.'} {texto}", total


def numeros_a_texto(numeros):
    """{1,2,3,5,8,9} -> '1-3, 5, 8-9'"""
    numeros = sorted(numeros)
    partes, i = [], 0
    while i < len(numeros):
        j = i
        while j + 1 < len(numeros) and numeros[j + 1] == numeros[j] + 1:
            j += 1
        partes.append(str(numeros[i]) if i == j else f"{numeros[i]}-{numeros[j]}")
        i = j + 1
    return ", ".join(partes)


def numeros_de_texto(texto, total):
    try:
        return {p + 1 for a, b in m.parsear_paginas(texto, total) for p in range(a, b + 1)}
    except ValueError:
        return set()


class Ayuda:
    """Texto emergente al pasar el mouse sobre un control."""

    def __init__(self, widget, texto):
        self.widget, self.texto, self.ventana, self._id = widget, texto, None, None
        widget.bind("<Enter>", self._programar, add="+")
        widget.bind("<Leave>", self._ocultar, add="+")
        widget.bind("<ButtonPress>", self._ocultar, add="+")

    def _programar(self, _e=None):
        self._id = self.widget.after(450, self._mostrar)

    def _mostrar(self):
        if self.ventana or not self.widget.winfo_exists():
            return
        x = self.widget.winfo_rootx() + 10
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.ventana = tk.Toplevel(self.widget)
        self.ventana.wm_overrideredirect(True)
        self.ventana.wm_geometry(f"+{x}+{y}")
        tk.Label(self.ventana, text=self.texto, bg="#FFFBE6", fg="#333", relief="solid", bd=1,
                 font=_fuente("Segoe UI", 9), padx=6, pady=3).pack()

    def _ocultar(self, _e=None):
        if self._id:
            self.widget.after_cancel(self._id)
            self._id = None
        if self.ventana:
            self.ventana.destroy()
            self.ventana = None


class Aplicacion:
    def __init__(self, raiz, dnd_tipo=None):
        from grilla_paginas import ServicioMiniaturas

        self.raiz = raiz
        self.dnd_tipo = dnd_tipo
        self.cfg = cargar_config()
        self.items = {}            # pestaña Unir: iid -> {"ruta", "paginas", "bytes"}
        self.rutas_en_lista = set()
        self.cola = queue.Queue()
        self.cola_conteo = queue.Queue()
        self.cancelar = threading.Event()
        self.hilo_trabajo = None
        self.inicio_trabajo = None
        self.cerrar_al_terminar = False
        self.bloqueables = []      # controles que se desactivan mientras hay un proceso
        self._arrastre = None

        self.var_formato = tk.StringVar(value=self.cfg.get("formato", "pdf"))
        self.var_modo = tk.StringVar(value=self.cfg.get("modo", "unir"))
        self.var_marcadores = tk.BooleanVar(value=self.cfg.get("marcadores", True))
        self.var_optimizar = tk.BooleanVar(value=self.cfg.get("optimizar", True))
        self.var_texto_excel = tk.BooleanVar(value=self.cfg.get("texto_excel", True))
        self.var_ia_tablas = tk.BooleanVar(value=self.cfg.get("ia_tablas", False))
        self.var_estado = tk.StringVar(value="Listo.")
        self.var_tiempo = tk.StringVar(value="")
        self.var_totales = tk.StringVar(value="")
        self._en_fondo = 0

        # Programa para convertir documentos (LibreOffice / Microsoft Office / conversión incluida)
        m.configurar_oficina(self.cfg.get("programa_oficina", "auto"), self.cfg.get("ruta_libreoffice"))
        self.programas = m.detectar_programas()
        modo_word = self.cfg.get("modo_word", "fiel")
        ext_word = self.cfg.get("ext_word", ".docx")
        if ext_word == ".odt" and not self.programas["libreoffice"]:
            ext_word = ".docx"
        self.var_modo_word = tk.StringVar(value=next((k for k, v in MODOS_WORD.items() if v == modo_word),
                                                     list(MODOS_WORD)[0]))
        self.var_ext_word = tk.StringVar(value=next((k for k, v in EXTENSIONES_WORD.items() if v == ext_word),
                                                    "Word (.docx)"))
        diseno = self.cfg.get("diseno_excel", "documento")
        self.var_diseno_excel = tk.StringVar(value=next((k for k, v in DISENOS_EXCEL.items() if v == diseno),
                                                        list(DISENOS_EXCEL)[0]))
        self._limpiar_previas()
        self._sesion = secrets.token_hex(3)

        self._configurar_ventana()
        self.servicio = ServicioMiniaturas(raiz)
        self._construir_encabezado()
        self._construir_barra_inferior()
        self.cuaderno = ttk.Notebook(raiz, padding=(10, 8, 10, 0))
        self.cuaderno.pack(fill="both", expand=True)
        self._pestana_unir()
        self._pestana_organizar()
        self._pestana_dividir()
        self._pestana_editar()
        self._pestana_herramientas()
        self._pestana_lotes()
        self._pestana_recientes()
        self.cuaderno.bind("<<NotebookTabChanged>>", self._cambio_pestana)
        self._textos_pestanas = [self.cuaderno.tab(i, "text") for i in range(self.cuaderno.index("end"))]
        self.cuaderno.bind("<Configure>", self._ajustar_pestanas)
        self._actualizar_programa()

        self._actualizar_opciones()
        self._actualizar_totales()
        self._cambio_pestana()
        threading.Thread(target=self._hilo_contador, daemon=True).start()
        self.raiz.after(100, self._revisar_cola)
        self.raiz.protocol("WM_DELETE_WINDOW", self._al_cerrar)
        # Un error inesperado nunca cierra el programa: se informa y se sigue trabajando
        self._ultimo_error = 0
        self.raiz.report_callback_exception = self._error_inesperado
        threading.excepthook = lambda a: self._registrar_error("".join(
            traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)))
        self.raiz.after(900, self._ofrecer_recuperacion)
        self.raiz.after(1500, self._comprobar_instalacion)
        threading.Thread(target=self._mantenimiento_de_recuperacion, daemon=True).start()

    # ================================================================== VENTANA
    def _configurar_ventana(self):
        r = self.raiz
        r.title(titulo_ventana())
        r.configure(bg=COLOR_FONDO)
        pantalla_w, pantalla_h = r.winfo_screenwidth(), r.winfo_screenheight()
        self.pantalla_baja = pantalla_h < 900
        # 4.2.1: con «escala 125 %/150 %» de Windows los tamaños en píxeles también se multiplican (a 100 % queda igual que antes)
        self.escala = _plataforma.escala_de_pantalla(r)
        g = _plataforma.geometria_inicial(pantalla_w, pantalla_h, self.escala)
        r.minsize(g["min_ancho"], g["min_alto"])
        r.geometry(f"{g['ancho']}x{g['alto']}+{g['x']}+{g['y']}")

        estilo = ttk.Style()
        if "vista" in estilo.theme_names():
            estilo.theme_use("vista")
        elif "clam" in estilo.theme_names():
            estilo.theme_use("clam")
        fuente = _fuente("Segoe UI", 10)
        estilo.configure(".", font=fuente)
        estilo.configure("TFrame", background=COLOR_FONDO)
        estilo.configure("TNotebook", background=COLOR_FONDO)
        self.nivel_pestanas = 0
        self._aplicar_nivel_pestanas(0)                      # 4.2.1: se compacta sola si las 7 no caben (ver _ajustar_pestanas)
        estilo.configure("Tarjeta.TFrame", background="white")
        estilo.configure("TLabel", background=COLOR_FONDO)
        estilo.configure("Tarjeta.TLabel", background="white")
        estilo.configure("Suave.TLabel", background="white", foreground=COLOR_TEXTO_SUAVE, font=_fuente("Segoe UI", 9))
        estilo.configure("SuaveFondo.TLabel", foreground=COLOR_TEXTO_SUAVE, font=_fuente("Segoe UI", 9))
        estilo.configure("Error.TLabel", background="white", foreground=COLOR_ERROR, font=_fuente("Segoe UI", 9))
        estilo.configure("Aviso.TLabel", background="white", foreground="#9A6700", font=_fuente("Segoe UI Semibold", 9))
        estilo.configure("Titulo.TLabel", background="white", font=_fuente("Segoe UI Semibold", 11))
        estilo.configure("TRadiobutton", background="white")
        estilo.configure("TCheckbutton", background="white")
        estilo.configure("Fondo.TCheckbutton", background=COLOR_FONDO)
        estilo.configure("Treeview", rowheight=self.px(26), font=fuente)
        estilo.configure("Treeview.Heading", font=_fuente("Segoe UI Semibold", 10))
        estilo.configure("Horizontal.TProgressbar", thickness=16)
        estilo.configure("TButton", padding=(7, 3), width=-3)
        estilo.configure("TMenubutton", padding=(7, 3), width=-3)

    def px(self, n):
        """Píxeles «de siempre» (a 100 %) convertidos a la escala de la pantalla (Windows al 125 % o 150 %)."""
        return int(round(n * self.escala))

    def _aplicar_nivel_pestanas(self, nivel):
        n = _plataforma.NIVELES_PESTANAS[nivel]
        ttk.Style().configure("TNotebook.Tab", padding=(self.px(n["padx"]), self.px(n["pady"])),
                              font=_fuente("Segoe UI Semibold", n["puntos"]))
        self.nivel_pestanas = nivel

    def _ancho_pestanas(self, nivel):
        """Ancho que necesitan las pestañas en ese nivel de compactación (medido con la letra real)."""
        n = _plataforma.NIVELES_PESTANAS[nivel]
        letra = tkfont.Font(root=self.raiz, font=_fuente("Segoe UI Semibold", n["puntos"]))
        total = 0
        for texto in self._textos_pestanas:
            total += letra.measure(_plataforma.texto_de_pestana(texto, n["corto"])) + 2 * self.px(n["padx"]) + self.px(6)
        return total + self.px(24)                          # margen: borde de la pestaña elegida y del cuaderno

    def _ajustar_pestanas(self, _evento=None):
        """Si las 7 pestañas no caben (ventana pequeña o escala alta) usa relleno menor, letra de 9 y los nombres sin número."""
        if getattr(self, "_ajustando_pestanas", False) or not getattr(self, "_textos_pestanas", None):
            return
        disponible = self.cuaderno.winfo_width() - 2 * self.px(10)
        if disponible <= 1:                                  # aún sin dibujar
            return
        nivel = _plataforma.elegir_nivel_pestanas(disponible, self._ancho_pestanas)
        if nivel == self.nivel_pestanas:
            return
        self._ajustando_pestanas = True
        try:
            self._aplicar_nivel_pestanas(nivel)
            corto = _plataforma.NIVELES_PESTANAS[nivel]["corto"]
            for i, texto in enumerate(self._textos_pestanas):
                self.cuaderno.tab(i, text=_plataforma.texto_de_pestana(texto, corto))
        finally:
            self._ajustando_pestanas = False

    SUBTITULOS = ("Unir · Organizar · Dividir · Editar · Convertir   —   PDF, Word, Excel, PowerPoint e imágenes",
                  "Unir · Organizar · Dividir · Editar · Convertir", "")

    def _construir_encabezado(self):
        cab = tk.Frame(self.raiz, bg=COLOR_PRIMARIO)
        cab.pack(fill="x")
        self._cabecera = cab
        self._logo = None
        try:
            self._logo = tk.PhotoImage(file=os.path.join(CARPETA_APP, "icono_32.png"))
        except tk.TclError:
            pass
        self._piezas_cabecera = []
        if self._logo:
            lbl_logo = tk.Label(cab, image=self._logo, bg=COLOR_PRIMARIO)
            lbl_logo.pack(side="left", padx=(16, 0), pady=6)
            self._piezas_cabecera.append(lbl_logo)
        lbl_titulo = tk.Label(cab, text=APP_NOMBRE, bg=COLOR_PRIMARIO, fg="white", font=_fuente("Segoe UI Semibold", 15))
        lbl_titulo.pack(side="left", padx=(10, 12), pady=8)
        self._piezas_cabecera.append(lbl_titulo)
        # El botón se coloca ANTES que el subtítulo: si falta sitio (ventana pequeña o Windows al 150 %), lo que se acorta es
        # el subtítulo y nunca el botón.
        self.btn_programa = tk.Button(cab, text="⚙ Conversión", command=self.dialogo_programas, bg=COLOR_PRIMARIO,
                                      fg="white", activebackground="#2B5F8F", activeforeground="white", relief="flat",
                                      bd=0, font=_fuente("Segoe UI", 9), cursor="hand2", padx=10, pady=4)
        self.btn_programa.pack(side="right", padx=(0, 12))
        self._piezas_cabecera.append(self.btn_programa)
        Ayuda(self.btn_programa, "Programa que se usa para abrir Word/Excel/PowerPoint y para guardar en Word")
        self._letra_subtitulo = _fuente("Segoe UI", 10)
        self.lbl_subtitulo = tk.Label(cab, text=self.SUBTITULOS[0], bg=COLOR_PRIMARIO, fg="#D6E4F0", font=self._letra_subtitulo)
        self.lbl_subtitulo.pack(side="left", pady=8)
        cab.bind("<Configure>", self._ajustar_encabezado)

    def _ajustar_encabezado(self, _evento=None):
        """El subtítulo se acorta (o se quita) cuando no cabe junto al título y al botón."""
        letra = tkfont.Font(root=self.raiz, font=self._letra_subtitulo)
        ocupado = sum(w.winfo_reqwidth() for w in self._piezas_cabecera) + self.px(16 + 10 + 12 + 12 + 12)
        disponible = self._cabecera.winfo_width() - ocupado
        for texto in self.SUBTITULOS:
            if not texto or letra.measure(texto) <= disponible:
                if self.lbl_subtitulo.cget("text") != texto:
                    self.lbl_subtitulo.configure(text=texto)
                return

    # ================================================================== SERVICIOS PARA LAS PESTAÑAS
    def ayuda(self, widget, texto):
        Ayuda(widget, texto)

    def registrar_drop(self, widgets, funcion):
        self._registrar_drop(widgets, funcion)

    def pedir_archivos(self, titulo, multiple=True):
        return self._pedir_archivos(titulo, multiple)

    def ruta_seleccionada_lista(self):
        sel = self.arbol.selection() or self.arbol.get_children()[:1]
        return self.items[sel[0]]["ruta"] if sel else None

    def mensaje(self, texto):
        messagebox.showinfo(APP_NOMBRE, texto, parent=self.raiz)

    def confirmar(self, texto):
        return messagebox.askyesno(APP_NOMBRE, texto, parent=self.raiz)

    def log(self, texto, nivel="info"):
        self._log(texto, nivel)

    def en_segundo_plano(self, funcion, al_terminar, texto=None):
        """Ejecuta funcion() en otro hilo (la ventana no se congela) y luego al_terminar(resultado, error)."""
        self._en_fondo += 1
        self.raiz.config(cursor="watch")
        if texto and not self.hilo_trabajo:
            self.var_estado.set(texto)

        def hilo():
            try:
                resultado, error = funcion(), None
            except Exception as e:   # se informa en la ventana
                resultado, error = None, e
                if not isinstance(e, (ArchivoInvalido, PermissionError, ValueError)):
                    traceback.print_exc()
            self.cola.put(("llamar", al_terminar, resultado, error))

        threading.Thread(target=hilo, daemon=True).start()

    @staticmethod
    def _limpiar_previas():
        """Borra las vistas previas temporales y las copias convertidas de sesiones anteriores (privacidad)."""
        _motor_inicio.limpiar_conversiones()
        try:
            for nombre in os.listdir(CARPETA_PREVIAS):
                ruta = os.path.join(CARPETA_PREVIAS, nombre)
                if time.time() - os.path.getmtime(ruta) > 3600:
                    if os.path.isdir(ruta):
                        shutil.rmtree(ruta, ignore_errors=True)
                    else:
                        os.remove(ruta)
        except OSError:
            pass

    @staticmethod
    def _ruta_previa(prefijo):
        os.makedirs(CARPETA_PREVIAS, exist_ok=True)
        return os.path.join(CARPETA_PREVIAS, f"{prefijo}_{secrets.token_hex(4)}.pdf")

    # ---------------------------------------------------------------- programa para convertir
    def _texto_programa(self):
        """(texto corto, detalle, es_aviso) sobre qué programa se usará."""
        p, pref = self.programas, m.PROGRAMA_OFICINA
        lo = f"LibreOffice {p['version'] or ''}".strip()
        hay_ms = p["word"] or p["excel"] or p["powerpoint"]
        if pref == "basico":
            return "Conversión incluida", "Se usa solo la conversión incluida (básica).", True
        if pref == "office":
            if hay_ms:
                return "Microsoft Office", "Se usa Microsoft Office.", False
            if p["libreoffice"]:
                return lo, "No se encontró Microsoft Office: se usa LibreOffice.", True
        if p["libreoffice"]:
            return lo, f"Se usa {lo}.", False
        if pref == "libreoffice":
            return "LibreOffice no encontrado", "No se encontró LibreOffice.", True
        if hay_ms:
            return "Microsoft Office", "Se usa Microsoft Office.", False
        return "Conversión básica", ("No se encontró LibreOffice ni Microsoft Office: se usa la conversión "
                                     "básica incluida."), True

    def _actualizar_programa(self):
        corto, _, aviso = self._texto_programa()
        self.btn_programa.configure(text=f"⚙ Conversión: {corto}" + ("  ⚠" if aviso else ""))
        valores = list(EXTENSIONES_WORD) if self.programas["libreoffice"] and m.PROGRAMA_OFICINA in (
            "auto", "libreoffice") else ["Word (.docx)"]
        self.combo_ext_word.configure(values=valores)
        if self.var_ext_word.get() not in valores:
            self.var_ext_word.set("Word (.docx)")
        self._actualizar_opciones()

    def dialogo_programas(self):
        if self.hilo_trabajo:
            return
        d = tk.Toplevel(self.raiz)
        d.title("Programa para convertir documentos")
        d.configure(bg="white")
        d.resizable(False, False)
        d.transient(self.raiz)
        marco = ttk.Frame(d, style="Tarjeta.TFrame", padding=20)
        marco.pack(fill="both", expand=True)
        ttk.Label(marco, text="¿Con qué programa convertir?", style="Titulo.TLabel",
                  font=_fuente("Segoe UI Semibold", 13)).pack(anchor="w")
        ttk.Label(marco, text="Se usa para abrir documentos de Word, Excel y PowerPoint, y para guardar en Word con "
                              "el diseño fiel al original. Con el mismo programa con el que abres tus documentos, "
                              "el resultado se ve igual.", style="Suave.TLabel", wraplength=520,
                  justify="left").pack(anchor="w", pady=(4, 10))
        var_det = tk.StringVar()
        ttk.Label(marco, textvariable=var_det, style="Tarjeta.TLabel", justify="left").pack(anchor="w", pady=(0, 10))
        ruta_manual = [self.cfg.get("ruta_libreoffice")]

        def detectar():
            m.configurar_oficina(m.PROGRAMA_OFICINA, ruta_manual[0])
            self.programas = m.detectar_programas()
            p = self.programas
            if p["libreoffice"]:
                lo = f"✔ LibreOffice {p['version'] or ''} — {p['libreoffice']}"
            else:
                lo = "✗ LibreOffice: no encontrado"
            apps = [n for n, k in (("Word", "word"), ("Excel", "excel"), ("PowerPoint", "powerpoint")) if p[k]]
            ms = f"✔ Microsoft Office: {', '.join(apps)}" if apps else "✗ Microsoft Office: no encontrado"
            var_det.set(f"Encontrado en este equipo:\n   {lo}\n   {ms}")

        detectar()
        var_prog = tk.StringVar(value=m.PROGRAMA_OFICINA)
        for clave, texto in PROGRAMAS_OFICINA:
            ttk.Radiobutton(marco, text=texto, value=clave, variable=var_prog).pack(anchor="w", pady=2)
        fila = ttk.Frame(marco, style="Tarjeta.TFrame")
        fila.pack(anchor="w", pady=(12, 0))

        def buscar():
            r = filedialog.askopenfilename(parent=d, title="Busca soffice.exe (carpeta «program» de LibreOffice)",
                                           filetypes=[("LibreOffice", "soffice.exe soffice"), ("Todos", "*.*")],
                                           initialdir=os.environ.get("ProgramFiles", os.path.expanduser("~")))
            if r:
                ruta_manual[0] = os.path.abspath(r)
                detectar()

        def descargar():
            import webbrowser
            webbrowser.open("https://es.libreoffice.org/descarga/descargar-libreoffice/")

        ttk.Button(fila, text="Buscar LibreOffice…", command=buscar).pack(side="left")
        ttk.Button(fila, text="Volver a detectar", command=detectar).pack(side="left", padx=6)
        ttk.Button(fila, text="Descargar LibreOffice (gratis)", command=descargar).pack(side="left")

        def guardar():
            programa = var_prog.get()
            cambio = (programa != m.PROGRAMA_OFICINA) or (ruta_manual[0] != self.cfg.get("ruta_libreoffice"))
            m.configurar_oficina(programa, ruta_manual[0])
            self.cfg.update(programa_oficina=programa, ruta_libreoffice=ruta_manual[0])
            guardar_config(self.cfg)
            self.programas = m.detectar_programas()
            d.destroy()
            self._actualizar_programa()
            self._log("Conversión: " + self._texto_programa()[1], "aviso" if self._texto_programa()[2] else "ok")
            if cambio:   # las vistas y los conteos de documentos de oficina se rehacen con el nuevo programa
                self.servicio.olvidar_todo()
                for iid, info in self.items.items():
                    if os.path.splitext(info["ruta"])[1].lower() in m.EXT_OFFICE:
                        info["paginas"] = None
                        self.arbol.set(iid, "paginas", "…")
                        self.cola_conteo.put((iid, info["ruta"]))
                self._actualizar_totales()
                for g in (self.grilla, self.div_grilla):
                    g.redibujar()
                self.editor.dibujar()

        def cancelar():   # deja todo como estaba
            m.configurar_oficina(self.cfg.get("programa_oficina", "auto"), self.cfg.get("ruta_libreoffice"))
            self.programas = m.detectar_programas()
            d.destroy()

        botones = ttk.Frame(marco, style="Tarjeta.TFrame")
        botones.pack(anchor="e", pady=(18, 0))
        ttk.Button(botones, text="Cancelar", command=cancelar).pack(side="right")
        ttk.Button(botones, text="✔ Guardar", command=guardar).pack(side="right", padx=6)
        d.protocol("WM_DELETE_WINDOW", cancelar)
        d.update_idletasks()
        x = self.raiz.winfo_rootx() + (self.raiz.winfo_width() - d.winfo_width()) // 2
        y = self.raiz.winfo_rooty() + (self.raiz.winfo_height() - d.winfo_height()) // 3
        d.geometry(f"+{max(0, x)}+{max(0, y)}")
        d.grab_set()
        d.bind("<Escape>", lambda e: cancelar())

    def _construir_barra_inferior(self):
        abajo = ttk.Frame(self.raiz, padding=(14, 6, 14, 10))
        abajo.pack(side="bottom", fill="x")
        abajo.columnconfigure(0, weight=1)
        fila = ttk.Frame(abajo)
        fila.grid(row=0, column=0, sticky="ew")
        fila.columnconfigure(0, weight=1)
        progreso = ttk.Frame(fila)
        progreso.grid(row=0, column=0, sticky="ew", padx=(0, 12))
        progreso.columnconfigure(0, weight=1)
        self.barra = ttk.Progressbar(progreso, maximum=1000, mode="determinate")
        self.barra.grid(row=0, column=0, columnspan=3, sticky="ew")
        ttk.Label(progreso, textvariable=self.var_estado).grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Label(progreso, textvariable=self.var_tiempo, style="SuaveFondo.TLabel").grid(
            row=1, column=1, sticky="e", pady=(4, 0), padx=(0, 10))
        self.var_previa = tk.BooleanVar(value=self.cfg.get("vista_previa", True))
        ttk.Checkbutton(progreso, text="Vista previa antes de guardar", variable=self.var_previa,
                        style="Fondo.TCheckbutton",
                        command=lambda: self.cfg.update(vista_previa=self.var_previa.get())).grid(
            row=1, column=3, sticky="e", pady=(4, 0), padx=(10, 0))
        self.var_ver_log = tk.BooleanVar(value=self.cfg.get("ver_registro", not self.pantalla_baja))
        ttk.Checkbutton(progreso, text="Ver registro", variable=self.var_ver_log, style="Fondo.TCheckbutton",
                        command=self._mostrar_log).grid(row=1, column=2, sticky="e", pady=(4, 0))

        self.btn_accion = tk.Button(
            fila, text="▶  Iniciar", command=self.accion_principal, bg=COLOR_ACENTO, fg="white",
            activebackground=COLOR_ACENTO_HOVER, activeforeground="white", relief="flat",
            font=_fuente("Segoe UI Semibold", 12), cursor="hand2", padx=22, pady=6, bd=0)
        self.btn_accion.grid(row=0, column=1, sticky="ns")
        self.btn_accion.bind("<Enter>", lambda e: self.btn_accion.configure(bg=COLOR_ACENTO_HOVER)
                             if str(self.btn_accion["state"]) == "normal" else None)
        self.btn_accion.bind("<Leave>", lambda e: self.btn_accion.configure(bg=COLOR_ACENTO)
                             if str(self.btn_accion["state"]) == "normal" else None)
        self.btn_cancelar = ttk.Button(fila, text="Cancelar", command=self.cancelar_trabajo, state="disabled")
        self.btn_cancelar.grid(row=0, column=2, sticky="ns", padx=(6, 0))

        self.marco_log = ttk.Frame(abajo)
        self.marco_log.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        self.marco_log.columnconfigure(0, weight=1)
        self.registro = tk.Text(self.marco_log, height=4, wrap="word", font=_fuente("Consolas", 9), relief="flat",
                                bg="white", fg="#333", padx=8, pady=4, state="disabled")
        sb = ttk.Scrollbar(self.marco_log, orient="vertical", command=self.registro.yview)
        self.registro.configure(yscrollcommand=sb.set)
        self.registro.grid(row=0, column=0, sticky="ew")
        sb.grid(row=0, column=1, sticky="ns")
        self.registro.tag_configure("error", foreground=COLOR_ERROR)
        self.registro.tag_configure("aviso", foreground="#9A6700")
        self.registro.tag_configure("ok", foreground="#2E7D32")
        self.registro.tag_configure("titulo", font=_fuente("Consolas", 9, "bold"))
        self._mostrar_log()
        self._log("Bienvenido. Agrega archivos en «Unir y convertir» o elige otra pestaña.", "titulo")
        if not self.dnd_tipo:
            self._log(f"(Arrastrar archivos desde {_plataforma.nombre_explorador()} no está disponible en este equipo; "
                      "usa los botones.)", "aviso")

    def _mostrar_log(self):
        if self.var_ver_log.get():
            self.marco_log.grid()
        else:
            self.marco_log.grid_remove()
        self.cfg["ver_registro"] = self.var_ver_log.get()

    def _tarjeta(self, padre, padding=10):
        return ttk.Frame(padre, style="Tarjeta.TFrame", padding=padding)

    def _registrar_drop(self, widgets, funcion):
        if not self.dnd_tipo:
            return
        for w in widgets:
            try:
                w.drop_target_register(self.dnd_tipo)
                w.dnd_bind("<<Drop>>", funcion)
            except Exception:
                pass

    def _cambio_pestana(self, _e=None):
        actual = self.cuaderno.index("current")
        textos = {0: "▶  Unir / Convertir", 1: "✔  Guardar resultado", 2: "✂  Dividir", 3: "✔  Guardar cambios",
                  4: "▶  Aplicar y guardar", 5: "▶  Crear y empezar trabajo", 6: "✎  Abrir en el editor"}
        self.btn_accion.configure(text=textos.get(actual, "▶  Iniciar"))
        if actual == 5 and self.lotes is not None:
            self.lotes.al_mostrar()          # el motor y la base de trabajos se crean aquí, la primera vez
        if actual == 6 and self.recientes is not None:
            self.recientes.al_mostrar()
        if actual == 1 and not self.grilla.paginas and self.items and not self.hilo_trabajo:
            self.raiz.after(50, lambda: self.org_desde_lista(preguntar=False))

    def accion_principal(self):
        actual = self.cuaderno.index("current")
        if actual == 0:
            self.iniciar_unir()
        elif actual == 1:
            self.iniciar_organizar()
        elif actual == 2:
            self.iniciar_dividir()
        elif actual == 3:
            self.iniciar_editar()
        elif actual == 4:
            self.iniciar_herramienta()
        elif actual == 5 and self.lotes is not None:
            self.lotes.crear_trabajo()
        elif actual == 6 and self.recientes is not None:
            self.recientes.abrir_seleccionado()

    # ================================================================== PESTAÑA 6: LOTES (motor masivo)
    def _pestana_lotes(self):
        """Pestaña «Lotes». Es independiente: si no se puede construir, se registra el error y el resto del programa
        funciona igual. La base de trabajos (SQLite) y el motor no se crean hasta que se muestra la pestaña."""
        self.lotes = None
        try:
            import lotes_pestana
            pest = ttk.Frame(self.cuaderno, padding=(0, 8, 0, 4))
            self.lotes = lotes_pestana.PestanaLotes(self, pest)
            self.cuaderno.add(pest, text="  6 · Lotes  ")
        except Exception:
            self.lotes = None
            self._registrar_error("No se pudo construir la pestaña Lotes:\n" + traceback.format_exc())

    # ================================================================== PESTAÑA 7: RECIENTES Y RECUPERACIÓN
    def _pestana_recientes(self):
        """Pestaña «Recientes». Independiente: si no se puede construir, se registra el error y el resto funciona igual."""
        self.recientes = None
        try:
            import pestana_recientes
            pest = ttk.Frame(self.cuaderno, padding=(0, 8, 0, 4))
            self.recientes = pestana_recientes.PestanaRecientes(self, pest)
            self.cuaderno.add(pest, text="  7 · Recientes  ")
        except Exception:
            self.recientes = None
            self._registrar_error("No se pudo construir la pestaña Recientes:\n" + traceback.format_exc())

    # ================================================================== PESTAÑA 1: UNIR Y CONVERTIR
    def _pestana_unir(self):
        pest = ttk.Frame(self.cuaderno, padding=(0, 8, 0, 4))
        self.cuaderno.add(pest, text="  1 · Unir y convertir  ")
        pest.columnconfigure(0, weight=1)
        pest.rowconfigure(0, weight=1)

        izq = self._tarjeta(pest)
        izq.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        izq.columnconfigure(0, weight=1)
        izq.rowconfigure(1, weight=1)

        barra = ttk.Frame(izq, style="Tarjeta.TFrame")
        barra.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))

        def boton(texto, cmd, lado="left", ayuda=None):
            b = ttk.Button(barra, text=texto, command=cmd)
            b.pack(side=lado, padx=(0, 5))
            self.bloqueables.append(b)
            if ayuda:
                Ayuda(b, ayuda)
            return b

        boton("+ Archivos", self.agregar_archivos, ayuda="Agregar PDF, Word, Excel, PowerPoint, imágenes… (puedes elegir muchos a la vez)")
        boton("Carpeta…", self.agregar_carpeta, ayuda="Agregar todos los PDF e imágenes de una carpeta")
        boton("▲", lambda: self.mover(-1), ayuda="Subir los seleccionados (Ctrl+↑)").configure(width=2)
        boton("▼", lambda: self.mover(1), ayuda="Bajar los seleccionados (Ctrl+↓)").configure(width=2)
        self.btn_ordenar = ttk.Menubutton(barra, text="⇅ Ordenar")
        menu_orden = tk.Menu(self.btn_ordenar, tearoff=False)
        menu_orden.add_command(label="Por nombre (A → Z)", command=lambda: self.ordenar("nombre"))
        menu_orden.add_command(label="Por nombre (Z → A)", command=lambda: self.ordenar("nombre", True))
        menu_orden.add_command(label="Por fecha (más antiguos primero)", command=lambda: self.ordenar("fecha"))
        menu_orden.add_command(label="Por fecha (más recientes primero)", command=lambda: self.ordenar("fecha", True))
        menu_orden.add_command(label="Por tamaño (más pequeños primero)", command=lambda: self.ordenar("tamano"))
        menu_orden.add_separator()
        menu_orden.add_command(label="Invertir el orden actual", command=self.invertir)
        self.btn_ordenar["menu"] = menu_orden
        self.btn_ordenar.pack(side="left", padx=(0, 5))
        self.bloqueables.append(self.btn_ordenar)
        boton("Ver", self._ver_seleccion, ayuda="Vista previa del archivo seleccionado (o doble clic)")
        boton("Vaciar", self.limpiar, lado="right", ayuda="Vaciar la lista (no borra tus archivos)")
        boton("✖ Quitar", self.quitar_seleccion, lado="right", ayuda="Quitar los seleccionados de la lista (Supr)")

        columnas = ("n", "nombre", "paginas", "tamano", "carpeta")
        self.arbol = ttk.Treeview(izq, columns=columnas, show="headings", selectmode="extended", height=8)
        for col, titulo, ancho, estirar, anc in (
            ("n", "#", 50, False, "e"), ("nombre", "Archivo", 300, True, "w"),
            ("paginas", "Págs.", 70, False, "e"), ("tamano", "Tamaño", 90, False, "e"),
            ("carpeta", "Ubicación", 240, True, "w"),
        ):
            self.arbol.heading(col, text=titulo, anchor=anc)
            self.arbol.column(col, width=ancho, minwidth=40, stretch=estirar, anchor=anc)
        self.arbol.heading("nombre", command=lambda: self.ordenar("nombre"))
        self.arbol.heading("tamano", command=lambda: self.ordenar("tamano"))
        self.arbol.tag_configure("problema", foreground=COLOR_ERROR)
        self.arbol.tag_configure("destino", background="#DCEBFA")
        barra_v = ttk.Scrollbar(izq, orient="vertical", command=self.arbol.yview)
        self.arbol.configure(yscrollcommand=barra_v.set)
        self.arbol.grid(row=1, column=0, sticky="nsew")
        barra_v.grid(row=1, column=1, sticky="ns")

        self.lbl_vacio = tk.Label(
            self.arbol, bg="white", fg=COLOR_TEXTO_SUAVE, font=_fuente("Segoe UI", 12), justify="center",
            text=("Arrastra aquí tus documentos: PDF, Word, Excel, PowerPoint, imágenes…\n"
                  "o usa «+ Archivos» / «Carpeta…»") if self.dnd_tipo else
                 ("Usa «+ Archivos» o «Carpeta…» para elegir tus documentos:\nPDF, Word, Excel, PowerPoint, imágenes…"))
        ttk.Label(izq, textvariable=self.var_totales, style="Suave.TLabel").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ayuda_orden = ttk.Label(izq, text="El orden de la lista es el orden del resultado · arrastra filas para "
                                          "reordenar · doble clic: vista previa · para mover páginas sueltas usa la "
                                          "pestaña 2", style="Suave.TLabel", justify="left")
        ayuda_orden.grid(row=3, column=0, columnspan=2, sticky="w")
        # si no cabe en una línea (letras más anchas, ventana angosta) baja a la siguiente en vez de cortarse
        izq.bind("<Configure>", lambda e: ayuda_orden.configure(wraplength=max(300, e.width - 24)), add="+")

        self.arbol.bind("<Delete>", lambda e: self.quitar_seleccion())
        self.arbol.bind("<Control-a>", lambda e: (self.arbol.selection_set(self.arbol.get_children()), "break")[1])
        self.arbol.bind("<Control-Up>", lambda e: (self.mover(-1), "break")[1])
        self.arbol.bind("<Control-Down>", lambda e: (self.mover(1), "break")[1])
        self.arbol.bind("<Double-1>", self._doble_clic)
        self.arbol.bind("<Return>", lambda e: self._ver_seleccion())
        self.arbol.bind("<Button-3>", self._menu_contextual)
        self.arbol.bind("<ButtonPress-1>", self._arrastre_inicio, add="+")
        self.arbol.bind("<B1-Motion>", self._arrastre_mover, add="+")
        self.arbol.bind("<ButtonRelease-1>", self._arrastre_soltar, add="+")

        self.menu_ctx = tk.Menu(self.raiz, tearoff=False)
        self.menu_ctx.add_command(label="Vista previa", command=self._ver_seleccion)
        self.menu_ctx.add_command(label="Abrir con otro programa", command=self._abrir_seleccion)
        self.menu_ctx.add_command(label="Mostrar en carpeta", command=self._mostrar_seleccion)
        self.menu_ctx.add_separator()
        self.menu_ctx.add_command(label="Dividir este documento…", command=self._dividir_seleccion)
        self.menu_ctx.add_command(label="Editar / marcar este documento…", command=self._editar_seleccion)
        self.menu_ctx.add_command(label="Quitar de la lista", command=self.quitar_seleccion)
        self._registrar_drop((self.arbol, self.lbl_vacio, izq), self._al_soltar_archivos)

        # ---- opciones
        der = ttk.Frame(pest, style="Tarjeta.TFrame", padding=(14, 10, 14, 10))
        der.grid(row=0, column=1, sticky="nsew")
        der.columnconfigure(0, weight=1)
        ttk.Label(der, text="1. ¿Qué quieres obtener?", style="Titulo.TLabel").grid(sticky="w")
        self.radios_formato = []
        for clave, (titulo, desc, _) in FORMATOS.items():
            rb = ttk.Radiobutton(der, text=f"{titulo}  —  {desc}", value=clave, variable=self.var_formato,
                                 command=self._actualizar_opciones)
            rb.grid(sticky="w", pady=(5, 0))
            self.radios_formato.append(rb)
            self.bloqueables.append(rb)
        ttk.Separator(der).grid(sticky="ew", pady=9)
        ttk.Label(der, text="2. ¿Cómo lo quieres?", style="Titulo.TLabel").grid(sticky="w")
        self.rb_unir = ttk.Radiobutton(der, text="Todo junto en un solo archivo", value="unir",
                                       variable=self.var_modo, command=self._actualizar_opciones)
        self.rb_unir.grid(sticky="w", pady=(6, 0))
        self.rb_separado = ttk.Radiobutton(der, text="Un archivo por cada documento", value="separado",
                                           variable=self.var_modo, command=self._actualizar_opciones)
        self.rb_separado.grid(sticky="w", pady=(2, 0))
        self.lbl_modo = ttk.Label(der, text="", style="Suave.TLabel", wraplength=260)
        self.lbl_modo.grid(sticky="w", padx=(24, 0))
        ttk.Separator(der).grid(sticky="ew", pady=9)
        ttk.Label(der, text="3. Opciones", style="Titulo.TLabel").grid(sticky="w")
        self.chk_marcadores = ttk.Checkbutton(der, text="Índice con el nombre de cada archivo",
                                              variable=self.var_marcadores)
        self.chk_marcadores.grid(sticky="w", pady=(6, 0))
        self.chk_optimizar = ttk.Checkbutton(der, text="Optimizar el tamaño del PDF",
                                             variable=self.var_optimizar)
        self.chk_optimizar.grid(sticky="w", pady=(2, 0))
        # Word: diseño y formato
        self.frm_word = ttk.Frame(der, style="Tarjeta.TFrame")
        self.frm_word.grid(sticky="ew", pady=(6, 0))
        ttk.Label(self.frm_word, text="Diseño:", style="Tarjeta.TLabel").grid(row=0, column=0, sticky="w")
        combo_modo = ttk.Combobox(self.frm_word, textvariable=self.var_modo_word, values=list(MODOS_WORD),
                                  state="readonly", width=31)
        combo_modo.grid(row=0, column=1, sticky="w", padx=(6, 0))
        ttk.Label(self.frm_word, text="Guardar:", style="Tarjeta.TLabel").grid(row=1, column=0, sticky="w",
                                                                              pady=(4, 0))
        self.combo_ext_word = ttk.Combobox(self.frm_word, textvariable=self.var_ext_word,
                                           values=list(EXTENSIONES_WORD), state="readonly", width=31)
        self.combo_ext_word.grid(row=1, column=1, sticky="w", padx=(6, 0), pady=(4, 0))
        self.lbl_word = ttk.Label(self.frm_word, text="", style="Suave.TLabel", wraplength=280, justify="left")
        self.lbl_word.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        Ayuda(combo_modo, "Fiel: cada cosa queda en su lugar, igual que el original.\n"
                          "Texto continuo: párrafos normales, ideal para reescribir (el diseño puede variar).")
        Ayuda(self.combo_ext_word, "Si usas LibreOffice, el formato .odt es el suyo propio y se ve idéntico.")
        # Excel: diseño
        self.frm_excel = ttk.Frame(der, style="Tarjeta.TFrame")
        self.frm_excel.grid(sticky="ew", pady=(6, 0))
        ttk.Label(self.frm_excel, text="Diseño:", style="Tarjeta.TLabel").grid(row=0, column=0, sticky="w")
        combo_excel = ttk.Combobox(self.frm_excel, textvariable=self.var_diseno_excel, values=list(DISENOS_EXCEL),
                                   state="readonly", width=31)
        combo_excel.grid(row=0, column=1, sticky="w", padx=(6, 0))
        self.lbl_excel = ttk.Label(self.frm_excel, text="", style="Suave.TLabel", wraplength=280, justify="left")
        self.lbl_excel.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        for combo in (combo_modo, self.combo_ext_word, combo_excel):
            combo.bind("<<ComboboxSelected>>", lambda e: self._actualizar_opciones())
        self.chk_texto = ttk.Checkbutton(der, text="Copiar el texto si una página no tiene tablas",
                                         variable=self.var_texto_excel)
        self.chk_texto.grid(sticky="w", pady=(2, 0))
        self.chk_ia = ttk.Checkbutton(der, text="Detectar tablas con IA (más lenta)",
                                      variable=self.var_ia_tablas)
        self.chk_ia.grid(sticky="w", pady=(2, 0))
        self.ia_disponible = m.ia_tablas_disponible()
        if not self.ia_disponible:
            self.var_ia_tablas.set(False)
        self.bloqueables += [combo_modo, self.combo_ext_word, combo_excel]
        ttk.Separator(der).grid(sticky="ew", pady=9)
        ttk.Label(der, text="Imágenes (JPG, PNG…)", style="Titulo.TLabel").grid(sticky="w")
        hoja = self.cfg.get("hoja_imagenes", "original")
        m.fijar_hoja_imagenes(hoja)
        self.var_hoja_img = tk.StringVar(value="Tamaño original (sin márgenes)" if hoja == "original"
                                         else "Hoja A4 con márgenes")
        combo_hoja = ttk.Combobox(der, textvariable=self.var_hoja_img, state="readonly", width=30,
                                  values=["Hoja A4 con márgenes", "Tamaño original (sin márgenes)"])
        combo_hoja.grid(sticky="w", pady=(6, 0))
        combo_hoja.bind("<<ComboboxSelected>>", self._cambio_hoja_imagenes)
        ttk.Label(der, text="Siempre con su calidad original, sin recomprimir.", style="Suave.TLabel").grid(
            sticky="w")
        self.bloqueables.append(combo_hoja)
        self.bloqueables += [self.rb_unir, self.rb_separado, self.chk_marcadores, self.chk_optimizar,
                             self.chk_texto, self.chk_ia]

    # ---------------------------------------------------------------- lista de archivos
    def agregar_archivos(self):
        rutas = self._pedir_archivos("Elige los archivos (puedes seleccionar muchos con Ctrl o Shift)")
        if rutas:
            self._agregar_rutas(list(rutas))

    def _pedir_archivos(self, titulo, multiple=True):
        patron = lambda exts: " ".join(f"*{e}" for e in sorted(exts))
        tipos = [("Todos los documentos compatibles", patron(EXT_SOPORTADAS)), ("PDF", "*.pdf"),
                 ("Word / Writer", patron(EXT_WORD)), ("Excel / Calc", patron(EXT_EXCEL)),
                 ("PowerPoint / Impress", patron(EXT_PPT)), ("Imágenes", patron(EXT_IMAGEN)),
                 ("Todos los archivos", "*.*")]
        carpeta = self.cfg.get("carpeta_entrada") or os.path.expanduser("~")
        if multiple:
            rutas = filedialog.askopenfilenames(parent=self.raiz, title=titulo, filetypes=tipos, initialdir=carpeta)
        else:
            r = filedialog.askopenfilename(parent=self.raiz, title=titulo, filetypes=tipos, initialdir=carpeta)
            rutas = [r] if r else []
        rutas = list(rutas)
        if rutas:
            self.cfg["carpeta_entrada"] = os.path.dirname(rutas[0])
        return rutas

    def agregar_carpeta(self):
        carpeta = filedialog.askdirectory(parent=self.raiz, title="Elige la carpeta con tus archivos",
                                          initialdir=self.cfg.get("carpeta_entrada") or os.path.expanduser("~"))
        if not carpeta:
            return
        self.cfg["carpeta_entrada"] = carpeta
        sub = messagebox.askyesnocancel(APP_NOMBRE, "¿Incluir también los archivos de las subcarpetas?\n\n"
                                                    "Sí = carpeta y subcarpetas\nNo = solo esta carpeta",
                                        parent=self.raiz)
        if sub is not None:
            self._agregar_rutas([carpeta], recursivo=sub)

    def _rutas_soltadas(self, evento):
        rutas = list(self.raiz.tk.splitlist(evento.data))
        recursivo = True
        if any(os.path.isdir(r) for r in rutas):
            recursivo = messagebox.askyesno(APP_NOMBRE, "Soltaste una o más carpetas.\n"
                                                        "¿Incluir también sus subcarpetas?", parent=self.raiz)
        return self._expandir(rutas, recursivo)

    def _al_soltar_archivos(self, evento):
        if self.hilo_trabajo:
            return
        self._agregar_rutas(self._rutas_soltadas(evento), recursivo=True)

    def _expandir(self, rutas, recursivo):
        encontrados = []
        for r in rutas:
            if os.path.isdir(r):
                if recursivo:
                    for raiz, dirs, archivos in os.walk(r):
                        dirs.sort(key=clave_natural)
                        for a in sorted(archivos, key=clave_natural):
                            if os.path.splitext(a)[1].lower() in EXT_SOPORTADAS:
                                encontrados.append(os.path.join(raiz, a))
                else:
                    try:
                        nombres = sorted(os.listdir(r), key=clave_natural)
                    except OSError:
                        nombres = []
                    for a in nombres:
                        p = os.path.join(r, a)
                        if os.path.isfile(p) and os.path.splitext(a)[1].lower() in EXT_SOPORTADAS:
                            encontrados.append(p)
            elif os.path.isfile(r):
                encontrados.append(r)
        return encontrados

    def _agregar_rutas(self, rutas, recursivo=True):
        # Los archivos elegidos uno por uno se aceptan siempre (si no se pueden abrir, se marcan en rojo);
        # al recorrer carpetas solo se toman los formatos conocidos.
        elegidos_a_mano = not any(os.path.isdir(r) for r in rutas)
        self.raiz.config(cursor="watch")
        self.raiz.update_idletasks()
        agregados = repetidos = no_soportados = 0
        try:
            for ruta in self._expandir(rutas, recursivo):
                ruta = os.path.abspath(ruta)
                if os.path.splitext(ruta)[1].lower() not in EXT_SOPORTADAS and not elegidos_a_mano:
                    no_soportados += 1
                    continue
                clave = os.path.normcase(ruta)
                if clave in self.rutas_en_lista:
                    repetidos += 1
                    continue
                try:
                    peso = os.path.getsize(ruta)
                except OSError:
                    peso = 0
                iid = self.arbol.insert("", "end", values=(
                    "", os.path.basename(ruta), "…", tamano_legible(peso), os.path.dirname(ruta)))
                self.items[iid] = {"ruta": ruta, "paginas": None, "bytes": peso}
                self.rutas_en_lista.add(clave)
                self.cola_conteo.put((iid, ruta))
                agregados += 1
        finally:
            self.raiz.config(cursor="")
        self._renumerar()
        self._actualizar_totales()
        partes = [f"Se agregaron {agregados} archivo(s)."]
        if repetidos:
            partes.append(f"{repetidos} ya estaban en la lista.")
        if no_soportados:
            partes.append(f"{no_soportados} no son documentos compatibles y se ignoraron.")
        if agregados == 0 and not repetidos and not no_soportados:
            partes = ["No se encontraron documentos compatibles en lo que elegiste."]
        self._log(" ".join(partes), "ok" if agregados else "aviso")

    def rutas_de_lista(self):
        return [self.items[i]["ruta"] for i in self.arbol.get_children()]

    def quitar_seleccion(self):
        if self.hilo_trabajo:
            return
        sel = self.arbol.selection()
        if not sel:
            return
        siguiente = self.arbol.next(sel[-1]) or self.arbol.prev(sel[0])
        for iid in sel:
            info = self.items.pop(iid, None)
            if info:
                self.rutas_en_lista.discard(os.path.normcase(info["ruta"]))
        self.arbol.delete(*sel)
        if siguiente and self.arbol.exists(siguiente):
            self.arbol.selection_set(siguiente)
            self.arbol.focus(siguiente)
        self._renumerar()
        self._actualizar_totales()

    def limpiar(self):
        if self.hilo_trabajo or not self.items:
            return
        if len(self.items) > 5 and not messagebox.askyesno(
                APP_NOMBRE, f"¿Quitar los {len(self.items)} archivos de la lista?\n"
                            "(Tus archivos no se borran del equipo.)", parent=self.raiz):
            return
        self.arbol.delete(*self.arbol.get_children())
        self.items.clear()
        self.rutas_en_lista.clear()
        self._actualizar_totales()

    def mover(self, direccion):
        if self.hilo_trabajo:
            return
        sel = list(self.arbol.selection())
        if not sel:
            return
        hijos = list(self.arbol.get_children())
        indices = sorted(hijos.index(i) for i in sel)
        if (direccion < 0 and indices[0] == 0) or (direccion > 0 and indices[-1] == len(hijos) - 1):
            return
        orden = indices if direccion < 0 else list(reversed(indices))
        for idx in orden:
            self.arbol.move(hijos[idx], "", idx + direccion)
        self.arbol.see(hijos[orden[0]])
        self._renumerar()

    def ordenar(self, criterio, inverso=False):
        if self.hilo_trabajo or not self.items:
            return

        def clave(iid):
            info = self.items[iid]
            if criterio == "fecha":
                try:
                    return os.path.getmtime(info["ruta"])
                except OSError:
                    return 0
            if criterio == "tamano":
                return info["bytes"]
            return clave_natural(os.path.basename(info["ruta"]))

        self._aplicar_orden(sorted(self.arbol.get_children(), key=clave, reverse=inverso))

    def invertir(self):
        if not self.hilo_trabajo:
            self._aplicar_orden(list(reversed(self.arbol.get_children())))

    def _aplicar_orden(self, orden):
        for i, iid in enumerate(orden):
            self.arbol.move(iid, "", i)
        self._renumerar()

    def _renumerar(self):
        for i, iid in enumerate(self.arbol.get_children(), 1):
            self.arbol.set(iid, "n", i)
        if self.items:
            self.lbl_vacio.place_forget()
        else:
            self.lbl_vacio.place(relx=0.5, rely=0.45, anchor="center")

    def _actualizar_totales(self):
        n = len(self.items)
        if not n:
            self.var_totales.set("Sin archivos en la lista.")
            self._renumerar()
            return
        paginas = sum(v["paginas"] for v in self.items.values() if isinstance(v["paginas"], int))
        pendientes = sum(1 for v in self.items.values() if v["paginas"] is None)
        peso = sum(v["bytes"] for v in self.items.values())
        txt = f"{n} archivo(s)  ·  {paginas:,} páginas  ·  {tamano_legible(peso)}".replace(",", " ")
        if pendientes:
            txt += f"  ·  contando páginas… ({pendientes} pendientes)"
        self.var_totales.set(txt)

    # arrastrar filas para reordenar
    def _arrastre_inicio(self, e):
        fila = self.arbol.identify_row(e.y)
        region = self.arbol.identify_region(e.x, e.y)
        self._arrastre = fila if (fila and region == "cell" and not self.hilo_trabajo) else None
        self._arrastre_destino = None

    def _arrastre_mover(self, e):
        if not self._arrastre:
            return
        destino = self.arbol.identify_row(e.y)
        if destino == self._arrastre_destino:
            return
        if self._arrastre_destino and self.arbol.exists(self._arrastre_destino):
            self.arbol.item(self._arrastre_destino, tags=self._tags_base(self._arrastre_destino))
        self._arrastre_destino = destino
        if destino and destino not in self.arbol.selection():
            self.arbol.item(destino, tags=self._tags_base(destino) + ("destino",))
            self.arbol.config(cursor="sb_v_double_arrow")
        else:
            self.arbol.config(cursor="")

    def _arrastre_soltar(self, e):
        destino, origen = getattr(self, "_arrastre_destino", None), self._arrastre
        self._arrastre = self._arrastre_destino = None
        self.arbol.config(cursor="")
        if destino and self.arbol.exists(destino):
            self.arbol.item(destino, tags=self._tags_base(destino))
        if not origen or not destino or destino in self.arbol.selection():
            return
        hijos = list(self.arbol.get_children())
        seleccion = set(self.arbol.selection())
        sel = [i for i in hijos if i in seleccion] if origen in seleccion else [origen]
        hacia_abajo = hijos.index(destino) > hijos.index(sel[0])
        resto = [i for i in hijos if i not in set(sel)]
        pos = resto.index(destino) + (1 if hacia_abajo else 0)
        self._aplicar_orden(resto[:pos] + sel + resto[pos:])
        self.arbol.selection_set(sel)

    def _tags_base(self, iid):
        info = self.items.get(iid)
        return ("problema",) if info and isinstance(info["paginas"], str) else ()

    def _doble_clic(self, e):
        fila = self.arbol.identify_row(e.y)
        if fila and fila in self.items:
            self.ver_archivo(self.items[fila]["ruta"], self.items[fila]["paginas"])

    def _menu_contextual(self, e):
        fila = self.arbol.identify_row(e.y)
        if not fila:
            return
        if fila not in self.arbol.selection():
            self.arbol.selection_set(fila)
        self.menu_ctx.tk_popup(e.x_root, e.y_root)

    def _ver_seleccion(self):
        sel = self.arbol.selection() or self.arbol.get_children()[:1]
        if sel:
            info = self.items[sel[0]]
            self.ver_archivo(info["ruta"], info["paginas"])

    def _abrir_seleccion(self):
        for iid in self.arbol.selection()[:5]:
            abrir_con_sistema(self.items[iid]["ruta"])

    def _mostrar_seleccion(self):
        sel = self.arbol.selection()
        if sel:
            mostrar_en_carpeta(self.items[sel[0]]["ruta"])

    def _dividir_seleccion(self):
        sel = self.arbol.selection()
        if sel:
            self.cuaderno.select(2)
            self.div_cargar(self.items[sel[0]]["ruta"])

    def _editar_seleccion(self):
        sel = self.arbol.selection()
        if sel:
            self.cuaderno.select(3)
            self.editor.abrir(self.items[sel[0]]["ruta"])

    def _paginas_de_archivo(self, ruta, conocido=None):
        """Número de páginas (usa el conteo ya hecho si existe). None si no se puede abrir."""
        if isinstance(conocido, int):
            return conocido
        if self.hilo_trabajo:
            messagebox.showinfo(APP_NOMBRE, "Espera a que termine el proceso en curso.", parent=self.raiz)
            return None
        n = m.contar_paginas(ruta)
        return n if isinstance(n, int) and n > 0 else None

    def ver_archivo(self, ruta, conocido=None):
        from grilla_paginas import VisorPaginas

        n = self._paginas_de_archivo(ruta, conocido)
        if not n:
            messagebox.showwarning(APP_NOMBRE, f"No se puede mostrar «{os.path.basename(ruta)}»: está dañado "
                                               "o protegido con contraseña.", parent=self.raiz)
            return
        VisorPaginas(self.raiz, self.servicio, [(ruta, k, 0) for k in range(n)], 0,
                     titulo=f"Vista previa — {os.path.basename(ruta)}")

    def _hilo_contador(self):
        while True:
            iid, ruta = self.cola_conteo.get()
            ext = os.path.splitext(ruta)[1].lower()
            try:
                n = m.contar_paginas(ruta)
            except Exception:
                n = "error"
            metodo = m.metodo_conversion(ruta)
            if metodo:
                nombre = os.path.basename(ruta)
                if metodo == "basica":
                    self.cola.put(("log", f"⚠ «{nombre}» se convirtió con la conversión básica (el diseño puede "
                                          "variar). Para máxima fidelidad instala LibreOffice (gratis).", "aviso"))
                else:
                    self.cola.put(("log", f"✓ «{nombre}» convertido a PDF con "
                                          f"{'LibreOffice' if metodo == 'libreoffice' else 'Microsoft Office'}.", "ok"))
            elif n == "no convertible":
                self.cola.put(("log", f"✗ «{os.path.basename(ruta)}»: para este formato instala LibreOffice "
                                      "(gratis) o Microsoft Office.", "error"))
            self.cola.put(("paginas", iid, n))

    def _ext(self, formato):
        """Extensión del resultado según el formato y las opciones elegidas."""
        if formato == "word":
            ext = EXTENSIONES_WORD.get(self.var_ext_word.get(), ".docx")
            if ext == ".odt" and not (self.programas["libreoffice"] and m.PROGRAMA_OFICINA in ("auto", "libreoffice")):
                ext = ".docx"   # .odt solo se puede crear con LibreOffice
            return ext
        return FORMATOS[formato][2]

    def _opciones_salida(self):
        return {"modo_word": MODOS_WORD.get(self.var_modo_word.get(), "fiel"),
                "ext_word": self._ext("word"),
                "diseno_excel": DISENOS_EXCEL.get(self.var_diseno_excel.get(), "documento")}

    def _actualizar_opciones(self):
        if not hasattr(self, "frm_word"):
            return
        formato = self.var_formato.get()
        es_pdf = formato == "pdf"
        salida = self._opciones_salida()
        datos = salida["diseno_excel"] == "datos"
        if es_pdf:
            self.var_modo.set("unir")
        if not self.hilo_trabajo:
            self.rb_separado.configure(state="disabled" if es_pdf else "normal")
        for chk, visible in ((self.chk_marcadores, es_pdf), (self.chk_optimizar, es_pdf),
                             (self.frm_word, formato == "word"), (self.frm_excel, formato == "excel"),
                             (self.chk_texto, formato == "excel" and datos),
                             (self.chk_ia, formato == "excel" and self.ia_disponible)):
            if visible:
                chk.grid()
            else:
                chk.grid_remove()
        ext = salida["ext_word"]
        self.radios_formato[1].configure(text=f"Word ({ext})  —  texto editable")
        modo = self.var_modo.get()
        nombre_word = "Word" if ext == ".docx" else "documento de Writer (.odt)"
        if es_pdf:
            txt = "Se crea un único PDF con todas las páginas en el orden de la lista."
        elif formato == "word":
            txt = (f"Se unen los documentos y se crea un solo {nombre_word}." if modo == "unir" else
                   f"Se crea un {nombre_word} por cada archivo, en la carpeta que elijas.")
        elif modo == "unir":
            txt = ("Un Excel con una hoja por documento, con sus textos y tablas en el mismo orden." if not datos else
                   "Un Excel con todas las tablas juntas (columna Archivo para filtrar) y un resumen.")
        else:
            txt = "Se crea un Excel por cada archivo, en la carpeta que elijas."
        self.lbl_modo.configure(text=txt)
        # explicación de Word según el programa disponible
        p, pref = self.programas, m.PROGRAMA_OFICINA
        lo = bool(p["libreoffice"]) and pref in ("auto", "libreoffice")
        ms = bool(p["word"]) and pref in ("auto", "office")
        if salida["modo_word"] == "fluido" and ext == ".docx":
            info = "El texto queda en párrafos normales, fácil de corregir; el diseño puede variar un poco."
        elif lo:
            info = (f"Se convierte con {self._texto_programa()[0]}: cada cosa queda en su lugar y se ve igual al "
                    "abrirlo en LibreOffice" + (" y en Word." if ext == ".docx" else "."))
        elif ms:
            info = "Se convierte con Microsoft Word: cada cosa queda en su lugar."
        else:
            info = ("⚠ Sin LibreOffice ni Microsoft Word se usa la conversión incluida: algunos elementos pueden "
                    "moverse. Instala LibreOffice (gratis) para un resultado fiel (botón «⚙ Conversión», arriba).")
        self.lbl_word.configure(text=info, style="Error.TLabel" if info.startswith("⚠") else "Suave.TLabel")
        self.lbl_excel.configure(text="Una hoja por documento: textos y tablas en el mismo orden que en el original, "
                                      "con bordes y encabezados." if not datos else
                                 "Todas las tablas en una hoja «Datos», con columna Archivo para filtrar.")

    def iniciar_unir(self):
        rutas = self.rutas_de_lista()
        if not rutas:
            messagebox.showinfo(APP_NOMBRE, "Primero agrega los archivos que quieres procesar.", parent=self.raiz)
            return
        formato, modo = self.var_formato.get(), self.var_modo.get()
        problemas = [v for v in self.items.values() if isinstance(v["paginas"], str)]
        if problemas and not messagebox.askyesno(
                APP_NOMBRE, f"{len(problemas)} archivo(s) parecen dañados o protegidos con contraseña "
                            "(marcados en rojo).\n\nSe omitirán y se continuará con el resto. ¿Continuar?",
                parent=self.raiz):
            return
        paginas = sum(v["paginas"] for v in self.items.values() if isinstance(v["paginas"], int))
        if formato == "word" and modo == "unir" and paginas > 400:
            r = messagebox.askyesnocancel(
                APP_NOMBRE,
                f"Vas a crear un solo Word con unas {paginas} páginas. Puede tardar mucho y quedar muy "
                "pesado para abrir.\n\n¿Prefieres crear un Word por cada documento?\n\n"
                "Sí = un Word por documento (recomendado)\nNo = seguir con un solo Word", parent=self.raiz)
            if r is None:
                return
            if r:
                modo = "separado"
                self.var_modo.set("separado")
                self._actualizar_opciones()

        paginas = self._paginas_de_rutas(rutas)
        archivos = len({p[0] for p in paginas})
        n = len(paginas)
        if formato == "pdf":
            aviso = (f"Así quedará tu PDF: {n} página(s) de {archivos} archivo(s), en este orden. "
                     "Las imágenes se guardan con su calidad original, sin recomprimir.")
        elif formato == "word":
            aviso = (f"Contenido que se convertirá a Word ({n} páginas"
                     + (", en un solo documento). " if modo == "unir" else f", un Word por cada uno de los {archivos} archivos). ")
                     + "El texto queda editable; imágenes y gráficos se conservan en alta resolución. "
                     + self.lbl_word.cget("text").lstrip("⚠ "))
        else:
            aviso = (f"Páginas que se pasarán a Excel ({n} páginas de {archivos} archivo(s)). "
                     "Si una página es solo una imagen (escaneo), no tendrá texto ni tablas.")
        self._con_vista_previa(paginas, aviso, lambda: self._unir_destino_y_lanzar(rutas, formato, modo))

    def _unir_destino_y_lanzar(self, rutas, formato, modo):
        reemplazar = False
        if modo == "unir":
            sugerido = {"pdf": "PDF_unificado", "word": "Documento_unificado", "excel": "Tablas_extraidas"}[formato]
            destino = self._pedir_destino_archivo(formato, sugerido)
            if not destino:
                return
            if os.path.normcase(destino) in self.rutas_en_lista:
                messagebox.showwarning(APP_NOMBRE, "No puedes guardar encima de uno de los archivos de la "
                                                   "lista. Elige otro nombre.", parent=self.raiz)
                return
            carpeta = os.path.dirname(destino)
        else:
            destino = self._pedir_carpeta("Elige la carpeta donde se guardarán los archivos")
            if not destino:
                return
            ext = self._ext(formato)
            nombres = [os.path.splitext(os.path.basename(r))[0] + ext for r in rutas]
            reemplazar = self._preguntar_reemplazo(destino, nombres)
            if reemplazar is None:
                return
            carpeta = destino

        opciones = {
            "accion": "unir", "rutas": rutas, "formato": formato, "modo": modo, "destino": destino,
            "reemplazar": reemplazar, "marcadores": self.var_marcadores.get(),
            "optimizar": self.var_optimizar.get(), "texto_excel": self.var_texto_excel.get(),
            "ia_tablas": self.var_ia_tablas.get(), "carpeta_resultado": carpeta, **self._opciones_salida(),
        }
        self.cfg.update(formato=formato, modo=self.var_modo.get(), marcadores=opciones["marcadores"],
                        optimizar=opciones["optimizar"], texto_excel=opciones["texto_excel"],
                        ia_tablas=opciones["ia_tablas"], **self._opciones_salida())
        self._lanzar(opciones, f"{FORMATOS[formato][0]}, {len(rutas)} archivo(s)")

    # ---------------------------------------------------------------- vista previa antes de guardar
    def _con_vista_previa(self, paginas, aviso, continuar, forzar=False):
        """Muestra exactamente lo que se va a guardar; «Guardar…» sigue con el proceso."""
        from grilla_paginas import VisorPaginas

        if (not self.var_previa.get() and not forzar) or not paginas:
            continuar()
            return
        self.vista_previa = VisorPaginas(
            self.raiz, self.servicio, paginas, 0, titulo="Vista previa — así se guardará",
            acciones=[("Volver", lambda: None, False), ("✔  Guardar…", continuar, True)],
            aviso=aviso, miniaturas=True)

    def _cambio_hoja_imagenes(self, _e=None):
        modo = "original" if self.var_hoja_img.get().startswith("Tamaño") else "a4"
        m.fijar_hoja_imagenes(modo)
        self.cfg["hoja_imagenes"] = modo
        self.servicio.olvidar_todo()
        for g in (self.grilla, self.div_grilla):
            g.redibujar()

    # ---------------------------------------------------------------- diálogos de destino
    def _pedir_destino_archivo(self, formato, sugerido, con_fecha=True, carpeta=None):
        ext = self._ext(formato)
        carpeta = carpeta or self.cfg.get("carpeta_salida") or self.cfg.get("carpeta_entrada") or os.path.expanduser("~")
        destino = filedialog.asksaveasfilename(
            parent=self.raiz, title="¿Dónde guardar el resultado?", initialdir=carpeta,
            initialfile=sugerido + (datetime.datetime.now().strftime("_%Y-%m-%d_%H%M") if con_fecha else "") + ext,
            defaultextension=ext, filetypes=TIPOS_DIALOGO[ext])
        if not destino:
            return None
        if not destino.lower().endswith(ext):
            destino += ext
        destino = os.path.abspath(destino)
        self.cfg["carpeta_salida"] = os.path.dirname(destino)
        return destino

    def _pedir_carpeta(self, titulo, inicial=None):
        inicial = inicial or self.cfg.get("carpeta_salida") or self.cfg.get("carpeta_entrada") or os.path.expanduser("~")
        carpeta = filedialog.askdirectory(parent=self.raiz, initialdir=inicial, title=titulo)
        if not carpeta:
            return None
        carpeta = os.path.abspath(carpeta)
        self.cfg["carpeta_salida"] = carpeta
        return carpeta

    def _preguntar_reemplazo(self, carpeta, nombres):
        """False = numerar copias, True = reemplazar, None = cancelar."""
        existentes = sum(1 for n in set(nombres) if os.path.exists(os.path.join(carpeta, n)))
        if not existentes:
            return False
        return messagebox.askyesnocancel(
            APP_NOMBRE, f"En esa carpeta ya hay {existentes} archivo(s) con el mismo nombre.\n\n"
                        "Sí = reemplazarlos\nNo = guardar copias numeradas, ej. «informe (1).pdf»",
            parent=self.raiz)

    # ================================================================== PESTAÑA 2: ORGANIZAR PÁGINAS
    def _pestana_organizar(self):
        from grilla_paginas import GrillaPaginas

        pest = ttk.Frame(self.cuaderno, padding=(0, 8, 0, 4))
        self.cuaderno.add(pest, text="  2 · Organizar páginas  ")
        tarjeta = self._tarjeta(pest, padding=8)
        tarjeta.pack(fill="both", expand=True)
        tarjeta.columnconfigure(0, weight=1)
        tarjeta.rowconfigure(2, weight=1)

        fila1 = ttk.Frame(tarjeta, style="Tarjeta.TFrame")
        fila1.grid(row=0, column=0, sticky="ew")
        fila2 = ttk.Frame(tarjeta, style="Tarjeta.TFrame")
        fila2.grid(row=1, column=0, sticky="ew", pady=(6, 6))

        def boton(padre, texto, cmd, ancho=None, ayuda=None):
            b = ttk.Button(padre, text=texto, command=cmd, width=ancho)
            b.pack(side="left", padx=(0, 4))
            self.bloqueables.append(b)
            if ayuda:
                Ayuda(b, ayuda)
            return b

        boton(fila1, "⇩ Desde la lista", lambda: self.org_desde_lista(True),
              ayuda="Traer las páginas de los archivos de la pestaña 1")
        boton(fila1, "+ Agregar…", self.org_agregar, ayuda="Agregar más PDF o imágenes al final")
        ttk.Separator(fila1, orient="vertical").pack(side="left", fill="y", padx=6)
        boton(fila1, "↺ Izq.", lambda: self.grilla.rotar(-90), ayuda="Girar a la izquierda")
        boton(fila1, "↻ Der.", lambda: self.grilla.rotar(90), ayuda="Girar a la derecha (Ctrl+R)")
        boton(fila1, "⊕ Duplicar", lambda: self.grilla.duplicar(), ayuda="Duplicar las seleccionadas (Ctrl+D)")
        boton(fila1, "▢ En blanco", self.org_en_blanco, ayuda="Insertar una página en blanco después de la "
                                                              "seleccionada (o al final)")
        boton(fila1, "✕ Eliminar", lambda: self.grilla.eliminar(), ayuda="Quitar del resultado (Supr)")
        ttk.Separator(fila1, orient="vertical").pack(side="left", fill="y", padx=6)
        boton(fila1, "⇤ Inicio", lambda: self.grilla.mover_seleccion(0), ayuda="Mover las seleccionadas al inicio")
        boton(fila1, "⇥ Final", lambda: self.grilla.mover_seleccion(len(self.grilla.paginas)),
              ayuda="Mover las seleccionadas al final")
        ttk.Separator(fila1, orient="vertical").pack(side="left", fill="y", padx=6)
        self.btn_deshacer = boton(fila1, "↶", lambda: self.grilla.deshacer(), ayuda="Deshacer (Ctrl+Z)")
        self.btn_rehacer = boton(fila1, "↷", lambda: self.grilla.rehacer(), ayuda="Rehacer (Ctrl+Y)")

        sel_btn = ttk.Menubutton(fila2, text="☑ Seleccionar")
        menu_sel = tk.Menu(sel_btn, tearoff=False)
        for etiqueta, tipo in (("Todas (Ctrl+A)", "todas"), ("Ninguna", "ninguna"), ("Impares (1, 3, 5…)", "impares"),
                               ("Pares (2, 4, 6…)", "pares"), ("Invertir selección", "invertir")):
            menu_sel.add_command(label=etiqueta, command=lambda t=tipo: self.grilla.seleccionar(t))
        sel_btn["menu"] = menu_sel
        sel_btn.pack(side="left", padx=(0, 4))
        self.bloqueables.append(sel_btn)
        boton(fila2, "Ver en grande", self.org_ver, ayuda="Ver la página en grande (doble clic o Enter)")
        boton(fila2, "⇅ Invertir", lambda: self.grilla.invertir(),
              ayuda="Invertir el orden de las seleccionadas (o de todas)")
        ttk.Label(fila2, text="Tamaño:", style="Tarjeta.TLabel").pack(side="left", padx=(8, 4))
        self.var_tam = tk.StringVar(value=self.cfg.get("miniaturas", "Pequeñas" if self.pantalla_baja else "Medianas"))
        combo_tam = ttk.Combobox(fila2, textvariable=self.var_tam, values=list(GrillaPaginas.TAMANOS),
                                 state="readonly", width=8)
        combo_tam.pack(side="left")
        combo_tam.bind("<<ComboboxSelected>>", lambda e: (self.grilla.fijar_tamano(self.var_tam.get()),
                                                          self.cfg.update(miniaturas=self.var_tam.get())))
        self.var_org_solo_sel = tk.BooleanVar(value=False)
        ttk.Checkbutton(fila2, text="Solo seleccionadas", variable=self.var_org_solo_sel).pack(side="right")
        self.var_org_formato = tk.StringVar(value="PDF")
        combo_fmt = ttk.Combobox(fila2, textvariable=self.var_org_formato, values=list(FORMATO_POR_NOMBRE),
                                 state="readonly", width=11)
        combo_fmt.pack(side="right", padx=(4, 12))
        ttk.Label(fila2, text="Guardar como:", style="Tarjeta.TLabel").pack(side="right", padx=(8, 0))
        self.bloqueables += [combo_tam, combo_fmt]

        self.grilla = GrillaPaginas(
            tarjeta, self.servicio, editable=True, tamano=self.var_tam.get(), al_cambiar=self._org_estado,
            al_abrir=self.org_ver, al_menu=self._org_menu,
            texto_vacio="Aquí verás todas las páginas para ordenarlas.\n\n"
                        "Usa «⇩ Desde la lista» para traer los archivos de la pestaña 1,\n"
                        "o «+ Agregar…»" + (" / arrastra PDF aquí." if self.dnd_tipo else "."))
        self.grilla.grid(row=2, column=0, sticky="nsew")
        self.var_org_estado = tk.StringVar()
        ttk.Label(tarjeta, textvariable=self.var_org_estado, style="Suave.TLabel").grid(row=3, column=0, sticky="w",
                                                                                      pady=(6, 0))
        self._registrar_drop((self.grilla.canvas,), self._org_soltar)

        self.menu_org = tk.Menu(self.raiz, tearoff=False)
        self.menu_org.add_command(label="Ver en grande", command=self.org_ver)
        self.menu_org.add_separator()
        self.menu_org.add_command(label="↻ Rotar a la derecha", command=lambda: self.grilla.rotar(90))
        self.menu_org.add_command(label="↺ Rotar a la izquierda", command=lambda: self.grilla.rotar(-90))
        self.menu_org.add_command(label="⊕ Duplicar", command=lambda: self.grilla.duplicar())
        self.menu_org.add_command(label="▢ Insertar página en blanco después", command=self.org_en_blanco)
        self.menu_org.add_command(label="⇤ Mover al inicio", command=lambda: self.grilla.mover_seleccion(0))
        self.menu_org.add_command(label="⇥ Mover al final",
                                  command=lambda: self.grilla.mover_seleccion(len(self.grilla.paginas)))
        self.menu_org.add_command(label="⇅ Invertir orden de la selección", command=lambda: self.grilla.invertir())
        self.menu_org.add_separator()
        self.menu_org.add_command(label="✕ Eliminar", command=lambda: self.grilla.eliminar())
        self._org_estado()

    def _org_estado(self):
        g = self.grilla
        n, s = len(g.paginas), len(g.sel)
        if not n:
            self.var_org_estado.set("Sin páginas.")
        else:
            archivos = len({p[0] for p in g.paginas})
            self.var_org_estado.set(
                f"{n} página(s) de {archivos} archivo(s)  ·  {s} seleccionada(s)      Arrastra para mover · "
                "Ctrl/Shift+clic para elegir varias · doble clic: ver en grande · clic derecho: más opciones · "
                "Ctrl+Z: deshacer")
        if not self.hilo_trabajo:
            self.btn_deshacer.configure(state="normal" if g.historial else "disabled")
            self.btn_rehacer.configure(state="normal" if g.rehacer_pila else "disabled")

    def _org_menu(self, idx, evento):
        self.menu_org.tk_popup(evento.x_root, evento.y_root)

    def _paginas_de_rutas(self, rutas):
        conocidos = {os.path.normcase(v["ruta"]): v["paginas"] for v in self.items.values()}
        paginas, malos = [], []
        self.raiz.config(cursor="watch")
        self.raiz.update_idletasks()
        try:
            for ruta in rutas:
                n = conocidos.get(os.path.normcase(ruta))
                if not isinstance(n, int):
                    n = m.contar_paginas(ruta)
                if isinstance(n, int) and n > 0:
                    paginas.extend((ruta, k, 0) for k in range(n))
                else:
                    malos.append(ruta)
        finally:
            self.raiz.config(cursor="")
        for ruta in malos:
            self._log(f"✗ {os.path.basename(ruta)}: no se puede abrir (dañado o con contraseña); se omitió.", "error")
        return paginas

    def org_desde_lista(self, preguntar=True):
        if self.hilo_trabajo:
            return
        rutas = self.rutas_de_lista()
        if not rutas:
            if preguntar:
                messagebox.showinfo(APP_NOMBRE, "La lista de la pestaña «1 · Unir y convertir» está vacía.\n"
                                                "Agrega archivos allí o usa «+ Agregar…».", parent=self.raiz)
            return
        reemplazar = True
        if self.grilla.paginas and preguntar:
            r = messagebox.askyesnocancel(APP_NOMBRE, "Ya hay páginas en el organizador.\n\n"
                                                      "Sí = reemplazarlas por las de la lista\n"
                                                      "No = agregar las de la lista al final", parent=self.raiz)
            if r is None:
                return
            reemplazar = r
        paginas = self._paginas_de_rutas(rutas)
        if reemplazar:
            self.grilla.cargar(paginas, conservar_historial=bool(self.grilla.paginas))
        else:
            self.grilla.agregar(paginas)
        self._log(f"Organizador: {len(paginas)} página(s) de {len(rutas)} archivo(s).", "ok")

    def org_en_blanco(self):
        """Inserta una hoja en blanco (del tamaño de la página vecina) después de la última seleccionada."""
        if self.hilo_trabajo:
            return
        g = self.grilla
        sel = sorted(g.sel)
        pos = sel[-1] + 1 if sel else len(g.paginas)
        ref = g.paginas[pos - 1] if 0 < pos <= len(g.paginas) else (g.paginas[0] if g.paginas else None)
        ancho, alto = 595.0, 842.0
        if ref is not None:
            try:
                with m.CANDADO_PDF:
                    pagina = self.servicio._doc(ref[0])[ref[1]]
                    ancho, alto = pagina.rect.width, pagina.rect.height
                if ref[2] % 180:
                    ancho, alto = alto, ancho
            except Exception:
                ancho, alto = 595.0, 842.0
        os.makedirs(CARPETA_PREVIAS, exist_ok=True)
        ruta = os.path.join(CARPETA_PREVIAS, f"en_blanco_{self._sesion}_{int(round(ancho))}x{int(round(alto))}.pdf")
        if not os.path.isfile(ruta):
            with m.CANDADO_PDF:
                d = m.pymupdf.open()
                d.new_page(width=ancho, height=alto)
                d.save(ruta)
                d.close()
        g.insertar(pos, [(ruta, 0, 0)])

    def org_agregar(self):
        if self.hilo_trabajo:
            return
        rutas = self._pedir_archivos("Elige los PDF o imágenes para agregar al organizador")
        if rutas:
            self.grilla.agregar(self._paginas_de_rutas(rutas))

    def _org_soltar(self, evento):
        if not self.hilo_trabajo:
            self.grilla.agregar(self._paginas_de_rutas(self._rutas_soltadas(evento)))

    def org_ver(self, idx=None):
        from grilla_paginas import VisorPaginas

        g = self.grilla
        if not g.paginas:
            return
        if idx is None:
            idx = min(g.sel) if g.sel else 0

        def al_rotar(i, grados):
            if i < len(g.paginas):
                g._guardar_historial()
                ruta, num, rot = g.paginas[i]
                g.paginas[i] = (ruta, num, (rot + grados) % 360)
                g._cambio()

        VisorPaginas(self.raiz, self.servicio, g.paginas, idx, titulo="Vista previa del resultado",
                     al_rotar=al_rotar)

    def iniciar_organizar(self):
        g = self.grilla
        paginas = g.seleccionadas() if self.var_org_solo_sel.get() else list(g.paginas)
        if not paginas:
            messagebox.showinfo(APP_NOMBRE, "No hay páginas para guardar." if not self.var_org_solo_sel.get()
                                else "No hay páginas seleccionadas.", parent=self.raiz)
            return
        formato = FORMATO_POR_NOMBRE.get(self.var_org_formato.get(), "pdf")
        nombre_fmt = {"pdf": "PDF", "word": f"Word ({self._ext('word')})", "excel": "Excel"}[formato]
        aviso = (f"Así se guardará: {len(paginas)} página(s) en {nombre_fmt}, en este orden y con "
                 "estas rotaciones. Las imágenes conservan su calidad original."
                 + (" Opciones de Word y Excel: las de la pestaña 1." if formato != "pdf" else ""))
        self._con_vista_previa(paginas, aviso, lambda: self._organizar_destino_y_lanzar(paginas, formato))

    def _organizar_destino_y_lanzar(self, paginas, formato):
        destino = self._pedir_destino_archivo(formato, "Paginas_organizadas")
        if not destino:
            return
        indices = {}
        lista = [(indices.setdefault(r, len(indices)), n, rot) for r, n, rot in paginas]
        fuentes = list(indices)
        if os.path.normcase(destino) in {os.path.normcase(f) for f in fuentes}:
            messagebox.showwarning(APP_NOMBRE, "No puedes guardar encima de uno de los archivos que estás "
                                               "usando. Elige otro nombre.", parent=self.raiz)
            return
        opciones = {"accion": "organizar", "paginas": lista, "fuentes": fuentes, "formato": formato,
                    "destino": destino, "optimizar": True, "texto_excel": self.var_texto_excel.get(),
                    "ia_tablas": self.var_ia_tablas.get(), "carpeta_resultado": os.path.dirname(destino),
                    **self._opciones_salida()}
        self._lanzar(opciones, f"Guardando {len(lista)} página(s) organizadas ({self.var_org_formato.get()})")

    # ================================================================== PESTAÑA 3: DIVIDIR / EXTRAER
    def _pestana_dividir(self):
        from grilla_paginas import GrillaPaginas

        self.div_ruta, self.div_total, self.div_toc, self.div_marcas = None, 0, [], {}
        self._div_pendiente = None
        pest = ttk.Frame(self.cuaderno, padding=(0, 8, 0, 4))
        self.cuaderno.add(pest, text="  3 · Dividir / Extraer  ")
        pest.columnconfigure(0, weight=1)
        pest.rowconfigure(0, weight=1)

        izq = self._tarjeta(pest, padding=8)
        izq.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        izq.columnconfigure(0, weight=1)
        izq.rowconfigure(1, weight=1)
        arriba = ttk.Frame(izq, style="Tarjeta.TFrame")
        arriba.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        botones_div = ttk.Frame(arriba, style="Tarjeta.TFrame")
        botones_div.pack(side="top", fill="x")
        b1 = ttk.Button(botones_div, text="Elegir PDF…", command=self.div_elegir)
        b1.pack(side="left")
        b2 = ttk.Button(botones_div, text="⬅ Desde la lista", command=self.div_desde_lista)
        b2.pack(side="left", padx=6)
        b4 = ttk.Button(botones_div, text="✕ Quitar archivo", command=self.div_quitar)
        b4.pack(side="right")
        self.bloqueables.append(b4)
        b3 = ttk.Button(botones_div, text="Ver en grande", command=lambda: self.div_ver())
        b3.pack(side="left")
        self.bloqueables += [b1, b2, b3]
        self.var_div_info = tk.StringVar(value="Ningún documento elegido.")
        ttk.Label(arriba, textvariable=self.var_div_info, style="Suave.TLabel").pack(side="bottom", anchor="w",
                                                                                  pady=(6, 0))

        self.div_grilla = GrillaPaginas(
            izq, self.servicio, editable=False, tamano="Pequeñas", al_abrir=self.div_ver,
            al_clic=self._div_clic, etiqueta=self._div_etiqueta,
            texto_vacio="✂\n\nElige el documento que quieres dividir.\n"
                        "Verás aquí cómo quedará repartido antes de guardar.")
        self.div_grilla.grid(row=1, column=0, sticky="nsew")
        self._registrar_drop((self.div_grilla.canvas,), self._div_soltar)

        der = ttk.Frame(pest, style="Tarjeta.TFrame", padding=(14, 10, 14, 10))
        der.grid(row=0, column=1, sticky="nsew")
        der.columnconfigure(1, weight=1)
        ttk.Label(der, text="¿Cómo quieres dividirlo?", style="Titulo.TLabel").grid(row=0, column=0, columnspan=3,
                                                                                   sticky="w", pady=(0, 4))
        self.var_div_modo = tk.StringVar(value="cada_n")
        self.var_div_valores = {
            "cada_n": tk.StringVar(value="5"), "despues_de": tk.StringVar(value=""),
            "rangos": tk.StringVar(value=""), "extraer": tk.StringVar(value=""),
            "marcadores": tk.StringVar(value="1"), "tamano": tk.StringVar(value="10"),
        }
        filas = (
            ("cada_pagina", "Una página por archivo", None, ""),
            ("cada_n", "Cada", "cada_n", "páginas"),
            ("despues_de", "Cortar después de:", "despues_de", ""),
            ("rangos", "Un archivo por rango:", "rangos", ""),
            ("extraer", "Extraer a un solo archivo:", "extraer", ""),
            ("marcadores", "Por capítulos, nivel", "marcadores", ""),
            ("tamano", "Partes de máximo", "tamano", "MB"),
        )
        fila = 1
        for modo, texto, var, sufijo in filas:
            rb = ttk.Radiobutton(der, text=texto, value=modo, variable=self.var_div_modo,
                                 command=self.div_programar)
            rb.grid(row=fila, column=0, sticky="w", pady=3)
            self.bloqueables.append(rb)
            if var:
                corto = modo in ("cada_n", "marcadores", "tamano")
                celda = ttk.Frame(der, style="Tarjeta.TFrame")
                celda.grid(row=fila, column=1, columnspan=2, sticky="w" if corto else "ew", padx=(4, 0))
                ent = ttk.Entry(celda, textvariable=self.var_div_valores[var], width=6 if corto else 18)
                ent.pack(side="left", fill="x", expand=not corto)
                ent.bind("<FocusIn>", lambda e, mo=modo: (self.var_div_modo.set(mo), self.div_programar()))
                self.var_div_valores[var].trace_add("write", lambda *a: self.div_programar())
                self.bloqueables.append(ent)
                if sufijo:
                    ttk.Label(celda, text=sufijo, style="Tarjeta.TLabel").pack(side="left", padx=(6, 0))
            fila += 1
        ttk.Label(der, text="Rangos: 1-3, 5, 8-  (8- = hasta el final). En «Cortar después» y «Extraer» "
                            "también puedes hacer clic en las miniaturas.", style="Suave.TLabel",
                  wraplength=300, justify="left").grid(row=fila, column=0, columnspan=3, sticky="w", pady=(4, 6))
        fila += 1
        ttk.Separator(der).grid(row=fila, column=0, columnspan=3, sticky="ew", pady=6)
        fila += 1
        ttk.Label(der, text="Vista previa del resultado", style="Titulo.TLabel").grid(
            row=fila, column=0, columnspan=3, sticky="w")
        fila += 1
        self.lbl_div_resumen = ttk.Label(der, text="", style="Suave.TLabel", wraplength=300, justify="left")
        self.lbl_div_resumen.grid(row=fila, column=0, columnspan=3, sticky="w", pady=(2, 4))
        fila += 1
        marco = ttk.Frame(der, style="Tarjeta.TFrame")
        marco.grid(row=fila, column=0, columnspan=3, sticky="nsew")
        der.rowconfigure(fila, weight=1)
        marco.columnconfigure(0, weight=1)
        marco.rowconfigure(0, weight=1)
        self.lb_div = tk.Listbox(marco, height=6, width=42, font=_fuente("Segoe UI", 9), relief="flat",
                                 highlightthickness=1, highlightcolor="#D0D7E2", activestyle="none")
        sb = ttk.Scrollbar(marco, orient="vertical", command=self.lb_div.yview)
        self.lb_div.configure(yscrollcommand=sb.set)
        self.lb_div.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.div_actualizar()

    def div_elegir(self):
        rutas = self._pedir_archivos("Elige el documento que quieres dividir", multiple=False)
        if rutas:
            self.div_cargar(rutas[0])

    def div_quitar(self):
        """Quita el documento cargado (por ejemplo, si se arrastró uno equivocado)."""
        if self.hilo_trabajo or not self.div_ruta:
            return
        nombre = os.path.basename(self.div_ruta)
        self.div_ruta, self.div_total, self.div_toc, self.div_marcas = None, 0, [], {}
        self.var_div_info.set("Ningún documento elegido.")
        self.div_grilla.cargar([])
        self.div_actualizar()
        self._log(f"Se quitó «{nombre}» de la pestaña Dividir (el archivo no se borró).", "info")

    def div_desde_lista(self):
        sel = self.arbol.selection() or self.arbol.get_children()[:1]
        if not sel:
            messagebox.showinfo(APP_NOMBRE, "La lista de la pestaña 1 está vacía.", parent=self.raiz)
            return
        self.div_cargar(self.items[sel[0]]["ruta"])

    def _div_soltar(self, evento):
        rutas = [r for r in self.raiz.tk.splitlist(evento.data) if os.path.isfile(r)]
        if rutas and not self.hilo_trabajo:
            self.div_cargar(rutas[0])

    def div_cargar(self, ruta):
        if self.hilo_trabajo:
            return
        self.raiz.config(cursor="watch")
        self.raiz.update_idletasks()
        try:
            total, toc = m.info_pdf(ruta)
        except ArchivoInvalido as e:
            self.raiz.config(cursor="")
            messagebox.showwarning(APP_NOMBRE, f"No se puede usar «{os.path.basename(ruta)}»: {e}.", parent=self.raiz)
            return
        self.raiz.config(cursor="")
        self.div_ruta, self.div_total, self.div_toc = ruta, total, toc
        niveles = sorted({e[0] for e in toc})
        info = f"{os.path.basename(ruta)}  ·  {total} página(s)  ·  {tamano_legible(m._peso(ruta))}"
        info += f"  ·  índice: {len(toc)} marcadores (niveles {', '.join(map(str, niveles))})" if toc else "  ·  sin índice"
        self.var_div_info.set(info)
        self.div_grilla.cargar([(ruta, k, 0) for k in range(total)])
        self.div_actualizar()

    def _div_clic(self, idx):
        modo = self.var_div_modo.get()
        if modo not in ("despues_de", "extraer") or not self.div_total:
            return
        var = self.var_div_valores[modo]
        numeros = numeros_de_texto(var.get(), self.div_total)
        numeros ^= {idx + 1}
        if modo == "despues_de":
            numeros.discard(self.div_total)
        var.set(numeros_a_texto(numeros))

    def _div_etiqueta(self, idx):
        if not self.div_marcas:
            return None
        valor = self.div_marcas.get(idx)
        if valor is None:
            return ("", None) if self.var_div_modo.get() == "extraer" else None
        return valor

    def div_programar(self):
        if self._div_pendiente:
            self.raiz.after_cancel(self._div_pendiente)
        self._div_pendiente = self.raiz.after(250, self.div_actualizar)

    def _div_plan(self):
        """Devuelve (plan, mensaje_error). En modo tamaño el plan es None."""
        modo = self.var_div_modo.get()
        if modo == "tamano":
            return None, None
        valor = self.var_div_valores.get(modo, tk.StringVar()).get()
        try:
            return m.planificar_division(self.div_total, modo, valor, self.div_toc), None
        except ValueError as e:
            return [], str(e)

    def div_actualizar(self):
        from grilla_paginas import COLORES_PARTES

        self._div_pendiente = None
        self.lb_div.delete(0, "end")
        self.div_marcas = {}
        if not self.div_ruta:
            self.lbl_div_resumen.configure(text="Elige un PDF para ver cómo quedará.", style="Suave.TLabel")
            self.div_grilla.redibujar()
            return
        modo = self.var_div_modo.get()
        base = m.nombre_seguro(os.path.splitext(os.path.basename(self.div_ruta))[0], 60)
        if modo == "tamano":
            try:
                mb = float(self.var_div_valores["tamano"].get().replace(",", "."))
                if mb <= 0:
                    raise ValueError
                aprox = max(1, math.ceil(m._peso(self.div_ruta) / (mb * 1048576)))
                self.lbl_div_resumen.configure(
                    text=f"Unos {aprox} archivo(s) de hasta {mb:g} MB cada uno. El reparto exacto de páginas "
                         "se calcula al dividir.", style="Suave.TLabel")
            except ValueError:
                self.lbl_div_resumen.configure(text="Escribe el tamaño máximo en MB, por ejemplo: 10",
                                               style="Error.TLabel")
            self.div_grilla.redibujar()
            return
        plan, error = self._div_plan()
        if error:
            self.lbl_div_resumen.configure(text="⚠ " + error, style="Error.TLabel")
            self.div_grilla.redibujar()
            return
        extraer = modo == "extraer"
        for k, (sufijo, tramos) in enumerate(plan):
            texto, n = describir_tramos(tramos)
            if k < 1000:
                self.lb_div.insert("end", f"{base}_{sufijo}.pdf  —  {texto}  ({n})")
            color = COLORES_PARTES[k % len(COLORES_PARTES)]
            for a, b in tramos:
                for i in range(a, b + 1):
                    self.div_marcas[i] = ("Se extrae" if extraer else f"Archivo {k + 1}", color)
        if len(plan) > 1000:
            self.lb_div.insert("end", f"… y {len(plan) - 1000} más")
        resumen = (f"Se creará 1 archivo con {len(self.div_marcas)} página(s)." if extraer else
                   f"Se crearán {len(plan)} archivo(s).")
        self.lbl_div_resumen.configure(text=resumen + " Los colores de las miniaturas muestran a qué archivo "
                                                      "va cada página.", style="Suave.TLabel")
        self.div_grilla.redibujar()

    def div_ver(self, idx=None):
        from grilla_paginas import VisorPaginas

        if not self.div_ruta:
            return
        if idx is None:
            idx = min(self.div_grilla.sel) if self.div_grilla.sel else 0
        VisorPaginas(self.raiz, self.servicio, self.div_grilla.paginas, idx,
                     titulo=f"Vista previa — {os.path.basename(self.div_ruta)}")

    def iniciar_dividir(self):
        if not self.div_ruta:
            messagebox.showinfo(APP_NOMBRE, "Primero elige el documento que quieres dividir.", parent=self.raiz)
            return
        modo = self.var_div_modo.get()
        valor = self.var_div_valores.get(modo, tk.StringVar()).get()
        plan, error = self._div_plan()
        if error:
            messagebox.showwarning(APP_NOMBRE, error, parent=self.raiz)
            return
        if modo == "tamano":
            try:
                if float(valor.replace(",", ".")) <= 0:
                    raise ValueError
            except ValueError:
                messagebox.showwarning(APP_NOMBRE, "Escribe el tamaño máximo en MB, por ejemplo: 10", parent=self.raiz)
                return
        if plan:
            paginas = [(self.div_ruta, i, 0) for _, tramos in plan for a, b in tramos for i in range(a, b + 1)]
            aviso = (f"Se creará 1 archivo con estas {len(paginas)} páginas." if modo == "extraer" else
                     f"Se crearán {len(plan)} archivo(s) con estas páginas, en este orden "
                     "(los colores en la pestaña Dividir muestran a qué archivo va cada una).")
        else:
            paginas = [(self.div_ruta, i, 0) for i in range(self.div_total)]
            aviso = f"Se dividirá en partes de hasta {valor} MB."
        self._con_vista_previa(paginas, aviso, lambda: self._dividir_destino_y_lanzar(plan, modo, valor))

    def _dividir_destino_y_lanzar(self, plan, modo, valor):
        carpeta = self._pedir_carpeta("Elige la carpeta donde se guardarán las partes",
                                      inicial=os.path.dirname(self.div_ruta))
        if not carpeta:
            return
        reemplazar = False
        if plan:
            base = m.nombre_seguro(os.path.splitext(os.path.basename(self.div_ruta))[0], 60)
            reemplazar = self._preguntar_reemplazo(carpeta, [f"{base}_{s}.pdf" for s, _ in plan])
            if reemplazar is None:
                return
        opciones = {"accion": "dividir", "ruta": self.div_ruta, "modo": modo, "valor": valor,
                    "destino": carpeta, "reemplazar": reemplazar, "carpeta_resultado": carpeta}
        self._lanzar(opciones, f"Dividiendo {os.path.basename(self.div_ruta)}")

    # ================================================================== PESTAÑA 4: EDITAR Y MARCAR
    def _pestana_editar(self):
        from editor_pdf import EditorPDF

        pest = ttk.Frame(self.cuaderno, padding=(0, 8, 0, 4))
        self.cuaderno.add(pest, text="  4 · Editar y marcar  ")
        self.editor = EditorPDF(pest, self)
        self.editor.pack(fill="both", expand=True)
        self.bloqueables += self.editor.controles

    def iniciar_editar(self):
        ed = self.editor
        ed._confirmar_entrada()
        if not ed.ruta:
            messagebox.showinfo(APP_NOMBRE, "Primero abre el documento que quieres modificar o marcar.",
                                parent=self.raiz)
            return
        if not ed.ediciones:
            messagebox.showinfo(APP_NOMBRE, "Todavía no hiciste ningún cambio en el documento.\n\nElige una "
                                            "herramienta a la izquierda (texto, ✓, resaltar, firma…) y haz clic "
                                            "sobre la página.", parent=self.raiz)
            return
        ruta, ediciones, n = ed.ruta, ed.ediciones_para_guardar(), len(ed.tamanos)

        def continuar():
            self._editar_destino_y_lanzar(ruta, ediciones)

        if not self.var_previa.get():
            continuar()
            return
        tmp = self._ruta_previa("edicion")

        def preparar():
            with m.CANDADO_PDF:
                m.aplicar_ediciones(ruta, ediciones, tmp)
            return tmp

        def listo(_r, error):
            if error is not None:
                messagebox.showerror(APP_NOMBRE, f"No se pudo preparar la vista previa:\n{error}", parent=self.raiz)
                return
            tapados = any(e["tipo"] in ("tapar", "cambiar") for e in ediciones)
            aviso = (f"Así quedará tu documento con los cambios ({n} página(s)). "
                     + ("Lo que tapaste o cambiaste se elimina de verdad del PDF (no solo se cubre). " if tapados else "")
                     + "Tu archivo original no se modifica, salvo que elijas guardar encima.")
            self._con_vista_previa([(tmp, k, 0) for k in range(n)], aviso, continuar)

        self.en_segundo_plano(preparar, listo, "Preparando la vista previa…")

    def _editar_destino_y_lanzar(self, ruta, ediciones):
        base = os.path.splitext(os.path.basename(ruta))[0]
        destino = self._pedir_destino_archivo("pdf", base + "_editado", con_fecha=False,
                                              carpeta=os.path.dirname(ruta))
        if not destino:
            return
        opciones = {"accion": "editar", "ruta": ruta, "ediciones": ediciones, "destino": destino,
                    "carpeta_resultado": os.path.dirname(destino)}
        self._lanzar(opciones, f"Guardando los cambios de «{os.path.basename(ruta)}»")

    # ================================================================== PESTAÑA 5: HERRAMIENTAS
    def _pestana_herramientas(self):
        pest = ttk.Frame(self.cuaderno, padding=(0, 8, 0, 4))
        self.cuaderno.add(pest, text="  5 · Herramientas  ")
        pest.columnconfigure(1, weight=1)
        pest.rowconfigure(0, weight=1)

        menu = self._tarjeta(pest, padding=8)
        menu.grid(row=0, column=0, sticky="ns", padx=(0, 10))
        ttk.Label(menu, text="Elige qué hacer:", style="Titulo.TLabel").grid(row=0, column=0, columnspan=2,
                                                                            sticky="w", padx=4, pady=(0, 6))
        claves = [c for c, _, _ in HERRAMIENTAS_PDF]
        self.colores_pers, self._ultimo_color = {}, {}
        self.var_herr = tk.StringVar(value=self.cfg.get("herramienta") if self.cfg.get("herramienta") in claves
                                     else "comprimir")
        for k, (clave, titulo, desc) in enumerate(HERRAMIENTAS_PDF):
            rb = tk.Radiobutton(menu, text=titulo, value=clave, variable=self.var_herr, indicatoron=False,
                                anchor="w", font=_fuente("Segoe UI", 10), bg="#F7F9FC", selectcolor="#DCEBFA",
                                activebackground="#EEF3FA", relief="flat", bd=0, padx=10, pady=3, width=17,
                                cursor="hand2", command=self._herr_cambio)
            rb.grid(row=1 + k // 2, column=k % 2, sticky="ew", padx=2, pady=2)
            Ayuda(rb, desc if len(desc) < 90 else desc[:desc.find(".", 40) + 1] or desc)
            self.bloqueables.append(rb)

        cuerpo = self._tarjeta(pest, padding=(16, 10, 16, 10))
        cuerpo.grid(row=0, column=1, sticky="nsew")
        cuerpo.columnconfigure(0, weight=1)
        cuerpo.rowconfigure(2, weight=1)
        self.lbl_herr_titulo = ttk.Label(cuerpo, text="", style="Titulo.TLabel", font=_fuente("Segoe UI Semibold", 13))
        self.lbl_herr_titulo.grid(row=0, column=0, sticky="w")
        self.lbl_herr_desc = ttk.Label(cuerpo, text="", style="Suave.TLabel", wraplength=640, justify="left")
        self.lbl_herr_desc.grid(row=1, column=0, sticky="w", pady=(2, 8))

        # ---- lista de archivos (todas las herramientas menos «alternar»)
        self.herr_rutas = []
        lista = ttk.Frame(cuerpo, style="Tarjeta.TFrame")
        lista.grid(row=2, column=0, sticky="nsew")
        lista.columnconfigure(0, weight=1)
        lista.rowconfigure(1, weight=1)
        self.frm_herr_lista = lista
        barra = ttk.Frame(lista, style="Tarjeta.TFrame")
        barra.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        for texto, cmd, ayuda, lado in (
                ("+ Archivos…", self.herr_agregar, "Elegir los PDF (o documentos) a procesar", "left"),
                ("⇩ Desde la lista", self.herr_desde_lista, "Usar los archivos de la pestaña 1", "left"),
                ("Ver", self.herr_ver, "Vista previa del archivo seleccionado (o doble clic)", "left"),
                ("Vaciar", self.herr_vaciar, "Vaciar la lista (no borra tus archivos)", "right"),
                ("✕ Quitar", self.herr_quitar, "Quitar los seleccionados de la lista (Supr)", "right")):
            b = ttk.Button(barra, text=texto, command=cmd)
            b.pack(side=lado, padx=(0, 5))
            Ayuda(b, ayuda)
            self.bloqueables.append(b)
        self.lb_herr = tk.Listbox(lista, selectmode="extended", font=_fuente("Segoe UI", 10), relief="flat", height=4,
                                  highlightthickness=1, highlightcolor="#D0D7E2", highlightbackground="#D0D7E2",
                                  activestyle="none", selectbackground="#DCEBFA", selectforeground="#1F2937")
        sb = ttk.Scrollbar(lista, orient="vertical", command=self.lb_herr.yview)
        self.lb_herr.configure(yscrollcommand=sb.set)
        self.lb_herr.grid(row=1, column=0, sticky="nsew")
        sb.grid(row=1, column=1, sticky="ns")
        self.lbl_herr_vacio = tk.Label(self.lb_herr, bg="white", fg=COLOR_TEXTO_SUAVE, font=_fuente("Segoe UI", 11),
                                       justify="center",
                                       text="Agrega aquí los archivos: «+ Archivos…», «⇩ Desde la lista»"
                                            + (" o arrástralos." if self.dnd_tipo else "."))
        self.lb_herr.bind("<Delete>", lambda e: self.herr_quitar())
        self.lb_herr.bind("<Double-1>", lambda e: self.herr_ver())
        self.var_herr_total = tk.StringVar(value="")
        ttk.Label(lista, textvariable=self.var_herr_total, style="Suave.TLabel").grid(row=2, column=0, sticky="w",
                                                                                     pady=(4, 0))
        self._registrar_drop((self.lb_herr, self.lbl_herr_vacio), self._herr_soltar)

        # ---- paneles con dos archivos (reemplazan a la lista)
        self.frm_alt = ttk.Frame(cuerpo, style="Tarjeta.TFrame")
        self.frm_alt.grid(row=2, column=0, sticky="nsew")
        self._panel_alternar(self.frm_alt)
        self.frm_comp = ttk.Frame(cuerpo, style="Tarjeta.TFrame")
        self.frm_comp.grid(row=2, column=0, sticky="nsew")
        self._panel_comparar(self.frm_comp)

        # ---- opciones de cada herramienta
        self.frm_herr_opc = ttk.Frame(cuerpo, style="Tarjeta.TFrame")
        self.frm_herr_opc.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self.paneles_herr = {}
        for clave in claves:
            marco = ttk.Frame(self.frm_herr_opc, style="Tarjeta.TFrame")
            marco.grid(row=0, column=0, sticky="ew")
            self.paneles_herr[clave] = marco
            constructor = getattr(self, f"_opciones_{clave}", None)
            if constructor:
                constructor(marco)
        self._herr_lista_cambio()
        self._herr_cambio()

    # ---------------- opciones de cada herramienta
    def _fila(self, padre, fila, texto):
        ttk.Label(padre, text=texto, style="Tarjeta.TLabel").grid(row=fila, column=0, sticky="w", pady=3,
                                                                 padx=(0, 10))

    def _registrar(self, *widgets):
        self.bloqueables += list(widgets)
        return widgets[0] if len(widgets) == 1 else widgets

    def _opciones_comprimir(self, p):
        self.var_comp_nivel = tk.StringVar(value=self.cfg.get("compresion_v2", "baja"))
        for i, (valor, texto) in enumerate((
                ("baja", "Sin pérdida (recomendado) — mismas imágenes y misma calidad; solo optimiza el archivo"),
                ("recomendada", "Equilibrada — BAJA la calidad de las fotos a 150 ppp: mucho más liviano"),
                ("extrema", "Máxima — BAJA bastante la calidad de las fotos (96 ppp): se nota al imprimir"))):
            self._registrar(ttk.Radiobutton(p, text=texto, value=valor, variable=self.var_comp_nivel)).grid(
                row=i, column=0, sticky="w", pady=2)
        ttk.Label(p, text="Antes de guardar verás el primer archivo ya comprimido y cuánto pesará, para revisar la "
                          "nitidez con zoom. Si no se puede achicar, se guarda igual que el original (nunca más "
                          "pesado ni peor).", style="Suave.TLabel", wraplength=620, justify="left").grid(
            row=3, column=0, sticky="w", pady=(6, 0))

    def _opciones_proteger(self, p):
        self.var_clave1, self.var_clave2 = tk.StringVar(), tk.StringVar()
        self.var_perm_imprimir = tk.BooleanVar(value=True)
        self.var_perm_copiar = tk.BooleanVar(value=True)
        self.var_ver_clave = tk.BooleanVar(value=False)
        self._fila(p, 0, "Contraseña:")
        e1 = self._registrar(ttk.Entry(p, textvariable=self.var_clave1, show="•", width=28))
        e1.grid(row=0, column=1, sticky="w")
        self._fila(p, 1, "Repítela:")
        e2 = self._registrar(ttk.Entry(p, textvariable=self.var_clave2, show="•", width=28))
        e2.grid(row=1, column=1, sticky="w")

        def mostrar():
            for e in (e1, e2):
                e.configure(show="" if self.var_ver_clave.get() else "•")
        self._registrar(ttk.Checkbutton(p, text="Mostrar", variable=self.var_ver_clave, command=mostrar)).grid(
            row=0, column=2, sticky="w", padx=8)
        self._registrar(ttk.Checkbutton(p, text="Permitir imprimir", variable=self.var_perm_imprimir)).grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self._registrar(ttk.Checkbutton(p, text="Permitir copiar el texto", variable=self.var_perm_copiar)).grid(
            row=3, column=0, columnspan=3, sticky="w")
        ttk.Label(p, text="Se usa cifrado AES de 256 bits. Guarda bien la contraseña: si la olvidas no se puede "
                          "recuperar el contenido.", style="Suave.TLabel", wraplength=620, justify="left").grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(6, 0))

    def _opciones_desbloquear(self, p):
        self.var_clave_abrir = tk.StringVar()
        self._fila(p, 0, "Contraseña actual:")
        self._registrar(ttk.Entry(p, textvariable=self.var_clave_abrir, show="•", width=28)).grid(
            row=0, column=1, sticky="w")
        ttk.Label(p, text="Si el PDF se abre sin contraseña y solo tiene restricciones (no deja imprimir o copiar), "
                          "deja el campo vacío.", style="Suave.TLabel", wraplength=620, justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def _combo_color(self, p, var, clave, ancho=11):
        cb = ttk.Combobox(p, textvariable=var, values=list(COLORES_MARCA) + ["Otro color…"], state="readonly",
                          width=ancho)
        self._ultimo_color[clave] = var.get()

        def elegido(_e=None):
            if var.get() != "Otro color…":
                self._ultimo_color[clave] = var.get()
                return
            from tkinter import colorchooser
            previo = self.colores_pers.get(clave)
            res = colorchooser.askcolor(color="#%02x%02x%02x" % tuple(int(c * 255) for c in previo) if previo else None,
                                        parent=self.raiz, title="Elige un color")
            if res and res[0]:
                self.colores_pers[clave] = tuple(round(c / 255, 4) for c in res[0])
                var.set("Color " + str(res[1]).upper())
                self._ultimo_color[clave] = var.get()
            else:
                var.set(self._ultimo_color.get(clave, "Negro"))
        cb.bind("<<ComboboxSelected>>", elegido)
        return cb

    def _leer_color(self, var, clave):
        v = var.get()
        return COLORES_MARCA.get(v) or self.colores_pers.get(clave, (0, 0, 0))

    def _opciones_numerar(self, p):
        fuentes = h2.fuentes_disponibles()
        self.var_num_formato = tk.StringVar(value=self.cfg.get("num_formato", FORMATOS_NUMERO[0]))
        self.var_num_pos = tk.StringVar(value=self.cfg.get("num_posicion", "Abajo, al centro"))
        self.var_num_inicio = tk.IntVar(value=1)
        self.var_num_tamano = tk.IntVar(value=int(self.cfg.get("num_tamano", 10)))
        self.var_num_margen = tk.IntVar(value=int(self.cfg.get("num_margen", 9)))
        self.var_num_omitir = tk.BooleanVar(value=False)
        self.var_num_fuente = tk.StringVar(value=self.cfg.get("num_fuente", fuentes[0]))
        if self.var_num_fuente.get() not in fuentes:
            self.var_num_fuente.set(fuentes[0])
        self.var_num_neg = tk.BooleanVar(value=bool(self.cfg.get("num_neg", False)))
        self.var_num_cur = tk.BooleanVar(value=False)
        self.var_num_color = tk.StringVar(value=self.cfg.get("num_color", "Negro"))
        if self.var_num_color.get() not in COLORES_MARCA:
            self.var_num_color.set("Negro")
        self._fila(p, 0, "Formato:")
        self._registrar(ttk.Combobox(p, textvariable=self.var_num_formato, values=FORMATOS_NUMERO, width=24)).grid(
            row=0, column=1, sticky="w")
        ttk.Label(p, text="{n} = número, {total} = total de páginas", style="Suave.TLabel").grid(
            row=0, column=2, columnspan=3, sticky="w", padx=8)
        self._fila(p, 1, "Posición:")
        self._registrar(ttk.Combobox(p, textvariable=self.var_num_pos, values=list(POSICIONES_NUMERO),
                                     state="readonly", width=24)).grid(row=1, column=1, sticky="w")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=1, column=2, columnspan=3, sticky="w", padx=(8, 0))
        ttk.Label(fila, text="Margen del borde (mm):", style="Tarjeta.TLabel").pack(side="left")
        self._registrar(ttk.Spinbox(fila, from_=0, to=100, textvariable=self.var_num_margen, width=4)).pack(
            side="left", padx=(4, 0))
        self._fila(p, 2, "Empezar en:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=2, column=1, columnspan=4, sticky="w")
        self._registrar(ttk.Spinbox(fila, from_=0, to=99999, textvariable=self.var_num_inicio, width=6)).pack(side="left")
        ttk.Label(fila, text="   Tamaño de letra:", style="Tarjeta.TLabel").pack(side="left")
        self._registrar(ttk.Spinbox(fila, from_=5, to=60, textvariable=self.var_num_tamano, width=4)).pack(side="left",
                                                                                                         padx=(4, 0))
        self._fila(p, 3, "Letra:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=3, column=1, columnspan=4, sticky="w")
        self._registrar(ttk.Combobox(fila, textvariable=self.var_num_fuente, values=fuentes, state="readonly",
                                     width=22)).pack(side="left")
        self._registrar(ttk.Checkbutton(fila, text="Negrita", variable=self.var_num_neg)).pack(side="left", padx=(8, 0))
        self._registrar(ttk.Checkbutton(fila, text="Cursiva", variable=self.var_num_cur)).pack(side="left", padx=(8, 0))
        ttk.Label(fila, text="   Color:", style="Tarjeta.TLabel").pack(side="left")
        self._registrar(self._combo_color(fila, self.var_num_color, "num", 11)).pack(side="left", padx=(4, 0))
        self._registrar(ttk.Checkbutton(p, text="No numerar la primera página (portada)",
                                        variable=self.var_num_omitir)).grid(row=4, column=0, columnspan=5, sticky="w",
                                                                            pady=(6, 0))

    def _opciones_marca(self, p):
        fuentes = h2.fuentes_disponibles()
        self.var_marca_tipo = tk.StringVar(value="texto")
        self.var_marca_texto = tk.StringVar(value=self.cfg.get("marca_texto", "CONFIDENCIAL"))
        self.var_marca_fuente = tk.StringVar(value=self.cfg.get("marca_fuente", fuentes[0]))
        if self.var_marca_fuente.get() not in fuentes:
            self.var_marca_fuente.set(fuentes[0])
        self.var_marca_neg = tk.BooleanVar(value=bool(self.cfg.get("marca_neg", True)))
        self.var_marca_cur = tk.BooleanVar(value=False)
        self.var_marca_vectorial = tk.BooleanVar(value=False)   # por omisión: texto como imagen (se ve igual en todos los visores)
        self.var_marca_tamano = tk.IntVar(value=60)
        self.var_marca_opacidad = tk.IntVar(value=20)
        self.var_marca_color = tk.StringVar(value="Rojo")
        self.var_marca_imagen = tk.StringVar(value="")
        self.var_marca_ancho = tk.IntVar(value=50)
        self.var_marca_pos = tk.StringVar(value=self.cfg.get("marca_pos", "Centro"))
        if self.var_marca_pos.get() not in POSICIONES_MARCA:
            self.var_marca_pos.set("Centro")
        self.var_marca_angulo = tk.IntVar(value=int(self.cfg.get("marca_angulo", 45)))
        self.var_marca_encima = tk.StringVar(value="encima")
        self.var_marca_paginas = tk.StringVar(value="")
        self._fila(p, 0, "La marca es:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=0, column=1, sticky="w")
        for texto, valor in (("Un texto", "texto"), ("Una imagen (logo, sello…)", "imagen")):
            self._registrar(ttk.Radiobutton(fila, text=texto, value=valor, variable=self.var_marca_tipo,
                                            command=self._marca_tipo_cambio)).pack(side="left", padx=(0, 14))
        # ---- texto
        self.frm_marca_texto = ttk.Frame(p, style="Tarjeta.TFrame")
        self.frm_marca_texto.grid(row=1, column=0, columnspan=2, sticky="w")
        ft = self.frm_marca_texto
        self._fila(ft, 0, "Texto:")
        self._registrar(ttk.Entry(ft, textvariable=self.var_marca_texto, width=36)).grid(row=0, column=1, sticky="w")
        self._fila(ft, 1, "Letra:")
        fila = ttk.Frame(ft, style="Tarjeta.TFrame")
        fila.grid(row=1, column=1, sticky="w")
        self._registrar(ttk.Combobox(fila, textvariable=self.var_marca_fuente, values=fuentes, state="readonly",
                                     width=22)).pack(side="left")
        self._registrar(ttk.Checkbutton(fila, text="Negrita", variable=self.var_marca_neg)).pack(side="left", padx=(8, 0))
        self._registrar(ttk.Checkbutton(fila, text="Cursiva", variable=self.var_marca_cur)).pack(side="left", padx=(8, 0))
        self._fila(ft, 2, "Tamaño y color:")
        fila = ttk.Frame(ft, style="Tarjeta.TFrame")
        fila.grid(row=2, column=1, sticky="w")
        self._registrar(ttk.Spinbox(fila, from_=8, to=300, textvariable=self.var_marca_tamano, width=5)).pack(side="left")
        ttk.Label(fila, text="   Color:", style="Tarjeta.TLabel").pack(side="left")
        self._registrar(self._combo_color(fila, self.var_marca_color, "marca", 11)).pack(side="left", padx=(4, 0))
        self._fila(ft, 3, "")
        fila = ttk.Frame(ft, style="Tarjeta.TFrame")
        fila.grid(row=3, column=1, sticky="w")
        self._registrar(ttk.Checkbutton(fila, text="Texto vectorial (se puede seleccionar y buscar)",
                                        variable=self.var_marca_vectorial)).pack(side="left")
        ttk.Label(fila, text="  LibreOffice y Word pueden mostrarlo sin transparencia",
                  style="Suave.TLabel").pack(side="left")
        # ---- imagen
        self.frm_marca_img = ttk.Frame(p, style="Tarjeta.TFrame")
        self.frm_marca_img.grid(row=1, column=0, columnspan=2, sticky="w")
        fi = self.frm_marca_img
        self._fila(fi, 0, "Imagen:")
        fila = ttk.Frame(fi, style="Tarjeta.TFrame")
        fila.grid(row=0, column=1, sticky="w")
        self._registrar(ttk.Button(fila, text="Elegir imagen…", command=self._marca_elegir_imagen)).pack(side="left")
        self.lbl_marca_img = ttk.Label(fila, text="(ninguna)", style="Suave.TLabel", width=34)
        self.lbl_marca_img.pack(side="left", padx=8)
        self._fila(fi, 1, "Ancho:")
        fila = ttk.Frame(fi, style="Tarjeta.TFrame")
        fila.grid(row=1, column=1, sticky="w")
        self._registrar(ttk.Spinbox(fila, from_=5, to=150, textvariable=self.var_marca_ancho, width=5)).pack(side="left")
        ttk.Label(fila, text=" % del ancho de la hoja  (PNG con fondo transparente queda mejor)",
                  style="Suave.TLabel").pack(side="left")
        # ---- común
        self._fila(p, 2, "Posición:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=2, column=1, sticky="w")
        self._registrar(ttk.Combobox(fila, textvariable=self.var_marca_pos, values=list(POSICIONES_MARCA),
                                     state="readonly", width=32)).pack(side="left")
        ttk.Label(fila, text="   Giro (°):", style="Tarjeta.TLabel").pack(side="left")
        self._registrar(ttk.Spinbox(fila, from_=-180, to=180, increment=15, textvariable=self.var_marca_angulo,
                                    width=5)).pack(side="left", padx=(4, 0))
        self._fila(p, 3, "Transparencia:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=3, column=1, sticky="w")
        lbl = ttk.Label(fila, text="", style="Tarjeta.TLabel", width=12)

        def mostrar(*_):
            lbl.configure(text=f"{self.var_marca_opacidad.get()} % visible")
        escala = ttk.Scale(fila, from_=5, to=100, orient="horizontal", length=180,
                           command=lambda v: (self.var_marca_opacidad.set(int(float(v))), mostrar()))
        escala.set(self.var_marca_opacidad.get())
        escala.pack(side="left")
        lbl.pack(side="left", padx=8)
        mostrar()
        self._registrar(escala)
        self._registrar(ttk.Radiobutton(fila, text="Encima del texto", value="encima",
                                        variable=self.var_marca_encima)).pack(side="left", padx=(8, 0))
        self._registrar(ttk.Radiobutton(fila, text="Debajo", value="debajo",
                                        variable=self.var_marca_encima)).pack(side="left", padx=(8, 0))
        self._fila(p, 4, "Páginas:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=4, column=1, sticky="w")
        self._registrar(ttk.Entry(fila, textvariable=self.var_marca_paginas, width=18)).pack(side="left")
        ttk.Label(fila, text="  vacío = todas; o por ejemplo: 1-3, 5, 8-", style="Suave.TLabel").pack(side="left")
        self._marca_tipo_cambio()

    def _marca_tipo_cambio(self):
        if self.var_marca_tipo.get() == "imagen":
            self.frm_marca_texto.grid_remove()
            self.frm_marca_img.grid()
        else:
            self.frm_marca_img.grid_remove()
            self.frm_marca_texto.grid()

    def _marca_elegir_imagen(self):
        r = filedialog.askopenfilename(parent=self.raiz, title="Elige la imagen de la marca de agua",
                                       initialdir=self.cfg.get("carpeta_entrada") or os.path.expanduser("~"),
                                       filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp"),
                                                  ("Todos los archivos", "*.*")])
        if r:
            self.var_marca_imagen.set(r)
            nombre = os.path.basename(r)
            self.lbl_marca_img.configure(text=nombre if len(nombre) < 38 else nombre[:35] + "…")

    def _opciones_pdfa(self, p):
        self.var_pdfa_nivel = tk.StringVar(value=self.cfg.get("pdfa_nivel", "Automático (recomendado)"))
        if self.var_pdfa_nivel.get() not in NIVELES_PDFA:
            self.var_pdfa_nivel.set("Automático (recomendado)")
        for i, texto in enumerate(NIVELES_PDFA):
            self._registrar(ttk.Radiobutton(p, text=texto, value=texto, variable=self.var_pdfa_nivel)).grid(
                row=i, column=0, sticky="w", pady=1)
        self._nota(p, 4, "Se incluyen las fuentes y los colores quedan en estándar sRGB. Al terminar el programa "
                         "COMPARA cada página con la original y te avisa de cualquier diferencia. Lo que PDF/A no "
                         "permite (por ejemplo, que los formularios se puedan rellenar) queda como contenido fijo. "
                         "Las fotos se guardan sin pérdida de calidad, por eso el archivo puede pesar más.", 1)

    def _opciones_recortar(self, p):
        self.var_rec_modo = tk.StringVar(value=self.cfg.get("rec_modo", "auto"))
        self.var_rec_margen = tk.IntVar(value=int(self.cfg.get("rec_margen", 5)))
        self.var_rec_igual = tk.BooleanVar(value=True)
        self.var_rec_paginas = tk.StringVar(value="")
        self.var_rec_lados = {k: tk.IntVar(value=0) for k in ("arriba", "abajo", "izquierda", "derecha")}
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=0, column=0, columnspan=2, sticky="w")
        for texto, valor in (("Automático: quitar los márgenes en blanco", "auto"),
                             ("Manual: indicar los milímetros", "manual")):
            self._registrar(ttk.Radiobutton(fila, text=texto, value=valor, variable=self.var_rec_modo,
                                            command=self._rec_modo_cambio)).pack(side="left", padx=(0, 16))
        self.frm_rec_auto = ttk.Frame(p, style="Tarjeta.TFrame")
        self.frm_rec_auto.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(self.frm_rec_auto, text="Dejar un margen de (mm):", style="Tarjeta.TLabel").pack(side="left")
        self._registrar(ttk.Spinbox(self.frm_rec_auto, from_=0, to=50, textvariable=self.var_rec_margen,
                                    width=4)).pack(side="left", padx=(4, 12))
        self._registrar(ttk.Checkbutton(self.frm_rec_auto, text="Mismo recorte en las hojas del mismo tamaño",
                                        variable=self.var_rec_igual)).pack(side="left")
        self.frm_rec_manual = ttk.Frame(p, style="Tarjeta.TFrame")
        self.frm_rec_manual.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        for k, (clave, texto) in enumerate((("arriba", "Arriba"), ("abajo", "Abajo"), ("izquierda", "Izquierda"),
                                            ("derecha", "Derecha"))):
            ttk.Label(self.frm_rec_manual, text=f"{texto} (mm):", style="Tarjeta.TLabel").grid(
                row=0, column=2 * k, sticky="e", padx=(0 if k == 0 else 10, 4))
            self._registrar(ttk.Spinbox(self.frm_rec_manual, from_=0, to=400, textvariable=self.var_rec_lados[clave],
                                        width=5)).grid(row=0, column=2 * k + 1)
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(fila, text="Páginas:", style="Tarjeta.TLabel").pack(side="left")
        self._registrar(ttk.Entry(fila, textvariable=self.var_rec_paginas, width=18)).pack(side="left", padx=6)
        ttk.Label(fila, text="vacío = todas; o por ejemplo: 1-3, 5, 8-", style="Suave.TLabel").pack(side="left")
        self._nota(p, 3, "El recorte solo oculta lo que queda fuera de la hoja: las imágenes y el texto no se tocan "
                         "ni pierden calidad. Se guarda una copia «_recortado».", 2)
        self._rec_modo_cambio()

    def _rec_modo_cambio(self):
        if self.var_rec_modo.get() == "manual":
            self.frm_rec_auto.grid_remove()
            self.frm_rec_manual.grid()
        else:
            self.frm_rec_manual.grid_remove()
            self.frm_rec_auto.grid()

    def _opciones_formularios(self, p):
        self.var_form_modo = tk.StringVar(value=self.cfg.get("form_modo", "rellenar"))
        self.var_form_aplanar = tk.BooleanVar(value=False)
        self.var_form_resaltar = tk.BooleanVar(value=True)
        for i, (texto, valor) in enumerate((
                ("Rellenar los campos de un formulario PDF", "rellenar"),
                ("Crear campos rellenables en un formulario «de papel» (detecta rayas, casillas y celdas vacías)",
                 "detectar"),
                ("Aplanar: dejar el formulario rellenado como página fija (ya no se edita)", "aplanar"))):
            self._registrar(ttk.Radiobutton(p, text=texto, value=valor, variable=self.var_form_modo,
                                            command=self._form_modo_cambio)).grid(row=i, column=0, sticky="w", pady=1)
        self.frm_form_extra = ttk.Frame(p, style="Tarjeta.TFrame")
        self.frm_form_extra.grid(row=3, column=0, sticky="w", pady=(4, 0))
        self.chk_form_aplanar = self._registrar(ttk.Checkbutton(
            self.frm_form_extra, text="Aplanar al terminar (así no se puede seguir editando)",
            variable=self.var_form_aplanar))
        self.chk_form_resaltar = self._registrar(ttk.Checkbutton(
            self.frm_form_extra, text="Pintar los campos de azul clarito para verlos mejor",
            variable=self.var_form_resaltar))
        self._nota(p, 4, "Con «Rellenar» se abrirá una ventana con los campos del primer archivo (o el seleccionado) "
                         "para escribirlos. Tu original no se modifica: siempre se guarda una copia.", 1)
        self._form_modo_cambio()

    def _form_modo_cambio(self):
        modo = self.var_form_modo.get()
        self.chk_form_aplanar.pack_forget()
        self.chk_form_resaltar.pack_forget()
        if modo == "rellenar":
            self.chk_form_aplanar.pack(anchor="w")
        elif modo == "detectar":
            self.chk_form_resaltar.pack(anchor="w")

    def _opciones_html(self, p):
        self.var_html_url = tk.StringVar(value="")
        self.var_html_papel = tk.StringVar(value=self.cfg.get("html_papel", "A4"))
        self.var_html_horizontal = tk.BooleanVar(value=False)
        self.var_html_margen = tk.IntVar(value=int(self.cfg.get("html_margen", 15)))
        self._fila(p, 0, "Dirección web:")
        self._registrar(ttk.Entry(p, textvariable=self.var_html_url, width=52)).grid(row=0, column=1, columnspan=3,
                                                                                    sticky="w")
        self._fila(p, 1, "Hoja:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=1, column=1, columnspan=3, sticky="w")
        self._registrar(ttk.Combobox(fila, textvariable=self.var_html_papel, values=PAPELES_HTML, state="readonly",
                                     width=8)).pack(side="left")
        self._registrar(ttk.Checkbutton(fila, text="Horizontal", variable=self.var_html_horizontal)).pack(
            side="left", padx=10)
        ttk.Label(fila, text="Margen (mm):", style="Tarjeta.TLabel").pack(side="left")
        self._registrar(ttk.Spinbox(fila, from_=0, to=50, textvariable=self.var_html_margen, width=4)).pack(
            side="left", padx=4)
        self._nota(p, 2, "Escribe la dirección de una página web, o agrega arriba archivos .html guardados en tu "
                         "equipo. Para una página web se descarga SOLO esa página (con sus imágenes y estilos) y se "
                         "convierte aquí. Las páginas que se arman con JavaScript (como Gmail o Facebook) pueden salir "
                         "incompletas; las páginas de texto, noticias y documentación salen muy bien.", 4)

    def _opciones_imagenes(self, p):
        self.var_img_formato = tk.StringVar(value=self.cfg.get("img_formato", "jpg"))
        self.var_img_ppp = tk.StringVar(value=self.cfg.get("img_ppp2", "300 ppp (recomendado)"))
        self._fila(p, 0, "Formato:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=0, column=1, sticky="w")
        self._registrar(ttk.Radiobutton(fila, text="JPG (más liviano)", value="jpg",
                                        variable=self.var_img_formato)).pack(side="left")
        self._registrar(ttk.Radiobutton(fila, text="PNG (sin pérdida, más pesado)", value="png",
                                        variable=self.var_img_formato)).pack(side="left", padx=(12, 0))
        self._fila(p, 1, "Resolución:")
        self._registrar(ttk.Combobox(p, textvariable=self.var_img_ppp, state="readonly", width=24, values=[
            "96 ppp (pantalla)", "150 ppp", "200 ppp", "300 ppp (recomendado)", "600 ppp (máxima)"])).grid(
            row=1, column=1, sticky="w")
        ttk.Label(p, text="Se crea una carpeta por documento con una imagen por página "
                          "(«informe_p001.jpg», «informe_p002.jpg»…). Las páginas escaneadas se guardan con su imagen "
                          "original: misma resolución y sin volver a comprimirla.", style="Suave.TLabel", wraplength=620,
                  justify="left").grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def _opciones_rotar(self, p):
        self.var_rot_angulo = tk.IntVar(value=90)
        self.var_rot_cuales = tk.StringVar(value="todas")
        self._fila(p, 0, "Girar:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=0, column=1, sticky="w")
        for texto, valor in (("↻ 90° a la derecha", 90), ("180°", 180), ("↺ 90° a la izquierda", 270)):
            self._registrar(ttk.Radiobutton(fila, text=texto, value=valor, variable=self.var_rot_angulo)).pack(
                side="left", padx=(0, 12))
        self._fila(p, 1, "Páginas:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=1, column=1, sticky="w")
        for texto, valor in (("Todas", "todas"), ("Solo impares (1, 3, 5…)", "impares"),
                             ("Solo pares (2, 4, 6…)", "pares")):
            self._registrar(ttk.Radiobutton(fila, text=texto, value=valor, variable=self.var_rot_cuales)).pack(
                side="left", padx=(0, 12))
        ttk.Label(p, text="Se guarda una copia «_rotado» de cada archivo; tus originales no se modifican.",
                  style="Suave.TLabel").grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def _nota(self, p, fila, texto, columnas=3):
        ttk.Label(p, text=texto, style="Suave.TLabel", wraplength=620, justify="left").grid(
            row=fila, column=0, columnspan=columnas, sticky="w", pady=(6, 0))

    def _opciones_reparar(self, p):
        self._nota(p, 0, "Arregla archivos que no abren, abren con errores o se descargaron incompletos: rearma el "
                         "índice interno y la lista de páginas, quita basura y rescata todas las páginas legibles. "
                         "Se guarda una copia «_reparado»; el archivo dañado no se toca.")

    def _opciones_ocr(self, p):
        self.var_ocr_idioma = tk.StringVar(value=self.cfg.get("ocr_idioma", "Español + inglés"))
        self.var_ocr_precision = tk.StringVar(value=self.cfg.get("ocr_precision", "alta"))
        self.var_ocr_todas = tk.BooleanVar(value=False)
        self.var_ocr_enderezar = tk.BooleanVar(value=True)
        self._fila(p, 0, "Idioma del documento:")
        self._registrar(ttk.Combobox(p, textvariable=self.var_ocr_idioma, state="readonly", width=18,
                                     values=list(IDIOMAS_OCR))).grid(row=0, column=1, sticky="w")
        self._fila(p, 1, "Precisión:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=1, column=1, columnspan=2, sticky="w")
        self._registrar(ttk.Radiobutton(fila, text="Alta (recomendada)", value="alta",
                                        variable=self.var_ocr_precision)).pack(side="left")
        self._registrar(ttk.Radiobutton(fila, text="Rápida (para cientos de páginas)", value="rapida",
                                        variable=self.var_ocr_precision)).pack(side="left", padx=(12, 0))
        self._registrar(ttk.Checkbutton(p, text="Enderezar las páginas escaneadas de costado o al revés",
                                        variable=self.var_ocr_enderezar)).grid(row=2, column=0, columnspan=3,
                                                                               sticky="w", pady=(4, 0))
        self._registrar(ttk.Checkbutton(p, text="Corregir también las páginas cuyo texto sale raro al copiarlo "
                                                "(las que tienen texto correcto no se tocan)",
                                        variable=self.var_ocr_todas)).grid(
            row=3, column=0, columnspan=3, sticky="w")
        self._nota(p, 4, "La imagen escaneada no se toca: se agrega el texto invisible encima, así que el documento se "
                         "ve igual pero ahora puedes buscar (Ctrl+F), seleccionar y copiar. Tarda unos segundos por "
                         "página.")

    def _opciones_censurar(self, p):
        ttk.Label(p, text="Palabras o frases a censurar (una por línea; por ejemplo nombres):",
                  style="Tarjeta.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        self.txt_censura = tk.Text(p, height=3, width=60, font=_fuente("Segoe UI", 10), relief="solid", bd=1,
                                   highlightthickness=0)
        self.txt_censura.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(2, 6))
        self._registrar(self.txt_censura)
        ttk.Label(p, text="Buscar y censurar también:", style="Tarjeta.TLabel").grid(row=2, column=0, columnspan=3,
                                                                                    sticky="w")
        import herramientas_pdf as hx
        self.var_censura = {}
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=3, column=0, columnspan=3, sticky="w")
        for clave, (nombre, _) in hx.PATRONES_CENSURA.items():
            self.var_censura[clave] = tk.BooleanVar(value=self.cfg.get(f"censura_{clave}", True))
            self._registrar(ttk.Checkbutton(fila, text=nombre, variable=self.var_censura[clave])).pack(
                side="left", padx=(0, 12))
        guardado = self.cfg.get("censura_color")
        self.var_censura_color = tk.StringVar(value=guardado if guardado in COLORES_MARCA else "Negro")
        fila_color = ttk.Frame(p, style="Tarjeta.TFrame")
        fila_color.grid(row=4, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Label(fila_color, text="Color de los recuadros:", style="Tarjeta.TLabel").pack(side="left")
        self._registrar(self._combo_color(fila_color, self.var_censura_color, "censura", 11)).pack(
            side="left", padx=(6, 0))
        ttk.Label(fila_color, text="   Con blanco no se nota que había algo, pero el dato se elimina igual.",
                  style="Suave.TLabel").pack(side="left")
        self.var_censura_meta = tk.BooleanVar(value=True)
        self._registrar(ttk.Checkbutton(p, text="Quitar los datos ocultos del archivo (autor, programa, fechas)",
                                        variable=self.var_censura_meta)).grid(row=5, column=0, columnspan=3,
                                                                              sticky="w", pady=(4, 0))
        self._nota(p, 6, "Para tapar a mano una zona (una firma, una foto…) usa «Tapar» en la pestaña 4: con el "
                         "color negro o blanco tapa de ese color.")

    def _opciones_firmar(self, p):
        self._nota(p, 0, "Agrega el documento a la lista y pulsa «▶ Aplicar y guardar»: se abrirá en «4 · Editar y "
                         "marcar» con la herramienta de firma. Dibuja tu firma con el mouse (queda nítida a cualquier "
                         "tamaño) o elige una imagen escaneada, haz clic donde va y guarda. Puedes agrandarla con la "
                         "esquina azul.")

    def _opciones_markdown(self, p):
        self._nota(p, 0, "Se crea un archivo .md por documento, con títulos (#), negritas, listas, tablas y enlaces. "
                         "Antes de guardar verás el resultado del primero. Si el PDF es un escaneo, usa antes «OCR».")

    def _opciones_resumir(self, p):
        self.var_res_largo = tk.StringVar(value=self.cfg.get("resumen_largo", "medio"))
        self.var_res_formato = tk.StringVar(value=self.cfg.get("resumen_formato", "PDF"))
        self._fila(p, 0, "Largo:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=0, column=1, sticky="w")
        for texto, valor in (("Corto (3-6 ideas)", "corto"), ("Medio", "medio"), ("Largo", "largo")):
            self._registrar(ttk.Radiobutton(fila, text=texto, value=valor, variable=self.var_res_largo)).pack(
                side="left", padx=(0, 12))
        self._fila(p, 1, "Guardar como:")
        self._registrar(ttk.Combobox(p, textvariable=self.var_res_formato, values=["PDF", "Word (.docx)",
                                                                                  "Texto (.txt)"],
                                     state="readonly", width=14)).grid(row=1, column=1, sticky="w")
        self._nota(p, 2, "Resumen automático sin internet: elige las frases más importantes del documento (tal como "
                         "están escritas, con su número de página) y sus temas clave. Funciona en español e inglés.")

    def _opciones_traducir(self, p):
        self.var_trad_destino = tk.StringVar(value=self.cfg.get("traducir_a", "es"))
        self._fila(p, 0, "Traducir al:")
        fila = ttk.Frame(p, style="Tarjeta.TFrame")
        fila.grid(row=0, column=1, sticky="w")
        for texto, valor in (("Español", "es"), ("Inglés", "en")):
            self._registrar(ttk.Radiobutton(fila, text=texto, value=valor, variable=self.var_trad_destino,
                                            command=self._trad_estado)).pack(side="left", padx=(0, 12))
        self.lbl_trad_estado = ttk.Label(p, text="", style="Suave.TLabel", wraplength=620, justify="left")
        self.lbl_trad_estado.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
        b = ttk.Button(p, text="Instalar modelo desde archivo…", command=self._trad_instalar_archivo)
        b.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        Ayuda(b, "Si ya descargaste un modelo «.argosmodel» (por ejemplo en otra PC)")
        self.bloqueables.append(b)
        self._nota(p, 3, "Traducción automática sin internet (calidad media, como un traductor automático básico). "
                         "Se conservan el diseño, las tablas, las imágenes y los números. Revisa el resultado antes "
                         "de usarlo en algo importante.")

    def _trad_estado(self):
        import herramientas_pdf as hx
        destino = self.var_trad_destino.get()
        origen = "en" if destino == "es" else "es"
        nombre = "inglés → español" if destino == "es" else "español → inglés"
        if hx.modelo_instalado(origen, destino):
            texto, estilo = f"✔ Modelo {nombre} instalado: funciona sin internet.", "Suave.TLabel"
        else:
            mb = hx.TAMANO_APROX_MB[(origen, destino)]
            texto = (f"El modelo {nombre} se descarga una sola vez (unos {mb} MB) la primera vez que traduzcas; "
                     "después funciona siempre sin internet.")
            estilo = "Suave.TLabel"
        self.lbl_trad_estado.configure(text=texto, style=estilo)
        self.cfg["traducir_a"] = destino

    def _trad_instalar_archivo(self):
        import herramientas_pdf as hx
        r = filedialog.askopenfilename(parent=self.raiz, title="Elige el modelo de traducción (.argosmodel)",
                                       filetypes=[("Modelo de traducción", "*.argosmodel *.zip"), ("Todos", "*.*")])
        if not r:
            return
        try:
            origen, destino = hx.instalar_modelo_desde_archivo(r)
        except ArchivoInvalido as e:
            messagebox.showwarning(APP_NOMBRE, f"No se pudo instalar: {e}.", parent=self.raiz)
            return
        self._log(f"✓ Modelo de traducción {origen}→{destino} instalado. "
                  f"SHA-256 del archivo: {hx.ULTIMA_HUELLA_MODELO['sha256']}", "ok")
        self._trad_estado()

    def _panel_comparar(self, f):
        f.columnconfigure(1, weight=1)
        self.comp_rutas = [None, None]
        self.var_comp = [tk.StringVar(value="(sin elegir)"), tk.StringVar(value="(sin elegir)")]
        for k, texto in enumerate(("Original (versión anterior):", "Nueva versión:")):
            ttk.Label(f, text=texto, style="Tarjeta.TLabel").grid(row=k, column=0, sticky="w", pady=4)
            ttk.Label(f, textvariable=self.var_comp[k], style="Suave.TLabel").grid(row=k, column=1, sticky="w", padx=6)
            fila_b = ttk.Frame(f, style="Tarjeta.TFrame")
            fila_b.grid(row=k, column=2, sticky="e")
            b = ttk.Button(fila_b, text="Elegir…", command=lambda i=k: self.comp_elegir(i))
            b.pack(side="left")
            bq = ttk.Button(fila_b, text="✕", width=3, command=lambda i=k: self.comp_quitar(i))
            bq.pack(side="left", padx=(4, 0))
            Ayuda(bq, "Quitar este archivo")
            self.bloqueables += [b, bq]
        ttk.Label(f, text="Se compara el texto palabra por palabra (también si cambió de página). En documentos "
                          "escaneados se comparan las imágenes y se marcan las zonas distintas. El resultado es un PDF "
                          "con las dos versiones lado a lado y la lista de cambios al inicio.",
                  style="Suave.TLabel", wraplength=600, justify="left").grid(row=2, column=0, columnspan=3, sticky="w",
                                                                              pady=(10, 0))
        self._registrar_drop((f,), self._comp_soltar)

    def comp_elegir(self, k):
        if self.hilo_trabajo:
            return
        rutas = self._pedir_archivos("Elige la versión " + ("original" if k == 0 else "nueva"), multiple=False)
        if rutas:
            self._comp_fijar(k, rutas[0])

    def _comp_fijar(self, k, ruta):
        n = m.contar_paginas(ruta)
        if not isinstance(n, int):
            messagebox.showwarning(APP_NOMBRE, f"No se puede usar «{os.path.basename(ruta)}» (dañado o con "
                                               "contraseña).", parent=self.raiz)
            return
        self.comp_rutas[k] = ruta
        self.var_comp[k].set(f"{os.path.basename(ruta)}  ({n} págs.)")

    def _comp_soltar(self, evento):
        rutas = [r for r in self._rutas_soltadas(evento) if os.path.isfile(r)]
        for r in rutas[:2]:
            k = 0 if self.comp_rutas[0] is None else 1
            self._comp_fijar(k, r)

    def comp_quitar(self, k):
        if not self.hilo_trabajo:
            self.comp_rutas[k] = None
            self.var_comp[k].set("(sin elegir)")

    def _panel_alternar(self, alt):
        alt.columnconfigure(1, weight=1)
        self.alt_rutas = [None, None]
        self.alt_paginas = [0, 0]
        self.var_alt = [tk.StringVar(value="(sin elegir)"), tk.StringVar(value="(sin elegir)")]
        for k, texto in enumerate(("PDF A (caras delanteras):", "PDF B (caras traseras):")):
            ttk.Label(alt, text=texto, style="Tarjeta.TLabel").grid(row=k, column=0, sticky="w", pady=4)
            ttk.Label(alt, textvariable=self.var_alt[k], style="Suave.TLabel").grid(row=k, column=1, sticky="w",
                                                                                   padx=6)
            fila_b = ttk.Frame(alt, style="Tarjeta.TFrame")
            fila_b.grid(row=k, column=2, sticky="e")
            b = ttk.Button(fila_b, text="Elegir…", command=lambda i=k: self.alt_elegir(i))
            b.pack(side="left")
            bq = ttk.Button(fila_b, text="✕", width=3, command=lambda i=k: self.alt_quitar(i))
            bq.pack(side="left", padx=(4, 0))
            Ayuda(bq, "Quitar este archivo")
            self.bloqueables += [b, bq]
        self.var_alt_invertir = tk.BooleanVar(value=True)
        chk = ttk.Checkbutton(alt, text="El PDF B está al revés (se escaneó empezando por la última hoja)",
                              variable=self.var_alt_invertir, command=self.alt_actualizar)
        chk.grid(row=2, column=0, columnspan=3, sticky="w", pady=(10, 4))
        self.bloqueables.append(chk)
        self.lbl_alt = ttk.Label(alt, text="", style="Suave.TLabel", wraplength=600, justify="left")
        self.lbl_alt.grid(row=3, column=0, columnspan=3, sticky="w", pady=(4, 12))
        botones = ttk.Frame(alt, style="Tarjeta.TFrame")
        botones.grid(row=4, column=0, columnspan=3, sticky="w")
        for texto, cmd in (("Ver resultado", self.alt_ver), ("Abrir en el organizador", self.alt_organizar)):
            b = ttk.Button(botones, text=texto, command=cmd)
            b.pack(side="left", padx=(0, 6))
            self.bloqueables.append(b)
        self.alt_actualizar()

    # ---------------- lista de archivos de las herramientas
    def _herr_cambio(self):
        h = self.var_herr.get()
        _, titulo, desc = next(x for x in HERRAMIENTAS_PDF if x[0] == h)
        self.lbl_herr_titulo.configure(text=titulo)
        self.lbl_herr_desc.configure(text=desc)
        for clave, marco in self.paneles_herr.items():
            if clave == h:
                marco.grid()
            else:
                marco.grid_remove()
        for clave, marco in (("alternar", self.frm_alt), ("comparar", self.frm_comp)):
            if clave == h:
                marco.grid()
            else:
                marco.grid_remove()
        if h in CON_DOS_ARCHIVOS:
            self.frm_herr_lista.grid_remove()
        else:
            self.frm_herr_lista.grid()
        if h == "traducir":
            self._trad_estado()
        self.cfg["herramienta"] = h

    def _herr_agregar_rutas(self, rutas):
        existentes = {os.path.normcase(r) for r in self.herr_rutas}
        nuevos = 0
        for r in rutas:
            r = os.path.abspath(r)
            if os.path.isfile(r) and os.path.normcase(r) not in existentes:
                self.herr_rutas.append(r)
                existentes.add(os.path.normcase(r))
                nuevos += 1
        self._herr_lista_cambio()
        return nuevos

    def _herr_lista_cambio(self):
        self.lb_herr.delete(0, "end")
        for i, r in enumerate(self.herr_rutas, 1):
            self.lb_herr.insert("end", f"  {i}.  {os.path.basename(r)}      ({tamano_legible(m._peso(r))})")
        n = len(self.herr_rutas)
        if n:
            self.lbl_herr_vacio.place_forget()
            peso = sum(m._peso(r) for r in self.herr_rutas)
            self.var_herr_total.set(f"{n} archivo(s)  ·  {tamano_legible(peso)}")
        else:
            self.lbl_herr_vacio.place(relx=0.5, rely=0.5, anchor="center")
            self.var_herr_total.set("Sin archivos.")

    def herr_agregar(self):
        if not self.hilo_trabajo:
            self._herr_agregar_rutas(self._pedir_archivos("Elige los archivos"))

    def herr_desde_lista(self):
        if self.hilo_trabajo:
            return
        rutas = self.rutas_de_lista()
        if not rutas:
            messagebox.showinfo(APP_NOMBRE, "La lista de la pestaña «1 · Unir y convertir» está vacía.",
                                parent=self.raiz)
            return
        self._herr_agregar_rutas(rutas)

    def _herr_soltar(self, evento):
        if not self.hilo_trabajo:
            self._herr_agregar_rutas(self._rutas_soltadas(evento))

    def herr_quitar(self):
        if self.hilo_trabajo:
            return
        for i in sorted(self.lb_herr.curselection(), reverse=True):
            del self.herr_rutas[i]
        self._herr_lista_cambio()

    def herr_vaciar(self):
        if not self.hilo_trabajo:
            self.herr_rutas = []
            self._herr_lista_cambio()

    def herr_ver(self):
        sel = self.lb_herr.curselection()
        if self.herr_rutas:
            self.ver_archivo(self.herr_rutas[sel[0] if sel else 0])

    # ---------------- ejecutar una herramienta
    def iniciar_herramienta(self):
        h = self.var_herr.get()
        if h == "alternar":
            self.iniciar_alternar()
            return
        if h == "comparar":
            self.iniciar_comparar()
            return
        rutas = list(self.herr_rutas)
        if h == "html":
            url = self.var_html_url.get().strip()
            if url:
                if not h2.es_direccion_web(url):
                    messagebox.showwarning(APP_NOMBRE, "Esa dirección no parece válida. Escríbela así: "
                                                       "https://www.ejemplo.com/pagina", parent=self.raiz)
                    return
                rutas.append(url)
        if not rutas:
            messagebox.showinfo(APP_NOMBRE, "Agrega primero lo que quieras procesar: «+ Archivos…», «⇩ Desde la lista» o "
                                            "arrástralo." if h != "html" else "Escribe una dirección web o agrega "
                                            "archivos .html con «+ Archivos…».", parent=self.raiz)
            return
        if h == "rotar":
            self.iniciar_rotar(rutas)
            return
        if h == "firmar":
            sel = self.lb_herr.curselection()
            self.cuaderno.select(3)
            self.editor.herramienta.set("imagen")
            self.editor.abrir(rutas[sel[0] if sel else 0])
            self.raiz.after(400, lambda: self.editor.ruta and self.editor._cambio_herramienta(True))
            return
        opciones = {"accion": "herramienta", "herramienta": h, "rutas": rutas}
        if h == "comprimir":
            opciones["nivel"] = self.var_comp_nivel.get()
            self.cfg["compresion_v2"] = opciones["nivel"]
        elif h == "proteger":
            c1, c2 = self.var_clave1.get(), self.var_clave2.get()
            if not c1:
                messagebox.showwarning(APP_NOMBRE, "Escribe la contraseña.", parent=self.raiz)
                return
            if c1 != c2:
                messagebox.showwarning(APP_NOMBRE, "Las dos contraseñas no coinciden. Escríbelas de nuevo.",
                                       parent=self.raiz)
                return
            restringe = not (self.var_perm_imprimir.get() and self.var_perm_copiar.get())
            # con restricciones, la clave de «dueño» debe ser otra (si no, cualquiera las quitaría)
            opciones.update(clave=c1, clave_duenio=secrets.token_urlsafe(18) if restringe else c1,
                            permitir_imprimir=self.var_perm_imprimir.get(),
                            permitir_copiar=self.var_perm_copiar.get())
        elif h == "desbloquear":
            opciones["clave"] = self.var_clave_abrir.get()
        elif h == "numerar":
            formato = self.var_num_formato.get().strip() or "{n}"
            if "{n}" not in formato:
                formato += " {n}"
            try:
                inicio, tamano, margen = (int(self.var_num_inicio.get()), int(self.var_num_tamano.get()),
                                          int(self.var_num_margen.get()))
            except (tk.TclError, ValueError):
                messagebox.showwarning(APP_NOMBRE, "Revisa los números de «Empezar en», «Tamaño» y «Margen».",
                                       parent=self.raiz)
                return
            opciones.update(formato_numero=formato, posicion=POSICIONES_NUMERO[self.var_num_pos.get()],
                            inicio=inicio, tamano=max(5, min(60, tamano)), omitir_primera=self.var_num_omitir.get(),
                            fuente=self.var_num_fuente.get(), negrita=self.var_num_neg.get(),
                            cursiva=self.var_num_cur.get(), color=self._leer_color(self.var_num_color, "num"),
                            margen_mm=max(0, min(100, margen)))
            self.cfg.update(num_formato=formato, num_posicion=self.var_num_pos.get(), num_tamano=opciones["tamano"],
                            num_margen=opciones["margen_mm"], num_fuente=self.var_num_fuente.get(),
                            num_neg=self.var_num_neg.get(), num_color=self.var_num_color.get())
        elif h == "marca":
            tipo = self.var_marca_tipo.get()
            try:
                tamano, angulo, ancho = (int(self.var_marca_tamano.get()), int(self.var_marca_angulo.get()),
                                         int(self.var_marca_ancho.get()))
            except (tk.TclError, ValueError):
                messagebox.showwarning(APP_NOMBRE, "Revisa los números de tamaño, giro y ancho.", parent=self.raiz)
                return
            paginas = self.var_marca_paginas.get().strip()
            if paginas:
                try:
                    h2._rango_paginas(paginas, 10 ** 6)
                except ValueError as e:
                    messagebox.showwarning(APP_NOMBRE, str(e), parent=self.raiz)
                    return
            opciones.update(tipo=tipo, opacidad=self.var_marca_opacidad.get() / 100,
                            angulo=max(-180, min(180, angulo)), posicion=POSICIONES_MARCA[self.var_marca_pos.get()],
                            encima=self.var_marca_encima.get() == "encima", paginas=paginas)
            if tipo == "imagen":
                if not self.var_marca_imagen.get() or not os.path.isfile(self.var_marca_imagen.get()):
                    messagebox.showwarning(APP_NOMBRE, "Elige la imagen de la marca de agua con «Elegir imagen…».",
                                           parent=self.raiz)
                    return
                opciones.update(imagen=self.var_marca_imagen.get(), ancho_pct=max(5, min(150, ancho)))
            else:
                texto = self.var_marca_texto.get().strip()
                if not texto:
                    messagebox.showwarning(APP_NOMBRE, "Escribe el texto de la marca de agua.", parent=self.raiz)
                    return
                opciones.update(texto=texto, tamano=max(8, min(300, tamano)), fuente=self.var_marca_fuente.get(),
                                negrita=self.var_marca_neg.get(), cursiva=self.var_marca_cur.get(),
                                vectorial=self.var_marca_vectorial.get(),
                                color=self._leer_color(self.var_marca_color, "marca"))
                self.cfg.update(marca_texto=texto, marca_fuente=self.var_marca_fuente.get(),
                                marca_neg=self.var_marca_neg.get())
            self.cfg.update(marca_pos=self.var_marca_pos.get(), marca_angulo=opciones["angulo"])
        elif h == "pdfa":
            opciones["nivel_pdfa"] = NIVELES_PDFA[self.var_pdfa_nivel.get()]
            self.cfg["pdfa_nivel"] = self.var_pdfa_nivel.get()
        elif h == "recortar":
            paginas = self.var_rec_paginas.get().strip()
            if paginas:
                try:
                    h2._rango_paginas(paginas, 10 ** 6)
                except ValueError as e:
                    messagebox.showwarning(APP_NOMBRE, str(e), parent=self.raiz)
                    return
            try:
                lados = {k: max(0, int(v.get())) for k, v in self.var_rec_lados.items()}
                margen = max(0, int(self.var_rec_margen.get()))
            except (tk.TclError, ValueError):
                messagebox.showwarning(APP_NOMBRE, "Revisa los milímetros: deben ser números.", parent=self.raiz)
                return
            if self.var_rec_modo.get() == "manual" and not any(lados.values()):
                messagebox.showwarning(APP_NOMBRE, "Escribe cuántos milímetros recortar de algún lado, o elige "
                                                   "«Automático».", parent=self.raiz)
                return
            opciones.update(modo=self.var_rec_modo.get(), margen_mm=margen, igual=self.var_rec_igual.get(),
                            paginas=paginas, **lados)
            self.cfg.update(rec_modo=opciones["modo"], rec_margen=margen)
        elif h == "formularios":
            modo = self.var_form_modo.get()
            opciones.update(modo_form=modo, aplanar=self.var_form_aplanar.get(),
                            resaltar=self.var_form_resaltar.get())
            self.cfg["form_modo"] = modo
            if modo == "rellenar":
                self._iniciar_rellenar(opciones)
                return
        elif h == "html":
            try:
                margen = int(self.var_html_margen.get())
            except (tk.TclError, ValueError):
                margen = 15
            opciones.update(papel=self.var_html_papel.get(), horizontal=self.var_html_horizontal.get(),
                            margen_mm=max(0, min(50, margen)))
            self.cfg.update(html_papel=opciones["papel"], html_margen=opciones["margen_mm"])
        elif h == "imagenes":
            ppp = int(self.var_img_ppp.get().split()[0])
            opciones.update(formato_imagen=self.var_img_formato.get(), dpi=ppp, calidad_jpg=95)
            self.cfg.update(img_formato=self.var_img_formato.get(), img_ppp2=self.var_img_ppp.get())
        elif h == "ocr":
            opciones.update(idioma=IDIOMAS_OCR[self.var_ocr_idioma.get()], precision=self.var_ocr_precision.get(),
                            todas=self.var_ocr_todas.get(), enderezar=self.var_ocr_enderezar.get())
            self.cfg.update(ocr_idioma=self.var_ocr_idioma.get(), ocr_precision=self.var_ocr_precision.get())
        elif h == "censurar":
            terminos = self.txt_censura.get("1.0", "end").strip()
            patrones = [k for k, v in self.var_censura.items() if v.get()]
            if not terminos and not patrones:
                messagebox.showwarning(APP_NOMBRE, "Escribe qué palabras censurar o marca algún tipo de dato "
                                                   "(DNI, correos…).", parent=self.raiz)
                return
            opciones.update(terminos=terminos, patrones=patrones, metadatos=self.var_censura_meta.get(),
                            relleno=self._leer_color(self.var_censura_color, "censura"))
            for k, v in self.var_censura.items():
                self.cfg[f"censura_{k}"] = v.get()
            if self.var_censura_color.get() in COLORES_MARCA:
                self.cfg["censura_color"] = self.var_censura_color.get()
        elif h == "resumir":
            opciones.update(longitud=self.var_res_largo.get(),
                            formato_resumen=FORMATOS_RESUMEN[self.var_res_formato.get()])
            self.cfg.update(resumen_largo=self.var_res_largo.get(), resumen_formato=self.var_res_formato.get())
        elif h == "traducir":
            self._iniciar_traduccion(opciones)
            return

        def continuar():
            self._herramienta_destino_y_lanzar(opciones)

        varios = f" Se procesarán los {len(rutas)} archivos." if len(rutas) > 1 else ""
        if h in ("proteger", "imagenes"):
            paginas = self._paginas_de_rutas(rutas)
            if not paginas:
                return
            if h == "proteger":
                aviso = ("El contenido no cambia: así se verá al abrirlo con la contraseña." + varios)
            else:
                n = len(paginas)
                aviso = (f"Se crearán {n} imagen(es) {opciones['formato_imagen'].upper()} a {opciones['dpi']} ppp, "
                         "una por cada página que ves aquí.")
            self._con_vista_previa(paginas, aviso, continuar)
            return
        if h == "markdown":
            self._vista_previa_markdown(rutas, continuar)
            return
        # Estas siempre se prueban antes (para avisar de una contraseña equivocada, un archivo irrecuperable…)
        obligatoria = h in ("desbloquear", "reparar", "censurar", "ocr", "pdfa", "formularios", "recortar", "html")
        if h == "html" and any(not os.path.isfile(r) for r in rutas):
            continuar()   # una dirección web: se descarga una sola vez, al convertir
            return
        if not self.var_previa.get() and not obligatoria:
            continuar()
            return
        self._vista_previa_herramienta(opciones, continuar)

    def _iniciar_rellenar(self, opciones):
        """Lee los campos del archivo (el seleccionado o el primero) y abre la ventana para escribirlos."""
        rutas = opciones["rutas"]
        sel = self.lb_herr.curselection()
        ruta = rutas[sel[0] if sel and sel[0] < len(rutas) else 0]
        if len(rutas) > 1:
            self._log(f"Se rellenará solo «{os.path.basename(ruta)}» (los formularios se rellenan de a uno).", "info")
        opciones["rutas"] = [ruta]

        def leer():
            with m.CANDADO_PDF:
                doc = m._abrir_para_herramienta(ruta)
                try:
                    return h2.campos_formulario(doc)
                finally:
                    doc.close()

        def listo(campos, error):
            nombre = os.path.basename(ruta)
            if error is not None:
                messagebox.showwarning(APP_NOMBRE, f"No se pudo leer «{nombre}»: {error}", parent=self.raiz)
                return
            if not campos:
                if messagebox.askyesno(APP_NOMBRE, f"«{nombre}» no tiene campos de formulario rellenables.\n\n"
                                                   "Si es un formulario «de papel» (con rayas o casillas) puedo "
                                                   "detectarlos y crearlos.\n\n¿Cambiar a «Crear campos "
                                                   "rellenables»?", parent=self.raiz):
                    self.var_form_modo.set("detectar")
                    self._form_modo_cambio()
                return

            def aceptar(valores):
                opciones["valores"] = valores

                def continuar():
                    self._herramienta_destino_y_lanzar(opciones)
                self._vista_previa_herramienta(opciones, continuar)
            self._dialogo_rellenar(ruta, campos, aceptar)
        self.en_segundo_plano(leer, listo, "Leyendo los campos del formulario…")

    def _dialogo_rellenar(self, ruta, campos, al_aceptar):
        v = tk.Toplevel(self.raiz)
        v.title(f"Rellenar formulario — {os.path.basename(ruta)}")
        v.geometry("680x560")
        v.minsize(520, 360)
        v.transient(self.raiz)
        tk.Label(v, text="Escribe en los campos y pulsa «Continuar». Verás cómo queda antes de guardar; tu archivo "
                         "original no se modifica.", bg="#E8F1FB", fg="#1F4E79", anchor="w", justify="left",
                 padx=12, pady=6, wraplength=640).pack(fill="x")
        abajo = ttk.Frame(v, padding=8)
        abajo.pack(side="bottom", fill="x")
        marco = ttk.Frame(v)
        marco.pack(fill="both", expand=True)
        lienzo = tk.Canvas(marco, highlightthickness=0, bg="white")
        barra = ttk.Scrollbar(marco, orient="vertical", command=lienzo.yview)
        lienzo.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        lienzo.pack(side="left", fill="both", expand=True)
        interior = tk.Frame(lienzo, bg="white")
        ventana = lienzo.create_window((0, 0), window=interior, anchor="nw")
        interior.bind("<Configure>", lambda e: lienzo.configure(scrollregion=lienzo.bbox("all")))
        lienzo.bind("<Configure>", lambda e: lienzo.itemconfigure(ventana, width=e.width))
        _plataforma.enlazar_rueda(v, lambda pasos: lienzo.yview_scroll(pasos, "units"))
        entradas = {}
        editables = [c for c in campos if not c["solo_lectura"]]
        for c in editables:
            fila = tk.Frame(interior, bg="white")
            fila.pack(fill="x", padx=12, pady=3)
            etiqueta = (c["etiqueta"] or c["nombre"]).strip()
            tk.Label(fila, text=f"{etiqueta}\n(página {c['pagina'] + 1})", bg="white", anchor="w", justify="left",
                     width=30, wraplength=230, font=_fuente("Segoe UI", 9)).pack(side="left")
            if c["tipo"] in ("casilla", "opcion"):
                var = tk.BooleanVar(value=bool(c["valor"]))
                ttk.Checkbutton(fila, variable=var, text="marcada").pack(side="left")
            elif c["tipo"] == "lista":
                var = tk.StringVar(value=str(c["valor"] or ""))
                ttk.Combobox(fila, textvariable=var, values=c["opciones"], width=34).pack(side="left", fill="x",
                                                                                         expand=True)
            else:
                var = tk.StringVar(value=str(c["valor"] or ""))
                ttk.Entry(fila, textvariable=var, width=38).pack(side="left", fill="x", expand=True)
            entradas[c["xref"]] = var
        if len(editables) < len(campos):
            tk.Label(interior, text=f"({len(campos) - len(editables)} campo(s) de solo lectura no se pueden cambiar)",
                     bg="white", fg=COLOR_TEXTO_SUAVE).pack(anchor="w", padx=12, pady=6)

        def continuar():
            valores = {x: var.get() for x, var in entradas.items()}
            v.destroy()
            al_aceptar(valores)
        tk.Button(abajo, text="Continuar", command=continuar, bg="#2E7D32", fg="white", relief="flat", padx=16,
                  pady=4, font=_fuente("Segoe UI Semibold", 10), cursor="hand2").pack(side="right")
        ttk.Button(abajo, text="Cancelar", command=v.destroy).pack(side="right", padx=8)
        v.after(100, lambda: (v.lift(), v.focus_force()))

    def _vista_previa_herramienta(self, opciones, continuar, traductor=None):
        h, rutas = opciones["herramienta"], opciones["rutas"]
        tmp = self._ruta_previa(h)
        varios = f" Se procesarán los {len(rutas)} archivos." if len(rutas) > 1 else ""
        primero = "el primer archivo" if len(rutas) > 1 else "tu archivo"

        def preparar():
            if h == "traducir":
                import herramientas_pdf as hx
                t = hx.Traductor(opciones["origen_idioma"], opciones["destino_idioma"])
                return m.vista_previa_herramienta(opciones, tmp, traductor=t)
            return m.vista_previa_herramienta(opciones, tmp)

        def listo(info, error):
            nombre = os.path.basename(rutas[0])
            if error is not None:
                if isinstance(error, ArchivoInvalido):
                    messagebox.showwarning(APP_NOMBRE, f"«{nombre}»: {error}.", parent=self.raiz)
                else:
                    messagebox.showerror(APP_NOMBRE, f"No se pudo preparar «{nombre}»:\n{error}", parent=self.raiz)
                return
            antes, despues, n = info.get("antes", 0), info.get("despues", 0), info.get("paginas", 0)
            if h == "comprimir":
                if despues < antes * 0.97:
                    aviso = (f"Así quedará {primero}: {tamano_legible(antes)} → {tamano_legible(despues)} "
                             f"({100 * (1 - despues / antes):.0f} % menos). Revisa la nitidez con «100 %» o «200 %».")
                else:
                    aviso = (f"{primero.capitalize()} ya está optimizado ({tamano_legible(antes)}): no se puede "
                             "reducir sin perder calidad, así que se guardará igual. Solo si necesitas menos peso a "
                             "costa de calidad, elige «Equilibrada».")
            elif h == "desbloquear":
                aviso = f"Contraseña correcta. Así quedará {primero}, ya sin contraseña ni restricciones."
            elif h == "reparar":
                hecho = "; ".join(info["acciones"]) or "no tenía errores graves; se guardará limpio"
                aviso = (f"Se recuperaron {info['paginas']} página(s) de «{nombre}» ({hecho})."
                         + (f" No se pudieron recuperar las páginas {info['perdidas']}." if info["perdidas"] else ""))
            elif h == "censurar":
                if not info.get("censurados"):
                    messagebox.showinfo(APP_NOMBRE, f"En «{nombre}» no se encontró nada que censurar con esas "
                                                    "opciones. Revisa las palabras (se buscan tal cual, sin importar "
                                                    "mayúsculas).", parent=self.raiz)
                    if len(rutas) == 1:
                        return
                color = {(0, 0, 0): "negro", (1, 1, 1): "blanco"}.get(
                    tuple(opciones.get("relleno", (0, 0, 0))), "el color elegido")
                aviso = (f"Así quedará {primero}: {info.get('censurados', 0)} dato(s) eliminados y tapados en "
                         f"{color}. No se pueden recuperar seleccionando ni copiando.")
            elif h == "ocr":
                if not info.get("escaneadas"):
                    if not messagebox.askyesno(APP_NOMBRE, f"«{nombre}» ya tiene texto en todas sus páginas (no "
                                                           "parece escaneado).\n\n¿Guardar igual?", parent=self.raiz):
                        return
                    continuar()
                    return
                muestra = info.get("muestra") or "(no se reconoció texto: ¿la imagen es muy borrosa?)"
                aviso = (f"Texto reconocido en la página {info['primera']} de {primero}: «{muestra}»  —  "
                         f"Se reconocerán {info['escaneadas']} página(s) escaneada(s). El documento se verá igual; "
                         "el texto queda invisible encima para buscar, seleccionar y copiar.")
            elif h == "resumir":
                aviso = (f"Resumen de {primero}: {info['oraciones']} ideas principales. Se guardará como "
                         f"{self.var_res_formato.get()}.")
            elif h == "traducir":
                aviso = (f"Primeras páginas de {primero} ya traducidas ({info.get('bloques', 0)} textos). "
                         "Revisa el resultado: es una traducción automática.")
            elif h == "pdfa":
                if info.get("avisos"):
                    aviso = (f"Así quedará {primero} en {info['nivel']} ({tamano_legible(antes)} → "
                             f"{tamano_legible(despues)}). ATENCIÓN: " + "; ".join(info["avisos"]) + ".")
                else:
                    aviso = (f"Así quedará {primero} en {info['nivel']} ({tamano_legible(antes)} → "
                             f"{tamano_legible(despues)}). La comprobación automática comparó todas las páginas, el "
                             "texto, los enlaces, los marcadores y los adjuntos: no se perdió nada.")
            elif h == "recortar":
                aviso = f"Así quedará {primero} recortado ({n} página(s)). Lo recortado solo se oculta."
            elif h == "formularios":
                modo = opciones.get("modo_form")
                aviso = {"detectar": f"Se crearon {info.get('campos', 0)} campo(s) rellenables en {primero}: "
                                     "pásales el mouse y escribe para comprobarlo.",
                         "rellenar": f"Así quedará {primero} con los campos rellenados.",
                         "aplanar": f"Así quedará {primero}: el formulario aplanado (ya no se edita)."}.get(modo, "")
            elif h == "html":
                aviso = (f"Así quedará la página «{info.get('titulo', '')}» en PDF ({n} página(s))."
                         + (f" ⚠ {info['faltaron']} imagen(es) o estilo(s) no se pudieron bajar." if info.get("faltaron")
                            else ""))
            else:
                aviso = f"Así quedará {primero} ({n} página(s))."
            if not n or not self.var_previa.get():
                continuar()
                return
            self._con_vista_previa([(tmp, k, 0) for k in range(n)], aviso + varios, continuar)

        texto = {"ocr": "Reconociendo el texto de la primera página…", "traducir": "Traduciendo las primeras páginas…",
                 "resumir": "Buscando las ideas principales…", "reparar": "Reparando…",
                 "pdfa": "Convirtiendo a PDF/A y comprobando que no falte nada…", "html": "Convirtiendo la página…",
                 "formularios": "Preparando el formulario…", "recortar": "Recortando…"}.get(h, "Preparando la vista previa…")
        self.en_segundo_plano(preparar, listo, texto)

    def _vista_previa_markdown(self, rutas, continuar):
        def preparar():
            import herramientas_pdf as hx
            with m.CANDADO_PDF:
                doc, _ = m.abrir_como_pdf(rutas[0])
                try:
                    return hx.pdf_a_markdown(doc)
                finally:
                    doc.close()

        def listo(texto, error):
            if error is not None:
                messagebox.showwarning(APP_NOMBRE, f"No se pudo convertir «{os.path.basename(rutas[0])}»: {error}",
                                       parent=self.raiz)
                return
            if not self.var_previa.get():
                continuar()
                return
            v = tk.Toplevel(self.raiz)
            v.title(f"Vista previa — {os.path.splitext(os.path.basename(rutas[0]))[0]}.md")
            v.geometry("820x640")
            v.transient(self.raiz)
            tk.Label(v, text="Así quedará el Markdown" + (" del primer archivo" if len(rutas) > 1 else "") +
                             (" — ⚠ casi no tiene texto: si es un escaneo usa antes «OCR»." if len(texto.strip()) < 20
                              else "."), bg="#E8F1FB", fg="#1F4E79", anchor="w", padx=12, pady=6).pack(fill="x")
            abajo = ttk.Frame(v, padding=8)
            abajo.pack(side="bottom", fill="x")
            caja = tk.Text(v, wrap="word", font=_fuente("Consolas", 10), padx=10, pady=8)
            sb = ttk.Scrollbar(v, orient="vertical", command=caja.yview)
            caja.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            caja.pack(fill="both", expand=True)
            caja.insert("1.0", texto)
            caja.configure(state="disabled")

            def guardar():
                v.destroy()
                continuar()
            tk.Button(abajo, text="✔  Guardar…", command=guardar, bg=COLOR_ACENTO, fg="white", relief="flat",
                      font=_fuente("Segoe UI Semibold", 11), padx=18, pady=5, cursor="hand2").pack(side="right")
            ttk.Button(abajo, text="Volver", command=v.destroy).pack(side="right", padx=6)
            self.vista_previa = v
            v.confirmar = guardar

        self.en_segundo_plano(preparar, listo, "Convirtiendo a Markdown…")

    # ---------------- traducir
    def _iniciar_traduccion(self, opciones):
        import herramientas_pdf as hx
        destino = self.var_trad_destino.get()
        rutas = opciones["rutas"]

        def detectar():
            with m.CANDADO_PDF:
                doc, _ = m.abrir_como_pdf(rutas[0])
                try:
                    texto = " ".join(doc[i].get_text() for i in range(min(3, doc.page_count)))
                finally:
                    doc.close()
            return hx.detectar_idioma(texto) if len(texto.split()) >= 5 else None

        def detectado(idioma, error):
            if error is not None:
                messagebox.showwarning(APP_NOMBRE, f"No se puede usar «{os.path.basename(rutas[0])}»: {error}.",
                                       parent=self.raiz)
                return
            if idioma is None:
                messagebox.showinfo(APP_NOMBRE, "Ese documento casi no tiene texto. Si es un escaneo, usa antes "
                                                "«OCR (escaneos)».", parent=self.raiz)
                return
            if idioma == destino:
                nombre = "español" if destino == "es" else "inglés"
                messagebox.showinfo(APP_NOMBRE, f"El documento ya parece estar en {nombre}. Elige el otro idioma en "
                                                "«Traducir al».", parent=self.raiz)
                return
            origen = "en" if destino == "es" else "es"
            opciones.update(origen_idioma=origen, destino_idioma=destino)
            if not hx.modelo_instalado(origen, destino):
                mb = hx.TAMANO_APROX_MB[(origen, destino)]
                if not messagebox.askyesno(
                        APP_NOMBRE, f"Para traducir sin internet hace falta descargar UNA sola vez el modelo de "
                                    f"traducción {'inglés → español' if destino == 'es' else 'español → inglés'} "
                                    f"(unos {mb} MB).\n\nDespués funcionará siempre sin conexión. ¿Descargarlo ahora?",
                        parent=self.raiz):
                    return
                self._traduccion_pendiente = opciones
                self._lanzar({"accion": "descargar_modelo", "origen_idioma": origen, "destino_idioma": destino},
                             "Descargando el modelo de traducción (solo esta vez)")
                return
            seguir = lambda: self._herramienta_destino_y_lanzar(opciones)
            if self.var_previa.get():
                self._vista_previa_herramienta(opciones, seguir)
            else:
                seguir()

        self.en_segundo_plano(detectar, detectado, "Revisando el idioma del documento…")

    # ---------------- comparar
    def iniciar_comparar(self):
        if not all(self.comp_rutas):
            messagebox.showinfo(APP_NOMBRE, "Elige las dos versiones que quieres comparar.", parent=self.raiz)
            return
        a, b = self.comp_rutas
        tmp = self._ruta_previa("comparacion")

        def preparar():
            import herramientas_pdf as hx
            with m.CANDADO_PDF:
                return hx.comparar_pdfs(a, b, tmp)

        def listo(info, error):
            if error is not None:
                messagebox.showwarning(APP_NOMBRE, f"No se pudo comparar: {error}", parent=self.raiz)
                return
            if not info["cambios"] and not info["visuales"]:
                aviso = "No se encontraron diferencias: los dos documentos dicen lo mismo."
            else:
                aviso = (f"{info['cambios']} cambio(s): {info['eliminadas']} palabra(s) quitadas (rojo) y "
                         f"{info['agregadas']} agregadas (verde), en {info['paginas_con_cambios']} página(s). "
                         "La primera página lista todos los cambios.")
            with m.CANDADO_PDF:
                n = m.contar_paginas(tmp)

            def guardar():
                base = os.path.splitext(os.path.basename(b))[0]
                destino = self._pedir_destino_archivo("pdf", f"Comparacion_{base}", con_fecha=False,
                                                      carpeta=os.path.dirname(b))
                if destino:
                    self._lanzar({"accion": "copiar_resultado", "origen": tmp, "destino": destino,
                                  "carpeta_resultado": os.path.dirname(destino), "ruta_a": a, "ruta_b": b},
                                 "Guardando la comparación")
            if not self.var_previa.get():
                self._log("Comparación: " + aviso, "ok")
                guardar()
                return
            self._con_vista_previa([(tmp, k, 0) for k in range(n)], aviso, guardar)

        self.en_segundo_plano(preparar, listo, "Comparando los documentos…")

    def _herramienta_destino_y_lanzar(self, opciones):
        h, rutas = opciones["herramienta"], opciones["rutas"]
        carpeta = self._pedir_carpeta("Elige la carpeta donde se guardarán los resultados",
                                      inicial=os.path.dirname(rutas[0]) if os.path.isfile(rutas[0])
                                      else (self.cfg.get("carpeta_salida") or os.path.expanduser("~")))
        if not carpeta:
            return
        nombres = [m.nombre_salida_herramienta(h, os.path.splitext(os.path.basename(r))[0]
                                               if os.path.isfile(r) or h != "html" else h2.nombre_para_web(r), opciones)
                   for r in rutas]
        reemplazar = self._preguntar_reemplazo(carpeta, nombres)
        if reemplazar is None:
            return
        opciones.update(destino=carpeta, reemplazar=reemplazar, carpeta_resultado=carpeta)
        titulo = next(t for c, t, _ in HERRAMIENTAS_PDF if c == h).split("  ", 1)[-1]
        self._lanzar(opciones, f"{titulo}: {len(rutas)} archivo(s)")

    def alt_elegir(self, k):
        if self.hilo_trabajo:
            return
        rutas = self._pedir_archivos(f"Elige el documento {'A (caras delanteras)' if k == 0 else 'B (caras traseras)'}",
                                     multiple=False)
        if not rutas:
            return
        try:
            n, _ = m.info_pdf(rutas[0])
        except ArchivoInvalido as e:
            messagebox.showwarning(APP_NOMBRE, f"No se puede usar ese archivo: {e}.", parent=self.raiz)
            return
        self.alt_rutas[k], self.alt_paginas[k] = rutas[0], n
        self.var_alt[k].set(f"{os.path.basename(rutas[0])}  ({n} págs.)")
        self.alt_actualizar()

    def alt_quitar(self, k):
        if self.hilo_trabajo:
            return
        self.alt_rutas[k], self.alt_paginas[k] = None, 0
        self.var_alt[k].set("(sin elegir)")
        self.alt_actualizar()

    def _alt_secuencia(self):
        if not all(self.alt_rutas):
            return None
        secuencia = m.secuencia_alternada(self.alt_paginas[0], self.alt_paginas[1], self.var_alt_invertir.get())
        return [(self.alt_rutas[f], n, r) for f, n, r in secuencia]

    def alt_actualizar(self):
        sec = self._alt_secuencia()
        if not sec:
            self.lbl_alt.configure(text="Elige los dos documentos para ver cómo quedará.", style="Suave.TLabel")
            return
        etiquetas = []
        for ruta, n, _ in sec[:6]:
            etiquetas.append(f"{'A' if ruta == self.alt_rutas[0] else 'B'}{n + 1}")
        texto = f"Resultado: {', '.join(etiquetas)}{'…' if len(sec) > 6 else ''}  ({len(sec)} páginas)"
        if self.alt_paginas[0] != self.alt_paginas[1]:
            texto += "\n⚠ Los PDF no tienen la misma cantidad de páginas; las que sobren van al final."
        self.lbl_alt.configure(text=texto, style="Suave.TLabel")

    def alt_ver(self):
        from grilla_paginas import VisorPaginas

        sec = self._alt_secuencia()
        if sec:
            VisorPaginas(self.raiz, self.servicio, sec, 0, titulo="Vista previa — páginas alternadas")
        else:
            messagebox.showinfo(APP_NOMBRE, "Primero elige los dos PDF.", parent=self.raiz)

    def alt_organizar(self):
        sec = self._alt_secuencia()
        if not sec:
            messagebox.showinfo(APP_NOMBRE, "Primero elige los dos PDF.", parent=self.raiz)
            return
        self.grilla.cargar(sec, conservar_historial=bool(self.grilla.paginas))
        self.cuaderno.select(1)

    def iniciar_alternar(self):
        if not all(self.alt_rutas):
            messagebox.showinfo(APP_NOMBRE, "Primero elige los dos PDF.", parent=self.raiz)
            return
        sec = self._alt_secuencia()
        self._con_vista_previa(sec, f"Así quedará el PDF alternado: {len(sec)} páginas (A1, B1, A2, B2…).",
                               self._alternar_destino_y_lanzar)

    def _alternar_destino_y_lanzar(self):
        destino = self._pedir_destino_archivo("pdf", "Paginas_alternadas")
        if not destino:
            return
        if os.path.normcase(destino) in {os.path.normcase(r) for r in self.alt_rutas}:
            messagebox.showwarning(APP_NOMBRE, "Elige otro nombre: no se puede guardar encima de A o B.",
                                   parent=self.raiz)
            return
        opciones = {"accion": "alternar", "ruta_a": self.alt_rutas[0], "ruta_b": self.alt_rutas[1],
                    "invertir_b": self.var_alt_invertir.get(), "destino": destino,
                    "carpeta_resultado": os.path.dirname(destino)}
        self._lanzar(opciones, "Alternando páginas de dos PDF")

    def iniciar_rotar(self, rutas):
        angulo, cuales = self.var_rot_angulo.get(), self.var_rot_cuales.get()
        paginas = [(r, k, angulo if (cuales == "todas" or (cuales == "impares" and k % 2 == 0)
                                      or (cuales == "pares" and k % 2 == 1)) else 0)
                   for r, k, _ in self._paginas_de_rutas(rutas)]
        aviso = (f"Así quedarán las copias rotadas ({len(rutas)} archivo(s), {len(paginas)} páginas). "
                 "Tus originales no se modifican.")
        self._con_vista_previa(paginas, aviso, lambda: self._rotar_destino_y_lanzar(rutas))

    def _rotar_destino_y_lanzar(self, rutas):
        carpeta = self._pedir_carpeta("Elige la carpeta donde se guardarán las copias rotadas",
                                      inicial=os.path.dirname(rutas[0]))
        if not carpeta:
            return
        nombres = [os.path.splitext(os.path.basename(r))[0] + "_rotado.pdf" for r in rutas]
        reemplazar = self._preguntar_reemplazo(carpeta, nombres)
        if reemplazar is None:
            return
        opciones = {"accion": "rotar", "rutas": rutas, "destino": carpeta, "angulo": self.var_rot_angulo.get(),
                    "cuales": self.var_rot_cuales.get(), "reemplazar": reemplazar, "carpeta_resultado": carpeta}
        self._lanzar(opciones, f"Rotando {len(rutas)} archivo(s)")

    # ================================================================== EJECUCIÓN COMÚN
    def _lanzar(self, opciones, descripcion):
        guardar_config(self.cfg)
        self.cancelar.clear()
        self._modo_ocupado(True)
        self.barra["value"] = 0
        self.inicio_trabajo = time.time()
        self.var_estado.set("Empezando…")
        self._log(f"── Iniciando: {descripcion} ──", "titulo")
        self.hilo_trabajo = threading.Thread(target=self._hilo_trabajo, args=(opciones,), daemon=True)
        self.hilo_trabajo.start()

    def _hilo_trabajo(self, opciones):
        trabajo = Trabajo(self.cola.put, self.cancelar)
        trabajo.decidir_sin_copia = self._preguntar_sin_copia      # solo se usa si el ajuste es «preguntar»
        resultado = {"estado": "ok", "mensaje": "", "opciones": opciones}
        try:
            m.ejecutar_trabajo(opciones, trabajo)
        except Cancelado:
            resultado["estado"] = "cancelado"
        except m.CopiaPreviaNoGuardada as e:
            resultado.update(estado="error", mensaje=str(e))          # ya viene explicado: qué pasó y cómo cambiarlo
        except (ArchivoInvalido, ValueError) as e:
            resultado.update(estado="error", mensaje=str(e))
        except MemoryError:
            resultado.update(estado="error", mensaje="El equipo se quedó sin memoria. Prueba con menos archivos "
                                                     "por vez o con «Un archivo por cada documento».")
        except Exception as e:
            claro = m.explicar_error(e)
            if isinstance(e, PermissionError) and str(e).startswith("No se pudo guardar"):
                resultado.update(estado="error", mensaje=str(e))      # ya viene explicado por reemplazar_archivo
            elif claro:
                resultado.update(estado="error", mensaje=f"No se pudo completar: {claro}.")
            else:
                self._registrar_error(traceback.format_exc())
                resultado.update(estado="error", mensaje=f"Ocurrió un error inesperado:\n{e}")
        resultado["salidas"] = list(trabajo.salidas)
        resultado["errores"] = list(trabajo.errores)
        self.cola.put(("fin", resultado))

    def cancelar_trabajo(self):
        if self.hilo_trabajo and not self.cancelar.is_set():
            self.cancelar.set()
            self.var_estado.set("Cancelando… espera a que termine la página actual.")
            self.btn_cancelar.configure(state="disabled")

    def _modo_ocupado(self, ocupado):
        for w in self.bloqueables:
            try:
                if isinstance(w, ttk.Combobox):
                    w.configure(state="disabled" if ocupado else "readonly")
                else:
                    w.configure(state="disabled" if ocupado else "normal")
            except tk.TclError:
                pass
        self.btn_accion.configure(state="disabled" if ocupado else "normal",
                                  bg="#9E9E9E" if ocupado else COLOR_ACENTO, cursor="" if ocupado else "hand2")
        self.btn_cancelar.configure(state="normal" if ocupado else "disabled")
        if not ocupado:
            self._actualizar_opciones()
            self._org_estado()
            self.editor._estado()

    def _revisar_cola(self):
        progreso = None
        cambios_paginas = False
        try:
            for _ in range(2000):
                evento = self.cola.get_nowait()
                tipo = evento[0]
                if tipo == "progreso":
                    progreso = evento
                elif tipo == "log":
                    self._log(evento[1], evento[2])
                elif tipo == "paginas":
                    _, iid, n = evento
                    if iid in self.items:
                        self.items[iid]["paginas"] = n
                        self.arbol.set(iid, "paginas", n if isinstance(n, int) else f"⚠ {n}")
                        if isinstance(n, str):
                            self.arbol.item(iid, tags=("problema",))
                        cambios_paginas = True
                elif tipo == "fin":
                    self._terminar(evento[1])
                elif tipo == "preguntar_copia":
                    self._responder_pregunta_de_copia(*evento[1:])
                elif tipo == "llamar":
                    self._en_fondo = max(0, self._en_fondo - 1)
                    if not self._en_fondo:
                        self.raiz.config(cursor="")
                        if not self.hilo_trabajo:
                            self.var_estado.set("Listo.")
                    try:
                        evento[1](evento[2], evento[3])
                    except Exception:
                        traceback.print_exc()
        except queue.Empty:
            pass
        if progreso and self.hilo_trabajo:
            _, frac, texto = progreso
            self.barra["value"] = frac * 1000
            if texto:
                self.var_estado.set(texto)
            transcurrido = time.time() - self.inicio_trabajo
            if frac > 0.02 and transcurrido > 3:
                restante = transcurrido * (1 - frac) / frac
                self.var_tiempo.set(f"{frac * 100:.0f} %  ·  {tiempo_legible(transcurrido)}  ·  "
                                    f"faltan ~{tiempo_legible(restante)}")
            else:
                self.var_tiempo.set(f"{frac * 100:.0f} %")
        if cambios_paginas:
            self._actualizar_totales()
        if self.raiz.winfo_exists():
            self.raiz.after(100, self._revisar_cola)

    def _terminar(self, res):
        self.hilo_trabajo = None
        self._modo_ocupado(False)
        self.avisar_fallos_de_copia()
        duracion = tiempo_legible(time.time() - self.inicio_trabajo)
        salidas, errores, opciones = res["salidas"], res["errores"], res["opciones"]
        carpeta = opciones.get("carpeta_resultado") or os.path.dirname(opciones.get("destino", ""))
        for ruta in salidas:  # si se sobrescribió un archivo que se estaba mostrando
            self.servicio.olvidar_ruta(ruta)

        reporte = None
        if errores and carpeta and os.path.isdir(carpeta):
            reporte = os.path.join(carpeta, datetime.datetime.now().strftime("archivos_con_problemas_%Y%m%d_%H%M%S.txt"))
            try:
                with open(reporte, "w", encoding="utf-8") as f:
                    f.write(f"{APP_NOMBRE} — archivos que no se pudieron procesar\n")
                    f.write(f"Fecha: {datetime.datetime.now():%d/%m/%Y %H:%M}\n\n")
                    for ruta, motivo in errores:
                        f.write(f"• {ruta}\n    Motivo: {motivo}\n")
            except OSError:
                reporte = None

        if self.cerrar_al_terminar:
            if self.lotes is not None:
                self.lotes.cerrar()
            guardar_config(self.cfg)
            self.raiz.destroy()
            return
        if opciones.get("accion") == "descargar_modelo":
            pendiente, self._traduccion_pendiente = getattr(self, "_traduccion_pendiente", None), None
            self._trad_estado()
            if res["estado"] == "ok":
                self.barra["value"] = 1000
                self.var_estado.set("Modelo de traducción instalado.")
                self._log(f"✓ Listo en {duracion}. Ahora se traduce el documento.", "ok")
                if pendiente:
                    self.raiz.after(200, lambda: self._iniciar_traduccion(pendiente))
                return
        if res["estado"] == "cancelado":
            self.barra["value"] = 0
            self.var_estado.set("Proceso cancelado.")
            self.var_tiempo.set("")
            self._log("Proceso cancelado por el usuario.", "aviso")
            if salidas:
                self._log(f"Se alcanzaron a crear {len(salidas)} archivo(s) antes de cancelar.", "aviso")
            return
        if res["estado"] == "error":
            self.barra["value"] = 0
            self.var_estado.set("No se pudo completar.")
            self.var_tiempo.set("")
            self._log(res["mensaje"], "error")
            extra = f"\n\nEl detalle de los archivos con problemas está en:\n{reporte}" if reporte else ""
            messagebox.showerror(APP_NOMBRE, res["mensaje"] + extra, parent=self.raiz)
            return
        self.barra["value"] = 1000
        self.var_estado.set(f"¡Listo! Terminado en {duracion}.")
        self.var_tiempo.set("100 %")
        self._log(f"✓ Terminado en {duracion}. Archivos creados: {len(salidas)}."
                  + (f" Con problemas: {len(errores)}." if errores else ""), "ok")
        self._anotar_recientes(salidas, opciones)
        if opciones.get("accion") == "editar" and salidas:
            self.editor.guardado(salidas[0])
        if reporte:
            self._log(f"Lista de archivos con problemas: {reporte}", "aviso")
        self._dialogo_final(salidas, errores, carpeta, duracion, reporte, opciones)

    def _originales_de(self, opciones):
        accion = opciones.get("accion")
        if accion in ("unir", "rotar", "herramienta"):
            return [r for r in opciones.get("rutas", []) if os.path.isfile(r)]   # una dirección web no es un archivo
        if accion == "editar":
            return [opciones["ruta"]]
        if accion == "organizar":   # (las hojas en blanco que agrega el organizador son temporales, no tuyas)
            return [f for f in opciones.get("fuentes", [])
                    if not os.path.normcase(f).startswith(os.path.normcase(CARPETA_PREVIAS))]
        if accion == "dividir":
            return [opciones["ruta"]]
        if accion in ("alternar", "copiar_resultado"):
            return [r for r in (opciones.get("ruta_a"), opciones.get("ruta_b")) if r]
        return []

    def _borrar_creados(self, salidas, reporte):
        rutas = [r for r in list(salidas) + ([reporte] if reporte else []) if r and os.path.exists(r)]
        if not rutas:
            messagebox.showinfo(APP_NOMBRE, "Ya no queda nada por borrar.", parent=self.raiz)
            return
        if not messagebox.askyesno(APP_NOMBRE, f"¿Enviar a la {_plataforma.nombre_papelera()} los {len(rutas)} archivo(s) "
                                               "que se acaban de crear?\n\nPodrás recuperarlos desde la Papelera.",
                                   parent=self.raiz):
            return
        self._soltar_archivos(rutas)
        n = enviar_a_papelera(rutas)
        self._quitar_de_la_lista([r for r in rutas if not os.path.exists(r)])
        self._log(f"Se enviaron a la Papelera {n} archivo(s) creados.", "aviso")
        self._avisar_papelera(n, len(rutas), "")

    def _avisar_papelera(self, enviados, total, que):
        tipo, texto = _plataforma.aviso_papelera(enviados, total, que)
        (messagebox.showinfo if tipo == "info" else messagebox.showwarning)(APP_NOMBRE, texto, parent=self.raiz)

    def _borrar_originales(self, opciones):
        rutas = [r for r in self._originales_de(opciones) if r and os.path.exists(r)]
        if not rutas:
            messagebox.showinfo(APP_NOMBRE, "Los archivos originales ya no están.", parent=self.raiz)
            return
        lista = "\n".join("• " + os.path.basename(r) for r in rutas[:8]) + ("\n…" if len(rutas) > 8 else "")
        if not messagebox.askyesno(APP_NOMBRE, f"¿Enviar a la Papelera los {len(rutas)} archivo(s) ORIGINALES que "
                                               f"usaste?\n\n{lista}\n\nEl resultado nuevo se conserva. Podrás "
                                               "recuperarlos desde la Papelera.", icon="warning", parent=self.raiz):
            return
        self._soltar_archivos(rutas)
        n = enviar_a_papelera(rutas)
        self._quitar_de_la_lista([r for r in rutas if not os.path.exists(r)])
        self._log(f"Se enviaron a la Papelera {n} archivo(s) originales.", "aviso")
        self._avisar_papelera(n, len(rutas), "originales")

    def _soltar_archivos(self, rutas):
        """Cierra lo que el programa tenga abierto de estos archivos (en Windows no se pueden borrar si no)."""
        norm = lambda r: os.path.normcase(os.path.abspath(r))
        quitar = {norm(r) for r in rutas}
        if self.editor.ruta and norm(self.editor.ruta) in quitar:
            self.editor.cerrar(preguntar=False)
        for r in rutas:
            self.servicio.olvidar_ruta(r, cerrar=True)

    def _quitar_de_la_lista(self, rutas):
        norm = lambda r: os.path.normcase(os.path.abspath(r))
        quitar = {norm(r) for r in rutas}
        if not quitar:
            return
        if self.editor.ruta and norm(self.editor.ruta) in quitar:
            self.editor.cerrar(preguntar=False)
        if any(norm(r) in quitar for r in self.herr_rutas):
            self.herr_rutas = [r for r in self.herr_rutas if norm(r) not in quitar]
            self._herr_lista_cambio()
        for iid in [i for i, v in self.items.items() if norm(v["ruta"]) in quitar]:
            self.items.pop(iid, None)
            self.arbol.delete(iid)
        self.rutas_en_lista -= quitar
        if self.div_ruta and norm(self.div_ruta) in quitar:
            self.div_quitar()
        for k in (0, 1):
            if self.alt_rutas[k] and norm(self.alt_rutas[k]) in quitar:
                self.alt_quitar(k)
            if self.comp_rutas[k] and norm(self.comp_rutas[k]) in quitar:
                self.comp_quitar(k)
        if self.grilla.paginas:
            self.grilla.cargar([p for p in self.grilla.paginas if norm(p[0]) not in quitar],
                               conservar_historial=True)
        self._renumerar()
        self._actualizar_totales()

    def empezar_de_nuevo(self, accion):
        """Deja la pestaña lista para otro trabajo (no borra ningún archivo del equipo)."""
        if accion == "unir":
            self.arbol.delete(*self.arbol.get_children())
            self.items.clear()
            self.rutas_en_lista.clear()
            self._actualizar_totales()
        elif accion in ("rotar", "herramienta"):
            self.herr_vaciar()
        elif accion == "editar":
            self.editor.cerrar(preguntar=False)
        elif accion == "organizar":
            self.grilla.cargar([])
        elif accion == "dividir":
            self.div_quitar()
        elif accion == "alternar":
            self.alt_quitar(0)
            self.alt_quitar(1)
        elif accion == "copiar_resultado":
            self.comp_quitar(0)
            self.comp_quitar(1)
        self.barra["value"] = 0
        self.var_estado.set("Listo para un trabajo nuevo.")
        self.var_tiempo.set("")

    def _dialogo_final(self, salidas, errores, carpeta, duracion, reporte, opciones=None):
        opciones = opciones or {}
        d = tk.Toplevel(self.raiz)
        d.title("¡Listo!")
        d.configure(bg="white")
        d.resizable(False, False)
        d.transient(self.raiz)
        marco = ttk.Frame(d, style="Tarjeta.TFrame", padding=22)
        marco.pack(fill="both", expand=True)
        tk.Label(marco, text="✔", bg="white", fg="#2E7D32", font=_fuente("Segoe UI Symbol", 30)).grid(row=0, column=0, rowspan=3,
                                                                                padx=(0, 16), sticky="n")
        ttk.Label(marco, text="¡Proceso terminado!", style="Titulo.TLabel",
                  font=_fuente("Segoe UI Semibold", 14)).grid(row=0, column=1, sticky="w")
        detalle = f"Se guardó:\n{salidas[0]}" if len(salidas) == 1 else f"Se crearon {len(salidas)} archivos en:\n{carpeta}"
        detalle += f"\n\nTiempo: {duracion}"
        if errores:
            detalle += (f"\n\n⚠ {len(errores)} archivo(s) no se pudieron procesar (dañados o con contraseña)."
                        + ("\nSe guardó la lista en «archivos_con_problemas…txt»." if reporte else ""))
        ttk.Label(marco, text=detalle, style="Tarjeta.TLabel", wraplength=460, justify="left").grid(
            row=1, column=1, sticky="w", pady=(6, 14))
        botones = ttk.Frame(marco, style="Tarjeta.TFrame")
        botones.grid(row=2, column=1, sticky="e")

        def accion(funcion):
            d.destroy()
            funcion()

        if len(salidas) == 1 and salidas[0].lower().endswith(".pdf"):
            ttk.Button(botones, text="Vista previa",
                       command=lambda: accion(lambda: self.ver_archivo(salidas[0]))).pack(side="left", padx=4)
        if len(salidas) == 1:
            ttk.Button(botones, text="Abrir archivo",
                       command=lambda: accion(lambda: abrir_con_sistema(salidas[0]))).pack(side="left", padx=4)
        ttk.Button(botones, text="Abrir carpeta",
                   command=lambda: accion(lambda: abrir_con_sistema(carpeta))).pack(side="left", padx=4)
        ttk.Button(botones, text="Cerrar", command=d.destroy).pack(side="left", padx=4)

        otras = ttk.Frame(marco, style="Tarjeta.TFrame")
        otras.grid(row=3, column=1, sticky="e", pady=(10, 0))
        borrar = ttk.Menubutton(otras, text="✕ Borrar…")
        menu = tk.Menu(borrar, tearoff=False)
        menu.add_command(label=f"Lo que se acaba de crear ({len(salidas)} archivo(s))",
                         command=lambda: accion(lambda: self._borrar_creados(salidas, reporte)))
        originales = self._originales_de(opciones)
        if originales:
            menu.add_command(label=f"Los archivos originales usados ({len(originales)})",
                             command=lambda: accion(lambda: self._borrar_originales(opciones)))
        borrar["menu"] = menu
        borrar.pack(side="left", padx=4)
        ttk.Button(otras, text="↺ Empezar de nuevo",
                   command=lambda: accion(lambda: self.empezar_de_nuevo(opciones.get("accion")))).pack(
            side="left", padx=4)
        ttk.Label(marco, text=f"«Borrar» envía a la {_plataforma.nombre_papelera()}: siempre se puede recuperar.",
                  style="Suave.TLabel").grid(row=4, column=1, sticky="e", pady=(4, 0))
        d.update_idletasks()
        x = self.raiz.winfo_rootx() + (self.raiz.winfo_width() - d.winfo_width()) // 2
        y = self.raiz.winfo_rooty() + (self.raiz.winfo_height() - d.winfo_height()) // 3
        d.geometry(f"+{max(0, x)}+{max(0, y)}")
        d.grab_set()
        d.focus_set()
        d.bind("<Escape>", lambda e: d.destroy())

    def _log(self, texto, nivel="info"):
        self.registro.configure(state="normal")
        hora = datetime.datetime.now().strftime("%H:%M:%S")
        self.registro.insert("end", f"[{hora}] {texto}\n", nivel)
        lineas = int(self.registro.index("end-1c").split(".")[0])
        if lineas > 3000:
            self.registro.delete("1.0", f"{lineas - 3000}.0")
        self.registro.see("end")
        self.registro.configure(state="disabled")
        if nivel == "error" and not self.var_ver_log.get() and not self.hilo_trabajo:
            pass  # los errores se resumen al final; no movemos la ventana

    @staticmethod
    def _registrar_error(detalle):
        try:
            with open(ARCHIVO_REGISTRO, "a", encoding="utf-8") as f:
                f.write(f"\n[{datetime.datetime.now()}]\n{detalle[-20000:]}\n")
        except OSError:
            pass

    def _error_inesperado(self, tipo, valor, tb):
        detalle = "".join(traceback.format_exception(tipo, valor, tb))
        self._registrar_error(detalle)
        try:
            self.raiz.config(cursor="")
            self._log(f"✗ Error inesperado: {valor}. El programa sigue funcionando; el detalle está en "
                      f"{ARCHIVO_REGISTRO}", "error")
            if time.time() - self._ultimo_error > 5:
                self._ultimo_error = time.time()
                messagebox.showerror(APP_NOMBRE, "Algo falló en esa acción, pero el programa sigue abierto y tus "
                                                 "archivos no se modificaron.\n\n"
                                                 f"Detalle: {valor}\n\nSe guardó en: {ARCHIVO_REGISTRO}",
                                     parent=self.raiz)
        except Exception:
            pass

    # ---------------- recuperación del editor (si el programa o la PC se apagan de golpe)
    def almacen(self):
        """Recientes, copias de seguridad y trabajo sin guardar (todo local; ver recuperacion_pdf)."""
        import recuperacion_pdf
        return recuperacion_pdf.almacen()

    def _mantenimiento_de_recuperacion(self):
        """Al abrir (en segundo plano, con 10.000 documentos no debe retrasar la ventana): cierra los permisos de la carpeta
        de recuperación y borra los temporales que dejó un cierre brusco, que guardaban rutas y ediciones para siempre."""
        try:
            self.almacen().mantenimiento()
        except Exception:
            pass                                  # es un extra: nunca interrumpe el arranque

    def anotar_reciente(self, ruta, accion):
        try:
            self.almacen().anotar_reciente(ruta, accion)
        except Exception:
            pass                                  # los recientes son un extra: nunca interrumpen lo que se está haciendo

    def _anotar_recientes(self, salidas, opciones):
        """Lo que un trabajo creó pasa a «Recientes» (como mucho 10, para que dividir en 200 partes no inunde la lista)."""
        try:
            accion = m.motivo_de_operacion(opciones)
            existentes = [r for r in salidas if os.path.isfile(r)][:10]
            for ruta in reversed(existentes):     # así el primero que se creó queda arriba
                self.anotar_reciente(ruta, accion)
        except Exception:
            pass

    def guardar_recuperacion(self, ruta, ediciones, pagina=0):
        """Trabajo del editor sin guardar (por si se va la luz). Sin ediciones, quita lo pendiente de ese documento."""
        if not ruta:
            return
        try:
            al = self.almacen()
            if not al.guardar_trabajo(ruta, ediciones, pagina) and ediciones:
                self._avisar_trabajo_sin_guardar(al, ruta)
        except Exception:
            pass

    # ---------------- avisos cuando una copia de seguridad (o el trabajo para recuperar) no se pudo guardar
    def _avisar_trabajo_sin_guardar(self, al, ruta):
        """UNA vez por documento y sesión (el editor lo intenta tras cada cambio): si no se puede guardar el trabajo,
        lo que no se guarde a mano se perderá si se va la luz. Después queda el aviso de «7 · Recientes»."""
        ya = self.__dict__.setdefault("_trabajo_avisado", set())
        clave = os.path.normcase(os.path.abspath(ruta))
        f = next((f for f in al.fallos() if f["tipo"] == "trabajo" and os.path.normcase(os.path.abspath(f["ruta"])) == clave), None)
        if f is None or clave in ya:
            return
        ya.add(clave)
        al.marcar_fallos_vistos("trabajo")
        messagebox.showwarning(APP_NOMBRE, f"No se pudo guardar tu trabajo de «{f['nombre']}» para recuperarlo.\n\n"
                               f"Si se va la luz o el programa se cierra, los cambios que no guardes a mano se perderán.\n\n"
                               f"Motivo: {f['texto']}\n\nLa carpeta de recuperación se ve en «7 · Recientes» → Ajustes.",
                               parent=self.raiz)

    def avisar_fallos_de_copia(self):
        """Al terminar una operación: un solo cuadro con lo que se guardó sin copia de la versión anterior. Los
        detenidos ya se explican en el mensaje de error de la operación."""
        try:
            al = self.almacen()
            censuras = [f for f in al.fallos_sin_ver() if f["tipo"] == "censura"]
            al.marcar_fallos_vistos("censura")
            for f in censuras:
                self._ofrecer_borrar_copias_previas(al, f)
            nuevos = [f for f in al.fallos_sin_ver() if f["tipo"] == "copia"]
            al.marcar_fallos_vistos("copia")
            seguidos = [f for f in nuevos if f["accion"] != "detenido"]
            if not seguidos:
                return
            lineas = [f"  • «{f['nombre']}»: {f['texto']}" for f in seguidos[:6]]
            if len(seguidos) > 6:
                lineas.append(f"  … y {len(seguidos) - 6} más.")
            messagebox.showwarning(APP_NOMBRE, "El resultado se guardó, pero estos archivos quedaron sin copia de "
                                   "seguridad de la versión anterior:\n\n" + "\n".join(lineas) +
                                   "\n\nSi te equivocaste en ellos, no podrás volver atrás. Puedes subir el límite por "
                                   "documento o elegir qué hacer en estos casos en «7 · Recientes» → Ajustes.",
                                   parent=self.raiz)
        except Exception:
            pass

    def _ofrecer_borrar_copias_previas(self, al, f):
        """«Censurar»/«Tapar» no guardan copia, pero las que otras operaciones hicieron ANTES de ese archivo siguen en la
        carpeta de recuperación con lo que se ocultó: se avisa y se ofrece borrarlas (nunca se borran solas)."""
        if not messagebox.askyesno(
                APP_NOMBRE, f"«{f['nombre']}» quedó censurado/tapado, pero hay {f['cantidad']} copia(s) de seguridad "
                f"anteriores de ese archivo que pueden contener lo que ocultaste.\n\n{f['texto']}\n\n"
                "¿Quieres borrar esas copias ahora?\n«Sí»: se borran solo esas copias (el documento no se toca).\n"
                "«No»: se quedan guardadas; las verás marcadas en «7 · Recientes».", parent=self.raiz):
            return
        n = al.borrar_versiones_de(f["ruta"], solo_anteriores_a_censura=True)
        al.quitar_fallo("censura", f["ruta"])
        self._log(f"✓ Se borraron {n} copia(s) anteriores de «{f['nombre']}».", "ok")

    ESPERA_PREGUNTA_COPIA = 900               # segundos que espera una respuesta antes de dejar el original como estaba

    def _preguntar_sin_copia(self, nombre, detalle):
        """Lo llama el hilo del trabajo (ajuste «preguntar»): pide a la ventana que pregunte y espera la respuesta."""
        respuesta, listo = {"valor": "detener"}, threading.Event()
        self.cola.put(("preguntar_copia", nombre, detalle, respuesta, listo))
        listo.wait(timeout=self.ESPERA_PREGUNTA_COPIA)       # si nadie contesta en 15 minutos, lo seguro es no tocar el original
        return respuesta["valor"]

    def _responder_pregunta_de_copia(self, nombre, detalle, respuesta, listo):
        try:
            continuar = messagebox.askyesno(
                APP_NOMBRE, f"No se pudo guardar una copia de seguridad de la versión anterior de «{nombre}».\n\n{detalle}\n\n"
                "«Sí»: continuar sin copia (también para el resto de esta operación).\n"
                "«No»: detener y dejar el archivo como está.", parent=self.raiz)
            respuesta["valor"] = "continuar" if continuar else "detener"
        finally:
            listo.set()

    def abrir_en_editor(self, ruta, ediciones=None, pagina=0):
        self.cuaderno.select(3)
        self.editor.abrir(ruta, ediciones_iniciales=ediciones, pagina_inicial=pagina)

    def mostrar_en_carpeta_de(self, ruta):
        mostrar_en_carpeta(ruta) if os.path.isfile(ruta) else abrir_con_sistema(ruta)

    def abrir_en_sistema(self, ruta):
        abrir_con_sistema(ruta)

    def _comprobar_instalacion(self):
        """Avisa UNA vez por sesión si la instalación no coincide con su compilación (ver comprobar_instalacion)."""
        if getattr(self, "_instalacion_comprobada", False):
            return
        self._instalacion_comprobada = True
        try:
            texto = comprobar_instalacion()
            if texto:
                messagebox.showwarning(APP_NOMBRE, texto)
        except Exception:
            pass

    def _ofrecer_recuperacion(self):
        """Al abrir: si el programa o la PC se apagaron con cambios sin guardar en el editor, se ofrece recuperarlos."""
        try:
            al = self.almacen()
            al.importar_recuperacion_antigua(ARCHIVO_RECUPERACION)      # la ranura única de versiones anteriores
            pendientes = []
            for t in al.trabajos():
                if t["existe"]:
                    pendientes.append(t)
                else:
                    al.quitar_trabajo(t["ruta"])                          # sin el PDF no hay dónde aplicar los cambios
        except Exception:
            return
        if not pendientes:
            return
        t = pendientes[0]
        texto = (f"La última vez el programa se cerró sin guardar {len(t['ediciones'])} cambio(s) que hiciste en "
                 f"«{t['nombre']}» ({fecha_legible(t['fecha'])}, pestaña Editar y marcar).")
        if t["cambio_el_pdf"]:
            texto += "\n\nOjo: ese archivo cambió desde entonces; los cambios se aplicarían sobre su versión actual."
        if len(pendientes) > 1:
            texto += (f"\n\nHay {len(pendientes) - 1} más con trabajo sin guardar; los verás en la pestaña "
                      "«7 · Recientes».")
        texto += ("\n\n«Sí»: recuperar ahora.\n«No»: descartar esos cambios.\n«Cancelar»: decidir después (quedan guardados).")
        r = messagebox.askyesnocancel(APP_NOMBRE, texto, parent=self.raiz)
        if r is True:
            self.cuaderno.select(3)
            self.editor.abrir(t["ruta"], preguntar=False, ediciones_iniciales=t["ediciones"], pagina_inicial=t["pagina"])
        elif r is False:
            al.quitar_trabajo(t["ruta"])

    def _al_cerrar(self):
        if not self.hilo_trabajo and self.editor.modificado and not messagebox.askyesno(
                APP_NOMBRE, "Tienes cambios sin guardar en «Editar y marcar».\n\n¿Salir igual (se pierden)?",
                parent=self.raiz):
            return
        if self.hilo_trabajo:
            if not messagebox.askyesno(APP_NOMBRE, "Hay un proceso en curso. ¿Cancelarlo y salir?", parent=self.raiz):
                return
            self.cerrar_al_terminar = True
            self.cancelar_trabajo()
            return
        if self.lotes is not None:
            if self.lotes.hay_trabajo_en_marcha() and not messagebox.askyesno(
                    APP_NOMBRE, "Hay trabajos de «Lotes» en curso o en cola.\n\nSi sales ahora se detendrán y "
                                "quedarán en pausa; podrás reanudarlos al abrir el programa de nuevo. Tus "
                                "documentos originales no se tocan.\n\n¿Salir?", parent=self.raiz):
                return
            self.lotes.cerrar()
        guardar_config(self.cfg)
        self.raiz.destroy()


def main():
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # texto nítido en pantallas con escala
        except Exception:
            pass
    if sys.platform.startswith("win"):
        try:  # agrupa la ventana con su propio ícono en la barra de tareas
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("UnificadorPDF.App")
        except Exception:
            pass
    raiz = tk.Tk(className=_plataforma.clase_de_ventana())
    raiz.withdraw()
    _plataforma.iniciar_fuentes(raiz)       # Linux: elige las familias instaladas más parecidas a las de Windows
    try:
        if sys.platform.startswith("win"):
            raiz.iconbitmap(default=os.path.join(CARPETA_APP, "icono.ico"))
        else:
            raiz.iconphoto(True, tk.PhotoImage(file=os.path.join(CARPETA_APP, "icono.png")))
    except tk.TclError:
        pass
    if m.pymupdf is None:
        messagebox.showerror(APP_NOMBRE, "Falta el componente PyMuPDF.\n\nCierra esta ventana y vuelve a abrir "
                                         "«Iniciar_Unificador_PDF.bat» para instalarlo.")
        raiz.destroy()
        return
    dnd_tipo = None
    try:
        from tkinterdnd2 import DND_FILES, TkinterDnD
        TkinterDnD._require(raiz)
        dnd_tipo = DND_FILES
    except Exception:
        dnd_tipo = None
    app = Aplicacion(raiz, dnd_tipo)
    raiz.deiconify()
    iniciales = [a for a in sys.argv[1:] if os.path.exists(a)]
    if iniciales:
        raiz.after(300, lambda: app._agregar_rutas(iniciales, recursivo=True))
    raiz.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        detalle = traceback.format_exc()
        try:
            with open(ARCHIVO_REGISTRO, "a", encoding="utf-8") as f:
                f.write(f"\n[{datetime.datetime.now()}]\n{detalle}\n")
        except OSError:
            pass
        try:
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror(APP_NOMBRE, "El programa encontró un error y debe cerrarse.\n\n"
                                             f"Detalle guardado en:\n{ARCHIVO_REGISTRO}\n\n{detalle[-600:]}")
            r.destroy()
        except Exception:
            pass
