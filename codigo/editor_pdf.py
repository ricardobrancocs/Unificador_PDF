# -*- coding: utf-8 -*-
"""
Editor visual de PDF (pestaña «Editar y marcar»).
Las ediciones se guardan como una lista de diccionarios en coordenadas visibles de la página (puntos);
motor_pdf.aplicar_ediciones() las escribe en el PDF al guardar.
"""

import copy
import os
from collections import OrderedDict
import tkinter as tk
from tkinter import colorchooser, ttk

from plataforma import es_windows as _es_windows, fuente as _fuente
import motor_pdf as m
from grilla_paginas import GrillaPaginas

GRIS = "#5F6B7A"
FAMILIAS = {"helv": "Arial", "tiro": "Times New Roman", "cour": "Courier New"}
NOMBRES_FUENTE = {"Helvetica / Arial": "helv", "Times": "tiro", "Courier": "cour"}
COLORES = [("#000000", "Negro"), ("#1F4FD1", "Azul"), ("#C62828", "Rojo"), ("#2E7D32", "Verde"),
           ("#F9D71C", "Amarillo"), ("#FFFFFF", "Blanco")]
HERRAMIENTAS = [
    ("seleccionar", "↖", "Seleccionar y mover (Supr borra · doble clic edita un texto)"),
    ("texto", "T", "Escribir texto: haz clic donde quieras escribir"),
    ("cambiar", "✎", "Cambiar un texto existente: haz clic sobre el texto"),
    ("marca_si", "✓", "Marcar ✓: clic en la casilla"),
    ("marca_no", "✗", "Marcar ✗: clic en la casilla"),
    ("resaltar", "▬", "Resaltar: arrastra sobre el texto"),
    ("trazo", "✐", "Dibujar a mano alzada"),
    ("rect", "□", "Rectángulo: arrastra"),
    ("elipse", "○", "Óvalo: arrastra"),
    ("linea", "╱", "Línea: arrastra"),
    ("flecha", "→", "Flecha: arrastra"),
    ("tapar", "▮", "Tapar / borrar: arrastra sobre lo que quieras tapar (con qué, lo eliges en «Tapar con»)"),
    ("imagen", "▣", "Imagen o firma: elige o dibuja una firma y haz clic o arrastra"),
]
ZOOMS = ["Ajustar al ancho", "75 %", "100 %", "125 %", "150 %", "200 %"]


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c * 255)))) for c in rgb)


def _rgb(hx):
    hx = hx.lstrip("#")
    return tuple(int(hx[i:i + 2], 16) / 255 for i in (0, 2, 4))


TAPAR_AUTOMATICO = "Automático"
TAPAR_COLOR_ELEGIDO = "Color elegido"
MODOS_TAPAR = (TAPAR_AUTOMATICO, TAPAR_COLOR_ELEGIDO)
NOTAS_TAPAR = {TAPAR_AUTOMATICO: "Negro o blanco tapan de ese color; con otro color se borra y queda el fondo.",
               TAPAR_COLOR_ELEGIDO: "Tapa con el color que elegiste arriba."}


def relleno_de_tapar(color_hex, modo):
    """Con qué se rellena un recuadro de «Tapar»: un color (r, g, b) o None («borrar»: el motor usa el color del fondo).
    · Automático: negro → negro (censurar), blanco → blanco puro; cualquier otro color → el del fondo (como siempre).
    · Color elegido: exactamente el color que se eligió."""
    if modo == TAPAR_COLOR_ELEGIDO:
        return _rgb(color_hex)
    c = color_hex.lower()
    if c == "#000000":
        return (0.0, 0.0, 0.0)
    if c == "#ffffff":
        return (1.0, 1.0, 1.0)
    return None


def _caja(e):
    """Rectángulo que ocupa una edición (para seleccionar y mover)."""
    if "rect" in e:
        x0, y0, x1, y1 = e["rect"]
        if e["tipo"] == "cambiar" and e.get("texto"):   # el texto nuevo puede ser más largo que el original
            fuente = m.FUENTES_PDF.get((e.get("fuente", "helv"), bool(e.get("negrita"))), "helv")
            ancho = max(m.pymupdf.get_text_length(l, fontname=fuente, fontsize=float(e.get("tamano", 12)))
                        for l in e["texto"].split("\n"))
            x1 = max(x1, x0 + ancho)
    elif "puntos" in e:
        xs, ys = [p[0] for p in e["puntos"]], [p[1] for p in e["puntos"]]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    else:
        (ax, ay), (bx, by) = e["desde"], e["hasta"]
        x0, y0, x1, y1 = min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def _mover(e, dx, dy):
    if "rect" in e:
        x0, y0, x1, y1 = e["rect"]
        e["rect"] = (x0 + dx, y0 + dy, x1 + dx, y1 + dy)
    if "puntos" in e:
        e["puntos"] = [(x + dx, y + dy) for x, y in e["puntos"]]
    if "desde" in e:
        e["desde"] = (e["desde"][0] + dx, e["desde"][1] + dy)
        e["hasta"] = (e["hasta"][0] + dx, e["hasta"][1] + dy)



def texto_sin_documento(con_arrastre):
    """Texto de la pantalla del editor cuando aún no hay documento. Solo promete «arrastrarlo aquí» si el equipo puede."""
    como = "«Abrir documento…», «⇩ Desde la lista» o arrastrándolo aquí." if con_arrastre \
        else "«Abrir documento…» o «⇩ Desde la lista»."
    return ("✎\n\nAbre un documento para modificarlo o marcarlo:\n" + como + "\n\n"
            "Podrás escribir, marcar ✓ / ✗, resaltar, dibujar, tapar,\n"
            "cambiar textos y poner tu firma.")


class PanelFirma(tk.Toplevel):
    """Ventana para dibujar una firma con el mouse (queda vectorial: nítida a cualquier tamaño)."""

    def __init__(self, master, al_aceptar):
        super().__init__(master)
        self.title("Dibuja tu firma")
        self.resizable(False, False)
        self.transient(master)
        self.al_aceptar = al_aceptar
        self.trazos, self.actual = [], None
        ttk.Label(self, text="Firma con el mouse dentro del recuadro:", padding=(12, 10, 12, 4)).pack(anchor="w")
        self.c = tk.Canvas(self, width=520, height=200, bg="white", highlightthickness=1,
                           highlightbackground="#B0B8C4", cursor="pencil")
        self.c.pack(padx=12)
        self.c.create_line(30, 160, 490, 160, fill="#D0D7E2", dash=(4, 3))
        self.c.bind("<ButtonPress-1>", self._inicio)
        self.c.bind("<B1-Motion>", self._mover)
        self.c.bind("<ButtonRelease-1>", lambda e: setattr(self, "actual", None))
        b = ttk.Frame(self, padding=12)
        b.pack(fill="x")
        ttk.Button(b, text="Borrar", command=self._limpiar).pack(side="left")
        ttk.Button(b, text="Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(b, text="✔ Usar esta firma", command=self._aceptar).pack(side="right", padx=6)
        self.grab_set()

    def _inicio(self, e):
        self.actual = [(e.x, e.y)]
        self.trazos.append(self.actual)

    def _mover(self, e):
        if self.actual is None:
            return
        x0, y0 = self.actual[-1]
        self.actual.append((e.x, e.y))
        self.c.create_line(x0, y0, e.x, e.y, width=2.5, capstyle="round", smooth=True, tags="firma")

    def _limpiar(self):
        self.trazos = []
        self.c.delete("firma")

    def _aceptar(self):
        puntos = [p for t in self.trazos for p in t]
        if len(puntos) < 3:
            return
        xs, ys = [p[0] for p in puntos], [p[1] for p in puntos]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
        w, h = max(x1 - x0, 1), max(y1 - y0, 1)
        norm = [[((x - x0) / w, (y - y0) / h) for x, y in t] for t in self.trazos if len(t) > 1]
        self.destroy()
        self.al_aceptar({"trazos": norm, "aspecto": w / h})


class EditorPDF(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, style="Tarjeta.TFrame", padding=8)
        self.app = app
        self.servicio = app.servicio
        self.ruta = None
        self.tamanos = []           # (ancho, alto) visibles de cada página, en puntos
        self.pagina = 0
        self.ediciones = []
        self.historial, self.rehacer_pila = [], []
        self.sel = None
        self.modificado = False
        self._siguiente_id = 1
        self.herramienta = tk.StringVar(value="texto")
        self.var_color = "#1F4FD1"
        self.var_tapar = tk.StringVar(value=TAPAR_AUTOMATICO)
        self.var_grosor = tk.IntVar(value=2)
        self.var_tamano = tk.IntVar(value=12)
        self.var_fuente = tk.StringVar(value="Helvetica / Arial")
        self.var_negrita = tk.BooleanVar(value=False)
        self.var_zoom = tk.StringVar(value="Ajustar al ancho")
        self.imagen_actual = None
        self._fotos = OrderedDict()   # imágenes para el lienzo (las más usadas)
        self._fondos = {}             # páginas con lo tapado/cambiado ya borrado (vista exacta)
        self._fondo_exacto = False
        self._arrastre = None
        self._entrada = None
        self._construir()

    # ================================================================== interfaz
    def _construir(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        b1 = ttk.Frame(self, style="Tarjeta.TFrame")
        b1.grid(row=0, column=0, sticky="ew")
        self.controles = []

        def boton(padre, texto, cmd, ayuda=None, **kw):
            b = ttk.Button(padre, text=texto, command=cmd, **kw)
            b.pack(side="left", padx=(0, 4))
            self.controles.append(b)
            if ayuda:
                self.app.ayuda(b, ayuda)
            return b

        boton(b1, "Abrir documento…", self.abrir_dialogo, "PDF, Word, Excel, PowerPoint, imágenes…")
        boton(b1, "⇩ Desde la lista", self.desde_lista, "Editar el archivo seleccionado en la pestaña 1")
        boton(b1, "✕ Cerrar", self.cerrar, "Cerrar el documento (sin guardar los cambios)")
        ttk.Separator(b1, orient="vertical").pack(side="left", fill="y", padx=6)
        boton(b1, "‹", lambda: self.ir(self.pagina - 1), "Página anterior (RePág)", width=3)
        self.var_num = tk.StringVar(value="")
        ent = ttk.Entry(b1, textvariable=self.var_num, width=5, justify="center")
        ent.pack(side="left")
        ent.bind("<Return>", lambda e: self._ir_entrada())
        self.lbl_total = ttk.Label(b1, text="", style="Tarjeta.TLabel")
        self.lbl_total.pack(side="left", padx=(4, 4))
        boton(b1, "›", lambda: self.ir(self.pagina + 1), "Página siguiente (AvPág)", width=3)
        ttk.Label(b1, text="Zoom:", style="Tarjeta.TLabel").pack(side="left", padx=(10, 4))
        combo = ttk.Combobox(b1, textvariable=self.var_zoom, values=ZOOMS, state="readonly", width=15)
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", lambda e: (self.lienzo.focus_set(), self.dibujar(True)))
        self.controles.append(combo)
        self.lbl_doc = ttk.Label(b1, text="", style="Suave.TLabel")
        self.lbl_doc.pack(side="left", padx=10)

        # Propiedades
        b2 = ttk.Frame(self, style="Tarjeta.TFrame")
        b2.grid(row=1, column=0, sticky="ew", pady=(6, 6))
        ttk.Label(b2, text="Color:", style="Tarjeta.TLabel").pack(side="left")
        self.botones_color = []
        for hx, nombre in COLORES:
            c = tk.Button(b2, bg=hx, activebackground=hx, width=2, relief="raised", bd=1,
                          command=lambda h=hx: self._fijar_color(h), cursor="hand2")
            c.pack(side="left", padx=1)
            self.app.ayuda(c, nombre)
            self.botones_color.append((c, hx))
        boton(b2, "…", self._elegir_color, "Más colores", width=3)
        ttk.Label(b2, text="Grosor:", style="Tarjeta.TLabel").pack(side="left", padx=(10, 2))
        sp = ttk.Spinbox(b2, from_=1, to=20, textvariable=self.var_grosor, width=3, command=self._aplicar_props)
        sp.pack(side="left")
        ttk.Label(b2, text="Letra:", style="Tarjeta.TLabel").pack(side="left", padx=(10, 2))
        sp2 = ttk.Spinbox(b2, from_=5, to=96, textvariable=self.var_tamano, width=4, command=self._aplicar_props)
        sp2.pack(side="left")
        cf = ttk.Combobox(b2, textvariable=self.var_fuente, values=list(NOMBRES_FUENTE), state="readonly", width=16)
        cf.pack(side="left", padx=(4, 0))
        cf.bind("<<ComboboxSelected>>", lambda e: self._aplicar_props())
        cn = ttk.Checkbutton(b2, text="Negrita", variable=self.var_negrita, command=self._aplicar_props)
        cn.pack(side="left", padx=(6, 0))
        self.controles += [sp, sp2, cf, cn]
        ttk.Separator(b2, orient="vertical").pack(side="left", fill="y", padx=8)
        self.btn_deshacer = boton(b2, "↶", self.deshacer, "Deshacer (Ctrl+Z)", width=3)
        self.btn_rehacer = boton(b2, "↷", self.rehacer, "Rehacer (Ctrl+Y)", width=3)
        # en Linux las letras son más anchas: el texto corto cabe y el detalle queda en la ayuda emergente
        boton(b2, "✕ Quitar lo seleccionado" if _es_windows() else "✕ Quitar", self.borrar_seleccion,
              "Quita la edición seleccionada (Supr)")

        # «Tapar con»: una fila propia que solo se ve con la herramienta Tapar (en la barra de arriba ya no cabe)
        self.caja_tapar = ttk.Frame(self, style="Tarjeta.TFrame")
        self.caja_tapar.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(self.caja_tapar, text="Tapar con:", style="Tarjeta.TLabel").pack(side="left", padx=(0, 4))
        self.cb_tapar = ttk.Combobox(self.caja_tapar, textvariable=self.var_tapar, values=list(MODOS_TAPAR),
                                     state="readonly", width=13)
        self.cb_tapar.pack(side="left")
        self.controles.append(self.cb_tapar)
        self.app.ayuda(self.cb_tapar, "Automático: negro tapa en negro, blanco tapa en blanco y con otro color se borra "
                                      "dejando el fondo. Color elegido: tapa con el color que elijas arriba.")
        self.var_nota_tapar = tk.StringVar()
        ttk.Label(self.caja_tapar, textvariable=self.var_nota_tapar, style="Suave.TLabel").pack(side="left", padx=10)
        self.var_tapar.trace_add("write", lambda *a: self.var_nota_tapar.set(NOTAS_TAPAR.get(self.var_tapar.get(), "")))
        self.var_nota_tapar.set(NOTAS_TAPAR[self.var_tapar.get()])
        self.caja_tapar.grid_remove()

        cuerpo = ttk.Frame(self, style="Tarjeta.TFrame")
        cuerpo.grid(row=3, column=0, sticky="nsew")
        cuerpo.columnconfigure(2, weight=1)
        cuerpo.rowconfigure(0, weight=1)
        paleta = ttk.Frame(cuerpo, style="Tarjeta.TFrame")
        paleta.grid(row=0, column=0, sticky="ns", padx=(0, 6))
        self.botones_herr = {}
        for clave, icono, ayuda in HERRAMIENTAS:
            rb = tk.Radiobutton(paleta, text=icono, value=clave, variable=self.herramienta, indicatoron=False,
                                width=3, font=_fuente("Segoe UI Symbol", 13), relief="flat", bd=1, bg="white",
                                selectcolor="#DCEBFA", activebackground="#EEF3FA", cursor="hand2",
                                command=lambda: self._cambio_herramienta(True))
            rb.pack(pady=1)
            self.app.ayuda(rb, ayuda)
            self.botones_herr[clave] = rb
            self.controles.append(rb)
        self.tira = GrillaPaginas(cuerpo, self.servicio, editable=False, tamano="Pequeñas",
                                  al_clic=lambda i: self.ir(i, desde_tira=True))
        self.tira.configure(width=GrillaPaginas.TAMANOS["Pequeñas"][0] + 60)
        self.tira.grid_propagate(False)
        self.tira.grid(row=0, column=1, sticky="ns", padx=(0, 6))
        marco = ttk.Frame(cuerpo)
        marco.grid(row=0, column=2, sticky="nsew")
        marco.columnconfigure(0, weight=1)
        marco.rowconfigure(0, weight=1)
        self.lienzo = tk.Canvas(marco, bg="#E4E8EE", highlightthickness=0, takefocus=1)
        sy = ttk.Scrollbar(marco, orient="vertical", command=self.lienzo.yview)
        sx = ttk.Scrollbar(marco, orient="horizontal", command=self.lienzo.xview)
        self.lienzo.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.lienzo.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        self.var_ayuda = tk.StringVar(value="")
        ttk.Label(self, textvariable=self.var_ayuda, style="Suave.TLabel").grid(row=4, column=0, sticky="w", pady=(6, 0))

        c = self.lienzo
        c.bind("<Configure>", lambda e: self.dibujar())
        c.bind("<ButtonPress-1>", self._presionar)
        c.bind("<B1-Motion>", self._mover_raton)
        c.bind("<ButtonRelease-1>", self._soltar)
        c.bind("<Double-1>", self._doble_clic)
        c.bind("<Delete>", lambda e: self.borrar_seleccion())
        c.bind("<Control-z>", lambda e: self.deshacer())
        c.bind("<Control-y>", lambda e: self.rehacer())
        c.bind("<Prior>", lambda e: self.ir(self.pagina - 1))
        c.bind("<Next>", lambda e: self.ir(self.pagina + 1))
        # En Windows la rueda llega a la ventana con el foco: se activa al entrar con el mouse.
        c.bind("<Enter>", lambda e: self._activar_rueda(True))
        c.bind("<Leave>", lambda e: self._activar_rueda(False))
        self.servicio.suscribir(self._llegaron)
        self.app.registrar_drop((c,), self._soltar_archivo)
        self._fijar_color(self.var_color)
        self._cambio_herramienta()
        self.dibujar()

    def _fijar_color(self, hx):
        self.var_color = hx
        for b, h in self.botones_color:
            b.configure(relief="sunken" if h.lower() == hx.lower() else "raised", bd=3 if h.lower() == hx.lower() else 1)
        self._aplicar_props()

    def _elegir_color(self):
        r = colorchooser.askcolor(color=self.var_color, parent=self, title="Elige un color")
        if r and r[1]:
            self._fijar_color(r[1])

    def _aplicar_props(self):
        """Si hay algo seleccionado, le aplica el color / grosor / letra actuales."""
        e = self._edicion(self.sel)
        if not e:
            return
        self._guardar_historial()
        if e["tipo"] in ("texto", "cambiar"):
            e.update(color=_rgb(self.var_color), tamano=float(self.var_tamano.get()),
                     fuente=NOMBRES_FUENTE[self.var_fuente.get()], negrita=self.var_negrita.get())
        elif e["tipo"] == "tapar":
            pass
        else:
            e.update(color=_rgb(self.var_color), grosor=float(self.var_grosor.get()))
        self._cambio()

    def _cambio_herramienta(self, desde_boton=False):
        h = self.herramienta.get()
        self.var_ayuda.set(next(a for k, _, a in HERRAMIENTAS if k == h) +
                           ("" if self.ruta else "   ·   Primero abre un documento."))
        cursores = {"seleccionar": "arrow", "texto": "xterm", "cambiar": "xterm", "trazo": "pencil"}
        self.lienzo.configure(cursor=cursores.get(h, "crosshair"))
        if h == "tapar":
            self.caja_tapar.grid()
        else:
            self.caja_tapar.grid_remove()
        if desde_boton:
            self._confirmar_entrada()
            if h != "seleccionar" and self.sel is not None:
                self.sel = None
                self.dibujar()
            if h == "imagen" and self.ruta:
                self._elegir_imagen()

    def _activar_rueda(self, activar):
        c = self.lienzo
        if activar:
            c.bind_all("<MouseWheel>", lambda e: self._rueda(-1 if e.delta > 0 else 1, e))
            c.bind_all("<Button-4>", lambda e: self._rueda(-1, e))
            c.bind_all("<Button-5>", lambda e: self._rueda(1, e))
        else:
            for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                c.unbind_all(ev)

    def _rueda(self, direccion, e):
        if not self.ruta:
            return
        if e.state & 0x4:   # Ctrl + rueda: zoom
            numericos = ZOOMS[1:]
            actual = self.var_zoom.get()
            i = numericos.index(actual) if actual in numericos else 2
            self.var_zoom.set(numericos[max(0, min(len(numericos) - 1, i - direccion))])
            self.dibujar(True)
            return
        primera, ultima = self.lienzo.yview()
        if direccion > 0 and ultima >= 0.999:
            if self.pagina + 1 < len(self.tamanos):
                self.ir(self.pagina + 1)
            return
        if direccion < 0 and primera <= 0.001:
            if self.pagina > 0:
                self.ir(self.pagina - 1, al_final=True)
            return
        self.lienzo.yview_scroll(direccion * 3, "units")

    def _elegir_imagen(self):
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label="Dibujar una firma…", command=lambda: PanelFirma(self, self._usar_imagen))
        menu.add_command(label="Elegir una imagen (PNG, JPG…)…", command=self._imagen_archivo)
        if self.imagen_actual:
            menu.add_separator()
            menu.add_command(label="Seguir con la última", command=lambda: None)
        b = self.botones_herr["imagen"]
        menu.tk_popup(b.winfo_rootx() + b.winfo_width(), b.winfo_rooty())

    def _imagen_archivo(self):
        from tkinter import filedialog
        r = filedialog.askopenfilename(parent=self, title="Elige la imagen o firma escaneada",
                                       filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp"),
                                                  ("Todos los archivos", "*.*")])
        if r:
            try:
                with m.CANDADO_PDF:
                    pix = m.pymupdf.Pixmap(r)
                    aspecto = pix.width / max(pix.height, 1)
            except Exception:
                self.app.mensaje("No se pudo abrir esa imagen.")
                return
            self._usar_imagen({"archivo": r, "aspecto": aspecto})

    def _usar_imagen(self, datos):
        self.imagen_actual = datos
        self.herramienta.set("imagen")
        self.var_ayuda.set("Haz clic donde va la imagen/firma (o arrastra para darle tamaño).")

    # ================================================================== documento
    def abrir_dialogo(self):
        rutas = self.app.pedir_archivos("Elige el documento que quieres editar", multiple=False)
        if rutas:
            self.abrir(rutas[0])

    def desde_lista(self):
        ruta = self.app.ruta_seleccionada_lista()
        if ruta:
            self.abrir(ruta)
        else:
            self.app.mensaje("La lista de la pestaña 1 está vacía.")

    def _soltar_archivo(self, evento):
        rutas = [r for r in self.tk.splitlist(evento.data) if os.path.isfile(r)]
        if rutas and not self.app.hilo_trabajo:
            self.abrir(rutas[0])

    def abrir(self, ruta, preguntar=True, ediciones_iniciales=None, pagina_inicial=0):
        if self.app.hilo_trabajo or getattr(self, "_abriendo", False):
            return
        if preguntar and self.modificado and not self.app.confirmar(
                "Hay cambios sin guardar en el documento actual. ¿Abrir otro igual (se pierden)?"):
            return

        def leer():
            with m.CANDADO_PDF:
                doc, _ = m.abrir_como_pdf(ruta)
                try:
                    return [(p.rect.width, p.rect.height) for p in doc]
                finally:
                    doc.close()

        def listo(tamanos, error):
            self._abriendo = False
            if error is not None:
                detalle = str(error) if isinstance(error, m.ArchivoInvalido) else "no se pudo abrir"
                self.app.mensaje(f"No se puede editar «{os.path.basename(ruta)}»: {detalle}.")
                return
            if not tamanos:
                self.app.mensaje(f"«{os.path.basename(ruta)}» no tiene páginas.")
                return
            self._cargar(ruta, tamanos)
            if ediciones_iniciales:   # cambios recuperados tras un cierre inesperado
                validas = [e for e in ediciones_iniciales if 0 <= e.get("pagina", -1) < len(tamanos)]
                for e in validas:
                    e["id"] = self._siguiente_id
                    self._siguiente_id += 1
                self.ediciones = validas
                self.modificado = bool(validas)
                self.ir(min(max(0, pagina_inicial), len(tamanos) - 1))
                self.app.log(f"Editor: se recuperaron {len(validas)} cambio(s) sin guardar.", "ok")
                self._cambio()

        self._abriendo = True
        self.app.en_segundo_plano(leer, listo, f"Abriendo «{os.path.basename(ruta)}»…")

    def _cargar(self, ruta, tamanos):
        self._cancelar_entrada()
        if self.ruta and self.modificado and os.path.normcase(self.ruta) != os.path.normcase(ruta):
            # se aceptó perder los cambios del documento anterior: ya no hay nada que recuperar de él
            self.app.guardar_recuperacion(self.ruta, None)
        self.ruta, self.tamanos, self.pagina = ruta, tamanos, 0
        self._fondos = {}
        self.ediciones, self.historial, self.rehacer_pila, self.sel = [], [], [], None
        self.modificado = False
        self.tira.cargar([(ruta, k, 0) for k in range(len(tamanos))])
        self.tira.sel = {0}
        self.lbl_doc.configure(text=f"{os.path.basename(ruta)}  ·  {len(tamanos)} página(s)")
        self._cambio_herramienta()
        self.lienzo.yview_moveto(0)
        self.dibujar(True)
        self.app.log(f"Editor: abierto «{os.path.basename(ruta)}».", "ok")
        self.app.anotar_reciente(ruta, "Editar")

    def cerrar(self, preguntar=True):
        if not self.ruta:
            return
        if preguntar and self.modificado and not self.app.confirmar("¿Cerrar el documento sin guardar los cambios?"):
            return
        self._cancelar_entrada()
        self.app.guardar_recuperacion(self.ruta, None)          # cerrar el documento: ya no hay nada pendiente de él
        self.ruta, self.tamanos, self.ediciones, self.sel = None, [], [], None
        self.historial, self.rehacer_pila = [], []
        self.modificado = False
        self.tira.cargar([])
        self.lbl_doc.configure(text="")
        self._cambio_herramienta()
        self.dibujar(True)

    def ir(self, num, desde_tira=False, al_final=False):
        if not self.ruta:
            return
        self._confirmar_entrada()
        num = max(0, min(num, len(self.tamanos) - 1))
        if num != self.pagina:
            self.pagina, self.sel = num, None
            self._mover_a = 1.0 if al_final else 0.0
        if not desde_tira:
            self.tira.sel = {num}
            self.tira.ancla = num
            self.tira.redibujar()
            self.tira.ver_indice(num)
        self.dibujar(True)

    def _ir_entrada(self):
        try:
            self.ir(int(self.var_num.get()) - 1)
        except ValueError:
            pass

    # ================================================================== dibujo
    def _zoom(self):
        if not self.ruta:
            return 1.0
        pw = self.tamanos[self.pagina][0]
        modo = self.var_zoom.get()
        if modo == "Ajustar al ancho":
            return max(0.2, (self.lienzo.winfo_width() - 40) / pw)
        return float(modo.replace("%", "")) / 100 * self.winfo_fpixels("1i") / 72

    def dibujar(self, _reiniciar=False):
        c = self.lienzo
        c.delete("all")
        cw, ch = max(c.winfo_width(), 100), max(c.winfo_height(), 100)
        if not self.ruta:
            c.configure(scrollregion=(0, 0, cw, ch))
            c.create_text(cw / 2, ch / 2, fill=GRIS, font=_fuente("Segoe UI", 12), justify="center",
                          text=texto_sin_documento(bool(getattr(self.app, "dnd_tipo", None))))
            self.var_num.set("")
            self.lbl_total.configure(text="")
            return
        self.var_num.set(str(self.pagina + 1))
        self.lbl_total.configure(text=f"de {len(self.tamanos)}")
        z = int(self._zoom() * 1000) / 1000   # igual que la imagen que dibuja el servicio
        pw, ph = self.tamanos[self.pagina]
        iw, ih = pw * z, ph * z
        self.ox, self.oy, self.z = max(20, (cw - iw) / 2), 20, z
        c.configure(scrollregion=(0, 0, max(cw, iw + 40), ih + 40))
        if getattr(self, "_mover_a", None) is not None:
            c.yview_moveto(self._mover_a)
            self._mover_a = None
        c.create_rectangle(self.ox + 3, self.oy + 3, self.ox + iw + 3, self.oy + ih + 3, fill="#C3C9D2", outline="")
        c.create_rectangle(self.ox, self.oy, self.ox + iw, self.oy + ih, fill="white", outline="#B0B8C4")
        # Fondo: la página tal cual, o —si hay cosas tapadas o cambiadas— la página con eso ya borrado
        # exactamente como quedará al guardar (líneas de tablas incluidas)
        fondo_ruta, fondo_num = self._fondo()
        self._fondo_exacto = fondo_ruta != self.ruta
        clave = (fondo_ruta, fondo_num, 0, int(z * 1000), 0)
        img = self.servicio.obtener(clave)
        if img is None and self._fondo_exacto:   # mientras se prepara, la página original
            img = self.servicio.obtener((self.ruta, self.pagina, 0, int(z * 1000), 0))
            if img is not None:
                self._fondo_exacto = False
        if img is not None:
            c.create_image(self.ox, self.oy, image=img, anchor="nw")
        else:
            c.create_text(self.ox + iw / 2, self.oy + 60, text="Cargando página…", fill=GRIS, font=_fuente("Segoe UI", 11))
        if self.servicio.obtener(clave) is None:
            self.servicio.pedir([clave], urgente=True)
        self._clave = clave
        for e in self.ediciones:
            if e["pagina"] == self.pagina:
                self._dibujar_edicion(e)
        e = self._edicion(self.sel)
        if e and e["pagina"] == self.pagina:
            x0, y0, x1, y1 = self._a_lienzo_caja(_caja(e))
            c.create_rectangle(x0 - 4, y0 - 4, x1 + 4, y1 + 4, outline="#1F6FD1", dash=(4, 3), width=1.5)
            if self._redimensionable(e):
                c.create_rectangle(x1 + 1, y1 + 1, x1 + 9, y1 + 9, fill="#1F6FD1", outline="white")
        en = self._entrada
        if en:   # el cuadro donde se está escribiendo sobrevive al redibujo
            en["ventana"] = c.create_window(*[v - 2 for v in self._a_lienzo(en["x"], en["y"])],
                                            window=en["widget"], anchor="nw")
        self._estado()

    def _fondo(self):
        """(ruta, página) de la imagen de fondo para la página actual."""
        borrados = [e for e in self.ediciones if e["pagina"] == self.pagina and e["tipo"] in ("tapar", "cambiar")]
        if not borrados:
            return self.ruta, self.pagina
        firma = (self.ruta, self.pagina, tuple((e["tipo"], tuple(round(v, 2) for v in e["rect"]), e.get("relleno"))
                                               for e in borrados))
        listo = self._fondos.get(firma)
        if listo and listo != "pendiente":
            return listo, 0
        if listo is None and self._arrastre is None:   # mientras se arrastra, no
            self._fondos[firma] = "pendiente"
            ruta, num = self.ruta, self.pagina
            copia = [{k: e[k] for k in ("tipo", "rect", "relleno") if k in e} for e in borrados]

            def preparar():
                return m.pagina_con_borrados(ruta, num, copia, self.app._ruta_previa("fondo"))

            def listo_cb(destino, error):
                if error is not None or self.ruta != ruta:
                    self._fondos.pop(firma, None)
                    return
                self._fondos[firma] = destino
                while len(self._fondos) > 60:
                    self._fondos.pop(next(iter(self._fondos)))
                if self.pagina == num:
                    self.dibujar()

            self.app.en_segundo_plano(preparar, listo_cb)
        return self.ruta, self.pagina

    def _estado(self):
        if self.app.hilo_trabajo:
            return
        self.btn_deshacer.configure(state="normal" if self.historial else "disabled")
        self.btn_rehacer.configure(state="normal" if self.rehacer_pila else "disabled")

    @staticmethod
    def _redimensionable(e):
        return "rect" in e and e["tipo"] not in ("texto", "cambiar")

    def _llegaron(self, claves):
        if self.ruta and getattr(self, "_clave", None) in claves:
            self.dibujar()

    def _a_lienzo(self, x, y):
        return self.ox + x * self.z, self.oy + y * self.z

    def _a_lienzo_caja(self, caja):
        x0, y0 = self._a_lienzo(caja[0], caja[1])
        x1, y1 = self._a_lienzo(caja[2], caja[3])
        return x0, y0, x1, y1

    def _a_pagina(self, ex, ey):
        cx, cy = self.lienzo.canvasx(ex), self.lienzo.canvasy(ey)
        return (cx - self.ox) / self.z, (cy - self.oy) / self.z

    def _guardar_foto(self, clave, datos):
        self._fotos[clave] = tk.PhotoImage(master=self, data=datos)
        while len(self._fotos) > 80:
            self._fotos.popitem(last=False)

    def _foto_color(self, w, h, rgb, alfa):
        """Rectángulo de color semitransparente (como quedará el resaltado en el PDF)."""
        clave = ("relleno", max(1, int(w)), max(1, int(h)), tuple(rgb), alfa)
        if clave in self._fotos:
            self._fotos.move_to_end(clave)
        else:
            with m.CANDADO_PDF:
                pix = m.pymupdf.Pixmap(m.pymupdf.csRGB, m.pymupdf.IRect(0, 0, clave[1], clave[2]), 1)
                # MuPDF guarda los colores multiplicados por la transparencia
                pix.set_rect(pix.irect, tuple(int(c * 255 * alfa) for c in rgb) + (int(alfa * 255),))
                datos = pix.tobytes("png")
            self._guardar_foto(clave, datos)
        return self._fotos[clave]

    def _foto_imagen(self, archivo, w, h):
        clave = (archivo, int(w), int(h))
        if clave in self._fotos:
            self._fotos.move_to_end(clave)
        else:
            try:
                with m.CANDADO_PDF:   # se dibuja igual que quedará en el PDF (transparencias incluidas)
                    doc = m.pymupdf.open()
                    pag = doc.new_page(width=max(1, int(w)), height=max(1, int(h)))
                    pag.insert_image(pag.rect, filename=archivo, keep_proportion=True)
                    datos = pag.get_pixmap(alpha=True).tobytes("png")
                    doc.close()
                self._guardar_foto(clave, datos)
            except Exception:
                return None
        return self._fotos[clave]

    def _dibujar_edicion(self, e):
        c, z, t = self.lienzo, self.z, e["tipo"]
        color = _hex(e.get("color", (0, 0, 0)))
        ancho = max(1, float(e.get("grosor", 2)) * z)
        if t in ("texto", "cambiar"):
            x0, y0, x1, y1 = self._a_lienzo_caja(e["rect"])
            if t == "cambiar" and not self._fondo_exacto:   # provisional, hasta tener el fondo exacto
                c.create_rectangle(x0 - 1, y0 - 1, x1 + 1, y1 + 1, fill="white", outline="")
            fuente = (FAMILIAS.get(e.get("fuente", "helv"), "Arial"), -max(4, int(e.get("tamano", 12) * z)),
                      "bold" if e.get("negrita") else "normal")
            c.create_text(x0, y0, text=e.get("texto", ""), anchor="nw", fill=color, font=fuente,
                          width=max(x1 - x0, 20) if t == "texto" else 0)
        elif t in ("marca_si", "marca_no"):
            x0, y0, x1, y1 = self._a_lienzo_caja(e["rect"])
            w, h = x1 - x0, y1 - y0
            g = max(1.5, w / 7)
            if t == "marca_si":
                c.create_line(x0 + w * .12, y0 + h * .55, x0 + w * .40, y0 + h * .85, x0 + w * .90, y0 + h * .15,
                              fill=color, width=g, capstyle="round", joinstyle="round")
            else:
                c.create_line(x0 + 2, y0 + 2, x1 - 2, y1 - 2, fill=color, width=g, capstyle="round")
                c.create_line(x1 - 2, y0 + 2, x0 + 2, y1 - 2, fill=color, width=g, capstyle="round")
        elif t == "resaltar":
            x0, y0, x1, y1 = self._a_lienzo_caja(e["rect"])
            c.create_image(x0, y0, anchor="nw", image=self._foto_color(x1 - x0, y1 - y0,
                                                                      tuple(e.get("color", (1, .93, .2))), 0.38))
        elif t == "trazo":
            pts = [v for x, y in e["puntos"] for v in self._a_lienzo(x, y)]
            if len(pts) >= 4:
                c.create_line(*pts, fill=color, width=ancho, capstyle="round", joinstyle="round", smooth=True)
        elif t in ("rect", "elipse"):
            f = c.create_rectangle if t == "rect" else c.create_oval
            f(*self._a_lienzo_caja(e["rect"]), outline=color, width=ancho)
        elif t in ("linea", "flecha"):
            c.create_line(*self._a_lienzo(*e["desde"]), *self._a_lienzo(*e["hasta"]), fill=color, width=ancho,
                          capstyle="round", arrow="last" if t == "flecha" else "none",
                          arrowshape=(max(8, ancho * 4), max(10, ancho * 5), max(4, ancho * 2)))
        elif t == "tapar":
            if self._fondo_exacto:   # el fondo ya muestra lo borrado: solo se marca la zona, muy suave
                c.create_rectangle(*self._a_lienzo_caja(e["rect"]), outline="#C9D2DE", dash=(2, 4))
            else:
                c.create_rectangle(*self._a_lienzo_caja(e["rect"]), fill=_hex(e.get("relleno", (1, 1, 1))),
                                   outline="#E0E4EA")
        elif t == "imagen":
            x0, y0, x1, y1 = self._a_lienzo_caja(e["rect"])
            if e.get("trazos"):
                for trazo in e["trazos"]:
                    pts = [v for x, y in trazo for v in (x0 + x * (x1 - x0), y0 + y * (y1 - y0))]
                    if len(pts) >= 4:
                        c.create_line(*pts, fill=color, width=ancho, capstyle="round", smooth=True)
            else:
                foto = self._foto_imagen(e["archivo"], x1 - x0, y1 - y0)
                if foto:
                    c.create_image((x0 + x1) / 2, (y0 + y1) / 2, image=foto)
                else:
                    c.create_rectangle(x0, y0, x1, y1, outline=GRIS, dash=(3, 3))

    # ================================================================== edición
    def _edicion(self, ident):
        return next((e for e in self.ediciones if e["id"] == ident), None)

    def _guardar_historial(self):
        self.historial.append(copy.deepcopy(self.ediciones))
        if len(self.historial) > 80:
            self.historial.pop(0)
        self.rehacer_pila.clear()

    def _agregar(self, e):
        self._guardar_historial()
        e["id"] = self._siguiente_id
        e["pagina"] = self.pagina
        self._siguiente_id += 1
        self.ediciones.append(e)
        # textos e imágenes quedan seleccionados (para ajustar color, tamaño o moverlos);
        # los trazos no, para seguir dibujando sin recuadros encima
        self.sel = e["id"] if e["tipo"] in ("texto", "cambiar", "imagen") else None
        self.modificado = True
        self._cambio()

    def _cambio(self):
        self.modificado = bool(self.ediciones)
        self.app.guardar_recuperacion(self.ruta, self.ediciones_para_guardar(), self.pagina)
        self.dibujar()

    def deshacer(self):
        if self._entrada:
            return
        if self.historial:
            self.rehacer_pila.append(copy.deepcopy(self.ediciones))
            self.ediciones = self.historial.pop()
            self.sel = None
            self._cambio()

    def rehacer(self):
        if self._entrada:
            return
        if self.rehacer_pila:
            self.historial.append(copy.deepcopy(self.ediciones))
            self.ediciones = self.rehacer_pila.pop()
            self.sel = None
            self._cambio()

    def borrar_seleccion(self):
        if self.sel is not None and self._edicion(self.sel):
            self._guardar_historial()
            self.ediciones = [e for e in self.ediciones if e["id"] != self.sel]
            self.sel = None
            self._cambio()

    def ediciones_para_guardar(self):
        return [{k: v for k, v in e.items() if k != "id"} for e in self.ediciones]

    def guardado(self, destino):
        """Tras guardar: se sigue trabajando sobre el archivo nuevo (los cambios ya quedaron dentro)."""
        self.modificado = False
        self.app.guardar_recuperacion(self.ruta, None)          # los cambios ya quedaron dentro del archivo guardado
        self.app.log("Editor: ahora ves el archivo guardado; puedes seguir haciendo cambios sobre él.", "info")
        self.abrir(destino, preguntar=False)

    def _props_texto(self):
        return dict(color=_rgb(self.var_color), tamano=float(self.var_tamano.get()),
                    fuente=NOMBRES_FUENTE[self.var_fuente.get()], negrita=self.var_negrita.get())

    def _presionar(self, ev):
        self.lienzo.focus_set()
        if not self.ruta or self.app.hilo_trabajo:
            return
        self._confirmar_entrada()
        x, y = self._a_pagina(ev.x, ev.y)
        h = self.herramienta.get()
        if h == "seleccionar":
            e = self._edicion(self.sel)
            if e and e["pagina"] == self.pagina and self._redimensionable(e):
                x1, y1 = _caja(e)[2:]
                tol = 9 / self.z
                if x1 - 2 / self.z <= x <= x1 + tol and y1 - 2 / self.z <= y <= y1 + tol:
                    r = e["rect"]
                    self._arrastre = {"modo": "redim", "antes": copy.deepcopy(self.ediciones), "movido": False,
                                      "aspecto": (r[2] - r[0]) / max(r[3] - r[1], 0.01),
                                      "dx": x1 - x, "dy": y1 - y}   # donde se tomó la esquina
                    return
            self.sel = None
            for e in reversed(self.ediciones):
                if e["pagina"] != self.pagina:
                    continue
                x0, y0, x1, y1 = _caja(e)
                margen = 6 / self.z
                if x0 - margen <= x <= x1 + margen and y0 - margen <= y <= y1 + margen:
                    self.sel = e["id"]
                    self._arrastre = {"x": x, "y": y, "movido": False, "antes": copy.deepcopy(self.ediciones)}
                    break
            self.dibujar()
            return
        if h == "texto":
            self._abrir_entrada(x, y, "", self._props_texto(), None)
            return
        if h == "cambiar":
            with m.CANDADO_PDF:
                doc, _ = m.abrir_como_pdf(self.ruta)
                try:
                    info = m.texto_en_punto(doc[self.pagina], (x, y))
                finally:
                    doc.close()
            if not info:
                self.var_ayuda.set("Aquí no hay texto para cambiar. Haz clic justo sobre las letras "
                                   "(o usa «T» para escribir texto nuevo).")
                return
            props = dict(color=info["color"], tamano=info["tamano"], fuente=info["fuente"], negrita=info["negrita"])
            self._abrir_entrada(info["rect"][0], info["rect"][1], info["texto"], props, None, cambiar=info["rect"])
            return
        if h in ("marca_si", "marca_no"):
            lado = max(8, float(self.var_tamano.get()) * 1.1)
            self._agregar({"tipo": h, "rect": (x - lado / 2, y - lado / 2, x + lado / 2, y + lado / 2),
                           "color": _rgb(self.var_color)})
            return
        if h == "imagen" and not self.imagen_actual:
            self._elegir_imagen()
            return
        self._arrastre = {"x": x, "y": y, "puntos": [(x, y)]}

    def _mover_raton(self, ev):
        a = self._arrastre
        if not a or not self.ruta:
            return
        x, y = self._a_pagina(ev.x, ev.y)
        pw, ph = self.tamanos[self.pagina]
        x, y = max(0, min(pw, x)), max(0, min(ph, y))
        h = self.herramienta.get()
        c = self.lienzo
        if h == "seleccionar":
            e = self._edicion(self.sel)
            if e and a.get("modo") == "redim":
                x0, y0 = e["rect"][0], e["rect"][1]
                x1 = max(x0 + 6, x + a["dx"])
                y1 = y0 + (x1 - x0) / a["aspecto"] if e["tipo"] == "imagen" else max(y0 + 6, y + a["dy"])
                e["rect"] = (x0, y0, x1, y1)
                a["movido"] = True
                self.dibujar()
            elif e:
                _mover(e, x - a["x"], y - a["y"])
                a["x"], a["y"], a["movido"] = x, y, True
                self.dibujar()
            return
        c.delete("provisional")
        if h == "trazo":
            a["puntos"].append((x, y))
            pts = [v for px, py in a["puntos"] for v in self._a_lienzo(px, py)]
            if len(pts) >= 4:
                c.create_line(*pts, fill=self.var_color, width=max(1, self.var_grosor.get() * self.z),
                              capstyle="round", smooth=True, tags="provisional")
            return
        x0, y0 = self._a_lienzo(a["x"], a["y"])
        x1, y1 = self._a_lienzo(x, y)
        a["fin"] = (x, y)
        if h in ("linea", "flecha"):
            c.create_line(x0, y0, x1, y1, fill=self.var_color, width=max(1, self.var_grosor.get() * self.z),
                          arrow="last" if h == "flecha" else "none", tags="provisional")
        else:
            c.create_rectangle(x0, y0, x1, y1, outline="#1F6FD1", dash=(4, 3), tags="provisional",
                               fill="#F9D71C" if h == "resaltar" else "", stipple="gray25" if h == "resaltar" else "")

    def _soltar(self, ev):
        a, self._arrastre = self._arrastre, None
        self.lienzo.delete("provisional")
        if not a or not self.ruta:
            return
        h = self.herramienta.get()
        if h == "seleccionar":
            if a.get("movido"):
                self.historial.append(a["antes"])
                self.rehacer_pila.clear()
                self._cambio()
            return
        if h == "trazo":
            if len(a["puntos"]) >= 2:
                self._agregar({"tipo": "trazo", "puntos": a["puntos"], "color": _rgb(self.var_color),
                               "grosor": float(self.var_grosor.get())})
            return
        x0, y0 = a["x"], a["y"]
        x1, y1 = a.get("fin", (x0, y0))
        grande = abs(x1 - x0) > 3 and abs(y1 - y0) > 3
        rect = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        if h in ("linea", "flecha"):
            if abs(x1 - x0) + abs(y1 - y0) > 4:
                self._agregar({"tipo": h, "desde": (x0, y0), "hasta": (x1, y1), "color": _rgb(self.var_color),
                               "grosor": float(self.var_grosor.get())})
        elif h == "imagen" and self.imagen_actual:
            if not grande:   # clic: tamaño por defecto
                ancho = 150 if self.imagen_actual.get("archivo") else 140
                alto = ancho / max(self.imagen_actual.get("aspecto", 1), 0.05)
                rect = (x0 - ancho / 2, y0 - alto / 2, x0 + ancho / 2, y0 + alto / 2)
            e = {"tipo": "imagen", "rect": rect, "color": _rgb(self.var_color),
                 "grosor": float(self.var_grosor.get())}
            e.update({k: v for k, v in self.imagen_actual.items() if k in ("archivo", "trazos")})
            self._agregar(e)
        elif grande and h in ("resaltar", "rect", "elipse", "tapar"):
            color = _rgb(self.var_color)
            if h == "resaltar" and self.var_color.lower() in ("#000000", "#1f4fd1", "#ffffff"):
                color = (1, .93, .2)   # con negro/azul/blanco el resaltado sería ilegible: amarillo
            e = {"tipo": h, "rect": rect, "color": color, "grosor": float(self.var_grosor.get())}
            if h == "tapar":
                relleno = relleno_de_tapar(self.var_color, self.var_tapar.get())
                if relleno is not None:
                    e["relleno"] = relleno   # negro = censurar; blanco = blanco puro; «color elegido» = ese color
            self._agregar(e)

    def _doble_clic(self, ev):
        e = self._edicion(self.sel)
        if e and e["tipo"] in ("texto", "cambiar") and self.herramienta.get() == "seleccionar":
            props = {k: e[k] for k in ("color", "tamano", "fuente", "negrita") if k in e}
            self._abrir_entrada(e["rect"][0], e["rect"][1], e["texto"], props, e["id"],
                                cambiar=e["rect"] if e["tipo"] == "cambiar" else None)

    # ---------------- cuadro para escribir sobre la página
    def _abrir_entrada(self, x, y, texto, props, editando, cambiar=None):
        self._confirmar_entrada()
        tam_px = max(8, int(props.get("tamano", 12) * self.z))
        fuente = (FAMILIAS.get(props.get("fuente", "helv"), "Arial"), -tam_px,
                  "bold" if props.get("negrita") else "normal")
        lineas = max(1, texto.count("\n") + 1)
        txt = tk.Text(self.lienzo, font=fuente, fg=_hex(props.get("color", (0, 0, 0))), bd=1, relief="solid",
                      highlightthickness=0, wrap="none", height=lineas, width=max(12, len(texto) + 4),
                      undo=True, insertbackground="#1F6FD1")
        txt.insert("1.0", texto)
        cx, cy = self._a_lienzo(x, y)
        ventana = self.lienzo.create_window(cx - 2, cy - 2, window=txt, anchor="nw")
        self._entrada = {"widget": txt, "ventana": ventana, "x": x, "y": y, "props": props, "editando": editando,
                         "cambiar": cambiar}
        txt.focus_set()
        txt.tag_add("sel", "1.0", "end-1c")
        txt.bind("<Return>", lambda e: (self._confirmar_entrada(), "break")[1])
        txt.bind("<Shift-Return>", lambda e: None)
        txt.bind("<Escape>", lambda e: self._cancelar_entrada())

        def ajustar(_e=None):
            contenido = txt.get("1.0", "end-1c")
            txt.configure(height=max(1, contenido.count("\n") + 1),
                          width=max(12, max((len(l) for l in contenido.split("\n")), default=0) + 3))
        txt.bind("<KeyRelease>", ajustar)
        self.var_ayuda.set("Escribe y pulsa Enter para confirmar (Shift+Enter: otra línea · Esc: cancelar).")

    def _cancelar_entrada(self):
        if self._entrada:
            self.lienzo.delete(self._entrada["ventana"])
            self._entrada["widget"].destroy()
            self._entrada = None
            self._cambio_herramienta()
        return "break"

    def _confirmar_entrada(self):
        en = self._entrada
        if not en:
            return
        texto = en["widget"].get("1.0", "end-1c").rstrip()
        self.lienzo.delete(en["ventana"])
        en["widget"].destroy()
        self._entrada = None
        self._cambio_herramienta()
        props = en["props"]
        if en["editando"] is not None:
            e = self._edicion(en["editando"])
            if e:
                self._guardar_historial()
                if texto:
                    e["texto"] = texto
                    if e["tipo"] == "texto":
                        e["rect"] = self._rect_texto(e["rect"][0], e["rect"][1], texto, e)
                else:
                    self.ediciones.remove(e)
                self._cambio()
            return
        if en["cambiar"]:
            if not texto:   # se borró todo el texto: se quita el original
                self._agregar({"tipo": "tapar", "rect": tuple(en["cambiar"]), "color": (1, 1, 1)})
            else:
                self._agregar({"tipo": "cambiar", "rect": tuple(en["cambiar"]), "texto": texto, **props})
        elif not texto:
            return
        else:
            self._agregar({"tipo": "texto", "rect": self._rect_texto(en["x"], en["y"], texto, props),
                           "texto": texto, **props})

    @staticmethod
    def _rect_texto(x, y, texto, props):
        tam = float(props.get("tamano", 12))
        fuente = m.FUENTES_PDF.get((props.get("fuente", "helv"), bool(props.get("negrita"))), "helv")
        lineas = texto.split("\n")
        ancho = max(m.pymupdf.get_text_length(l, fontname=fuente, fontsize=tam) for l in lineas) + tam * 0.8
        return (x, y, x + ancho, y + tam * 1.35 * len(lineas) + 2)
