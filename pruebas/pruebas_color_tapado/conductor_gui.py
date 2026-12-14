"""Maneja la aplicación REAL (pantalla virtual) y cuenta qué pasa al tapar con distintos colores.
Lo ejecuta test_color_tapado.py; imprime una sola línea «RESULTADO_JSON {...}» con lo observado.
Cada comprobación va en su propio try: si falta una pieza (todavía no existe) se anota None y las demás siguen.
"""
import json
import os
import sys
import tempfile
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
sys.path.insert(0, CODIGO)

casa = tempfile.mkdtemp(prefix="gui_casa_")
os.environ.update(HOME=casa, XDG_CONFIG_HOME=os.path.join(casa, "c"), XDG_DATA_HOME=os.path.join(casa, "d"),
                  APPDATA=os.path.join(casa, "c"), LOCALAPPDATA=os.path.join(casa, "d"))      # en Windows el programa usa estas, no HOME/XDG

import tkinter as tk                                    # noqa: E402
from tkinter import messagebox                          # noqa: E402
import pymupdf                                          # noqa: E402
import plataforma as P                                  # noqa: E402
import unificador_pdf as u                              # noqa: E402

PDF = sys.argv[1]
res = {}
cuadros = []      # los avisos que la aplicación habría mostrado (un cuadro de diálogo real bloquearía la prueba)
for _n in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askyesnocancel"):
    setattr(messagebox, _n, lambda *a, _n=_n, **k: (cuadros.append((_n, str(a[1:2])[:80])), False)[1])
raiz = tk.Tk()
raiz.withdraw()
P.iniciar_fuentes(raiz)
app = u.Aplicacion(raiz, None)
raiz.deiconify()
raiz.geometry("1280x900+0+0")
# la aplicación revisa a los 0,9 s si quedó trabajo sin guardar de otra vez: se la deja terminar de arrancar
_t = time.time()
while time.time() - _t < 2.0:
    raiz.update()
    time.sleep(0.05)


def intento(clave, f):
    try:
        res[clave] = f()
    except Exception as e:           # noqa: BLE001  (lo que falta se anota; lo demás sigue)
        res[clave] = None
        res.setdefault("errores", {})[clave] = f"{type(e).__name__}: {e}"


# ------------------------------------------------------------------ pestaña Herramientas → Censurar
def censurar(color):
    capturadas = []
    app._vista_previa_herramienta = lambda opciones, continuar, traductor=None: capturadas.append(dict(opciones))
    app.herr_rutas = [PDF]
    app.var_herr.set("censurar")
    app._herr_cambio()
    raiz.update()
    app.txt_censura.delete("1.0", "end")
    app.txt_censura.insert("1.0", "Perez")
    if color is not None:
        app.var_censura_color.set(color)
    app.iniciar_herramienta()
    return capturadas[0].get("relleno") if capturadas else "no llegó a lanzarse"


intento("censurar_sin_tocar", lambda: censurar(None))
intento("censurar_blanco", lambda: censurar("Blanco"))
intento("censurar_rojo", lambda: censurar("Rojo"))
intento("censurar_tiene_selector", lambda: bool(app.var_censura_color.get()))
intento("censurar_ayuda_dice_negro_fijo",
        lambda: "recuadros negros" in dict((k, d) for k, _t, d in u.HERRAMIENTAS_PDF)["censurar"])

# ------------------------------------------------------------------ pestaña Editar y marcar → Tapar
ed = app.editor
app.cuaderno.select(3)
raiz.update()
ed.abrir(PDF)
t0 = time.time()
while time.time() - t0 < 60 and not (ed.ruta == PDF and ed.servicio.obtener(ed._clave) is not None):
    raiz.update()
    time.sleep(0.05)
res["editor_abierto"] = ed.ruta == PDF
intento("selector_por_defecto", lambda: ed.var_tapar.get())      # antes de que el conductor lo cambie
ed.var_zoom.set("100 %")
ed.dibujar(True)
raiz.update()


def pant(x, y):
    return int(ed.ox + x * ed.z - ed.lienzo.canvasx(0)), int(ed.oy + y * ed.z - ed.lienzo.canvasy(0))


def ev(tipo, x, y):
    px, py = pant(x, y)
    ed.lienzo.event_generate(tipo, x=px, y=py)


def arrastrar(x0, y0, x1, y1):
    ev("<ButtonPress-1>", x0, y0)
    for k in range(1, 6):
        ev("<B1-Motion>", x0 + (x1 - x0) * k / 5, y0 + (y1 - y0) * k / 5)
    ev("<ButtonRelease-1>", x1, y1)
    raiz.update()


_arrastres = [0]


def tapar(color_hex, modo=None):
    # Cada recuadro va en un sitio distinto: dos pulsaciones seguidas en el mismo punto las toma Tk por un DOBLE CLIC
    # y entonces corre «_doble_clic» en vez de «_presionar» (la persona nunca pulsa dos veces idéntico en 0,5 s).
    desplazo = 40 * _arrastres[0]
    _arrastres[0] += 1
    ed.herramienta.set("tapar")
    ed._cambio_herramienta(True)
    ed._fijar_color(color_hex)
    if modo is not None:
        ed.var_tapar.set(modo)
    antes = len(ed.ediciones)
    arrastrar(60, 90 + desplazo, 200, 120 + desplazo)
    assert len(ed.ediciones) == antes + 1, "no se creó el recuadro"
    e = ed.ediciones[-1]
    assert e["tipo"] == "tapar"
    return list(e["relleno"]) if e.get("relleno") else None


intento("tapar_negro", lambda: tapar("#000000"))
intento("tapar_blanco", lambda: tapar("#FFFFFF"))
intento("tapar_azul_automatico", lambda: tapar("#1F4FD1"))
intento("tapar_rojo_automatico", lambda: tapar("#C62828"))
intento("tapar_rojo_color_elegido", lambda: tapar("#C62828", "Color elegido"))
intento("tapar_azul_color_elegido", lambda: tapar("#1F4FD1", "Color elegido"))


def selector_visible(herramienta):
    ed.herramienta.set(herramienta)
    ed._cambio_herramienta(True)
    raiz.update()
    return bool(ed.caja_tapar.winfo_ismapped())


intento("selector_visible_con_tapar", lambda: selector_visible("tapar"))


def recorrer(w):
    for h in w.winfo_children():
        yield h
        yield from recorrer(h)


def textos_cortados_del_editor():
    """Widgets del editor con texto que tienen menos sitio del que necesitan (con la herramienta Tapar activa)."""
    ed.herramienta.set("tapar")
    ed._cambio_herramienta(True)
    for _ in range(10):
        raiz.update()
        time.sleep(0.05)
    malos = []
    for w in recorrer(ed):
        try:
            if w.winfo_class() not in ("Label", "Button", "Checkbutton", "Radiobutton", "TLabel", "TButton",
                                       "TCheckbutton", "TRadiobutton") or not w.winfo_ismapped():
                continue
            if w.winfo_width() + 1 < w.winfo_reqwidth() or w.winfo_height() + 1 < w.winfo_reqheight():
                malos.append(f"{w.cget('text')[:40]} tiene {w.winfo_width()}x{w.winfo_height()} necesita "
                             f"{w.winfo_reqwidth()}x{w.winfo_reqheight()}")
        except tk.TclError:
            pass
    return malos


intento("textos_cortados_con_tapar", textos_cortados_del_editor)
intento("selector_visible_con_texto", lambda: selector_visible("texto"))
intento("selector_valores", lambda: list(ed.cb_tapar["values"]))
intento("recuadros_guardables_con_relleno",
        lambda: [list(e["relleno"]) if e.get("relleno") else None
                 for e in ed.ediciones_para_guardar() if e["tipo"] == "tapar"])
res["cuadros_de_dialogo"] = cuadros
print("RESULTADO_JSON " + json.dumps(res, ensure_ascii=False))
raiz.destroy()
