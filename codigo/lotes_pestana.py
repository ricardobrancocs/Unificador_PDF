"""
Pestaña «Lotes» de UnificadorPDF: importar carpetas enteras, elegir qué hacer con todos los documentos y seguir los
trabajos (pausar, reanudar, cancelar, reintentar, ver errores).

Este módulo tiene dos partes:
  1. FUNCIONES PURAS (sin pantalla): convierten lo que escribe el usuario en filtros y opciones válidas y dan los textos
     que se muestran. Se prueban sin ventana.
  2. La clase `PestanaLotes` (tkinter): la pantalla.

Independencia: al importarse este módulo NO se carga SQLite ni el motor. `lotes_servicio` (que sí los usa) se importa
solo la primera vez que el usuario abre la pestaña. Las demás herramientas de la aplicación no dependen de nada de esto.
"""
import datetime
import re

import lotes_catalogo as C

ErrorServicio = C.ErrorServicio
MB = 1024 * 1024

# ---------------------------------------------------------------------------- campos de cada operación
# Cada campo: clave, tipo (lista / texto / clave / casilla), etiqueta, valor inicial y, si es lista, sus opciones.
MODOS_DIVIDIR_TXT = [
    ("cada_pagina", "Una página por archivo"),
    ("cada_n", "Cada N páginas"),
    ("despues_de", "Cortar después de las páginas…"),
    ("rangos", "Un archivo por rango"),
    ("extraer", "Extraer páginas a un solo archivo"),
    ("marcadores", "Por capítulos (nivel de marcador)"),
    ("tamano", "Partes de un tamaño máximo"),
]
VALOR_DIVIDIR = {   # modo -> (valor inicial, ayuda del cuadro de texto; None = no lleva valor)
    "cada_pagina": ("", None),
    "cada_n": ("5", "Número de páginas de cada parte. Ejemplo: 5"),
    "despues_de": ("", "Páginas después de las cuales se corta. Ejemplo: 3, 7, 10"),
    "rangos": ("", "Un archivo por cada rango. Ejemplo: 1-3, 4-8, 9-12"),
    "extraer": ("", "Páginas que van a un solo archivo. Ejemplo: 1-3, 7"),
    "marcadores": ("1", "Nivel de marcador (1 = capítulos principales). Ejemplo: 1"),
    "tamano": ("10", "Tamaño máximo de cada parte, en MB. Ejemplo: 10"),
}
OPERACIONES_FORMULARIO = {
    "comprimir": [
        {"clave": "nivel", "tipo": "lista", "etiqueta": "Nivel de compresión", "inicial": "recomendada",
         "opciones": [("baja", "Baja (casi sin pérdida de calidad)"), ("recomendada", "Recomendada"),
                      ("extrema", "Extrema (el archivo más pequeño)")]}],
    "proteger": [
        {"clave": "clave", "tipo": "clave", "etiqueta": "Contraseña", "inicial": ""},
        {"clave": "clave2", "tipo": "clave", "etiqueta": "Repetir la contraseña", "inicial": ""},
        {"clave": "clave_duenio", "tipo": "clave", "etiqueta": "Contraseña de propietario (opcional)", "inicial": ""},
        {"clave": "permitir_imprimir", "tipo": "casilla", "etiqueta": "Permitir imprimir", "inicial": True},
        {"clave": "permitir_copiar", "tipo": "casilla", "etiqueta": "Permitir copiar el texto", "inicial": True}],
    "desbloquear": [
        {"clave": "clave", "tipo": "clave", "etiqueta": "Contraseña de los PDF", "inicial": ""}],
    "ocr": [
        {"clave": "idioma", "tipo": "lista", "etiqueta": "Idioma", "inicial": "spa+eng",
         "opciones": [("spa+eng", "Español e inglés"), ("spa", "Español"), ("eng", "Inglés")]},
        {"clave": "precision", "tipo": "lista", "etiqueta": "Precisión", "inicial": "alta",
         "opciones": [("alta", "Alta (más lento)"), ("rapida", "Rápida")]},
        {"clave": "enderezar", "tipo": "casilla", "etiqueta": "Enderezar las páginas torcidas", "inicial": True},
        {"clave": "todas", "tipo": "casilla", "inicial": False,
         "etiqueta": "Rehacer también las páginas cuyo texto sale dañado"}],
    "dividir": [
        {"clave": "modo", "tipo": "lista", "etiqueta": "Cómo dividir", "inicial": "cada_n",
         "opciones": MODOS_DIVIDIR_TXT},
        {"clave": "valor", "tipo": "texto", "etiqueta": "Valor", "inicial": VALOR_DIVIDIR["cada_n"][0]}],
    "reparar": [],
    "convertir": [],
    "unir": [
        {"clave": "prefijo", "tipo": "texto", "etiqueta": "Nombre base de los PDF", "inicial": "Unido"},
        {"clave": "max_archivos", "tipo": "texto", "etiqueta": "Archivos por PDF (máximo)",
         "inicial": str(C.DEFECTO_UNIR_MAX_ARCHIVOS)},
        {"clave": "marcadores", "tipo": "casilla", "etiqueta": "Crear un marcador por cada archivo", "inicial": True},
        {"clave": "tolerar_errores", "tipo": "casilla", "inicial": False,
         "etiqueta": "Si un archivo falla, crear el PDF sin él (en vez de no crearlo)"}],
    "organizar": [
        {"clave": "plantilla_carpeta", "tipo": "texto", "etiqueta": "Carpeta (plantilla)", "inicial": ""},
        {"clave": "plantilla_nombre", "tipo": "texto", "etiqueta": "Nombre (plantilla)", "inicial": "{nombre}"}],
}
AYUDA_PLANTILLAS = ("Marcas disponibles: {nombre} {ext} {n} {fecha} {anio} {mes} {dia} {carpeta}. "
                    "Ejemplo de carpeta: {anio}/{mes}")


def valores_iniciales(operacion):
    """Lo que muestra el formulario de una operación al abrirse."""
    v = {c["clave"]: c["inicial"] for c in OPERACIONES_FORMULARIO[operacion]}
    v["politica"] = "numerar"
    return v


# ---------------------------------------------------------------------------- filtros
def _mb_a_bytes(texto, nombre):
    texto = (texto or "").strip()
    if not texto:
        return None
    try:
        mb = float(texto.replace(",", "."))
        if mb < 0 or mb != mb:
            raise ValueError
    except ValueError:
        raise ErrorServicio(f"El tamaño {nombre} debe ser un número de MB, por ejemplo 1,5.") from None
    return int(mb * MB)


def _fecha(texto, fin_de_dia, nombre):
    texto = (texto or "").strip()
    if not texto:
        return None
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            dia = datetime.datetime.strptime(texto, formato)
        except ValueError:
            continue
        if fin_de_dia:
            dia = dia.replace(hour=23, minute=59, second=59, microsecond=999999)
        try:
            return dia.timestamp()
        except (OverflowError, OSError, ValueError):
            break
    raise ErrorServicio(f"La fecha «{texto}» ({nombre}) no es válida. Escríbela como AAAA-MM-DD "
                        f"(por ejemplo 2025-03-31) o como DD/MM/AAAA.")


def _patrones(texto):
    """«factura, boleta*» -> ['*factura*', 'boleta*']: sin comodines (* ?) se entiende «contiene»."""
    salida = []
    for p in re.split(r"[,;\n]", texto or ""):
        p = p.strip()
        if not p:
            continue
        salida.append(p if any(c in p for c in "*?[") else f"*{p}*")
    return salida


def filtros_desde_formulario(tipos, tam_min="", tam_max="", modif_desde="", modif_hasta="", incluir="", excluir="",
                             subcarpetas=True):
    """Convierte el formulario de filtros en el diccionario que entiende el importador. Lanza ErrorServicio con un
    mensaje listo para mostrar si algo está mal escrito."""
    if not tipos:
        raise ErrorServicio("Marca al menos un tipo de archivo.")
    minimo, maximo = _mb_a_bytes(tam_min, "mínimo"), _mb_a_bytes(tam_max, "máximo")
    if maximo is not None and maximo == 0:
        raise ErrorServicio("El tamaño máximo debe ser mayor que 0 MB.")
    if minimo is not None and maximo is not None and minimo > maximo:
        raise ErrorServicio("El tamaño mínimo no puede ser mayor que el máximo.")
    desde, hasta = _fecha(modif_desde, False, "desde"), _fecha(modif_hasta, True, "hasta")
    if desde is not None and hasta is not None and desde > hasta:
        raise ErrorServicio("La fecha «desde» no puede ser posterior a la fecha «hasta».")
    return {"extensiones": C.extensiones_para(list(tipos)), "tam_min": minimo, "tam_max": maximo,
            "modif_desde": desde, "modif_hasta": hasta, "incluir": _patrones(incluir), "excluir": _patrones(excluir),
            "subcarpetas": bool(subcarpetas)}


# ---------------------------------------------------------------------------- opciones
def opciones_desde_formulario(operacion, valores):
    """(opciones, secretos). Las contraseñas van SOLO en `secretos`: nunca se guardan en el disco."""
    v = valores_iniciales(operacion)
    v.update(valores)
    opciones = {"politica": v["politica"] if v["politica"] in ("numerar", "omitir") else "numerar"}
    secretos = {}
    texto = lambda k: str(v.get(k, "")).strip()          # noqa: E731
    if operacion == "comprimir":
        opciones["nivel"] = texto("nivel")
    elif operacion == "proteger":
        if v["clave"] != v.get("clave2", ""):
            raise ErrorServicio("Las dos contraseñas no coinciden.")
        if v["clave"]:
            secretos["clave"] = v["clave"]
        if v.get("clave_duenio"):
            secretos["clave_duenio"] = v["clave_duenio"]
        opciones["permitir_imprimir"] = bool(v["permitir_imprimir"])
        opciones["permitir_copiar"] = bool(v["permitir_copiar"])
    elif operacion == "desbloquear":
        if v["clave"]:
            secretos["clave"] = v["clave"]
    elif operacion == "ocr":
        opciones.update(idioma=texto("idioma"), precision=texto("precision"), todas=bool(v["todas"]),
                        enderezar=bool(v["enderezar"]))
    elif operacion == "dividir":
        opciones.update(modo=texto("modo"), valor=texto("valor"))
    elif operacion == "unir":
        try:
            n = int(texto("max_archivos"))
        except ValueError:
            raise ErrorServicio("Escribe cuántos archivos tendrá cada PDF como máximo (un número entero).") from None
        opciones.update(prefijo=texto("prefijo"), max_archivos=n, marcadores=bool(v["marcadores"]),
                        tolerar_errores=bool(v["tolerar_errores"]))
    elif operacion == "organizar":
        opciones.update(plantilla_carpeta=texto("plantilla_carpeta"), plantilla_nombre=texto("plantilla_nombre"))
    return opciones, secretos


# ---------------------------------------------------------------------------- textos
ESTADOS_TXT = {"preparando": "Preparando", "listo": "En cola", "en_curso": "En curso", "pausado": "En pausa",
               "cancelando": "Cancelando…", "cancelado": "Cancelado", "terminado": "Terminado"}


def miles(n):
    return f"{int(n):,}".replace(",", ".")


def formatear_bytes(n):
    if n < 1024:
        return f"{int(n)} B"
    valor = float(n)
    for unidad in ("KB", "MB", "GB", "TB"):
        valor /= 1024
        if valor < 1024 or unidad == "TB":
            return f"{valor:.1f}".replace(".", ",") + " " + unidad
    raise AssertionError("inalcanzable")


def texto_estado(fila):
    estado = fila["estado"]
    if estado == "en_curso" and fila.get("pausando"):
        return "Pausando…"
    if estado == "terminado" and fila["contadores"].get("error"):
        return "Terminado con errores"
    return ESTADOS_TXT.get(estado, estado)


def texto_progreso(fila):
    if fila["estado"] == "terminado":
        return "100 %"
    return f"{max(0, min(99, int(fila['fraccion'] * 100)))} %"


def texto_hechos(fila):
    c = fila["contadores"]
    hechos = c.get("ok", 0) + c.get("error", 0) + c.get("omitido", 0) + c.get("cancelado", 0)
    return f"{miles(hechos)} de {miles(c.get('total', 0))}"


def texto_importacion(r):
    """Resumen de lo que se importaría (o se importó), con lo descartado y lo que no se pudo leer."""
    n = r["aceptados"]
    texto = f"{miles(n)} {'archivo' if n == 1 else 'archivos'} ({formatear_bytes(r['bytes'])})"
    if r.get("carpetas"):
        texto += f" en {miles(r['carpetas'])} {'carpeta' if r['carpetas'] == 1 else 'carpetas'}"
    texto += "."
    descartes = C.texto_descartes(r.get("descartados") or {})
    if descartes:
        texto += f" Descartados: {descartes}."
    if r.get("n_sin_acceso"):
        texto += f" No se pudo leer {r['n_sin_acceso']} carpeta(s) o archivo(s)."
    return texto


# =============================================================================================== PANTALLA
import os            # noqa: E402  (la parte de pantalla va aparte de las funciones puras)
import queue         # noqa: E402
import subprocess    # noqa: E402
import sys           # noqa: E402
import threading     # noqa: E402
import tkinter as tk                                            # noqa: E402
from tkinter import filedialog, messagebox, simpledialog, ttk   # noqa: E402

TITULO = "UnificadorPDF"
TIPOS_UI = [("pdf", "PDF"), ("word", "Word"), ("excel", "Excel"), ("powerpoint", "PowerPoint"),
            ("imagenes", "Imágenes")]
INTERVALO_MS = 600          # cada cuánto se actualiza la tabla de trabajos
MAX_PROCESOS_UI = 16


def _abrir(ruta):
    """Abre una carpeta o archivo con el programa del sistema."""
    try:
        if hasattr(os, "startfile"):
            os.startfile(ruta)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", ruta])
    except OSError as e:
        messagebox.showerror(TITULO, f"No se pudo abrir:\n{ruta}\n\n{e}")


class PestanaLotes:
    """La pestaña. `app` aporta: raiz, cfg (diccionario que la aplicación guarda), ayuda(widget, texto) y
    registrar_drop(widgets, funcion). La base de trabajos y el motor se crean la primera vez que se muestra."""

    def __init__(self, app, padre, fabrica_servicio=None):
        self.app, self.raiz, self.padre = app, app.raiz, padre
        self.cfg = app.cfg.setdefault("lotes", {})
        self._fabrica = fabrica_servicio or self._fabrica_normal
        self.servicio = None
        self.error_motor = None
        self.origenes = []
        self._cola = queue.Queue()
        self._ocupado = None              # None / "analizando" / "importando"
        self._cancelar = None
        self._hilo = None
        self._valores_fila = {}           # iid -> valores mostrados (para no repintar lo que no cambió)
        self._filas = {}                  # iid -> último resumen del servicio
        self._hay_activos = False
        self._cerrado = False
        self._conv = {}                   # clave del campo -> {texto mostrado: valor}
        self._vars_campos = {}
        self._tic_id = None               # actualización periódica programada en Tk
        self._construir()
        self._tic()

    # ------------------------------------------------------------------ servicio (se crea al mostrarse)
    @staticmethod
    def _fabrica_normal():
        import lotes_servicio as V
        return V.Servicio()

    def al_mostrar(self):
        self._asegurar_servicio()

    def _asegurar_servicio(self):
        if self.servicio is not None or self.error_motor is not None or self._cerrado:
            return self.servicio
        servicio = None
        try:
            servicio = self._fabrica()
            info = servicio.iniciar()
        except Exception as e:
            if servicio is not None:
                try:
                    servicio.apagar()
                except Exception:
                    pass
            self.error_motor = str(e) or type(e).__name__
            self._registrar(f"No se pudo iniciar el motor de lotes: {type(e).__name__}: {e}")
            self.var_estado.set("No se pudo iniciar el motor de lotes (" + self.error_motor[:120] + "). "
                                "Las demás herramientas funcionan con normalidad.")
            self._actualizar_botones()
            return None
        self.servicio = servicio
        self._aplicar_recursos(desde_pantalla=False)
        self._aviso_recuperacion(info or {})
        self._refrescar()
        return servicio

    def _registrar(self, texto):
        registrar = getattr(self.app, "_registrar_error", None)
        if registrar:
            try:
                registrar(texto)
            except Exception:
                pass

    def _aviso_recuperacion(self, info):
        partes = []
        if info.get("trabajos_pausados"):
            partes.append(f"{info['trabajos_pausados']} trabajo(s) se interrumpieron y quedaron en pausa")
        if info.get("confirmaciones_completadas"):
            partes.append(f"se completó el guardado de {info['confirmaciones_completadas']} resultado(s)")
        if info.get("confirmaciones_perdidas"):
            partes.append(f"{info['confirmaciones_perdidas']} resultado(s) no se pudieron recuperar y se marcaron con error")
        if partes:
            self.var_estado.set("Recuperación tras un cierre inesperado: " + "; ".join(partes) + ". Los originales "
                                "no se tocaron. Revisa la lista y reanuda lo que quieras.")

    def hay_trabajo_en_marcha(self):
        if self._ocupado == "importando":
            return True
        return bool(self.servicio is not None and self.servicio.hay_trabajo_en_marcha())

    def cerrar(self):
        """Al salir del programa: cancela lo que se esté importando y apaga el motor (lo en curso queda en pausa)."""
        self._cerrado = True
        if self._tic_id is not None:
            try:
                self.raiz.after_cancel(self._tic_id)
            except tk.TclError:
                pass                                   # la ventana ya no existe
            self._tic_id = None
        if self._cancelar is not None:
            self._cancelar.set()
        if self._hilo is not None:
            self._hilo.join(timeout=5)
        if self.servicio is not None:
            try:
                self.servicio.apagar()
            except Exception as e:
                self._registrar(f"Error al apagar el motor de lotes: {e}")

    # ------------------------------------------------------------------ construcción de la pantalla
    def _construir(self):
        p = self.padre
        p.columnconfigure(0, weight=3)
        p.columnconfigure(1, weight=2)
        p.rowconfigure(1, weight=1)
        self.var_estado = tk.StringVar(value="")
        self._construir_documentos(p)
        self._construir_operacion(p)
        self._construir_trabajos(p)
        self._cambiar_operacion()

    def _tarjeta(self, padre, titulo, **grid):
        marco = ttk.Frame(padre, style="Tarjeta.TFrame", padding=(12, 8, 12, 8))
        marco.grid(**grid)
        ttk.Label(marco, text=titulo, style="Titulo.TLabel").grid(row=0, column=0, columnspan=4, sticky="w",
                                                                  pady=(0, 4))
        return marco

    def _construir_documentos(self, p):
        c = self._tarjeta(p, "1 · Documentos a procesar", row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 8))
        c.columnconfigure(0, weight=1)
        fila = ttk.Frame(c, style="Tarjeta.TFrame")
        fila.grid(row=1, column=0, columnspan=4, sticky="nsew")
        fila.columnconfigure(0, weight=1)
        self.lista = tk.Listbox(fila, height=4, activestyle="none", exportselection=False, selectmode="extended")
        self.lista.grid(row=0, column=0, sticky="nsew")
        barra = ttk.Scrollbar(fila, orient="vertical", command=self.lista.yview)
        barra.grid(row=0, column=1, sticky="ns")
        self.lista.configure(yscrollcommand=barra.set)
        botones = ttk.Frame(fila, style="Tarjeta.TFrame")
        botones.grid(row=0, column=2, sticky="n", padx=(8, 0))
        self.btn_carpeta = ttk.Button(botones, text="Agregar carpeta…", command=self.elegir_carpeta)
        self.btn_archivos = ttk.Button(botones, text="Agregar archivos…", command=self.elegir_archivos)
        self.btn_quitar_origen = ttk.Button(botones, text="Quitar", command=self.quitar_origenes)
        for k, b in enumerate((self.btn_carpeta, self.btn_archivos, self.btn_quitar_origen)):
            b.grid(row=k, column=0, sticky="ew", pady=1)
        self.app.ayuda(self.lista, "Carpetas y archivos que se procesarán. También puedes arrastrarlos aquí.")
        self.app.registrar_drop([self.lista], self._soltar)

        # ---- filtros
        self.var_tipos = {k: tk.BooleanVar(value=True) for k, _ in TIPOS_UI}
        self.var_todos = tk.BooleanVar(value=False)
        ttk.Label(c, text="Tipos:", style="Tarjeta.TLabel").grid(row=2, column=0, sticky="w", pady=(8, 0))
        tipos = ttk.Frame(c, style="Tarjeta.TFrame")
        tipos.grid(row=2, column=0, columnspan=4, sticky="w", padx=(46, 0), pady=(8, 0))
        self.chk_tipos = {}
        for k, (clave, texto) in enumerate(TIPOS_UI):
            self.chk_tipos[clave] = ttk.Checkbutton(tipos, text=texto, variable=self.var_tipos[clave])
            self.chk_tipos[clave].grid(row=0, column=k, padx=(0, 8))
        self.chk_todos = ttk.Checkbutton(tipos, text="Cualquier tipo", variable=self.var_todos,
                                         command=self._tipos_estado)
        self.chk_todos.grid(row=0, column=len(TIPOS_UI), padx=(0, 8))
        self.var_tam_min, self.var_tam_max = tk.StringVar(), tk.StringVar()
        self.var_desde, self.var_hasta = tk.StringVar(), tk.StringVar()
        self.var_incluir, self.var_excluir = tk.StringVar(), tk.StringVar()
        self.var_sub = tk.BooleanVar(value=True)
        f = ttk.Frame(c, style="Tarjeta.TFrame")
        f.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        ttk.Label(f, text="Tamaño (MB): de", style="Tarjeta.TLabel").grid(row=0, column=0, sticky="w")
        self.ent_tam_min = ttk.Entry(f, textvariable=self.var_tam_min, width=6)
        self.ent_tam_min.grid(row=0, column=1, padx=(4, 4))
        ttk.Label(f, text="a", style="Tarjeta.TLabel").grid(row=0, column=2)
        self.ent_tam_max = ttk.Entry(f, textvariable=self.var_tam_max, width=6)
        self.ent_tam_max.grid(row=0, column=3, padx=(4, 14))
        ttk.Label(f, text="Modificados desde", style="Tarjeta.TLabel").grid(row=0, column=4, sticky="w")
        self.ent_desde = ttk.Entry(f, textvariable=self.var_desde, width=11)
        self.ent_desde.grid(row=0, column=5, padx=(4, 4))
        ttk.Label(f, text="hasta", style="Tarjeta.TLabel").grid(row=0, column=6)
        self.ent_hasta = ttk.Entry(f, textvariable=self.var_hasta, width=11)
        self.ent_hasta.grid(row=0, column=7, padx=(4, 0))
        self.app.ayuda(self.ent_desde, "Fecha de modificación. Escríbela como AAAA-MM-DD (2025-03-31) o DD/MM/AAAA.")
        self.app.ayuda(self.ent_hasta, "Fecha de modificación. Escríbela como AAAA-MM-DD (2025-03-31) o DD/MM/AAAA.")
        g = ttk.Frame(c, style="Tarjeta.TFrame")
        g.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        g.columnconfigure(1, weight=1)
        g.columnconfigure(3, weight=1)
        ttk.Label(g, text="Nombre contiene:", style="Tarjeta.TLabel").grid(row=0, column=0, sticky="w")
        self.ent_incluir = ttk.Entry(g, textvariable=self.var_incluir)
        self.ent_incluir.grid(row=0, column=1, sticky="ew", padx=(4, 10))
        ttk.Label(g, text="Excluir:", style="Tarjeta.TLabel").grid(row=0, column=2, sticky="w")
        self.ent_excluir = ttk.Entry(g, textvariable=self.var_excluir)
        self.ent_excluir.grid(row=0, column=3, sticky="ew", padx=(4, 0))
        self.app.ayuda(self.ent_incluir, "Varias palabras separadas por coma. Sin comodines se entiende «contiene»; "
                                         "también puedes usar * y ?.")
        self.app.ayuda(self.ent_excluir, "Archivos cuyo nombre contenga estas palabras no se procesarán.")
        h = ttk.Frame(c, style="Tarjeta.TFrame")
        h.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        h.columnconfigure(2, weight=1)
        ttk.Checkbutton(h, text="Incluir subcarpetas", variable=self.var_sub).grid(row=0, column=0, sticky="w")
        self.btn_analizar = ttk.Button(h, text="Analizar", command=self.analizar)
        self.btn_analizar.grid(row=0, column=1, padx=(14, 8))
        self.var_analisis = tk.StringVar(value="")
        ttk.Label(h, textvariable=self.var_analisis, style="Suave.TLabel", wraplength=520, justify="left").grid(
            row=0, column=2, sticky="w")
        self.app.ayuda(self.btn_analizar, "Cuenta cuántos archivos se procesarían con estos filtros, sin hacer nada más.")

    def _construir_operacion(self, p):
        c = self._tarjeta(p, "2 · Qué hacer", row=0, column=1, sticky="nsew", pady=(0, 8))
        c.columnconfigure(1, weight=1)
        self.titulos_op = {o["clave"]: o["titulo"] for o in C.OPERACIONES_UI}
        self._op_por_titulo = {o["titulo"]: o["clave"] for o in C.OPERACIONES_UI}
        guardada = self.cfg.get("operacion")
        inicial = guardada if guardada in self.titulos_op else "comprimir"
        self.var_op = tk.StringVar(value=self.titulos_op[inicial])
        self.cmb_op = ttk.Combobox(c, textvariable=self.var_op, state="readonly",
                                   values=[o["titulo"] for o in C.OPERACIONES_UI])
        self.cmb_op.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.cmb_op.bind("<<ComboboxSelected>>", lambda e: self._cambiar_operacion())
        self.var_desc = tk.StringVar()
        ttk.Label(c, textvariable=self.var_desc, style="Suave.TLabel", wraplength=380, justify="left").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(2, 4))
        self.marco_opciones = ttk.Frame(c, style="Tarjeta.TFrame")
        self.marco_opciones.grid(row=3, column=0, columnspan=2, sticky="ew")
        self.marco_opciones.columnconfigure(1, weight=1)
        ttk.Label(c, text="Guardar resultados en:", style="Tarjeta.TLabel").grid(row=4, column=0, columnspan=2,
                                                                                  sticky="w", pady=(6, 0))
        self.var_salida = tk.StringVar(value=self.cfg.get("salida", ""))
        self.ent_salida = ttk.Entry(c, textvariable=self.var_salida)
        self.ent_salida.grid(row=5, column=0, sticky="ew")
        self.btn_salida = ttk.Button(c, text="Elegir…", command=self.elegir_salida)
        self.btn_salida.grid(row=5, column=1, padx=(6, 0))
        self.var_politica = tk.StringVar(value=self.cfg.get("politica", "numerar"))
        pol = ttk.Frame(c, style="Tarjeta.TFrame")
        pol.grid(row=6, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(pol, text="Si ya existe ese nombre:", style="Tarjeta.TLabel").grid(row=0, column=0, padx=(0, 6))
        ttk.Radiobutton(pol, text="numerarlo (1), (2)…", value="numerar", variable=self.var_politica).grid(row=0, column=1)
        ttk.Radiobutton(pol, text="omitirlo", value="omitir", variable=self.var_politica).grid(row=0, column=2,
                                                                                               padx=(8, 0))
        self.var_nombre = tk.StringVar()
        ttk.Label(c, text="Nombre del trabajo (opcional):", style="Tarjeta.TLabel").grid(row=7, column=0,
                                                                                         columnspan=2, sticky="w",
                                                                                         pady=(6, 0))
        self.ent_nombre = ttk.Entry(c, textvariable=self.var_nombre)
        self.ent_nombre.grid(row=8, column=0, columnspan=2, sticky="ew")
        rec = ttk.Frame(c, style="Tarjeta.TFrame")
        rec.grid(row=9, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.var_procesos = tk.StringVar(value=str(self.cfg.get("trabajadores", "")))
        self.var_memoria = tk.StringVar(value=str(self.cfg.get("memoria_mb", "")))
        ttk.Label(rec, text="Procesos a la vez:", style="Tarjeta.TLabel").grid(row=0, column=0)
        self.spn_procesos = ttk.Spinbox(rec, from_=1, to=MAX_PROCESOS_UI, width=4, textvariable=self.var_procesos,
                                        command=self._aplicar_recursos)
        self.spn_procesos.grid(row=0, column=1, padx=(4, 12))
        ttk.Label(rec, text="Memoria máx. (MB):", style="Tarjeta.TLabel").grid(row=0, column=2)
        self.spn_memoria = ttk.Spinbox(rec, from_=256, to=262144, increment=256, width=7,
                                       textvariable=self.var_memoria, command=self._aplicar_recursos)
        self.spn_memoria.grid(row=0, column=3, padx=(4, 0))
        for w in (self.spn_procesos, self.spn_memoria):
            w.bind("<Return>", lambda e: self._aplicar_recursos())
            w.bind("<FocusOut>", lambda e: self._aplicar_recursos())
        self.app.ayuda(self.spn_procesos, "Cuántos documentos se procesan a la vez. Más procesos terminan antes, "
                                          "pero usan más memoria y procesador.")
        self.app.ayuda(self.spn_memoria, "Memoria total que pueden usar todos los procesos juntos. Si no alcanza, "
                                         "el programa espera en vez de arriesgar el equipo.")

    def _construir_trabajos(self, p):
        c = self._tarjeta(p, "3 · Trabajos", row=1, column=0, columnspan=2, sticky="nsew")
        c.columnconfigure(0, weight=1)
        c.rowconfigure(1, weight=1)
        cols = ("nombre", "operacion", "estado", "progreso", "archivos", "errores", "omitidos")
        self.arbol = ttk.Treeview(c, columns=cols, show="headings", height=5, selectmode="browse")
        for col, texto, ancho, ancla in (("nombre", "Trabajo", 230, "w"), ("operacion", "Operación", 150, "w"),
                                         ("estado", "Estado", 140, "w"), ("progreso", "Progreso", 70, "e"),
                                         ("archivos", "Archivos", 110, "e"), ("errores", "Con error", 80, "e"),
                                         ("omitidos", "Omitidos", 80, "e")):
            self.arbol.heading(col, text=texto)
            self.arbol.column(col, width=ancho, anchor=ancla, stretch=(col == "nombre"))
        self.arbol.grid(row=1, column=0, sticky="nsew")
        barra = ttk.Scrollbar(c, orient="vertical", command=self.arbol.yview)
        barra.grid(row=1, column=1, sticky="ns")
        self.arbol.configure(yscrollcommand=barra.set)
        self.arbol.bind("<<TreeviewSelect>>", lambda e: self._actualizar_botones())
        self.arbol.bind("<Double-1>", lambda e: self.ver_errores())
        fila = ttk.Frame(c, style="Tarjeta.TFrame")
        fila.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.botones = {}
        for clave, texto, comando in (("pausar", "Pausar", self.pausar), ("reanudar", "Reanudar", self.reanudar),
                                      ("cancelar", "Cancelar", self.cancelar),
                                      ("reintentar", "Reintentar los errores", self.reintentar),
                                      ("errores", "Ver errores", self.ver_errores),
                                      ("abrir", "Abrir resultados", self.abrir_resultados),
                                      ("quitar", "Quitar de la lista", self.quitar),
                                      ("quitar_fin", "Quitar terminados", self.quitar_terminados)):
            self.botones[clave] = ttk.Button(fila, text=texto, command=comando)
            self.botones[clave].pack(side="left", padx=(0, 6))
        self.btn_cancelar_import = ttk.Button(fila, text="Cancelar importación", command=self.cancelar_importacion)
        ttk.Label(c, textvariable=self.var_estado, style="Suave.TLabel", wraplength=1000, justify="left").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self._fila_botones = fila

    # ------------------------------------------------------------------ operación elegida
    def operacion(self):
        return self._op_por_titulo[self.var_op.get()]

    def _cambiar_operacion(self):
        clave = self.operacion()
        op = next(o for o in C.OPERACIONES_UI if o["clave"] == clave)
        self.var_desc.set(op["descripcion"])
        self.cfg["operacion"] = clave
        for w in self.marco_opciones.winfo_children():
            w.destroy()
        self._conv, self._vars_campos = {}, {}
        fila = 0
        for campo in OPERACIONES_FORMULARIO[clave]:
            fila = self._crear_campo(campo, fila)
        if clave == "organizar":
            ttk.Label(self.marco_opciones, text=AYUDA_PLANTILLAS, style="Suave.TLabel", wraplength=380,
                      justify="left").grid(row=fila, column=0, columnspan=2, sticky="w")
        if clave == "dividir":
            self._modo_dividir_cambio()
        for k, v in self.chk_tipos.items():
            permitido = ("todos" in op["tipos"]) or (k in op["tipos"])
            self.var_tipos[k].set(permitido)
        self.var_todos.set("todos" in op["tipos"])
        self._tipos_estado(op)

    def _tipos_estado(self, op=None):
        if op is None:
            op = next(o for o in C.OPERACIONES_UI if o["clave"] == self.operacion())
        admite_todos = "todos" in op["tipos"]
        self.chk_todos.state(["!disabled"] if admite_todos else ["disabled"])
        if not admite_todos:
            self.var_todos.set(False)
        for k, chk in self.chk_tipos.items():
            permitido = admite_todos or (k in op["tipos"])
            if not permitido:
                self.var_tipos[k].set(False)
            chk.state(["!disabled"] if permitido and not self.var_todos.get() else ["disabled"])

    def _crear_campo(self, campo, fila):
        m, clave, tipo = self.marco_opciones, campo["clave"], campo["tipo"]
        if tipo == "casilla":
            var = tk.BooleanVar(value=campo["inicial"])
            ttk.Checkbutton(m, text=campo["etiqueta"], variable=var).grid(row=fila, column=0, columnspan=2,
                                                                          sticky="w")
        else:
            ttk.Label(m, text=campo["etiqueta"] + ":", style="Tarjeta.TLabel").grid(row=fila, column=0, sticky="w",
                                                                                     padx=(0, 6), pady=1)
            if tipo == "lista":
                self._conv[clave] = {txt: val for val, txt in campo["opciones"]}
                var = tk.StringVar(value=next(t for v, t in campo["opciones"] if v == campo["inicial"]))
                w = ttk.Combobox(m, textvariable=var, state="readonly", values=[t for _, t in campo["opciones"]])
                if clave == "modo":
                    w.bind("<<ComboboxSelected>>", lambda e: self._modo_dividir_cambio(cambio=True))
            else:
                var = tk.StringVar(value=campo["inicial"])
                w = ttk.Entry(m, textvariable=var, show="•" if tipo == "clave" else "")
            w.grid(row=fila, column=1, sticky="ew", pady=1)
            setattr(self, f"campo_{clave}", w)
        self._vars_campos[clave] = var
        return fila + 1

    def _modo_dividir_cambio(self, cambio=False):
        modo = self._conv["modo"][self._vars_campos["modo"].get()]
        inicial, ayuda = VALOR_DIVIDIR[modo]
        entrada = self.campo_valor
        if cambio:
            self._vars_campos["valor"].set(inicial)
        entrada.configure(state="normal" if ayuda else "disabled")
        self.app.ayuda(entrada, ayuda or "Este modo no necesita ningún valor.")

    def valores_formulario(self):
        v = {}
        for clave, var in self._vars_campos.items():
            valor = var.get()
            v[clave] = self._conv[clave].get(valor, valor) if clave in self._conv else valor
        v["politica"] = self.var_politica.get()
        return v

    # ------------------------------------------------------------------ documentos
    def agregar_origen(self, ruta):
        ruta = os.path.abspath(ruta)
        if not os.path.exists(ruta):
            return False
        clave = os.path.normcase(ruta)
        if any(os.path.normcase(o) == clave for o in self.origenes):
            return False
        self.origenes.append(ruta)
        self.lista.insert("end", ("📁 " if os.path.isdir(ruta) else "📄 ") + ruta)
        self.var_analisis.set("")
        return True

    def elegir_carpeta(self):
        ruta = filedialog.askdirectory(parent=self.raiz, title="Elige una carpeta con documentos", mustexist=True)
        if ruta:
            self.agregar_origen(ruta)

    def elegir_archivos(self):
        rutas = filedialog.askopenfilenames(parent=self.raiz, title="Elige documentos")
        for r in rutas or ():
            self.agregar_origen(r)

    def _soltar(self, evento):
        for r in self.raiz.tk.splitlist(evento.data):
            self.agregar_origen(r)

    def quitar_origenes(self):
        for i in reversed(self.lista.curselection()):
            self.lista.delete(i)
            del self.origenes[i]
        self.var_analisis.set("")

    def elegir_salida(self):
        ruta = filedialog.askdirectory(parent=self.raiz, title="Carpeta donde guardar los resultados")
        if ruta:
            self.var_salida.set(ruta)

    # ------------------------------------------------------------------ recursos
    def _aplicar_recursos(self, desde_pantalla=True):
        """Procesos y memoria: se aplican al motor y se recuerdan para la próxima vez."""
        s = self.servicio
        if s is None:
            return
        if not desde_pantalla:           # primera vez: lo recordado se aplica; lo demás se muestra
            cambios = {}
            for var, clave, destino in ((self.var_procesos, "trabajadores", "trabajadores"),
                                        (self.var_memoria, "presupuesto_mb", "presupuesto_mb")):
                if var.get().strip().isdigit():
                    cambios[destino] = int(var.get())
            if cambios:
                try:
                    s.configurar(**cambios)
                except ErrorServicio:
                    pass
            cfg = s.estado_recursos()["config"]
            self.var_procesos.set(str(cfg["trabajadores"]))
            self.var_memoria.set(str(cfg["presupuesto_mb"]))
            return
        try:
            n, memoria = int(self.var_procesos.get()), int(self.var_memoria.get())
        except ValueError:
            return self._restaurar_recursos("Escribe números enteros en «Procesos a la vez» y «Memoria máx.».")
        try:
            s.configurar(trabajadores=n, presupuesto_mb=memoria)
        except ErrorServicio as e:
            return self._restaurar_recursos(str(e))
        self.cfg.update(trabajadores=n, memoria_mb=memoria)

    def _restaurar_recursos(self, motivo):
        cfg = self.servicio.estado_recursos()["config"]
        self.var_procesos.set(str(cfg["trabajadores"]))
        self.var_memoria.set(str(cfg["presupuesto_mb"]))
        self.var_estado.set(motivo)

    # ------------------------------------------------------------------ analizar y crear (en un hilo aparte)
    def _filtros(self):
        tipos = ["todos"] if self.var_todos.get() else [k for k, v in self.var_tipos.items() if v.get()]
        return filtros_desde_formulario(tipos, self.var_tam_min.get(), self.var_tam_max.get(), self.var_desde.get(),
                                        self.var_hasta.get(), self.var_incluir.get(), self.var_excluir.get(),
                                        self.var_sub.get())

    def _avisar(self, texto):
        messagebox.showwarning(TITULO, texto, parent=self.raiz)

    def _iniciar_hilo(self, tipo, objetivo, *args):
        self._ocupado = tipo
        self._cancelar = threading.Event()
        self._hilo = threading.Thread(target=objetivo, args=args + (self._cancelar,), daemon=True)
        self._actualizar_botones()
        self._hilo.start()

    def analizar(self):
        if self._ocupado:
            return
        try:
            if not self.origenes:
                raise ErrorServicio("Agrega al menos una carpeta o archivo.")
            filtros = self._filtros()
        except ErrorServicio as e:
            return self._avisar(str(e))
        servicio = self._asegurar_servicio()
        if servicio is None:
            return self._avisar("El motor de lotes no está disponible: " + (self.error_motor or "error desconocido"))
        self.var_analisis.set("Analizando…")
        self._iniciar_hilo("analizando", self._hilo_analizar, servicio, list(self.origenes), filtros)

    def _hilo_analizar(self, servicio, origenes, filtros, cancelar):
        try:
            r = servicio.analizar(origenes, filtros, cancelar, lambda d: self._cola.put(("analisis", d)))
            self._cola.put(("analisis_fin", r))
        except Exception as e:
            self._cola.put(("fallo", f"{type(e).__name__}: {e}"))

    def crear_trabajo(self):
        """Valida el formulario y crea el trabajo (la importación se hace en un hilo y se puede cancelar)."""
        if self._ocupado:
            return
        servicio = self._asegurar_servicio()
        if servicio is None:
            return self._avisar("El motor de lotes no está disponible: " + (self.error_motor or "error desconocido"))
        try:
            if not self.origenes:
                raise ErrorServicio("Agrega al menos una carpeta o archivo a procesar.")
            op = self.operacion()
            filtros = self._filtros()
            opciones, secretos = opciones_desde_formulario(op, self.valores_formulario())
            params = dict(nombre=self.var_nombre.get().strip(), operacion=op, opciones=opciones,
                          carpeta_salida=self.var_salida.get().strip(), origenes=list(self.origenes),
                          filtros=filtros, secretos=secretos)
            C.validar_opciones(op, opciones, secretos)
        except ErrorServicio as e:
            return self._avisar(str(e))
        self.cfg.update(salida=params["carpeta_salida"], politica=opciones["politica"])
        self.var_estado.set("Importando documentos…")
        self._iniciar_hilo("importando", self._hilo_crear, servicio, params)

    def _hilo_crear(self, servicio, params, cancelar):
        try:
            r = servicio.crear_trabajo(cancelar=cancelar, emitir=lambda d: self._cola.put(("importando", d)), **params)
            self._cola.put(("creado", r))
        except C.ImportacionCancelada as e:
            self._cola.put(("cancelado", str(e)))
        except ErrorServicio as e:
            self._cola.put(("error", str(e)))
        except Exception as e:
            self._cola.put(("fallo", f"{type(e).__name__}: {e}"))

    def cancelar_importacion(self):
        if self._cancelar is not None:
            self._cancelar.set()
            self.var_estado.set("Cancelando la importación…")

    def _terminar_hilo(self):
        self._ocupado, self._hilo, self._cancelar = None, None, None
        self._actualizar_botones()

    def _atender_cola(self):
        try:
            while True:
                tipo, dato = self._cola.get_nowait()
                if tipo == "analisis":
                    self.var_analisis.set("Analizando… " + texto_importacion(dato))
                elif tipo == "analisis_fin":
                    self._terminar_hilo()
                    self.var_analisis.set("Se cancelló el análisis." if dato["cancelado"] else
                                          "Se procesarían " + texto_importacion(dato))
                elif tipo == "importando":
                    self.var_estado.set(f"Importando… {miles(dato['nuevos'])} archivos encontrados"
                                        f" ({miles(dato['carpetas'])} carpetas revisadas)")
                elif tipo == "creado":
                    self._terminar_hilo()
                    self._limpiar_claves()
                    extra = f" ({miles(dato['repetidos'])} repetidos no se contaron)" if dato["repetidos"] else ""
                    self.var_estado.set(f"Trabajo creado con {miles(dato['importados'])} archivos{extra}. "
                                        "Empieza en cuanto le toque en la cola.")
                    self.var_nombre.set("")
                    self._refrescar(seleccionar=dato["trabajo_id"])
                elif tipo in ("error", "cancelado"):
                    self._terminar_hilo()
                    self.var_estado.set(dato if tipo == "cancelado" else "")
                    if tipo == "error":
                        self._avisar(dato)
                elif tipo == "fallo":
                    self._terminar_hilo()
                    self._registrar("Fallo inesperado en la pestaña Lotes: " + dato)
                    self.var_estado.set("Ocurrió un error inesperado: " + dato[:200])
                    messagebox.showerror(TITULO, "Ocurrió un error inesperado:\n" + dato[:400], parent=self.raiz)
        except queue.Empty:
            pass

    def _limpiar_claves(self):
        for clave in ("clave", "clave2", "clave_duenio"):
            var = self._vars_campos.get(clave)
            if var is not None:
                var.set("")

    # ------------------------------------------------------------------ tabla de trabajos
    def _tic(self):
        if self._cerrado:
            return
        try:
            self._atender_cola()
            if self.servicio is not None and (self._hay_activos or self.padre.winfo_ismapped()):
                self._refrescar()
        except tk.TclError:
            return                                  # la ventana se cerró
        except Exception as e:
            self._registrar("Error al actualizar la pestaña Lotes: " + repr(e))
        self._tic_id = self.raiz.after(INTERVALO_MS, self._tic)

    def _refrescar(self, seleccionar=None):
        if self.servicio is None:
            return
        filas = self.servicio.resumen_trabajos()
        vistos = set()
        for f in filas:
            iid = str(f["id"])
            vistos.add(iid)
            c = f["contadores"]
            valores = (f["nombre"], self.titulos_op.get(f["operacion"], f["operacion"]), texto_estado(f),
                       texto_progreso(f), texto_hechos(f), miles(c["error"]), miles(c["omitido"]))
            if iid not in self._valores_fila:
                self.arbol.insert("", "end", iid=iid, values=valores)
            elif self._valores_fila[iid] != valores:
                self.arbol.item(iid, values=valores)
            self._valores_fila[iid] = valores
            self._filas[iid] = f
        for iid in set(self._valores_fila) - vistos:
            if self.arbol.exists(iid):
                self.arbol.delete(iid)
            self._valores_fila.pop(iid, None)
            self._filas.pop(iid, None)
        if seleccionar is not None and self.arbol.exists(str(seleccionar)):
            self.arbol.selection_set(str(seleccionar))
            self.arbol.see(str(seleccionar))
        self._hay_activos = any(f["estado"] in ("preparando", "listo", "en_curso", "cancelando") for f in filas)
        self._actualizar_botones()

    def _fila_sel(self):
        sel = self.arbol.selection()
        return self._filas.get(sel[0]) if sel else None

    def _actualizar_botones(self):
        f = self._fila_sel()
        estado = f["estado"] if f else None
        c = f["contadores"] if f else {}
        pausando = bool(f and f.get("pausando"))
        listo = self.servicio is not None and not self._ocupado
        reglas = {
            "pausar": estado in ("en_curso", "listo") and not pausando,
            "reanudar": estado == "pausado" or (estado == "en_curso" and pausando),
            "cancelar": estado in ("preparando", "listo", "en_curso", "pausado"),
            "reintentar": estado in ("terminado", "cancelado", "pausado") and bool(c.get("error")),
            "errores": bool(f and c.get("error")),
            "abrir": bool(f),
            "quitar": estado in ("terminado", "cancelado"),
            "quitar_fin": any(x["estado"] in ("terminado", "cancelado") for x in self._filas.values()),
        }
        for clave, activo in reglas.items():
            self.botones[clave].state(["!disabled"] if (activo and self.servicio is not None) else ["disabled"])
        ocupado = self._ocupado is not None
        for b in (self.btn_carpeta, self.btn_archivos, self.btn_quitar_origen, self.btn_analizar):
            b.state(["disabled"] if ocupado else ["!disabled"])
        if self._ocupado == "importando":
            self.btn_cancelar_import.pack(side="right")
        else:
            self.btn_cancelar_import.pack_forget()
        del listo

    # ------------------------------------------------------------------ acciones sobre un trabajo
    def _pedir_clave(self, nombre, confirmar):
        texto = f"Escribe la contraseña del trabajo «{nombre}».\nPor seguridad no se guarda en el disco."
        clave = simpledialog.askstring(TITULO, texto, show="•", parent=self.raiz)
        if not clave:
            return None
        if confirmar:
            otra = simpledialog.askstring(TITULO, "Repite la contraseña:", show="•", parent=self.raiz)
            if otra != clave:
                self._avisar("Las dos contraseñas no coinciden.")
                return None
        return clave

    def _con_claves(self, fila, funcion):
        s = self.servicio
        faltan = s.secretos_faltantes(fila["id"])
        if faltan:
            clave = self._pedir_clave(fila["nombre"], confirmar=(fila["operacion"] == "proteger"))
            if clave is None:
                return
            s.definir_secretos(fila["id"], {k: clave for k in faltan})
        funcion(fila["id"])

    def _ejecutar(self, funcion, con_claves=False):
        fila = self._fila_sel()
        if fila is None or self.servicio is None:
            return
        try:
            if con_claves:
                self._con_claves(fila, funcion)
            else:
                funcion(fila["id"])
        except ErrorServicio as e:
            self._avisar(str(e))
        self._refrescar()

    def pausar(self):
        self._ejecutar(self.servicio.pausar)

    def reanudar(self):
        self._ejecutar(lambda t: self.servicio.reanudar(t), con_claves=True)

    def cancelar(self):
        fila = self._fila_sel()
        if fila is None:
            return
        if messagebox.askyesno(TITULO, f"¿Cancelar el trabajo «{fila['nombre']}»?\n\nLo que ya se terminó se "
                                       "conserva; lo pendiente no se procesará.", parent=self.raiz):
            self._ejecutar(self.servicio.cancelar)

    def reintentar(self):
        self._ejecutar(lambda t: self.servicio.reintentar(t), con_claves=True)

    def quitar(self):
        fila = self._fila_sel()
        if fila is None:
            return
        self._ejecutar(self.servicio.quitar_trabajo)
        self.var_estado.set("Se quitó de la lista. No se borró ningún documento ni resultado.")

    def quitar_terminados(self):
        s = self.servicio
        n = 0
        for f in list(self._filas.values()):
            if f["estado"] in ("terminado", "cancelado"):
                try:
                    s.quitar_trabajo(f["id"])
                    n += 1
                except ErrorServicio:
                    pass
        self._refrescar()
        self.var_estado.set(f"Se quitaron {n} trabajo(s) de la lista. No se borró ningún documento ni resultado.")

    def abrir_resultados(self):
        fila = self._fila_sel()
        if fila is None:
            return
        ruta = fila["carpeta_salida"]
        if os.path.isdir(ruta):
            _abrir(ruta)
        else:
            self._avisar("Todavía no existe la carpeta de resultados:\n" + ruta)

    def ver_errores(self):
        fila = self._fila_sel()
        if fila is None or self.servicio is None or not fila["contadores"].get("error"):
            return
        errores = self.servicio.errores(fila["id"], 200)
        ventana = tk.Toplevel(self.raiz)
        ventana.title(f"Errores de «{fila['nombre']}»")
        ventana.geometry("820x380")
        ventana.transient(self.raiz)
        ventana.columnconfigure(0, weight=1)
        ventana.rowconfigure(1, weight=1)
        total = fila["contadores"]["error"]
        ttk.Label(ventana, text=f"{miles(total)} archivo(s) con error" +
                  (f" (se muestran los primeros {len(errores)})" if total > len(errores) else "") +
                  ". Los originales no se tocaron.", padding=8).grid(row=0, column=0, sticky="w")
        arbol = ttk.Treeview(ventana, columns=("archivo", "motivo", "intentos"), show="headings")
        for col, texto, ancho in (("archivo", "Archivo", 260), ("motivo", "Qué pasó", 460), ("intentos", "Intentos", 70)):
            arbol.heading(col, text=texto)
            arbol.column(col, width=ancho, anchor="w" if col != "intentos" else "e")
        for e in errores:
            nombre = ", ".join(e["archivos"][:3]) + (f" (+{len(e['archivos']) - 3})" if len(e["archivos"]) > 3 else "")
            arbol.insert("", "end", values=(nombre, e["mensaje"] or e["codigo"] or "", e["intentos"]))
        arbol.grid(row=1, column=0, sticky="nsew", padx=8)
        ttk.Button(ventana, text="Cerrar", command=ventana.destroy).grid(row=2, column=0, sticky="e", padx=8, pady=8)
        self._ventana_errores = ventana
