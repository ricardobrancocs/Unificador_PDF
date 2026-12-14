# -*- coding: utf-8 -*-
"""
Componentes visuales de páginas:
  - ServicioMiniaturas: dibuja las páginas en un hilo aparte y guarda las imágenes recientes.
  - GrillaPaginas: cuadrícula de miniaturas (solo dibuja lo visible, aguanta miles de páginas)
    con selección, arrastrar para mover, rotar, eliminar, duplicar y deshacer.
  - VisorPaginas: ventana para ver una página en grande y recorrer las demás.
"""

import math
import os
import queue
import threading
import tkinter as tk
from collections import OrderedDict, deque
from tkinter import ttk

from plataforma import fuente as _fuente
import motor_pdf as m

AZUL = "#1F6FD1"
AZUL_SUAVE = "#DCEBFA"
BORDE = "#D0D7E2"
GRIS_TEXTO = "#5F6B7A"
COLORES_PARTES = ["#1F6FD1", "#2E7D32", "#C2410C", "#7B1FA2", "#00838F", "#AD1457"]


# ============================================================================
class ServicioMiniaturas:
    """Renderiza páginas en segundo plano. Las claves son (ruta, página, rotación, ancho, alto)."""

    MAX_DOCS_ABIERTOS = 12
    MAX_PIXELES = 30_000_000       # tope de una página ampliada (≈ 400 % de un A4)
    PIXELES_GRANDE = 1_500_000     # desde aquí la imagen va a la caché de «grandes» (pocas)

    def __init__(self, raiz, max_imagenes=450):
        self.raiz = raiz
        self.max_imagenes = max_imagenes
        self.cache = OrderedDict()        # clave -> PhotoImage (solo hilo de la interfaz)
        self.grandes = OrderedDict()      # vistas ampliadas: ocupan mucha memoria, se guardan pocas
        self.calidad = {}                 # (ruta, página) -> descripción de nitidez
        self._cerrar_docs = False
        self.fallidas = set()
        self._oyentes = []
        self._lock = threading.Lock()
        self._evento = threading.Event()
        self._urgentes = deque()
        self._normales = deque()
        self._producidas = set()           # para no repetir trabajo
        self._resultados = queue.Queue()
        self._docs = OrderedDict()         # ruta -> documento abierto (solo hilo de render)
        threading.Thread(target=self._bucle, daemon=True).start()
        m.AL_INICIAR_TRABAJO.append(self.cerrar_documentos)
        self.raiz.after(40, self._entregar)

    # ---------------- interfaz
    def suscribir(self, funcion):
        self._oyentes.append(funcion)

    def desuscribir(self, funcion):
        if funcion in self._oyentes:
            self._oyentes.remove(funcion)

    def obtener(self, clave):
        for almacen in (self.cache, self.grandes):
            img = almacen.get(clave)
            if img is not None:
                almacen.move_to_end(clave)
                return img
        return None

    def pedir(self, claves, urgente=False):
        """Pide dibujar estas claves. Los pedidos normales reemplazan a los anteriores
        (al desplazarse ya no interesan las páginas que quedaron fuera de la vista)."""
        with self._lock:
            nuevas = [c for c in claves if c not in self.cache and c not in self.grandes
                      and c not in self.fallidas and c not in self._producidas]
            if urgente:
                self._urgentes.extendleft(reversed(nuevas))
            else:
                self._normales = deque(nuevas)
        if nuevas:
            self._evento.set()

    def olvidar_todo(self):
        """Descarta todo (p. ej. al cambiar cómo se colocan las imágenes en la hoja)."""
        self.cache.clear()
        self.grandes.clear()
        self.calidad.clear()
        self.fallidas.clear()
        with self._lock:
            self._producidas.clear()
            self._cerrar_docs = True
        self._evento.set()

    def olvidar_ruta(self, ruta, cerrar=False):
        """Descarta lo guardado de un archivo (por ejemplo, si cambió en el disco). Con cerrar=True también
        suelta el archivo abierto (en Windows no se puede borrar ni reemplazar mientras está abierto)."""
        if cerrar and m.CANDADO_PDF.acquire(timeout=5):
            try:
                norm = os.path.normcase(os.path.abspath(ruta))
                for clave in [c for c in self._docs if os.path.normcase(os.path.abspath(c)) == norm]:
                    try:
                        self._docs.pop(clave).close()
                    except Exception:
                        pass
            finally:
                m.CANDADO_PDF.release()
        for almacen in (self.cache, self.grandes):
            for clave in [c for c in almacen if c[0] == ruta]:
                del almacen[clave]
        for clave in [c for c in self.calidad if c[0] == ruta]:
            del self.calidad[clave]
        self.fallidas = {c for c in self.fallidas if c[0] != ruta}
        with self._lock:
            self._producidas = {c for c in self._producidas if c[0] != ruta}

    def _entregar(self):
        listas = []
        try:
            for _ in range(40):
                clave, datos, calidad = self._resultados.get_nowait()
                if calidad is not None:
                    self.calidad[(clave[0], clave[1])] = calidad
                if datos is None:
                    self.fallidas.add(clave)
                else:
                    try:
                        img = tk.PhotoImage(master=self.raiz, data=datos)
                        if img.width() * img.height() >= self.PIXELES_GRANDE:
                            self.grandes[clave] = img
                            while len(self.grandes) > 3:
                                vieja, _ = self.grandes.popitem(last=False)
                                with self._lock:
                                    self._producidas.discard(vieja)
                        else:
                            self.cache[clave] = img
                    except tk.TclError:
                        self.fallidas.add(clave)
                listas.append(clave)
        except queue.Empty:
            pass
        while len(self.cache) > self.max_imagenes:
            vieja, _ = self.cache.popitem(last=False)
            with self._lock:
                self._producidas.discard(vieja)
        if listas:
            for funcion in list(self._oyentes):
                try:
                    funcion(listas)
                except Exception:
                    pass
        self.raiz.after(40 if listas else 70, self._entregar)

    # ---------------- hilo de render
    def _bucle(self):
        while True:
            self._evento.wait()
            if self._cerrar_docs:
                with m.CANDADO_PDF:
                    self.cerrar_documentos()
                self._cerrar_docs = False
            with self._lock:
                if self._urgentes:
                    clave = self._urgentes.popleft()
                elif self._normales:
                    clave = self._normales.popleft()
                else:
                    self._evento.clear()
                    continue
                if clave in self._producidas:
                    continue
                self._producidas.add(clave)
            calidad = None
            try:
                datos, calidad = self._dibujar(clave)
            except Exception:
                datos = None
            self._resultados.put((clave, datos, calidad))

    def _dibujar(self, clave):
        """Clave (ruta, página, rotación, a, b): si b == 0, «a» es el zoom × 1000;
        si no, la página se ajusta dentro de un recuadro de a × b píxeles."""
        ruta, num, rot, ancho, alto = clave
        with m.CANDADO_PDF:
            doc = self._doc(ruta)
            pagina = doc[num]
            r = pagina.rect
            pw, ph = (r.height, r.width) if rot % 180 else (r.width, r.height)
            if alto == 0:
                zoom = ancho / 1000.0
            else:
                zoom = min(ancho / max(pw, 1), alto / max(ph, 1))
            tope = (self.MAX_PIXELES / max(pw * ph * zoom * zoom, 1)) ** 0.5
            zoom = min(zoom, zoom * tope)
            pix = pagina.get_pixmap(matrix=m.pymupdf.Matrix(zoom, zoom).prerotate(rot), alpha=False)
            calidad = None
            if (ruta, num) not in self.calidad:
                try:
                    calidad = m.calidad_pagina(pagina)
                except Exception:
                    calidad = None
            return pix.tobytes("ppm"), calidad

    def _doc(self, ruta):
        doc = self._docs.get(ruta)
        if doc is not None:
            self._docs.move_to_end(ruta)
            return doc
        doc, _ = m.abrir_como_pdf(ruta)
        self._docs[ruta] = doc
        while len(self._docs) > self.MAX_DOCS_ABIERTOS:
            _, viejo = self._docs.popitem(last=False)
            viejo.close()
        return doc

    def cerrar_documentos(self):
        """Se llama con el candado tomado antes de cada trabajo (libera los archivos en Windows)."""
        while self._docs:
            _, doc = self._docs.popitem()
            try:
                doc.close()
            except Exception:
                pass


# ============================================================================
class GrillaPaginas(ttk.Frame):
    """Cuadrícula de miniaturas. Cada página es una tupla (ruta, número_base0, rotación_extra)."""

    TAMANOS = {"Pequeñas": (96, 124), "Medianas": (132, 172), "Grandes": (190, 246)}
    MARGEN = 10

    def __init__(self, master, servicio, editable=True, tamano="Medianas", al_cambiar=None,
                 al_abrir=None, al_menu=None, al_clic=None, etiqueta=None, texto_vacio=""):
        super().__init__(master)
        self.servicio = servicio
        self.editable = editable
        self.al_cambiar, self.al_abrir, self.al_menu, self.al_clic = al_cambiar, al_abrir, al_menu, al_clic
        self.etiqueta = etiqueta
        self.texto_vacio = texto_vacio
        self.paginas = []
        self.sel = set()
        self.ancla = None
        self.historial, self.rehacer_pila = [], []
        self.cols = 1
        self.x_off = self.MARGEN
        self._arrastre = None
        self._redibujo_pendiente = False
        self._auto_scroll = None
        self.fijar_tamano(tamano, redibujar=False)

        self.canvas = tk.Canvas(self, bg="#EEF1F5", highlightthickness=0, takefocus=1)
        self.barra = ttk.Scrollbar(self, orient="vertical", command=self._yview)
        self.canvas.configure(yscrollcommand=self.barra.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.barra.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        c = self.canvas
        c.bind("<Configure>", lambda e: self.redibujar())
        c.bind("<ButtonPress-1>", self._presionar)
        c.bind("<B1-Motion>", self._mover_raton)
        c.bind("<ButtonRelease-1>", self._soltar)
        c.bind("<Double-1>", self._doble_clic)
        c.bind("<Button-3>", self._clic_derecho)
        c.bind("<Enter>", lambda e: self._activar_rueda(True))
        c.bind("<Leave>", lambda e: self._activar_rueda(False))
        c.bind("<Control-a>", lambda e: (self.seleccionar("todas"), "break")[1])
        c.bind("<Left>", lambda e: self._mover_foco(-1))
        c.bind("<Right>", lambda e: self._mover_foco(1))
        c.bind("<Up>", lambda e: self._mover_foco(-self.cols))
        c.bind("<Down>", lambda e: self._mover_foco(self.cols))
        c.bind("<Return>", lambda e: self._abrir_foco())
        c.bind("<space>", lambda e: self._abrir_foco())
        if editable:
            c.bind("<Delete>", lambda e: self.eliminar())
            c.bind("<Control-z>", lambda e: self.deshacer())
            c.bind("<Control-y>", lambda e: self.rehacer())
            c.bind("<Control-d>", lambda e: self.duplicar())
            c.bind("<Control-r>", lambda e: self.rotar(90))
        servicio.suscribir(self._llegaron_imagenes)
        self.bind("<Destroy>", lambda e: servicio.desuscribir(self._llegaron_imagenes) if e.widget is self else None)

    # ------------------------------------------------------------------ datos
    def fijar_tamano(self, nombre, redibujar=True):
        self.tam_nombre = nombre if nombre in self.TAMANOS else "Medianas"
        self.tw, self.th = self.TAMANOS[self.tam_nombre]
        self.cw, self.ch = self.tw + 26, self.th + 54
        if redibujar:
            self.redibujar()

    def cargar(self, paginas, conservar_historial=False):
        if conservar_historial:
            self._guardar_historial()
        else:
            self.historial.clear()
            self.rehacer_pila.clear()
        self.paginas = list(paginas)
        self.sel = set()
        self.ancla = None
        self.canvas.yview_moveto(0)
        self._cambio()

    def agregar(self, paginas):
        if not paginas:
            return
        self._guardar_historial()
        inicio = len(self.paginas)
        self.paginas.extend(paginas)
        self.sel = set(range(inicio, len(self.paginas)))
        self.ancla = inicio
        self._cambio()
        self.ver_indice(inicio)

    def insertar(self, pos, paginas):
        """Inserta páginas en una posición (y las deja seleccionadas)."""
        if not paginas:
            return
        self._guardar_historial()
        pos = max(0, min(pos, len(self.paginas)))
        self.paginas[pos:pos] = list(paginas)
        self.sel = set(range(pos, pos + len(paginas)))
        self.ancla = pos
        self._cambio()
        self.ver_indice(pos)

    def seleccionadas(self):
        return [self.paginas[i] for i in sorted(self.sel)]

    # ------------------------------------------------------------------ edición
    def _guardar_historial(self):
        self.historial.append((list(self.paginas), set(self.sel)))
        if len(self.historial) > 60:
            self.historial.pop(0)
        self.rehacer_pila.clear()

    def deshacer(self):
        if not self.historial:
            return
        self.rehacer_pila.append((list(self.paginas), set(self.sel)))
        self.paginas, self.sel = self.historial.pop()
        self._cambio()

    def rehacer(self):
        if not self.rehacer_pila:
            return
        self.historial.append((list(self.paginas), set(self.sel)))
        self.paginas, self.sel = self.rehacer_pila.pop()
        self._cambio()

    def mover_seleccion(self, destino):
        sel = sorted(self.sel)
        if not sel:
            return
        destino = max(0, min(destino, len(self.paginas)))
        # Soltar dentro del mismo bloque continuo no cambia nada
        if sel == list(range(sel[0], sel[-1] + 1)) and sel[0] <= destino <= sel[-1] + 1:
            return
        self._guardar_historial()
        elegidas = [self.paginas[i] for i in sel]
        resto = [p for i, p in enumerate(self.paginas) if i not in self.sel]
        pos = destino - sum(1 for i in sel if i < destino)
        self.paginas = resto[:pos] + elegidas + resto[pos:]
        self.sel = set(range(pos, pos + len(elegidas)))
        self.ancla = pos
        self._cambio()
        self.ver_indice(pos)

    def rotar(self, grados):
        if not self.sel:
            return
        self._guardar_historial()
        for i in self.sel:
            ruta, num, rot = self.paginas[i]
            self.paginas[i] = (ruta, num, (rot + grados) % 360)
        self._cambio()

    def eliminar(self):
        if not self.sel:
            return
        self._guardar_historial()
        primero = min(self.sel)
        self.paginas = [p for i, p in enumerate(self.paginas) if i not in self.sel]
        self.sel = {min(primero, len(self.paginas) - 1)} if self.paginas else set()
        self.ancla = min(self.sel) if self.sel else None
        self._cambio()

    def duplicar(self):
        if not self.sel:
            return
        self._guardar_historial()
        sel = sorted(self.sel)
        copias = [self.paginas[i] for i in sel]
        pos = sel[-1] + 1
        self.paginas[pos:pos] = copias
        self.sel = set(range(pos, pos + len(copias)))
        self.ancla = pos
        self._cambio()

    def invertir(self):
        sel = sorted(self.sel) if len(self.sel) > 1 else list(range(len(self.paginas)))
        if len(sel) < 2:
            return
        self._guardar_historial()
        valores = [self.paginas[i] for i in sel][::-1]
        for i, v in zip(sel, valores):
            self.paginas[i] = v
        self._cambio()

    def seleccionar(self, tipo):
        n = len(self.paginas)
        if tipo == "todas":
            self.sel = set(range(n))
        elif tipo == "ninguna":
            self.sel = set()
        elif tipo == "impares":
            self.sel = set(range(0, n, 2))
        elif tipo == "pares":
            self.sel = set(range(1, n, 2))
        elif tipo == "invertir":
            self.sel = set(range(n)) - self.sel
        self.ancla = min(self.sel) if self.sel else None
        self._cambio(solo_seleccion=True)

    def _cambio(self, solo_seleccion=False):
        self.redibujar()
        if self.al_cambiar:
            self.al_cambiar()

    # ------------------------------------------------------------------ dibujo
    def _yview(self, *args):
        self.canvas.yview(*args)
        self.redibujar()

    def redibujar(self):
        if not self._redibujo_pendiente:
            self._redibujo_pendiente = True
            self.after_idle(self._dibujar)

    def _llegaron_imagenes(self, claves):
        if any(c[3] == self.tw and c[4] == self.th for c in claves):
            self.redibujar()

    def _dibujar(self):
        self._redibujo_pendiente = False
        c = self.canvas
        if not c.winfo_exists():
            return
        c.delete("celda")
        ancho, alto_vista = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        n = len(self.paginas)
        self.cols = max(1, (ancho - 2 * self.MARGEN) // self.cw)
        self.x_off = max(self.MARGEN, (ancho - self.cols * self.cw) // 2)
        filas = math.ceil(n / self.cols) if n else 0
        alto_total = max(2 * self.MARGEN + filas * self.ch, alto_vista)
        c.configure(scrollregion=(0, 0, ancho, alto_total))
        if not n:
            c.create_text(ancho / 2, alto_vista / 2, text=self.texto_vacio, fill=GRIS_TEXTO,
                          font=_fuente("Segoe UI", 12), justify="center", tags="celda")
            return
        y_arriba = c.canvasy(0)
        f0 = max(0, int((y_arriba - self.MARGEN) // self.ch))
        f1 = min(filas - 1, int((y_arriba + alto_vista - self.MARGEN) // self.ch))
        faltan = []
        for fila in range(f0, f1 + 1):
            for col in range(self.cols):
                idx = fila * self.cols + col
                if idx >= n:
                    break
                self._dibujar_celda(idx, self.x_off + col * self.cw, self.MARGEN + fila * self.ch, faltan)
        # pedimos también la fila siguiente para que el desplazamiento se vea fluido
        for idx in range((f1 + 1) * self.cols, min(n, (f1 + 2) * self.cols)):
            ruta, num, rot = self.paginas[idx]
            clave = (ruta, num, rot, self.tw, self.th)
            if self.servicio.obtener(clave) is None:
                faltan.append(clave)
        self.servicio.pedir(faltan)
        if self._arrastre and self._arrastre.get("activo") and self._arrastre.get("insercion") is not None:
            self._dibujar_insercion(self._arrastre["insercion"])

    def _dibujar_celda(self, idx, x0, y0, faltan):
        c = self.canvas
        ruta, num, rot = self.paginas[idx]
        seleccionada = idx in self.sel
        cx = x0 + self.cw / 2
        marca = self.etiqueta(idx) if self.etiqueta else None
        fondo = AZUL_SUAVE if seleccionada else "white"
        if marca and marca[1] is None:  # página que queda fuera (p. ej. al extraer)
            fondo = "#F3F4F6"
        c.create_rectangle(x0 + 5, y0 + 5, x0 + self.cw - 5, y0 + self.th + 17, fill=fondo,
                           outline=AZUL if seleccionada else BORDE, width=3 if seleccionada else 1, tags="celda")
        clave = (ruta, num, rot, self.tw, self.th)
        img = self.servicio.obtener(clave)
        cy = y0 + 11 + self.th / 2
        if img is not None:
            c.create_image(cx, cy, image=img, tags="celda")
            if marca and marca[1] is None:
                c.create_rectangle(cx - img.width() / 2, cy - img.height() / 2, cx + img.width() / 2,
                                   cy + img.height() / 2, fill="white", stipple="gray50", outline="",
                                   tags="celda")
        elif clave in self.servicio.fallidas:
            c.create_text(cx, cy, text="⚠\nNo se pudo\nmostrar", fill="#B00020", justify="center",
                          font=_fuente("Segoe UI", 9), tags="celda")
        else:
            w, h = self.tw * 0.72, self.th * 0.9
            c.create_rectangle(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, fill="#F7F8FA",
                               outline="#E3E7ED", tags="celda")
            c.create_text(cx, cy, text="…", fill="#A0A8B4", font=_fuente("Segoe UI", 14), tags="celda")
            faltan.append(clave)
        if marca and marca[1]:
            c.create_rectangle(x0 + 5, y0 + 5, x0 + self.cw - 5, y0 + 22, fill=marca[1], outline="",
                               tags="celda")
            c.create_text(cx, y0 + 13, text=marca[0], fill="white", font=_fuente("Segoe UI Semibold", 8), tags="celda")
        if rot:
            c.create_text(x0 + self.cw - 10, y0 + self.th + 9, text=f"↻{rot}°", anchor="e",
                          fill=AZUL, font=_fuente("Segoe UI Semibold", 8), tags="celda")
        c.create_text(cx, y0 + self.th + 30, text=str(idx + 1), font=_fuente("Segoe UI Semibold", 10),
                      fill="#1F2937", tags="celda")
        nombre = os.path.splitext(os.path.basename(ruta))[0]
        maximo = max(8, self.tw // 8)
        if len(nombre) > maximo:
            nombre = nombre[:maximo - 1] + "…"
        c.create_text(cx, y0 + self.th + 45, text=f"{nombre} · p.{num + 1}", font=_fuente("Segoe UI", 8),
                      fill=GRIS_TEXTO, tags="celda")

    def ver_indice(self, idx):
        """Desplaza la vista para que se vea la página idx."""
        if not self.paginas:
            return
        self.update_idletasks()
        fila = idx // max(self.cols, 1)
        y = self.MARGEN + fila * self.ch
        alto_total = float(self.canvas.cget("scrollregion").split()[3]) if self.canvas.cget("scrollregion") else 1
        arriba = self.canvas.canvasy(0)
        alto_vista = self.canvas.winfo_height()
        if y < arriba or y + self.ch > arriba + alto_vista:
            self.canvas.yview_moveto(max(0, (y - self.MARGEN) / max(alto_total, 1)))
            self.redibujar()

    # ------------------------------------------------------------------ ratón y teclado
    def _indice_en(self, x, y):
        col = int((x - self.x_off) // self.cw)
        fila = int((y - self.MARGEN) // self.ch)
        if col < 0 or col >= self.cols or fila < 0:
            return None
        idx = fila * self.cols + col
        return idx if idx < len(self.paginas) else None

    def _insercion_en(self, x, y):
        n = len(self.paginas)
        filas = max(1, math.ceil(n / self.cols))
        fila = min(max(0, int((y - self.MARGEN) // self.ch)), filas - 1)
        col = min(max(0, int(round((x - self.x_off) / self.cw))), self.cols)
        return min(fila * self.cols + col, n)

    def _dibujar_insercion(self, ins):
        c = self.canvas
        c.delete("insercion")
        fila, col = divmod(ins, self.cols)
        if col == 0 and ins == len(self.paginas) and ins > 0:  # final de una fila completa
            fila, col = fila - 1, self.cols
        x = self.x_off + col * self.cw
        y = self.MARGEN + fila * self.ch
        c.create_line(x, y + 2, x, y + self.ch - 6, fill="#E11D48", width=4, tags=("insercion", "celda"))
        c.create_oval(x - 6, y - 4, x + 6, y + 8, fill="#E11D48", outline="", tags=("insercion", "celda"))

    def _presionar(self, e):
        self.canvas.focus_set()
        x, y = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
        idx = self._indice_en(x, y)
        ctrl, shift = bool(e.state & 0x4), bool(e.state & 0x1)
        self._arrastre = None
        if idx is None:
            if not ctrl and not shift:
                self.sel = set()
                self._cambio(solo_seleccion=True)
            return
        unico_al_soltar = None
        if shift and self.ancla is not None:
            rango = set(range(min(self.ancla, idx), max(self.ancla, idx) + 1))
            self.sel = (self.sel | rango) if ctrl else rango
        elif ctrl:
            self.sel ^= {idx}
            self.ancla = idx
        else:
            if idx in self.sel:
                unico_al_soltar = idx
            else:
                self.sel = {idx}
            self.ancla = idx
        self._arrastre = {"x": e.x, "y": e.y, "activo": False, "unico": unico_al_soltar, "insercion": None}
        self._cambio(solo_seleccion=True)
        if self.al_clic:
            self.al_clic(idx)

    def _mover_raton(self, e):
        a = self._arrastre
        if not a or not self.editable or not self.sel:
            return
        if not a["activo"]:
            if abs(e.x - a["x"]) + abs(e.y - a["y"]) < 8:
                return
            a["activo"] = True
            self.canvas.configure(cursor="fleur")
        a["evento"] = (e.x, e.y)
        x, y = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
        a["insercion"] = self._insercion_en(x, y)
        self._dibujar_insercion(a["insercion"])
        alto = self.canvas.winfo_height()
        direccion = -1 if e.y < 40 else (1 if e.y > alto - 40 else 0)
        if direccion and self._auto_scroll is None:
            self._auto_scroll = self.after(60, lambda: self._desplazar_arrastrando(direccion))

    def _desplazar_arrastrando(self, direccion):
        self._auto_scroll = None
        a = self._arrastre
        if not a or not a["activo"]:
            return
        self.canvas.yview_scroll(direccion, "units")
        self._dibujar()
        ex, ey = a.get("evento", (a["x"], a["y"]))
        a["insercion"] = self._insercion_en(self.canvas.canvasx(ex), self.canvas.canvasy(ey))
        self._dibujar_insercion(a["insercion"])
        alto = self.canvas.winfo_height()
        if (direccion < 0 and ey < 40) or (direccion > 0 and ey > alto - 40):
            self._auto_scroll = self.after(60, lambda: self._desplazar_arrastrando(direccion))

    def _soltar(self, e):
        a, self._arrastre = self._arrastre, None
        self.canvas.configure(cursor="")
        self.canvas.delete("insercion")
        if self._auto_scroll:
            self.after_cancel(self._auto_scroll)
            self._auto_scroll = None
        if not a:
            return
        if a["activo"] and a["insercion"] is not None:
            self.mover_seleccion(a["insercion"])
        elif a["unico"] is not None:
            self.sel = {a["unico"]}
            self._cambio(solo_seleccion=True)

    def _doble_clic(self, e):
        idx = self._indice_en(self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))
        if idx is not None and self.al_abrir:
            self.al_abrir(idx)

    def _clic_derecho(self, e):
        idx = self._indice_en(self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))
        if idx is None or not self.al_menu:
            return
        if idx not in self.sel:
            self.sel = {idx}
            self.ancla = idx
            self._cambio(solo_seleccion=True)
        self.al_menu(idx, e)

    def _mover_foco(self, delta):
        if not self.paginas:
            return "break"
        actual = self.ancla if self.ancla is not None else 0
        nuevo = max(0, min(len(self.paginas) - 1, actual + delta))
        self.sel = {nuevo}
        self.ancla = nuevo
        self._cambio(solo_seleccion=True)
        self.ver_indice(nuevo)
        return "break"

    def _abrir_foco(self):
        if self.ancla is not None and self.al_abrir and self.ancla < len(self.paginas):
            self.al_abrir(self.ancla)
        return "break"

    def _activar_rueda(self, activar):
        if activar:
            self.canvas.bind_all("<MouseWheel>", self._rueda)
            self.canvas.bind_all("<Button-4>", lambda e: self._rueda(e, -1))
            self.canvas.bind_all("<Button-5>", lambda e: self._rueda(e, 1))
        else:
            self.canvas.unbind_all("<MouseWheel>")
            self.canvas.unbind_all("<Button-4>")
            self.canvas.unbind_all("<Button-5>")

    def _rueda(self, e, direccion=None):
        if direccion is None:
            direccion = -1 if e.delta > 0 else 1
        self.canvas.yview_scroll(direccion * 2, "units")
        self.redibujar()


# ============================================================================
def texto_calidad(calidad):
    """(texto, color) para mostrar la nitidez de una página."""
    if not calidad:
        return "", "#5F6B7A"
    if calidad["tipo"] == "vectorial":
        return "✔ Calidad: texto y gráficos vectoriales, nítidos a cualquier tamaño.", "#2E7D32"
    w, h = calidad["px"]
    ppp = calidad["ppp"]
    base = f"Imagen de {w}×{h} px, {ppp:.0f} ppp en la hoja"
    if ppp >= 200:
        return f"✔ {base}: buena calidad, también para imprimir.", "#2E7D32"
    if ppp >= 120:
        return f"● {base}: bien en pantalla; al imprimir puede verse algo suave.", "#9A6700"
    return (f"⚠ {base}: resolución baja, se verá borrosa. El programa no le quita calidad, pero "
            "tampoco puede agregarla: usa el archivo original (PDF/Word) o escanéala a 300 ppp."), "#B00020"


class VisorPaginas(tk.Toplevel):
    """
    Ventana para ver páginas en grande, con zoom real y aviso de calidad.
    paginas: lista de (ruta, número_base0, rotación).
    acciones: [(texto, función, es_principal)] -> botones abajo (p. ej. «Guardar…»).
    """

    ZOOMS = ["Ajustar a la ventana", "Ajustar al ancho", "50 %", "100 %", "150 %", "200 %", "300 %", "400 %"]

    def __init__(self, master, servicio, paginas, indice=0, titulo="Vista previa", al_rotar=None,
                 acciones=None, aviso=None, miniaturas=False):
        super().__init__(master)
        self.servicio, self.paginas, self.al_rotar = servicio, list(paginas), al_rotar
        self.indice = max(0, min(indice, len(self.paginas) - 1))
        self.title(titulo)
        self.configure(bg="#F4F6F9")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(1180 if miniaturas else 1000, int(sw * 0.85)), min(1000, int(sh * 0.88))
        self.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 2 - 30)}")
        self.minsize(640, 460)
        self.transient(master)
        self.ppp_pantalla = self.winfo_fpixels("1i")
        self.var_zoom = tk.StringVar(value="Ajustar a la ventana")

        # Barra superior
        barra = ttk.Frame(self, padding=(8, 6))
        barra.pack(fill="x")
        ttk.Button(barra, text="⇤", width=3, command=lambda: self.ir(0)).pack(side="left")
        ttk.Button(barra, text="◀ Anterior", command=lambda: self.ir(self.indice - 1)).pack(side="left", padx=4)
        ttk.Label(barra, text="Página").pack(side="left", padx=(8, 4))
        self.var_num = tk.StringVar()
        entrada = ttk.Entry(barra, textvariable=self.var_num, width=6, justify="center")
        entrada.pack(side="left")
        entrada.bind("<Return>", self._ir_a_entrada)
        self.lbl_total = ttk.Label(barra, text="")
        self.lbl_total.pack(side="left", padx=(4, 8))
        ttk.Button(barra, text="Siguiente ▶", command=lambda: self.ir(self.indice + 1)).pack(side="left", padx=4)
        ttk.Button(barra, text="⇥", width=3, command=lambda: self.ir(len(self.paginas) - 1)).pack(side="left")
        ttk.Separator(barra, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Label(barra, text="Zoom:").pack(side="left", padx=(0, 4))
        combo = ttk.Combobox(barra, textvariable=self.var_zoom, values=self.ZOOMS, state="readonly", width=19)
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", lambda e: (self.canvas.focus_set(), self._mostrar(reiniciar_vista=True)))
        ttk.Button(barra, text="−", width=3, command=lambda: self._paso_zoom(-1)).pack(side="left", padx=(4, 0))
        ttk.Button(barra, text="+", width=3, command=lambda: self._paso_zoom(1)).pack(side="left", padx=(2, 0))
        if al_rotar:
            ttk.Separator(barra, orient="vertical").pack(side="left", fill="y", padx=10)
            ttk.Button(barra, text="↺", width=3, command=lambda: self._rotar(-90)).pack(side="left")
            ttk.Button(barra, text="↻", width=3, command=lambda: self._rotar(90)).pack(side="left", padx=2)
        if not acciones:
            ttk.Button(barra, text="Cerrar", command=self.destroy).pack(side="right")

        if aviso:
            tk.Label(self, text=aviso, bg="#E8F1FB", fg="#1F4E79", font=_fuente("Segoe UI", 10), anchor="w",
                     justify="left", padx=12, pady=6, wraplength=w - 40).pack(fill="x")
        self.lbl_info = tk.Label(self, text="", bg="#F4F6F9", fg="#1F2937", font=_fuente("Segoe UI", 9), anchor="w",
                                 padx=12)
        self.lbl_info.pack(fill="x")
        self.lbl_calidad = tk.Label(self, text="", bg="#F4F6F9", font=_fuente("Segoe UI Semibold", 9), anchor="w",
                                    justify="left", padx=12, wraplength=w - 40)
        self.lbl_calidad.pack(fill="x", pady=(0, 4))

        # Botones de acción abajo
        if acciones:
            abajo = ttk.Frame(self, padding=(10, 8))
            abajo.pack(side="bottom", fill="x")
            self._principal = None
            for texto, funcion, principal in reversed(acciones):
                if principal:
                    self._principal = funcion
                    b = tk.Button(abajo, text=texto, command=lambda f=funcion: self._accion(f), bg="#2E7D32",
                                  fg="white", activebackground="#256628", activeforeground="white", relief="flat",
                                  font=_fuente("Segoe UI Semibold", 11), padx=18, pady=5, cursor="hand2", bd=0)
                else:
                    b = ttk.Button(abajo, text=texto, command=lambda f=funcion: self._accion(f))
                b.pack(side="right", padx=(6, 0))
            ttk.Label(abajo, text="Revisa la nitidez con «100 %» o «200 %». Lo que ves aquí es lo que se guardará.",
                      foreground="#5F6B7A").pack(side="left")

        cuerpo = ttk.Frame(self)
        cuerpo.pack(fill="both", expand=True)
        self.tira = None
        if miniaturas and len(self.paginas) > 1:
            self.tira = GrillaPaginas(cuerpo, servicio, editable=False, tamano="Pequeñas",
                                      al_clic=lambda i: self.ir(i, desde_tira=True))
            self.tira.configure(width=GrillaPaginas.TAMANOS["Pequeñas"][0] + 60)
            self.tira.grid_propagate(False)
            self.tira.pack(side="left", fill="y")
            self.tira.cargar(self.paginas)
        marco = ttk.Frame(cuerpo)
        marco.pack(side="left", fill="both", expand=True)
        marco.columnconfigure(0, weight=1)
        marco.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(marco, bg="#3A3F47", highlightthickness=0)
        sy = ttk.Scrollbar(marco, orient="vertical", command=self.canvas.yview)
        sx = ttk.Scrollbar(marco, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")

        c = self.canvas
        c.bind("<Configure>", lambda e: self._programar())
        c.bind("<ButtonPress-1>", lambda e: (c.focus_set(), c.scan_mark(e.x, e.y)))
        c.bind("<B1-Motion>", lambda e: c.scan_dragto(e.x, e.y, gain=1))
        for tecla, delta in (("<Left>", -1), ("<Prior>", -1), ("<Right>", 1), ("<Next>", 1)):
            self.bind(tecla, lambda e, d=delta: self.ir(self.indice + d))
        self.bind("<Home>", lambda e: self.ir(0))
        self.bind("<End>", lambda e: self.ir(len(self.paginas) - 1))
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Control-plus>", lambda e: self._paso_zoom(1))
        self.bind("<Control-minus>", lambda e: self._paso_zoom(-1))
        self.bind("<Control-0>", lambda e: (self.var_zoom.set("Ajustar a la ventana"), self._mostrar(True)))
        c.bind("<MouseWheel>", self._rueda)
        c.bind("<Button-4>", lambda e: self._rueda(e, -1))
        c.bind("<Button-5>", lambda e: self._rueda(e, 1))
        servicio.suscribir(self._llegaron)
        self.bind("<Destroy>", lambda e: servicio.desuscribir(self._llegaron) if e.widget is self else None)
        self._pendiente = None
        self.focus_set()
        self.after(60, lambda: self._mostrar(True))

    # ---------------- zoom y claves
    def _clave(self):
        ruta, num, rot = self.paginas[self.indice]
        cw = max(100, self.canvas.winfo_width())
        ch = max(100, self.canvas.winfo_height())
        modo = self.var_zoom.get()
        if modo == "Ajustar a la ventana":
            return (ruta, num, rot, (cw - 24) // 8 * 8, (ch - 24) // 8 * 8)
        if modo == "Ajustar al ancho":
            return (ruta, num, rot, (cw - 30) // 8 * 8, 100000)
        pct = float(modo.replace("%", "").strip())
        return (ruta, num, rot, int(pct / 100 * self.ppp_pantalla / 72 * 1000), 0)

    def _paso_zoom(self, direccion):
        numericos = self.ZOOMS[2:]
        actual = self.var_zoom.get()
        if actual in numericos:
            i = max(0, min(len(numericos) - 1, numericos.index(actual) + direccion))
        else:
            i = 1 if direccion > 0 else 0  # desde «ajustar»: +  -> 100 %, − -> 50 %
        self.var_zoom.set(numericos[i])
        self._mostrar(True)

    def _rueda(self, e, direccion=None):
        if direccion is None:
            direccion = -1 if e.delta > 0 else 1
        if e.state & 0x4:  # Ctrl + rueda = zoom
            self._paso_zoom(-direccion)
            return
        if self.var_zoom.get() == "Ajustar a la ventana":
            self.ir(self.indice + direccion)
        elif e.state & 0x1:
            self.canvas.xview_scroll(direccion * 3, "units")
        else:
            self.canvas.yview_scroll(direccion * 3, "units")

    # ---------------- navegación
    def ir(self, indice, desde_tira=False):
        if not self.paginas:
            return
        nuevo = max(0, min(indice, len(self.paginas) - 1))
        cambio = nuevo != self.indice
        self.indice = nuevo
        if self.tira is not None and not desde_tira:
            self.tira.sel = {nuevo}
            self.tira.ancla = nuevo
            self.tira.redibujar()
            self.tira.ver_indice(nuevo)
        self._mostrar(reiniciar_vista=cambio)

    def _ir_a_entrada(self, _e=None):
        try:
            self.ir(int(self.var_num.get()) - 1)
        except ValueError:
            self._mostrar()

    def _rotar(self, grados):
        ruta, num, rot = self.paginas[self.indice]
        self.paginas[self.indice] = (ruta, num, (rot + grados) % 360)
        if self.al_rotar:
            self.al_rotar(self.indice, grados)
        self._mostrar(True)

    def confirmar(self):
        """Equivale a pulsar el botón principal (p. ej. «Guardar…»)."""
        if getattr(self, "_principal", None):
            self._accion(self._principal)

    def _accion(self, funcion):
        self.destroy()
        funcion()

    def _programar(self):
        if self._pendiente:
            self.after_cancel(self._pendiente)
        self._pendiente = self.after(120, self._mostrar)

    # ---------------- dibujo
    def _mostrar(self, reiniciar_vista=False):
        self._pendiente = None
        if not self.paginas or not self.winfo_exists():
            return
        ruta, num, rot = self.paginas[self.indice]
        self.var_num.set(str(self.indice + 1))
        self.lbl_total.configure(text=f"de {len(self.paginas)}")
        self.lbl_info.configure(text=f"{os.path.basename(ruta)}  —  página {num + 1} del archivo"
                                     + (f"  —  rotada {rot}°" if rot else ""))
        self._actualizar_calidad(ruta, num)
        clave = self._clave()
        c = self.canvas
        c.delete("all")
        cw, ch = c.winfo_width(), c.winfo_height()
        img = self.servicio.obtener(clave)
        if img is not None:
            iw, ih = img.width(), img.height()
            ancho, alto = max(cw, iw + 24), max(ch, ih + 24)
            c.create_image(ancho / 2, alto / 2, image=img)
            c.configure(scrollregion=(0, 0, ancho, alto))
            if reiniciar_vista:
                c.xview_moveto(max(0, (ancho - cw) / 2 / ancho) if iw + 24 > cw else 0)
                c.yview_moveto(0)
        else:
            c.configure(scrollregion=(0, 0, cw, ch))
            if clave in self.servicio.fallidas:
                c.create_text(cw / 2, ch / 2, text="No se pudo mostrar esta página.", fill="white",
                              font=_fuente("Segoe UI", 12))
            else:
                c.create_text(cw / 2, ch / 2, text="Cargando…", fill="#C9CED6", font=_fuente("Segoe UI", 12))
                self.servicio.pedir([clave], urgente=True)
                if self.indice + 1 < len(self.paginas):  # adelantamos la siguiente
                    r2, n2, rot2 = self.paginas[self.indice + 1]
                    self.servicio.pedir([(r2, n2, rot2, clave[3], clave[4])])
        self._ultima = clave

    def _llegaron(self, claves):
        if not self.paginas or not self.winfo_exists():
            return
        clave = self._clave()
        if clave in claves:
            self._mostrar(reiniciar_vista=True)
        elif any((c[0], c[1]) == (clave[0], clave[1]) for c in claves):
            self._actualizar_calidad(clave[0], clave[1])

    def _actualizar_calidad(self, ruta, num):
        texto, color = texto_calidad(self.servicio.calidad.get((ruta, num)))
        metodo = m.metodo_conversion(ruta)
        if metodo == "basica":
            texto = ("⚠ Conversión básica (no se encontró LibreOffice ni Microsoft Office): tablas y diseño "
                     "pueden variar respecto al original. Para máxima fidelidad instala LibreOffice (gratis).")
            color = "#9A6700"
        elif metodo:
            texto = (texto + "  ·  " if texto else "") + ("Convertido con LibreOffice." if metodo == "libreoffice"
                                                        else "Convertido con Microsoft Office.")
        self.lbl_calidad.configure(text=texto, fg=color)
