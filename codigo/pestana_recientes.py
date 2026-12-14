"""Pestaña «7 · Recientes»: los últimos documentos, las versiones anteriores de cada uno (para volver atrás si te
equivocas), el trabajo del editor que quedó sin guardar y los ajustes de todo eso.

Todo viene de recuperacion_pdf (local, sin red). Esta pestaña es independiente: si no se puede construir, el resto
del programa funciona igual (ver Aplicacion._pestana_recientes).
"""
import collections
import os
import time
import tkinter as tk
from tkinter import filedialog, ttk

import motor_pdf as m
import plataforma as _plataforma
import recuperacion_pdf as rec
from recuperacion_pdf import fecha_legible  # noqa: F401  (se usa aquí y se puede importar desde esta pestaña)

_SIMBOLO = {"ok": "✓", "aviso": "⚠", "info": "•"}


def _clave(ruta):
    return os.path.normcase(os.path.abspath(ruta))


class Desplazable:
    """Contenedor con barra vertical que solo aparece si el contenido no cabe (pantallas pequeñas, Windows al 125 % o 150 %).
    Si cabe, el contenido ocupa todo el alto, así que las listas se siguen estirando con la ventana como antes."""

    def __init__(self, padre, fondo="#F4F6F9"):
        self.lienzo = tk.Canvas(padre, highlightthickness=0, bd=0, background=fondo)
        self.barra = ttk.Scrollbar(padre, orient="vertical", command=self.lienzo.yview)
        self.lienzo.configure(yscrollcommand=self.barra.set)
        self.cuerpo = ttk.Frame(self.lienzo)
        # Con un ancho fijo desde el primer momento (900 hasta que el lienzo sepa el suyo): sin él, el contenido toma su ancho
        # natural, que depende de lo que reciba, y mientras la pestaña está oculta (lienzo de 1 px) puede entrar en bucle.
        self._ventana = self.lienzo.create_window(0, 0, window=self.cuerpo, anchor="nw", width=900)
        padre.columnconfigure(0, weight=1)
        padre.rowconfigure(0, weight=1)
        self.lienzo.grid(row=0, column=0, sticky="nsew")
        self.barra.grid(row=0, column=1, sticky="ns")
        self.barra.grid_remove()
        self.con_barra = False
        self._pedido = -1
        self._pendiente = False
        self._vivo = True
        self.cuerpo.bind("<Configure>", self._ajustar)
        self.lienzo.bind("<Configure>", self._al_cambiar_lienzo)
        self.lienzo.bind("<Destroy>", lambda e: setattr(self, "_vivo", False))
        # Las tareas se programan en la ventana principal (como las del resto del programa): quien cancela todo desde ella y
        # la destruye no se encuentra con comandos de Tcl ya borrados por un widget hijo.
        self._ventana_principal = self.lienzo.winfo_toplevel()
        self._ventana_principal.after(300, self._vigilar)

    def _al_cambiar_lienzo(self, e):
        """El contenido mide SIEMPRE lo mismo que el lienzo, desde el primer momento y sin esperar a ninguna maquetación.
        Si se le deja su ancho natural mientras se calcula, los textos que se parten según el ancho que reciben (y que al
        partirse piden otro ancho) pueden no ponerse de acuerdo nunca: Tk daba vueltas sin fin con el procesador al máximo."""
        if e.width > 1:
            self.lienzo.itemconfigure(self._ventana, width=e.width)
        self._ajustar()

    def reajustar(self):
        """Pide recalcular al terminar lo que se esté haciendo: Tk no avisa cuando cambia el alto que PIDE el contenido
        (solo cuando cambia su tamaño real, y aquí el tamaño real lo fijamos nosotros)."""
        if not self._pendiente and self._vivo:
            self._pendiente = True
            self._ventana_principal.after_idle(self._ajustar)

    def _vigilar(self):
        """Red de seguridad: si algo cambió el alto pedido y nadie llamó a reajustar(), se corrige en menos de 0,3 s."""
        if not self._vivo:
            return
        try:
            if self.cuerpo.winfo_reqheight() != self._pedido:
                self._ajustar()
            self._ventana_principal.after(300, self._vigilar)
        except tk.TclError:
            self._vivo = False

    def _ajustar(self, _evento=None):
        self._pendiente = False
        if not self._vivo or getattr(self, "_dentro", False):
            return
        self._dentro = True
        try:
            self.cuerpo.update_idletasks()          # que el alto PEDIDO ya incluya lo último que se mostró u ocultó
            self._ajustar_ahora()
        finally:
            self._dentro = False

    def _ajustar_ahora(self):
        ancho, visible = self.lienzo.winfo_width(), self.lienzo.winfo_height()
        if ancho <= 1 or visible <= 1:
            return
        pedido = self.cuerpo.winfo_reqheight()
        self._pedido = pedido
        alto = max(visible, pedido)
        self.lienzo.itemconfigure(self._ventana, width=ancho, height=alto)
        self.lienzo.configure(scrollregion=(0, 0, ancho, alto))
        self.lienzo.update_idletasks()
        necesita = pedido > visible + 1
        if necesita != self.con_barra:
            self.con_barra = necesita
            if necesita:
                self.barra.grid()
            else:
                self.barra.grid_remove()
                self.lienzo.yview_moveto(0)

    def _rueda(self, pasos):
        if self.con_barra:
            self.lienzo.yview_scroll(pasos, "units")

    def enlazar_rueda(self, raiz=None):
        """La rueda del ratón desplaza la pestaña estando sobre cualquier cosa menos las listas (esas se desplazan solas)."""
        def recorrer(w):
            if w.winfo_class() in ("Treeview", "Text", "Listbox"):
                return
            _plataforma.enlazar_rueda(w, self._rueda)
            for h in w.winfo_children():
                recorrer(h)
        recorrer(raiz or self.lienzo)
        recorrer(self.cuerpo)


class PestanaRecientes:
    def __init__(self, app, marco):
        self.app, self.marco = app, marco
        self.botones = {}
        self._docs = {}                    # iid de la lista de documentos -> datos
        self._trabajos = {}                # iid de la lista de trabajo sin guardar -> datos
        self.var_uso = tk.StringVar(value="")
        self.var_copias = tk.BooleanVar(value=True)
        self.var_recordar = tk.BooleanVar(value=True)
        self.var_versiones = tk.StringVar(value="")
        self.var_dias = tk.StringVar(value="")
        self.var_mb = tk.StringVar(value="")
        self.var_mb_archivo = tk.StringVar(value="")
        self.var_si_falla = tk.StringVar(value="continuar")
        self.px = getattr(app, "px", lambda n: n)            # píxeles de siempre -> píxeles de esta pantalla (escala de Windows)
        self._construir()

    # ================================================================== construcción
    def _almacen(self):
        return self.app.almacen()

    def _boton(self, padre, clave, texto, comando, columna, ayuda=None, **grid):
        """Los textos de los botones son cortos (caben en la ventana más pequeña); lo que hacen se explica en `ayuda`."""
        b = ttk.Button(padre, text=texto, command=comando, state="disabled")
        b.grid(row=grid.pop("row", 0), column=columna, padx=(0, 6), **grid)
        self.botones[clave] = b
        if ayuda:
            self.app.ayuda(b, ayuda)
        return b

    def _texto_que_se_ajusta(self, etiqueta):
        """El texto se parte en líneas según el ancho disponible (si no, en ventanas estrechas se cortaba por la derecha)."""
        recientes = collections.deque(maxlen=12)        # (cuándo, ancho al que se partió) de los últimos cambios
        estado = {"actual": None}

        def ajustar(e):
            nuevo = max(self.px(120), e.width - 4)
            if nuevo == estado["actual"]:
                return                                  # nada cambió: pedir otra maquetación solo alimentaría un bucle
            ahora = time.monotonic()
            if sum(1 for cuando, ancho in recientes if ancho == nuevo and ahora - cuando < 1.0) >= 3:
                # Disyuntor: en menos de un segundo el texto volvió tres veces al mismo ancho, o sea que dos medidas se
                # persiguen una a la otra (A→B→A→B…). Ese ancho no se vuelve a aplicar hasta pasado un segundo: se corta el
                # bucle en vez de girar sin fin (un ancho distinto, como al arrastrar el borde de la ventana, sí se aplica).
                return
            recientes.append((ahora, nuevo))
            estado["actual"] = nuevo
            etiqueta.configure(wraplength=nuevo)
            self.desplazable.reajustar()
        etiqueta.bind("<Configure>", ajustar)
        return etiqueta

    def _titulo_con_explicacion(self, tarjeta, titulo, explicacion):
        """Título y explicación en la misma línea (si no caben juntos, la explicación baja a otra línea)."""
        cab = ttk.Frame(tarjeta, style="Tarjeta.TFrame")
        cab.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        cab.columnconfigure(1, weight=1)
        ttk.Label(cab, text=titulo, style="Titulo.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self._texto_que_se_ajusta(ttk.Label(cab, style="Suave.TLabel", justify="left", text=explicacion)
                                  ).grid(row=0, column=1, sticky="ew")

    def _arbol(self, padre, columnas, altura):
        """columnas: [(id, titulo, ancho, estirar)]"""
        a = ttk.Treeview(padre, columns=[c[0] for c in columnas], show="headings", height=altura, selectmode="browse")
        for ident, titulo, ancho, estirar in columnas:
            a.heading(ident, text=titulo)
            a.column(ident, width=self.px(ancho), minwidth=self.px(40), stretch=estirar, anchor="w")
        barra = ttk.Scrollbar(padre, orient="vertical", command=a.yview)
        a.configure(yscrollcommand=barra.set)
        return a, barra

    def _construir(self):
        t = self.app._tarjeta
        self.desplazable = Desplazable(self.marco, ttk.Style().lookup("TFrame", "background") or "#F4F6F9")
        self.cuerpo = cuerpo = self.desplazable.cuerpo
        cuerpo.columnconfigure(0, weight=1)
        cuerpo.rowconfigure(2, weight=1, minsize=self.px(190))   # las listas no deben quedarse sin sitio en la ventana más pequeña

        # ---- avisos de la sesión: copias que no se pudieron guardar (solo se ve si hay)
        self.marco_avisos = t(cuerpo, padding=(10, 6))
        self.marco_avisos.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.marco_avisos.columnconfigure(0, weight=1)
        self.etiqueta_avisos = self._texto_que_se_ajusta(ttk.Label(self.marco_avisos, style="Aviso.TLabel", justify="left"))
        self.etiqueta_avisos.grid(row=0, column=0, sticky="ew")
        self._boton(self.marco_avisos, "cerrar_avisos", "Cerrar aviso", self.cerrar_avisos, 1,
                    ayuda="Quitar este aviso de la lista (las copias y los archivos no se tocan)")
        self.botones["cerrar_avisos"].configure(state="normal")
        self.marco_avisos.grid_remove()

        # ---- trabajo sin guardar (solo se ve si hay)
        self.marco_trabajo = t(cuerpo, padding=(10, 8))
        self.marco_trabajo.grid(row=1, column=0, sticky="ew", pady=(0, 4))
        self.marco_trabajo.columnconfigure(0, weight=1)
        cab = ttk.Frame(self.marco_trabajo, style="Tarjeta.TFrame")
        cab.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 4))
        cab.columnconfigure(1, weight=1)
        ttk.Label(cab, text="Trabajo sin guardar", style="Titulo.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 12))
        self._texto_que_se_ajusta(ttk.Label(cab, style="Suave.TLabel", justify="left",
                                            text="El programa se cerró sin que guardaras estos cambios del editor. Puedes recuperarlos o descartarlos.")
                                  ).grid(row=0, column=1, sticky="ew")
        self.arbol_trabajo, barra = self._arbol(self.marco_trabajo, [("doc", "Documento", 340, True), ("cambios", "Cambios", 80, False),
                                                                      ("cuando", "Cuándo", 130, False)], 2)
        self.arbol_trabajo.grid(row=1, column=0, sticky="ew")
        barra.grid(row=1, column=1, sticky="ns")
        fila = ttk.Frame(self.marco_trabajo, style="Tarjeta.TFrame")
        fila.grid(row=1, column=2, sticky="n", padx=(10, 0))
        self._boton(fila, "recuperar", "↶  Recuperar", self.recuperar_trabajo, 0, row=0, sticky="ew", pady=(0, 6),
                    ayuda="Abrir el documento en el editor con los cambios que no se habían guardado")
        self._boton(fila, "descartar", "Descartar", self.descartar_trabajo, 0, row=1, sticky="ew",
                    ayuda="Olvidar estos cambios sin guardar (el documento no se toca)")
        fila.columnconfigure(0, weight=1)
        self.arbol_trabajo.bind("<<TreeviewSelect>>", lambda e: self._actualizar_botones())

        # ---- documentos + versiones
        centro = ttk.Frame(cuerpo)
        centro.grid(row=2, column=0, sticky="nsew")
        centro.columnconfigure(0, weight=5, uniform="c")
        centro.columnconfigure(1, weight=4, uniform="c")
        centro.rowconfigure(0, weight=1)

        izq = t(centro, padding=(10, 8))
        izq.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        izq.columnconfigure(0, weight=1)
        izq.rowconfigure(1, weight=1)
        self._titulo_con_explicacion(izq, "Documentos recientes", "Elige uno para ver sus versiones.")
        self.arbol_docs, barra = self._arbol(izq, [("doc", "Documento", 150, True), ("accion", "Última acción", 105, False),
                                                    ("cuando", "Cuándo", 90, False), ("copias", "Copias", 62, False),
                                                    ("carpeta", "Carpeta", 40, True)], 2)
        self.arbol_docs.grid(row=1, column=0, sticky="nsew")
        barra.grid(row=1, column=1, sticky="ns")
        fila = ttk.Frame(izq, style="Tarjeta.TFrame")
        fila.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self._boton(fila, "abrir", "✎  Editar", self.abrir_seleccionado, 0,
                    ayuda="Abrir el documento elegido en el editor (también con doble clic)")
        self._boton(fila, "carpeta", "Mostrar carpeta", self.mostrar_carpeta, 1,
                    ayuda="Abrir la carpeta donde está el documento")
        self._boton(fila, "quitar", "Quitar de la lista", self.quitar_seleccionado, 2,
                    ayuda="Quitar solo de esta lista; no borra el archivo ni sus copias")
        self._boton(fila, "vaciar", "Vaciar lista", self.vaciar_recientes, 3,
                    ayuda="Vaciar la lista de recientes; no borra ningún archivo ni ninguna copia")
        self.botones["vaciar"].configure(state="normal")
        self.arbol_docs.bind("<<TreeviewSelect>>", lambda e: self._al_elegir_documento())
        self.arbol_docs.bind("<Double-1>", lambda e: self.abrir_seleccionado())

        der = t(centro, padding=(10, 8))
        der.grid(row=0, column=1, sticky="nsew")
        der.columnconfigure(0, weight=1)
        der.rowconfigure(1, weight=1)
        self._titulo_con_explicacion(der, "Versiones anteriores", "Copias de antes de reemplazar.")
        self.arbol_versiones, barra = self._arbol(der, [("cuando", "Cuándo", 95, False), ("motivo", "Qué se hizo", 120, True),
                                                         ("tamano", "Tamaño", 70, False)], 2)
        self.arbol_versiones.grid(row=1, column=0, sticky="nsew")
        barra.grid(row=1, column=1, sticky="ns")
        fila = ttk.Frame(der, style="Tarjeta.TFrame")
        fila.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self._boton(fila, "restaurar", "↶  Restaurar", self.restaurar_seleccionada, 0,
                    ayuda="Volver a esta versión (antes se guarda lo que hay ahora, por si te arrepientes)")
        self._boton(fila, "copia", "Guardar copia…", self.guardar_copia_de_seleccionada, 1,
                    ayuda="Guardar esta versión como un archivo aparte, sin tocar el documento")
        self._boton(fila, "borrar_copia", "Borrar copia", self.borrar_version_seleccionada, 2,
                    ayuda="Borrar esta versión guardada (no se puede deshacer)")
        self.fila_previas = ttk.Frame(der, style="Tarjeta.TFrame")           # solo aparece si hay copias anteriores a un censurado
        self.fila_previas.grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self._boton(self.fila_previas, "borrar_previas", "⚠  Borrar copias de antes de censurar", self.borrar_previas_a_censura, 0,
                    ayuda="Borrar las copias de este documento hechas ANTES de censurarlo o taparlo: todavía contienen lo que se ocultó")
        self.fila_previas.grid_remove()
        self.arbol_versiones.bind("<<TreeviewSelect>>", lambda e: self._actualizar_botones())

        # ---- ajustes (plegados al empezar: ocupaban mucho sitio; el espacio usado y la regla de privacidad siguen a la vista)
        aj = t(cuerpo, padding=(10, 3))
        aj.grid(row=3, column=0, sticky="ew", pady=(4, 0))
        aj.columnconfigure(2, weight=1)
        self._boton(aj, "ajustes", "⚙  Ajustes  ▸", self.alternar_ajustes, 0)
        self.botones["ajustes"].configure(state="normal")
        self.etiqueta_uso = ttk.Label(aj, textvariable=self.var_uso, style="Suave.TLabel")
        self.etiqueta_uso.grid(row=0, column=1, sticky="w", padx=(6, 14))
        self._texto_que_se_ajusta(ttk.Label(aj, style="Suave.TLabel", justify="left",
                  text="Todo se guarda solo en esta computadora. «Censurar» y «Tapar» nunca guardan copia de lo que ocultan.")
                  ).grid(row=0, column=2, sticky="ew")
        self.marco_ajustes = ttk.Frame(aj, style="Tarjeta.TFrame")
        self.marco_ajustes.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        self.marco_ajustes.columnconfigure(0, weight=1)
        self.marco_ajustes.grid_remove()
        ma = self.marco_ajustes
        marcas = ttk.Frame(ma, style="Tarjeta.TFrame")
        marcas.grid(row=0, column=0, sticky="ew")
        ttk.Checkbutton(marcas, text="Guardar una copia antes de reemplazar un archivo", variable=self.var_copias,
                        command=self.aplicar_ajustes).grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(marcas, text="Recordar los documentos recientes", variable=self.var_recordar,
                        command=self.aplicar_ajustes).grid(row=0, column=1, sticky="w", padx=(16, 0))
        # los cuatro números en dos filas (así no se salen de la ventana más pequeña ni con la escala al 150 %)
        numeros = ttk.Frame(ma, style="Tarjeta.TFrame")
        numeros.grid(row=1, column=0, sticky="w", pady=(6, 0))
        entradas = []
        for n, (texto, var, ancho) in enumerate((("Copias por archivo:", self.var_versiones, 4),
                                                 ("Guardarlas durante (días):", self.var_dias, 5),
                                                 ("Espacio máximo (MB):", self.var_mb, 7),
                                                 ("Límite por documento (MB):", self.var_mb_archivo, 7))):
            fila_n, col = divmod(n, 2)
            ttk.Label(numeros, text=texto, style="Tarjeta.TLabel").grid(row=fila_n, column=col * 2, sticky="w",
                                                                        padx=(0 if col == 0 else 18, 4), pady=(0 if fila_n == 0 else 4, 0))
            e = ttk.Entry(numeros, textvariable=var, width=ancho)
            e.grid(row=fila_n, column=col * 2 + 1, sticky="w", pady=(0 if fila_n == 0 else 4, 0))
            e.bind("<FocusOut>", lambda ev: self.aplicar_ajustes())
            e.bind("<Return>", lambda ev: self.aplicar_ajustes())
            entradas.append(e)
        self.entrada_versiones, self.entrada_dias, self.entrada_mb, self.entrada_mb_archivo = entradas
        self.app.ayuda(self.entrada_mb_archivo, "Los documentos más grandes que esto se procesan igual, pero sin copia de seguridad")
        # qué hacer si no se pudo guardar la copia de la versión anterior
        politica = ttk.Frame(ma, style="Tarjeta.TFrame")
        politica.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self._texto_que_se_ajusta(ttk.Label(politica, style="Tarjeta.TLabel", justify="left",
                                            text="Si no se puede guardar la copia de la versión anterior:")).grid(row=0, column=0, columnspan=3, sticky="ew")
        self.radios_si_falla = {}
        for n, (valor, texto) in enumerate((("continuar", "Continuar y avisarme"), ("preguntar", "Preguntarme"),
                                            ("detener", "Detener la operación"))):
            rb = ttk.Radiobutton(politica, text=texto, value=valor, variable=self.var_si_falla, command=self.aplicar_ajustes)
            rb.grid(row=1, column=n, sticky="w", padx=(0, 16))
            self.radios_si_falla[valor] = rb
        # paneles que se abren y se cierran
        fila = ttk.Frame(ma, style="Tarjeta.TFrame")
        fila.grid(row=3, column=0, sticky="w", pady=(8, 0))
        self._boton(fila, "condiciones", "Condiciones de recuperación  ▸", lambda: self._alternar_panel("condiciones"), 0,
                    ayuda="Cuándo se guardan copias y cuándo no, con tus ajustes actuales")
        self.botones["condiciones"].configure(state="normal")
        self._boton(fila, "privacidad", "Privacidad  ▸", lambda: self._alternar_panel("privacidad"), 1,
                    ayuda="Dónde se guardan las copias, quién puede leerlas y qué rutas se recuerdan")
        self.botones["privacidad"].configure(state="normal")
        self.paneles = {}
        for fila_p, clave in ((4, "condiciones"), (5, "privacidad")):
            marco_p = ttk.Frame(ma, style="Tarjeta.TFrame", padding=(8, 6))
            marco_p.grid(row=fila_p, column=0, sticky="ew", pady=(4, 0))
            marco_p.columnconfigure(0, weight=1)
            etiqueta = self._texto_que_se_ajusta(ttk.Label(marco_p, style="Tarjeta.TLabel", justify="left"))
            etiqueta.grid(row=0, column=0, sticky="ew")
            marco_p.grid_remove()
            self.paneles[clave] = (marco_p, etiqueta)
        fila = ttk.Frame(ma, style="Tarjeta.TFrame")
        fila.grid(row=6, column=0, sticky="w", pady=(8, 0))
        self._boton(fila, "carpeta_copias", "Abrir carpeta de copias", self.abrir_carpeta_de_copias, 0)
        self.botones["carpeta_copias"].configure(state="normal")
        self._boton(fila, "borrar_todo", "Borrar todas las copias…", self.borrar_todas_las_copias, 1)
        self.botones["borrar_todo"].configure(state="normal")
        self._boton(fila, "borrar_todo_datos", "Borrar todos los datos de recuperación…", self.borrar_todos_los_datos, 2,
                    ayuda="Borrar copias, lista de recientes, trabajo sin guardar y las rutas guardadas; tus documentos no se tocan")
        self.botones["borrar_todo_datos"].configure(state="normal")
        self.desplazable.enlazar_rueda(self.marco)
        self.refrescar()

    # ================================================================== avisos de la sesión
    @staticmethod
    def _linea_de_aviso(f):
        n = f["nombre"]
        if f["tipo"] == "trabajo":
            return f"«{n}»: no se pudo guardar tu trabajo para recuperarlo si se va la luz"
        if f["tipo"] == "censura":
            return f"«{n}»: {f['cantidad']} copia(s) anteriores a censurar/tapar pueden contener lo que ocultaste"
        if f["accion"] == "detenido":
            return f"«{n}»: no se guardó, porque no se pudo hacer antes la copia de la versión anterior"
        if f["accion"] == "continuo":
            return f"«{n}»: se guardó sin copia de seguridad de la versión anterior"
        return f"«{n}»: no se pudo guardar la copia de seguridad de la versión anterior"

    def texto_avisos(self, al=None):
        al = al or self._almacen()
        fallos = al.fallos()
        if not fallos:
            return ""
        lineas = ["⚠ En esta sesión:"] + ["   • " + self._linea_de_aviso(f) for f in fallos[:4]]
        if len(fallos) > 4:
            lineas.append(f"   … y {len(fallos) - 4} más.")
        lineas.append("Mira los motivos y cambia lo que se hace en estos casos en Ajustes.")
        return "\n".join(lineas)

    def _refrescar_avisos(self, al):
        texto = self.texto_avisos(al)
        self.etiqueta_avisos.configure(text=texto)
        if texto:
            self.marco_avisos.grid()
        else:
            self.marco_avisos.grid_remove()

    def cerrar_avisos(self):
        self._almacen().olvidar_fallos()
        self.refrescar()

    def alternar_ajustes(self):
        """Muestra u oculta los ajustes (empiezan ocultos)."""
        if self.marco_ajustes.winfo_manager():
            self.marco_ajustes.grid_remove()
            self.botones["ajustes"].configure(text="⚙  Ajustes  ▸")
        else:
            self.marco_ajustes.grid()
            self.botones["ajustes"].configure(text="⚙  Ajustes  ▾")
        self.desplazable.reajustar()

    def _alternar_panel(self, clave):
        marco_p, _ = self.paneles[clave]
        titulo = "Condiciones de recuperación" if clave == "condiciones" else "Privacidad"
        if marco_p.winfo_manager():
            marco_p.grid_remove()
            self.botones[clave].configure(text=f"{titulo}  ▸")
        else:
            marco_p.grid()                          # primero se muestra: solo se arman los paneles que están abiertos
            self._refrescar_paneles()
            self.botones[clave].configure(text=f"{titulo}  ▾")
        self.desplazable.reajustar()

    @staticmethod
    def _texto_de_lista(lista):
        return "\n".join(f"{_SIMBOLO.get(c['nivel'], '•')} {c['texto']}" for c in lista)

    def texto_condiciones(self, al=None):
        return self._texto_de_lista((al or self._almacen()).condiciones())

    def texto_privacidad(self, al=None):
        return self._texto_de_lista((al or self._almacen()).revisar_privacidad())

    def _refrescar_paneles(self, al=None):
        """Solo los paneles que están abiertos: los cerrados se arman al abrirlos (revisar la privacidad lee todas las copias)."""
        al = al or self._almacen()
        marco_c, etiqueta_c = self.paneles["condiciones"]
        marco_p, etiqueta_p = self.paneles["privacidad"]
        if marco_c.winfo_manager():
            etiqueta_c.configure(text=self.texto_condiciones(al))
        if marco_p.winfo_manager():
            etiqueta_p.configure(text=self.texto_privacidad(al))

    # ================================================================== datos
    def al_mostrar(self):
        self.refrescar()

    def _documentos(self, versiones=None):
        """Lo reciente y también lo que solo tiene copias, lo más nuevo primero."""
        al = self._almacen()
        docs = {}
        for r in al.recientes():
            docs[_clave(r["ruta"])] = {**r, "copias": 0}
        for v in (al.versiones() if versiones is None else versiones):
            k = _clave(v["ruta"])
            d = docs.get(k)
            if d is None:
                ruta = v["ruta"]
                d = docs[k] = {"ruta": ruta, "nombre": os.path.basename(ruta), "carpeta": os.path.dirname(ruta),
                               "accion": v["motivo"], "fecha": v["fecha"], "existe": os.path.isfile(ruta), "copias": 0}
            d["copias"] += 1
            d["fecha"] = max(d["fecha"], v["fecha"])
        return sorted(docs.values(), key=lambda d: d["fecha"], reverse=True)

    def refrescar(self):
        try:
            self._refrescar()
        except Exception:                     # la pestaña nunca debe tumbar el programa
            import traceback
            self.app._registrar_error("No se pudo actualizar la pestaña Recientes:\n" + traceback.format_exc())

    def _refrescar(self):
        al = self._almacen()
        ahora = time.time()
        # ajustes
        aj = al.ajustes()
        self.var_copias.set(aj["copias"])
        self.var_recordar.set(aj["recordar"])
        self.var_versiones.set(str(aj["max_versiones"]))
        self.var_dias.set(str(aj["dias"]))
        self.var_mb.set(str(aj["max_mb_total"]))
        self.var_mb_archivo.set(str(aj["max_mb_archivo"]))
        self.var_si_falla.set(aj["si_falla_copia"])
        self._refrescar_avisos(al)
        self._refrescar_paneles(al)
        todas = al.versiones()                # UNA sola lectura de todas las copias por refresco (con 20.000 copias cuesta ~1 s)
        # el tamaño anotado al copiar (medir cada archivo otra vez costaba ~0,9 s con 20.000 copias; la limpieza sí los mide)
        self.var_uso.set(f"Copias guardadas: {len(todas)} ({m.tamano_legible(sum(v['tamano'] for v in todas))}).")

        # trabajo sin guardar
        previa = self._clave_trabajo_elegido()
        self._trabajos = {}
        self.arbol_trabajo.delete(*self.arbol_trabajo.get_children())
        for i, t in enumerate(al.trabajos()):
            iid = f"t{i}"
            self._trabajos[iid] = t
            nombre = t["nombre"] + ("" if t["existe"] else " (el archivo ya no está)")
            self.arbol_trabajo.insert("", "end", iid=iid, values=(nombre, len(t["ediciones"]), fecha_legible(t["fecha"], ahora)))
        if self._trabajos:
            self.marco_trabajo.grid()
            elegido = next((i for i, t in self._trabajos.items() if _clave(t["ruta"]) == previa), next(iter(self._trabajos)))
            self.arbol_trabajo.selection_set(elegido)
        else:
            self.marco_trabajo.grid_remove()

        # documentos
        previo = self._clave_doc_elegido()
        self._docs = {}
        self.arbol_docs.delete(*self.arbol_docs.get_children())
        for i, d in enumerate(self._documentos(todas)):
            iid = f"d{i}"
            self._docs[iid] = d
            nombre = d["nombre"] + ("" if d["existe"] else " (ya no existe)")
            if d.get("respaldable") is False:
                nombre += f"  ⚠ pasa de {aj['max_mb_archivo']} MB: sin copias"
            self.arbol_docs.insert("", "end", iid=iid, values=(nombre, d["accion"], fecha_legible(d["fecha"], ahora), d["copias"],
                                                                d["carpeta"]))
            if previo and _clave(d["ruta"]) == previo:
                self.arbol_docs.selection_set(iid)
        self._mostrar_versiones()
        self._actualizar_botones()

    def _clave_doc_elegido(self):
        d = self._doc_elegido()
        return _clave(d["ruta"]) if d else None

    def _clave_trabajo_elegido(self):
        t = self._trabajo_elegido()
        return _clave(t["ruta"]) if t else None

    def _doc_elegido(self):
        sel = self.arbol_docs.selection()
        return self._docs.get(sel[0]) if sel else None

    def _version_elegida(self):
        sel = self.arbol_versiones.selection()
        if not sel:
            return None
        return next((v for v in self._versiones if v["id"] == sel[0]), None)

    def _trabajo_elegido(self):
        sel = self.arbol_trabajo.selection()
        return self._trabajos.get(sel[0]) if sel else None

    _versiones = ()

    def _mostrar_versiones(self):
        self.arbol_versiones.delete(*self.arbol_versiones.get_children())
        d = self._doc_elegido()
        self._versiones = self._almacen().versiones(d["ruta"]) if d else []
        ahora = time.time()
        for v in self._versiones:
            motivo = v["motivo"]
            if v.get("anterior_a_censura"):
                motivo = "⚠ Antes de " + str(v.get("censura_motivo", "censurar")).lower() + " · " + motivo
            self.arbol_versiones.insert("", "end", iid=v["id"], values=(fecha_legible(v["fecha"], ahora), motivo,
                                                                         m.tamano_legible(v["tamano"])))

    def _al_elegir_documento(self):
        self._mostrar_versiones()
        self._actualizar_botones()

    def _actualizar_botones(self):
        def poner(clave, activo):
            self.botones[clave].configure(state="normal" if activo else "disabled")
        hay_doc, hay_version, hay_trabajo = (self._doc_elegido() is not None, self._version_elegida() is not None,
                                             self._trabajo_elegido() is not None)
        for clave in ("abrir", "carpeta", "quitar"):
            poner(clave, hay_doc)
        for clave in ("restaurar", "copia", "borrar_copia"):
            poner(clave, hay_version)
        hay_previas = any(v.get("anterior_a_censura") for v in self._versiones)
        poner("borrar_previas", hay_previas)
        if hay_previas:
            self.fila_previas.grid()
        else:
            self.fila_previas.grid_remove()
        for clave in ("recuperar", "descartar"):
            poner(clave, hay_trabajo)
        self.desplazable.reajustar()

    # ================================================================== documentos
    def abrir_seleccionado(self):
        d = self._doc_elegido()
        if d is None:
            return
        if not os.path.isfile(d["ruta"]):
            self.app.mensaje(f"«{d['nombre']}» ya no está en esa carpeta.")
            return
        self.app.abrir_en_editor(d["ruta"])

    def mostrar_carpeta(self):
        d = self._doc_elegido()
        if d is None:
            return
        self.app.mostrar_en_carpeta_de(d["ruta"] if d["existe"] else d["carpeta"])

    def quitar_seleccionado(self):
        d = self._doc_elegido()
        if d is not None:
            self._almacen().quitar_reciente(d["ruta"])
            self.refrescar()

    def vaciar_recientes(self):
        if self.app.confirmar("¿Vaciar la lista de documentos recientes?\n\nNo se borra ningún archivo ni ninguna copia."):
            self._almacen().vaciar_recientes()
            self.refrescar()

    # ================================================================== versiones
    def _ocupado(self, activo):
        self.app.raiz.config(cursor="watch" if activo else "")
        self.app.raiz.update_idletasks()

    def borrar_previas_a_censura(self):
        d = self._doc_elegido()
        if d is None:
            return
        n = sum(1 for v in self._versiones if v.get("anterior_a_censura"))
        if not n or not self.app.confirmar(
                f"Vas a borrar {n} copia(s) de «{d['nombre']}» hechas antes de censurarlo o taparlo. Todavía contienen lo que "
                "se ocultó. El documento actual y las copias posteriores no se tocan.\n\nNo se puede deshacer. ¿Borrar?"):
            return
        self._almacen().borrar_versiones_de(d["ruta"], solo_anteriores_a_censura=True)
        self._almacen().quitar_fallo("censura", d["ruta"])
        self.refrescar()

    def restaurar_seleccionada(self):
        v = self._version_elegida()
        if v is None:
            return
        nombre = v["nombre"]
        if self.app.hilo_trabajo:
            self.app.mensaje("Espera a que termine el proceso en curso para restaurar una versión.")
            return
        abierto = self.app.editor.ruta
        if abierto and _clave(abierto) == _clave(v["ruta"]):
            self.app.mensaje(f"«{nombre}» está abierto en «Editar y marcar».\n\nCiérralo allí primero y vuelve a intentarlo.")
            return
        cuando = fecha_legible(v["fecha"])
        aviso = ""
        if v.get("anterior_a_censura"):
            aviso = (f"OJO: esta copia es de ANTES de censurar o tapar «{nombre}». "
                     "Contiene lo que se ocultó: si la restauras, el documento volverá a tenerlo.\n\n")
        if not self.app.confirmar(f"{aviso}Vas a devolver «{nombre}» a como estaba ({cuando}: {v['motivo']}).\n\n"
                                  "Lo que hay ahora se guarda como otra versión, así que si no te gusta podrás volver atrás "
                                  "desde esta misma lista.\n\n¿Restaurar?"):
            return
        al = self._almacen()
        self._ocupado(True)
        try:
            try:
                al.restaurar(v["id"])
            except rec.NoSePuedeConservarElActual as e:
                self._ocupado(False)
                if not self.app.confirmar(f"No se pudo guardar una copia de lo que hay ahora ({e}).\n\nSi sigues, "
                                          "esa versión se pierde.\n\n¿Restaurar de todos modos?"):
                    return
                self._ocupado(True)
                al.restaurar(v["id"], forzar=True)
        except rec.CopiaDanada:
            self._ocupado(False)
            self.app.mensaje("Esa copia está dañada y no se puede usar. Prueba con otra versión.")
            return
        except FileNotFoundError:
            self._ocupado(False)
            self.app.mensaje("La carpeta donde estaba el archivo ya no existe.\n\nUsa «Guardar copia…» para sacar esta "
                             "versión a otro lugar.")
            return
        except PermissionError:
            self._ocupado(False)
            self.app.mensaje(f"No se pudo restaurar «{nombre}» porque está abierto en otro programa.\n\n"
                             "Ciérralo e inténtalo de nuevo.")
            return
        except OSError as e:
            self._ocupado(False)
            self.app.mensaje(f"No se pudo restaurar «{nombre}»:\n{e}")
            return
        finally:
            self._ocupado(False)
        self.app.servicio.olvidar_ruta(v["ruta"])
        self.app.anotar_reciente(v["ruta"], "Restaurado")
        self.app.log(f"✓ «{nombre}» volvió a como estaba ({cuando}). Lo anterior quedó como otra versión.", "ok")
        self.refrescar()

    def guardar_copia_de_seleccionada(self):
        v = self._version_elegida()
        if v is None:
            return
        base, ext = os.path.splitext(v["nombre"])
        fecha = time.strftime("%Y-%m-%d %H%M", time.localtime(v["fecha"]))
        destino = filedialog.asksaveasfilename(parent=self.app.raiz, title="Guardar una copia de esta versión",
                                               initialdir=os.path.dirname(v["ruta"]) if os.path.isdir(os.path.dirname(v["ruta"])) else None,
                                               initialfile=f"{base} ({fecha}){ext}", defaultextension=ext)
        if not destino:
            return
        self._ocupado(True)
        try:
            self._almacen().copiar_version_a(v["id"], destino, sobrescribir=True)    # la ventana ya preguntó si pisar
        except rec.CopiaDanada:
            self.app.mensaje("Esa copia está dañada y no se puede usar. Prueba con otra versión.")
            return
        except OSError as e:
            self.app.mensaje(f"No se pudo guardar la copia:\n{e}")
            return
        finally:
            self._ocupado(False)
        self.app.log(f"✓ Copia guardada en «{destino}».", "ok")

    def borrar_version_seleccionada(self):
        v = self._version_elegida()
        if v is None:
            return
        if self.app.confirmar(f"¿Borrar esta copia de «{v['nombre']}» ({fecha_legible(v['fecha'])})?\n\nNo se puede deshacer."):
            self._almacen().borrar_version(v["id"])
            self.refrescar()

    # ================================================================== trabajo sin guardar
    def recuperar_trabajo(self):
        t = self._trabajo_elegido()
        if t is None:
            return
        if not t["existe"]:
            self.app.mensaje(f"«{t['nombre']}» ya no está en esa carpeta; no se pueden recuperar esos cambios.")
            return
        if t["cambio_el_pdf"] and not self.app.confirmar(
                f"«{t['nombre']}» cambió desde que se guardó ese trabajo.\n\nLos cambios se aplicarán sobre la versión actual "
                "del archivo.\n\n¿Recuperarlos de todos modos?"):
            return
        self.app.abrir_en_editor(t["ruta"], t["ediciones"], t["pagina"])

    def descartar_trabajo(self):
        t = self._trabajo_elegido()
        if t is None:
            return
        if self.app.confirmar(f"¿Descartar los cambios sin guardar de «{t['nombre']}»?\n\nDespués no se podrán recuperar."):
            self._almacen().quitar_trabajo(t["ruta"])
            self.refrescar()

    # ================================================================== ajustes
    def aplicar_ajustes(self):
        al = self._almacen()
        cambios = {"copias": bool(self.var_copias.get()), "recordar": bool(self.var_recordar.get()),
                   "si_falla_copia": self.var_si_falla.get()}
        for clave, var in (("max_versiones", self.var_versiones), ("dias", self.var_dias), ("max_mb_total", self.var_mb),
                           ("max_mb_archivo", self.var_mb_archivo)):
            texto = str(var.get()).strip()
            if texto.isdigit() and int(texto) >= 1:
                cambios[clave] = int(texto)
        try:
            antes = al.ajustes()
            nuevos = al.guardar_ajustes(cambios)
            if any(nuevos[k] < antes[k] for k in ("max_versiones", "dias", "max_mb_total")):
                al.limpiar()                   # solo si bajó un límite de conservación: otros ajustes no podan nada
        except OSError as e:
            self.app.mensaje(f"No se pudieron guardar los ajustes:\n{e}")
            return
        self.refrescar()          # vuelve a leer los ajustes (lo no válido vuelve al valor que sí rige) y marca al momento los
        #                           documentos que pasan del nuevo límite

    def abrir_carpeta_de_copias(self):
        carpeta = self._almacen().carpeta
        os.makedirs(carpeta, exist_ok=True)
        self.app.abrir_en_sistema(carpeta)

    def borrar_todas_las_copias(self):
        al = self._almacen()
        n = len(al.versiones())
        if n == 0:
            self.app.mensaje("No hay copias guardadas.")
            return
        if not self.app.confirmar(f"¿Borrar TODAS las copias guardadas ({n}, {m.tamano_legible(al.uso_bytes())})?\n\n"
                                  "Tus documentos actuales no se tocan, pero ya no podrás volver a versiones anteriores."):
            return
        al.vaciar_versiones()
        self.refrescar()

    def borrar_todos_los_datos(self):
        al = self._almacen()
        copias, recientes, trabajos = len(al.versiones()), len(al.recientes()), len(al.trabajos())
        if not self.app.confirmar(
                "¿Borrar TODOS los datos de recuperación de esta computadora?\n\n"
                f"• {copias} copia(s) de versiones anteriores ({m.tamano_legible(al.uso_bytes())})\n"
                f"• la lista de {recientes} documento(s) recientes y sus rutas\n"
                f"• {trabajos} trabajo(s) del editor sin guardar\n\n"
                "Tus documentos y tus ajustes no se tocan. No se puede deshacer."):
            return
        try:
            al.borrar_todo()
        except OSError as e:
            self.app.mensaje(f"No se pudo borrar todo:\n{e}")
            return
        self.refrescar()
        self.app.log("✓ Se borraron todos los datos de recuperación (copias, recientes y trabajo sin guardar).", "ok")
