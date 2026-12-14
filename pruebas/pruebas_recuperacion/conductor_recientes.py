"""Maneja la aplicación REAL (pantalla virtual) para comprobar la pestaña «Recientes» y la recuperación del editor.
Lo ejecuta test_recientes_gui.py:  conductor_recientes.py <escenario>
Imprime una sola línea «RESULTADO_JSON {...}» con lo observado. Cada comprobación va en su propio try: si falta
una pieza (todavía no existe) se anota None y las demás siguen.

Escenarios: arranque_si | arranque_no | arranque_despues | arranque_legado | arranque_cambio | arranque_sin_pdf | arranque_dos |
            pestana | editor | terminar
"""
import json
import os
import sys
import tempfile
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
sys.path.insert(0, CODIGO)

ESCENARIO = sys.argv[1]
casa = tempfile.mkdtemp(prefix="gui_recup_")
os.environ.update(HOME=casa, XDG_CONFIG_HOME=os.path.join(casa, "c"), XDG_DATA_HOME=os.path.join(casa, "d"),
                  APPDATA=os.path.join(casa, "c"), LOCALAPPDATA=os.path.join(casa, "d"))
os.environ["UNIFICADOR_RECUPERACION"] = os.path.join(casa, "almacen")

import tkinter as tk                                    # noqa: E402
from tkinter import filedialog, messagebox              # noqa: E402
import pymupdf                                          # noqa: E402
import plataforma as P                                  # noqa: E402
import recuperacion_pdf as rec                          # noqa: E402

res = {"escenario": ESCENARIO}
docs = os.path.join(casa, "docs")
os.makedirs(docs)


def hacer_pdf(nombre, texto="Cliente: Juan Perez Lopez", paginas=1):
    ruta = os.path.join(docs, nombre)
    d = pymupdf.open()
    for i in range(paginas):
        p = d.new_page(width=400, height=300)
        p.insert_text((40, 80), f"{texto} (pagina {i + 1})", fontsize=14)
    d.save(ruta)
    d.close()
    return ruta


def leer(ruta):
    with open(ruta, "rb") as f:
        return f.read()


EDICION = {"tipo": "texto", "pagina": 0, "rect": [40, 120, 300, 150], "texto": "recuperame", "color": [0, 0, 0],
           "tamano": 14.0, "fuente": "helv", "negrita": False}
almacen = rec.Almacen(os.environ["UNIFICADOR_RECUPERACION"])
RESPUESTAS = {}
llamadas = []


def falso(nombre):
    def f(*a, **k):
        mensaje = k.get("message") or (a[1] if len(a) > 1 else "")
        llamadas.append({"f": nombre, "mensaje": str(mensaje)})
        valor = RESPUESTAS.get(nombre)
        return valor() if callable(valor) else valor
    return f


for _n in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askyesnocancel"):
    setattr(messagebox, _n, falso(_n))

# ------------------------------------------------------------------ lo que ya hay guardado antes de abrir el programa
if ESCENARIO.startswith("arranque"):
    pdf = hacer_pdf("trabajo.pdf")
    res["pdf"] = pdf
    if ESCENARIO == "arranque_si":
        RESPUESTAS["askyesnocancel"] = True
        almacen.guardar_trabajo(pdf, [EDICION, dict(EDICION, texto="otra")], 0)
    elif ESCENARIO == "arranque_no":
        RESPUESTAS["askyesnocancel"] = False
        almacen.guardar_trabajo(pdf, [EDICION], 0)
    elif ESCENARIO == "arranque_despues":
        RESPUESTAS["askyesnocancel"] = None
        almacen.guardar_trabajo(pdf, [EDICION], 0)
    elif ESCENARIO == "arranque_legado":
        RESPUESTAS["askyesnocancel"] = True
        os.makedirs(os.path.join(casa, "c", "UnificadorPDF"), exist_ok=True)
        with open(os.path.join(casa, "c", "UnificadorPDF", "recuperacion_editor.json"), "w", encoding="utf-8") as f:
            json.dump({"ruta": pdf, "pagina": 0, "ediciones": [EDICION]}, f)
    elif ESCENARIO == "arranque_cambio":
        RESPUESTAS["askyesnocancel"] = None
        almacen.guardar_trabajo(pdf, [EDICION], 0)
        hacer_pdf("trabajo.pdf", "El archivo cambio mientras tanto, y ahora es distinto", paginas=2)
    elif ESCENARIO == "arranque_sin_pdf":
        RESPUESTAS["askyesnocancel"] = True
        fantasma = os.path.join(docs, "borrado.pdf")
        almacen.guardar_trabajo(fantasma, [EDICION], 0)
    elif ESCENARIO == "arranque_mantenimiento":
        # un cierre brusco anterior dejó un temporal viejo con datos dentro y permisos abiertos (lo hacía una versión previa)
        RESPUESTAS["askyesnocancel"] = None
        almacen.guardar_version(pdf, "Rotar")
        almacen.anotar_reciente(pdf, "Rotar")
        almacen.guardar_trabajo(pdf, [EDICION], 0)
        huerfano = os.path.join(almacen.carpeta, "trabajo", ".dato_huerfano.tmp")
        with open(huerfano, "w", encoding="utf-8") as f:
            f.write(json.dumps({"ruta": pdf, "ediciones": [EDICION]}))
        hace_dos_horas = time.time() - 7200
        os.utime(huerfano, (hace_dos_horas, hace_dos_horas))
        reciente = os.path.join(almacen.carpeta, "trabajo", ".dato_reciente.tmp")      # este es de ahora: puede estar en uso
        with open(reciente, "w", encoding="utf-8") as f:
            f.write("{}")
        if os.name == "posix":
            os.chmod(almacen.carpeta, 0o755)
            os.chmod(os.path.join(almacen.carpeta, "recientes.json"), 0o644)
        res["huerfano"], res["reciente_tmp"] = huerfano, reciente
        import threading as _hilos
        _mantenimiento_original = rec.Almacen.mantenimiento
        res["mantenimiento_en_hilo_principal"] = []

        def _mantenimiento_observado(self_, *a, **k):
            res["mantenimiento_en_hilo_principal"].append(_hilos.current_thread() is _hilos.main_thread())
            return _mantenimiento_original(self_, *a, **k)
        rec.Almacen.mantenimiento = _mantenimiento_observado
    elif ESCENARIO == "arranque_dos":
        RESPUESTAS["askyesnocancel"] = None
        otro = hacer_pdf("viejo.pdf", "Documento viejo")
        almacen.guardar_trabajo(otro, [EDICION], 0, fecha=time.time() - 3600)
        almacen.guardar_trabajo(pdf, [EDICION], 0)

if ESCENARIO in ("pestana", "minimo", "escala", "ajustes", "refresco"):
    RESPUESTAS["askyesnocancel"] = None
    RESPUESTAS["askyesno"] = True
    a = hacer_pdf("informe_a.pdf", "version uno")
    for i, motivo in enumerate(["Rotar", "Herramienta: Comprimir", "Editar"]):
        almacen.guardar_version(a, motivo)
        hacer_pdf("informe_a.pdf", f"version {i + 2} distinta")
    b = hacer_pdf("solo_reciente_b.pdf")
    c = hacer_pdf("solo_copias_c.pdf", "c1")
    almacen.guardar_version(c, "Unir")
    hacer_pdf("solo_copias_c.pdf", "c2")
    w = hacer_pdf("sin_guardar_w.pdf")
    almacen.anotar_reciente(a, "Rotar")
    almacen.anotar_reciente(b, "Unir")
    almacen.guardar_trabajo(w, [EDICION, dict(EDICION, texto="dos")], 0)
    res.update(a=a, b=b, c=c, w=w)

# ------------------------------------------------------------------ la aplicación
raiz = tk.Tk()
raiz.withdraw()
if os.environ.get("ESCALA"):                    # como Windows con «escala 125 %/150 %»: Tk pasa a 120/144 puntos por pulgada
    raiz.tk.call("tk", "scaling", float(os.environ["ESCALA"]) * 96 / 72)
P.iniciar_fuentes(raiz)
import unificador_pdf as u                              # noqa: E402

if os.environ.get("PANTALLA"):                  # simula la pantalla de otro equipo (p. ej. un portátil de 1366×768) para el cálculo de la ventana
    _pw, _ph = (int(n) for n in os.environ["PANTALLA"].split("x"))
    tk.Misc.winfo_screenwidth = lambda self: _pw
    tk.Misc.winfo_screenheight = lambda self: _ph
app = u.Aplicacion(raiz, None)
raiz.deiconify()
if ESCENARIO != "escala":
    raiz.geometry("1280x900+0+0")
_t = time.time()
while time.time() - _t < 2.5:                   # el programa mira a los 0,9 s si quedó trabajo sin guardar
    raiz.update()
    time.sleep(0.05)


def esperar(condicion, tope=30):
    t0 = time.time()
    while time.time() - t0 < tope and not condicion():
        raiz.update()
        time.sleep(0.05)
    return condicion()


def intento(clave, f):
    try:
        res[clave] = f()
    except Exception as e:           # noqa: BLE001  (lo que falta se anota; lo demás sigue)
        res[clave] = None
        res.setdefault("errores", {})[clave] = f"{type(e).__name__}: {e}"


def elegir(arbol, iid):
    """Elegir una fila como lo haría una persona: la ventana procesa el evento de selección antes del clic en un botón."""
    arbol.selection_set(iid)
    raiz.update()


def solo_nombres(rutas):
    return [os.path.basename(r) for r in rutas]


ed = app.editor
res["preguntas"] = [dict(c) for c in llamadas]
intento("pestana_actual", lambda: app.cuaderno.index("current"))
intento("editor_ruta", lambda: ed.ruta and os.path.basename(ed.ruta))
res["trabajos_al_arrancar"] = solo_nombres([t["ruta"] for t in almacen.trabajos()])

if ESCENARIO in ("arranque_si", "arranque_legado"):
    esperar(lambda: ed.ruta is not None and len(ed.ediciones) > 0)
    res["editor_ruta"] = ed.ruta and os.path.basename(ed.ruta)
    res["ediciones_recuperadas"] = len(ed.ediciones)
    res["pestana_actual"] = app.cuaderno.index("current")
    res["trabajos_al_arrancar_despues_de_abrir"] = solo_nombres([t["ruta"] for t in almacen.trabajos()])
    res["archivo_legado_sigue"] = os.path.exists(os.path.join(casa, "c", "UnificadorPDF", "recuperacion_editor.json"))

if ESCENARIO == "arranque_mantenimiento":
    from recuperacion_pdf import _modo
    esperar(lambda: not os.path.exists(res["huerfano"]), 10)                 # el mantenimiento corre en segundo plano
    time.sleep(0.3)
    res["huerfano_sigue"] = os.path.exists(res["huerfano"])
    res["reciente_tmp_sigue"] = os.path.exists(res["reciente_tmp"])
    res["modo_carpeta"] = _modo(almacen.carpeta)
    res["modo_recientes"] = _modo(os.path.join(almacen.carpeta, "recientes.json"))
    res["trabajos_intactos"] = solo_nombres([t["ruta"] for t in almacen.trabajos()])
    res["copias_intactas"] = len(almacen.versiones())

if ESCENARIO == "arranque_despues":
    intento("banner_visible", lambda: (app.cuaderno.select(6), raiz.update(), app.recientes.al_mostrar(), raiz.update(),
                                       bool(app.recientes.marco_trabajo.winfo_ismapped()))[-1])
    intento("filas_trabajo", lambda: [app.recientes.arbol_trabajo.item(i, "values")[0]
                                      for i in app.recientes.arbol_trabajo.get_children()])

if ESCENARIO == "arranque_dos":
    intento("filas_trabajo", lambda: (app.cuaderno.select(6), raiz.update(), app.recientes.al_mostrar(), raiz.update(),
                                      [app.recientes.arbol_trabajo.item(i, "values")[0]
                                       for i in app.recientes.arbol_trabajo.get_children()])[-1])

# ------------------------------------------------------------------ pestaña «Recientes»
if ESCENARIO == "pestana":
    R = app.recientes
    a, b, c, w = res["a"], res["b"], res["c"], res["w"]
    intento("texto_de_la_pestana", lambda: app.cuaderno.tab(6, "text").strip())
    app.cuaderno.select(6)
    raiz.update()
    R.al_mostrar()
    raiz.update()
    arbol, versiones = R.arbol_docs, R.arbol_versiones

    def fila_de(nombre):
        for i in arbol.get_children():
            if arbol.item(i, "values")[0].startswith(nombre):
                return i
        return None

    def nombres_docs():
        return [arbol.item(i, "values")[0] for i in arbol.get_children()]

    intento("docs", nombres_docs)
    intento("docs_columnas", lambda: [arbol.heading(c, "text") for c in arbol["columns"]])
    intento("copias_de_a", lambda: arbol.item(fila_de("informe_a.pdf"), "values")[3])
    intento("botones_sin_seleccion", lambda: {k: str(R.botones[k].cget("state")) for k in R.botones})
    intento("banner_visible", lambda: bool(R.marco_trabajo.winfo_ismapped()))
    intento("filas_trabajo", lambda: [R.arbol_trabajo.item(i, "values")[0] for i in R.arbol_trabajo.get_children()])
    intento("uso_texto", lambda: R.var_uso.get())

    elegir(arbol, fila_de("informe_a.pdf"))
    raiz.update()
    intento("versiones_de_a", lambda: [(versiones.item(i, "values")[1]) for i in versiones.get_children()])
    intento("botones_con_documento", lambda: {k: str(R.botones[k].cget("state")) for k in R.botones})

    # restaurar la versión más antigua (la «version uno»)
    vs = almacen.versiones(a)
    mas_antigua = vs[-1]
    res["version_mas_antigua_contenido_ok"] = pymupdf.open(almacen.ruta_de_version(mas_antigua["id"]))[0].get_text().startswith("version uno")
    elegir(versiones, mas_antigua["id"])
    raiz.update()
    RESPUESTAS["askyesno"] = False
    R.botones["restaurar"].invoke()
    res["restaurar_dijo_no_se_toco"] = pymupdf.open(a)[0].get_text().startswith("version 4")
    RESPUESTAS["askyesno"] = True
    llamadas.clear()
    R.botones["restaurar"].invoke()
    raiz.update()
    intento("restaurar_dejo_la_version", lambda: pymupdf.open(a)[0].get_text().startswith("version uno"))
    intento("restaurar_pregunta", lambda: llamadas[0]["mensaje"] if llamadas else None)
    intento("versiones_tras_restaurar", lambda: len(almacen.versiones(a)))
    intento("versiones_listadas_tras_restaurar", lambda: len(versiones.get_children()))
    intento("motivo_del_respaldo", lambda: almacen.versiones(a)[0]["motivo"])

    # no se restaura un archivo que está abierto en el editor
    antes = leer(a)
    ed.ruta = a
    llamadas.clear()
    elegir(versiones, almacen.versiones(a)[-1]["id"])
    R.botones["restaurar"].invoke()
    intento("restaurar_con_editor_abierto_no_toca", lambda: leer(a) == antes)
    intento("restaurar_con_editor_abierto_avisa", lambda: [x["f"] for x in llamadas])
    ed.ruta = None

    # guardar una copia en otro sitio
    destino = os.path.join(casa, "rescate.pdf")
    with open(destino, "wb") as f:                  # ya existe: la ventana «Guardar como» ya le preguntó a la persona si lo pisa
        f.write(b"%PDF algo que la persona acepto reemplazar")
    filedialog.asksaveasfilename = lambda *args, **k: destino
    elegir(versiones, almacen.versiones(a)[-1]["id"])
    R.botones["copia"].invoke()
    intento("copia_en_otro_sitio_existe", lambda: os.path.isfile(destino) and leer(destino) == leer(almacen.ruta_de_version(almacen.versiones(a)[-1]["id"])))
    intento("el_actual_no_cambio_al_copiar", lambda: leer(a) == antes)

    # borrar una versión
    n0 = len(almacen.versiones(a))
    elegir(versiones, almacen.versiones(a)[0]["id"])
    R.botones["borrar_copia"].invoke()
    intento("borrar_una_copia", lambda: len(almacen.versiones(a)) == n0 - 1)

    # abrir en el editor desde la lista
    elegir(arbol, fila_de("solo_reciente_b.pdf"))
    raiz.update()
    R.botones["abrir"].invoke()
    esperar(lambda: ed.ruta == b)
    intento("abrir_en_el_editor", lambda: (os.path.basename(ed.ruta), app.cuaderno.index("current")))
    ed.cerrar(preguntar=False)
    app.cuaderno.select(6)
    raiz.update()
    intento("texto_del_boton_principal", lambda: str(app.btn_accion.cget("text")))
    elegir(arbol, fila_de("solo_reciente_b.pdf"))
    app.accion_principal()
    esperar(lambda: ed.ruta == b)
    intento("boton_principal_abre", lambda: os.path.basename(ed.ruta or ""))
    ed.cerrar(preguntar=False)
    app.cuaderno.select(6)
    raiz.update()

    # mostrar carpeta (no abre nada de verdad en la prueba)
    abiertos = []
    u.mostrar_en_carpeta = lambda ruta: abiertos.append(ruta)
    elegir(arbol, fila_de("solo_reciente_b.pdf"))
    R.botones["carpeta"].invoke()
    intento("mostrar_carpeta", lambda: [os.path.basename(x) for x in abiertos])

    # quitar de la lista
    elegir(arbol, fila_de("solo_reciente_b.pdf"))
    R.botones["quitar"].invoke()
    intento("tras_quitar", lambda: "solo_reciente_b.pdf" in " ".join(nombres_docs()))
    intento("tras_quitar_las_copias_siguen", lambda: len(almacen.versiones(a)) > 0)

    # recuperar trabajo sin guardar
    elegir(R.arbol_trabajo, R.arbol_trabajo.get_children()[0])
    R.botones["recuperar"].invoke()
    esperar(lambda: ed.ruta == w and len(ed.ediciones) == 2)
    intento("recuperar_trabajo", lambda: (os.path.basename(ed.ruta), len(ed.ediciones), app.cuaderno.index("current")))
    ed.cerrar(preguntar=False)
    intento("cerrar_quita_la_ranura", lambda: almacen.trabajos() == [])
    app.cuaderno.select(6)
    raiz.update()
    R.al_mostrar()
    intento("banner_se_oculta", lambda: not R.marco_trabajo.winfo_ismapped())

    # descartar trabajo sin guardar
    almacen.guardar_trabajo(w, [EDICION], 0)
    R.al_mostrar()
    raiz.update()
    RESPUESTAS["askyesno"] = False
    elegir(R.arbol_trabajo, R.arbol_trabajo.get_children()[0])
    R.botones["descartar"].invoke()
    intento("descartar_dijo_no", lambda: len(almacen.trabajos()) == 1)
    RESPUESTAS["askyesno"] = True
    R.botones["descartar"].invoke()
    intento("descartar_trabajo", lambda: almacen.trabajos() == [])

    # ajustes
    R.var_copias.set(False)
    R.aplicar_ajustes()
    intento("ajuste_copias_guardado", lambda: almacen.ajustes()["copias"])
    R.var_copias.set(True)
    R.var_versiones.set("2")
    R.var_dias.set("7")
    R.var_mb.set("500")
    R.aplicar_ajustes()
    intento("ajustes_numeros_guardados", lambda: [almacen.ajustes()[k] for k in ("max_versiones", "dias", "max_mb_total")])
    intento("bajar_el_limite_se_aplica_ya", lambda: len(almacen.versiones(a)))
    R.var_dias.set("muchos")
    R.aplicar_ajustes()
    intento("ajuste_absurdo_no_se_guarda", lambda: almacen.ajustes()["dias"])
    intento("ajuste_absurdo_vuelve_al_valor", lambda: R.var_dias.get())
    R.var_recordar.set(False)
    R.aplicar_ajustes()
    almacen.anotar_reciente(b, "Unir")
    intento("recordar_apagado_no_anota", lambda: "solo_reciente_b.pdf" not in [x["nombre"] for x in almacen.recientes()])
    R.var_recordar.set(True)
    R.aplicar_ajustes()

    # vaciar la lista
    almacen.anotar_reciente(b, "Unir")
    R.al_mostrar()
    RESPUESTAS["askyesno"] = False
    R.botones["vaciar"].invoke()
    intento("vaciar_dijo_no", lambda: len(almacen.recientes()) > 0)
    RESPUESTAS["askyesno"] = True
    R.botones["vaciar"].invoke()
    intento("vaciar_lista", lambda: almacen.recientes() == [])
    intento("vaciar_lista_no_borra_copias", lambda: len(almacen.versiones()) > 0)

    # borrar todas las copias
    RESPUESTAS["askyesno"] = False
    R.botones["borrar_todo"].invoke()
    intento("borrar_todo_dijo_no", lambda: len(almacen.versiones()) > 0)
    RESPUESTAS["askyesno"] = True
    R.botones["borrar_todo"].invoke()
    intento("borrar_todo", lambda: almacen.versiones() == [])
    intento("uso_tras_borrar", lambda: R.var_uso.get())

    # que no se corte ningún texto
    def cortados():
        malos = []
        def recorrer(w):
            for h in w.winfo_children():
                try:
                    if h.winfo_class() in ("TButton", "TCheckbutton", "TLabel") and h.winfo_ismapped():
                        texto = str(h.cget("text"))
                        if texto and h.winfo_width() < h.winfo_reqwidth():
                            malos.append((texto[:40], h.winfo_width(), h.winfo_reqwidth()))
                except tk.TclError:
                    pass
                recorrer(h)
        recorrer(R.marco)
        return malos
    raiz.update()
    intento("textos_cortados", cortados)

# ------------------------------------------------------------------ el editor guarda y limpia su trabajo sin guardar
if ESCENARIO == "editor":
    pdf = hacer_pdf("doc.pdf")
    app.cuaderno.select(3)
    raiz.update()
    ed.abrir(pdf)
    esperar(lambda: ed.ruta == pdf and ed.servicio.obtener(ed._clave) is not None)
    intento("editor_abierto", lambda: ed.ruta == pdf)
    intento("abrir_anota_en_recientes", lambda: [(x["nombre"], x["accion"]) for x in almacen.recientes()])

    def agregar():
        ed._guardar_historial()
        e = dict(EDICION, id=ed._siguiente_id)
        ed._siguiente_id += 1
        ed.ediciones.append(e)
        ed._cambio()

    agregar()
    intento("al_editar_guarda_ranura", lambda: [(os.path.basename(t["ruta"]), len(t["ediciones"])) for t in almacen.trabajos()])
    ed.deshacer()
    intento("al_deshacer_todo_se_quita", lambda: almacen.trabajos() == [])
    agregar()
    ed.cerrar(preguntar=False)
    intento("al_cerrar_se_quita", lambda: almacen.trabajos() == [])
    ed.abrir(pdf)
    esperar(lambda: ed.ruta == pdf)
    agregar()
    otro = os.path.join(docs, "doc_guardado.pdf")
    import shutil
    shutil.copyfile(pdf, otro)
    ed.guardado(otro)
    esperar(lambda: ed.ruta == otro)
    intento("al_guardar_se_quita", lambda: almacen.trabajos() == [])
    ed.cerrar(preguntar=False)
    # abrir otro documento aceptando perder los cambios del actual: lo pendiente del anterior se descarta
    ed.abrir(pdf)
    esperar(lambda: ed.ruta == pdf)
    agregar()
    segundo = hacer_pdf("doc2.pdf", "otro documento")
    RESPUESTAS["askyesno"] = True
    ed.abrir(segundo)
    esperar(lambda: ed.ruta == segundo)
    intento("abrir_otro_descarta_lo_del_anterior", lambda: almacen.trabajos() == [])
    ed.cerrar(preguntar=False)
    # reabrir el MISMO documento aceptando perder los cambios del editor: lo pendiente se conserva (se puede recuperar desde «Recientes»)
    ed.abrir(pdf)
    esperar(lambda: ed.ruta == pdf)
    agregar()
    RESPUESTAS["askyesno"] = True
    ed.abrir(pdf)
    esperar(lambda: ed.ruta == pdf and not ed.modificado)
    intento("reabrir_el_mismo_conserva_lo_pendiente", lambda: [(os.path.basename(t["ruta"]), len(t["ediciones"])) for t in almacen.trabajos()])
    ed.cerrar(preguntar=False)
    # al salir con cambios sin guardar (y aceptando perderlos) la ranura se queda: es la segunda oportunidad
    ed.abrir(pdf)
    esperar(lambda: ed.ruta == pdf)
    agregar()
    RESPUESTAS["askyesno"] = True
    app.hilo_trabajo = None
    cerrada = []
    raiz.destroy = lambda: cerrada.append(1)          # que «salir» no cierre de verdad la ventana de la prueba
    try:
        app._al_cerrar()
    except Exception:
        pass
    intento("salir_con_cambios_deja_la_ranura", lambda: [os.path.basename(t["ruta"]) for t in almacen.trabajos()])
    # y salir con el editor sin cambios no toca lo pendiente de otro documento (por ejemplo, lo que se dejó para decidir después)
    ed.cerrar(preguntar=False)
    pendiente = hacer_pdf("pendiente.pdf", "pendiente")
    almacen.guardar_trabajo(pendiente, [EDICION], 0)
    almacen.guardar_trabajo(pdf, [EDICION], 0)        # lo que se dejó «para decidir después» del mismo documento que se abre a mano
    ed.abrir(pdf)
    esperar(lambda: ed.ruta == pdf)
    try:
        app._al_cerrar()
    except Exception:
        pass
    intento("salir_sin_cambios_no_toca_lo_pendiente_de_otro", lambda: [os.path.basename(t["ruta"]) for t in almacen.trabajos()])

# ------------------------------------------------------------------ lo que se anota al terminar un trabajo
if ESCENARIO == "terminar":
    app._dialogo_final = lambda *a, **k: None
    salidas = [hacer_pdf(f"salida_{i}.pdf") for i in range(3)]
    app.inicio_trabajo = time.time()
    app._terminar({"estado": "ok", "salidas": salidas, "errores": [], "mensaje": "",
                   "opciones": {"accion": "rotar", "rutas": [], "destino": docs}})
    intento("recientes_tras_rotar", lambda: sorted((x["nombre"], x["accion"]) for x in almacen.recientes()))
    almacen.vaciar_recientes()
    muchas = [hacer_pdf(f"parte_{i:02d}.pdf") for i in range(15)]
    app.inicio_trabajo = time.time()
    app._terminar({"estado": "ok", "salidas": muchas, "errores": [], "mensaje": "",
                   "opciones": {"accion": "dividir", "ruta": muchas[0], "destino": docs}})
    intento("tras_dividir_en_15_solo_anota_algunas", lambda: len(almacen.recientes()))
    almacen.vaciar_recientes()
    app.inicio_trabajo = time.time()
    app._terminar({"estado": "cancelado", "salidas": salidas, "errores": [], "mensaje": "",
                   "opciones": {"accion": "rotar", "rutas": [], "destino": docs}})
    app.inicio_trabajo = time.time()
    app._terminar({"estado": "error", "salidas": salidas, "errores": [], "mensaje": "fallo",
                   "opciones": {"accion": "rotar", "rutas": [], "destino": docs}})
    intento("cancelado_o_con_error_no_anota", lambda: almacen.recientes() == [])
    app.inicio_trabajo = time.time()
    app._terminar({"estado": "ok", "salidas": [os.path.join(docs, "no_es_pdf.txt")], "errores": [], "mensaje": "",
                   "opciones": {"accion": "herramienta", "herramienta": "markdown", "rutas": [], "destino": docs}})
    intento("un_archivo_que_no_existe_no_se_anota", lambda: almacen.recientes() == [])
    app.inicio_trabajo = time.time()
    app._terminar({"estado": "ok", "salidas": salidas[:1], "errores": [], "mensaje": "",
                   "opciones": {"accion": "herramienta", "herramienta": "censurar", "rutas": [], "destino": docs}})
    intento("censurar_si_aparece_en_recientes", lambda: [(x["nombre"], x["accion"]) for x in almacen.recientes()])


# ------------------------------------------------------------------ copia previa que falla: avisos y política (4.2.1)
if ESCENARIO.startswith("aviso_"):
    MB1 = 1024 * 1024
    al_app = rec.almacen()                      # el mismo almacén que usa la aplicación (los fallos viven en memoria)
    if ESCENARIO == "aviso_trabajo":
        os.makedirs(os.environ["UNIFICADOR_RECUPERACION"], exist_ok=True)
        with open(os.path.join(os.environ["UNIFICADOR_RECUPERACION"], "trabajo"), "wb") as f:
            f.write(b"x")                       # donde iría la carpeta del trabajo sin guardar hay un archivo: no se puede guardar
        pdf = hacer_pdf("editando.pdf")
        for _ in range(3):
            app.guardar_recuperacion(pdf, [EDICION], 0)
        raiz.update()
        res["llamadas"] = [dict(c) for c in llamadas]
        res["fallos"] = [(f["tipo"], f["nombre"], f["veces"]) for f in al_app.fallos()]
    elif ESCENARIO == "aviso_sin_respuesta":
        # la pregunta «¿continuar sin copia?» se queda sin contestar (la persona no está): lo seguro es NO tocar el original
        app.ESPERA_PREGUNTA_COPIA = 0.4
        app.cola = type("ColaQueNadieAtiende", (), {"put": lambda self_, x: None})()
        t0 = time.time()
        res["respuesta"] = app._preguntar_sin_copia("doc.pdf", "motivo de prueba")
        res["espero_segundos"] = round(time.time() - t0, 2)
    elif ESCENARIO == "aviso_muchos":
        # 9 archivos que se guardaron sin copia: los avisos no pueden ocupar la pantalla entera
        for i in range(9):
            ruta = os.path.join(docs, f"muchos_{i}.pdf")
            al_app.registrar_fallo("copia", ruta, "error", f"motivo {i}")
            al_app.resolver_fallo("copia", ruta, "continuo")
        res["cuadro_total"] = len(al_app.fallos())
        llamadas.clear()
        app.avisar_fallos_de_copia()
        raiz.update()
        res["llamadas"] = [dict(c) for c in llamadas]
        res["sin_ver_despues"] = len(al_app.fallos_sin_ver())
        app.cuaderno.select(6)
        raiz.update()
        app.recientes.al_mostrar()
        raiz.update()
        res["banner"] = app.recientes.texto_avisos()
        res["banner_visible"] = bool(app.recientes.marco_avisos.winfo_ismapped())
    elif ESCENARIO in ("aviso_censura_si", "aviso_censura_no"):
        # una salida de «censurar» que ya existía y tiene dos copias anteriores hechas por otras operaciones
        carpeta_salida = os.path.join(docs, "salida")
        os.makedirs(carpeta_salida)
        salida = os.path.join(carpeta_salida, "doc_censurado.pdf")
        for i in range(2):
            d = pymupdf.open()
            d.new_page(width=400, height=300).insert_text((40, 80), f"Cliente: Juan Perez Lopez (version {i})", fontsize=14)
            d.save(salida)
            d.close()
            al_app.guardar_version(salida, "Rotar")
        entrada = hacer_pdf("doc.pdf", "Cliente: Juan Perez Lopez y su telefono")
        app._dialogo_final = lambda *a, **k: llamadas.append({"f": "dialogo_final", "mensaje": ""})
        respuestas = iter([ESCENARIO == "aviso_censura_si", False, True])        # 1.ª: ¿borrar las copias previas?  2.ª y 3.ª: restaurar
        posterior = []

        def responder():
            if ESCENARIO == "aviso_censura_si" and not posterior:
                # mientras el cuadro está abierto otra operación guarda una copia DEL DOCUMENTO YA CENSURADO: esa no se debe borrar
                posterior.append(al_app.guardar_version(salida, "Rotar"))
            return next(respuestas, False)
        RESPUESTAS["askyesno"] = responder
        llamadas.clear()
        app._lanzar({"accion": "herramienta", "herramienta": "censurar", "rutas": [entrada], "terminos": "Perez", "patrones": [],
                     "metadatos": False, "destino": carpeta_salida, "reemplazar": True}, "prueba")
        esperar(lambda: app.hilo_trabajo is None, 60)
        raiz.update()
        res["llamadas"] = [dict(c) for c in llamadas]
        res["copias_tras_el_trabajo"] = [(v.get("anterior_a_censura") is not None) for v in al_app.versiones(salida)]
        res["salida_sin_texto"] = "Perez" not in " ".join(p.get_text() for p in pymupdf.open(salida))
        res["registro_de_censura"] = [(f["tipo"], f["cantidad"], f["accion"]) for f in al_app.fallos() if f["tipo"] == "censura"]
        def rastros():
            """Archivos del programa (configuración, registro técnico, recientes, trabajo sin guardar…) que contienen el
            texto censurado. Se excluyen los documentos del usuario y las copias de seguridad (esas ya se avisan)."""
            hallados = []
            for raiz_, _carpetas, archivos in os.walk(casa):
                if raiz_.startswith(docs) or (os.sep + "versiones") in raiz_:
                    continue
                for a in archivos:
                    try:
                        with open(os.path.join(raiz_, a), "rb") as f:
                            if b"perez" in f.read().lower():
                                hallados.append(os.path.relpath(os.path.join(raiz_, a), casa))
                    except OSError:
                        pass
            return hallados
        res["rastros_fuera_de_las_copias"] = rastros()
        res["auditoria"] = al_app.auditar_contenido(["Perez"])
        R = app.recientes
        intento("versiones_en_pantalla", lambda: (app.cuaderno.select(6), raiz.update(), R.al_mostrar(), raiz.update(),
                                                  [i for i in R.arbol_docs.get_children()
                                                   if R.arbol_docs.item(i, "values")[0].startswith("doc_censurado")],
                                                  )[-1] and (R.arbol_docs.selection_set(
                                                      [i for i in R.arbol_docs.get_children()
                                                       if R.arbol_docs.item(i, "values")[0].startswith("doc_censurado")][0]),
                                                      raiz.update(),
                                                      [R.arbol_versiones.item(i, "values")[1] for i in R.arbol_versiones.get_children()])[-1])
        intento("banner", lambda: R.texto_avisos())
        if ESCENARIO == "aviso_censura_no":
            intento("boton_borrar_previas_activo", lambda: str(R.botones["borrar_previas"].cget("state")))
            llamadas.clear()
            filas = R.arbol_versiones.get_children()
            if filas:
                R.arbol_versiones.selection_set(filas[0])
                raiz.update()
                antes = leer(salida)
                R.restaurar_seleccionada()                       # 2.ª respuesta: no
                raiz.update()
                res["tras_decir_no_a_restaurar"] = leer(salida) == antes
                res["pregunta_de_restaurar"] = [dict(c) for c in llamadas]
                R.restaurar_seleccionada()                       # 3.ª respuesta: sí
                raiz.update()
                res["tras_decir_si_a_restaurar_vuelve_el_texto"] = "Perez" in " ".join(p.get_text() for p in pymupdf.open(salida))
            llamadas.clear()
            R.arbol_docs.selection_set(R.arbol_docs.get_children()[0])
            raiz.update()
    else:
        politica = {"aviso_continuar": "continuar", "aviso_detener": "detener"}.get(ESCENARIO, "preguntar")
        al_app.guardar_ajustes({"si_falla_copia": politica, "max_mb_archivo": 1})
        RESPUESTAS["askyesno"] = ESCENARIO != "aviso_preguntar_no"
        entrada = hacer_pdf("entrada.pdf")
        carpeta_salida = os.path.join(docs, "salida")
        os.makedirs(carpeta_salida)
        destino = os.path.join(carpeta_salida, "entrada_rotado.pdf")
        grande = pymupdf.open()
        grande.new_page(width=200, height=200)
        grande.embfile_add("relleno", os.urandom(2 * MB1))
        grande.save(destino)
        grande.close()
        antes = leer(destino)
        app._dialogo_final = lambda *a, **k: llamadas.append({"f": "dialogo_final", "mensaje": ""})
        opciones = {"accion": "rotar", "rutas": [entrada], "destino": carpeta_salida, "cuales": "todas",
                    "reemplazar": True, "angulo": 90}
        llamadas.clear()
        app._lanzar(opciones, "prueba")
        esperar(lambda: app.hilo_trabajo is None, 60)
        raiz.update()
        res["llamadas"] = [dict(c) for c in llamadas]
        res["salida_cambio"] = leer(destino) != antes
        res["fallos"] = [(f["tipo"], f["nombre"], f["accion"]) for f in al_app.fallos()]
        res["quedan_temporales"] = [n for n in os.listdir(carpeta_salida) if n.endswith(".tmp")]
        intento("banner", lambda: (app.cuaderno.select(6), raiz.update(), app.recientes.al_mostrar(), raiz.update(),
                                   {"visible": bool(app.recientes.marco_avisos.winfo_ismapped()),
                                    "texto": app.recientes.texto_avisos()})[-1])
        if ESCENARIO == "aviso_continuar":
            intento("cerrar_aviso", lambda: (app.recientes.botones["cerrar_avisos"].invoke(), raiz.update(),
                                             {"visible": bool(app.recientes.marco_avisos.winfo_ismapped()),
                                              "fallos": len(al_app.fallos())})[-1])



# ------------------------------------------------------------------ ajustes nuevos de 4.2.1 (límite por documento, qué hacer si falla, paneles, borrar todo)
if ESCENARIO == "ajustes":
    R = app.recientes
    a, b, c, w = res["a"], res["b"], res["c"], res["w"]
    app.cuaderno.select(6)
    raiz.update()
    R.al_mostrar()
    R.alternar_ajustes()
    raiz.update()
    intento("valores_iniciales", lambda: {"mb_archivo": R.var_mb_archivo.get(), "si_falla": R.var_si_falla.get(),
                                          "entrada_visible": bool(R.entrada_mb_archivo.winfo_ismapped()),
                                          "radios_visibles": [bool(r.winfo_ismapped()) for r in R.radios_si_falla.values()]})

    def cambiar_limite(texto):
        R.entrada_mb_archivo.focus_force()
        raiz.update()
        R.var_mb_archivo.set(texto)
        R.entrada_mb_archivo.event_generate("<Return>")
        raiz.update()
        return {"var": R.var_mb_archivo.get(), "guardado": almacen.ajustes()["max_mb_archivo"]}

    intento("limite_a_1", lambda: cambiar_limite("1"))
    grande = os.path.join(docs, "grande_g.pdf")
    with open(grande, "wb") as f:
        f.write(b"%PDF-1.7\n" + b"0" * (2 * 1024 * 1024))
    almacen.anotar_reciente(grande, "Unir")
    R.refrescar()
    raiz.update()
    intento("fila_grande", lambda: [R.arbol_docs.item(i, "values")[0] for i in R.arbol_docs.get_children()
                                    if R.arbol_docs.item(i, "values")[0].startswith("grande_g.pdf")])
    intento("fila_normal", lambda: [R.arbol_docs.item(i, "values")[0] for i in R.arbol_docs.get_children()
                                    if R.arbol_docs.item(i, "values")[0].startswith("solo_reciente_b.pdf")])
    intento("limite_invalido", lambda: cambiar_limite("abc"))
    intento("limite_cero", lambda: cambiar_limite("0"))
    intento("limite_a_400", lambda: cambiar_limite("400"))
    intento("fila_grande_con_400", lambda: [R.arbol_docs.item(i, "values")[0] for i in R.arbol_docs.get_children()
                                            if R.arbol_docs.item(i, "values")[0].startswith("grande_g.pdf")])
    intento("limite_a_1_otra_vez", lambda: cambiar_limite("1"))
    intento("radio_detener", lambda: (R.radios_si_falla["detener"].invoke(), raiz.update(), almacen.ajustes()["si_falla_copia"],
                                      R.var_si_falla.get())[2:])
    intento("radio_preguntar", lambda: (R.radios_si_falla["preguntar"].invoke(), raiz.update(), almacen.ajustes()["si_falla_copia"])[2])
    intento("radio_detener_otra_vez", lambda: (R.radios_si_falla["detener"].invoke(), raiz.update(), almacen.ajustes()["si_falla_copia"])[2])

    def panel(clave):
        marco_p, etiqueta = R.paneles[clave]
        return {"visible": bool(marco_p.winfo_ismapped()), "texto": str(etiqueta.cget("text")), "boton": str(R.botones[clave].cget("text"))}

    intento("paneles_al_inicio", lambda: {k: panel(k)["visible"] for k in ("condiciones", "privacidad")})
    intento("condiciones_abierto", lambda: (R.botones["condiciones"].invoke(), raiz.update(), panel("condiciones"))[2])
    intento("privacidad_abierto", lambda: (R.botones["privacidad"].invoke(), raiz.update(), panel("privacidad"))[2])
    intento("ambos_abiertos", lambda: {k: panel(k)["visible"] for k in ("condiciones", "privacidad")})
    intento("condiciones_cerrado", lambda: (R.botones["condiciones"].invoke(), raiz.update(), panel("condiciones"))[2])
    # al cambiar un ajuste, el panel abierto se actualiza solo
    intento("privacidad_sigue", lambda: panel("privacidad")["visible"])
    intento("condiciones_se_actualiza", lambda: (R.botones["condiciones"].invoke(), raiz.update(), cambiar_limite("7"), panel("condiciones")["texto"])[3])

    # borrar todos los datos: primero que NO, luego que SÍ
    antes = lambda: {"copias": len(almacen.versiones()), "recientes": len(almacen.recientes()), "trabajos": len(almacen.trabajos())}
    intento("antes_de_borrar", antes)
    llamadas.clear()
    RESPUESTAS["askyesno"] = False
    intento("borrar_no", lambda: (R.botones["borrar_todo_datos"].invoke(), raiz.update(), antes())[2])
    intento("pregunta_borrar", lambda: [x["mensaje"] for x in llamadas if x["f"] == "askyesno"])
    RESPUESTAS["askyesno"] = True
    intento("borrar_si", lambda: (R.botones["borrar_todo_datos"].invoke(), raiz.update(), antes())[2])
    intento("ajustes_tras_borrar", lambda: {k: almacen.ajustes()[k] for k in ("max_mb_archivo", "si_falla_copia")})
    intento("documentos_siguen_en_disco", lambda: all(os.path.isfile(x) for x in (a, b, c, w)))
    intento("lista_vacia", lambda: len(R.arbol_docs.get_children()))
    intento("trabajo_banner_oculto", lambda: bool(R.marco_trabajo.winfo_ismapped()))
    intento("carpeta_sin_rutas", lambda: [n for n in os.listdir(almacen.carpeta)])

# ------------------------------------------------------------------ escala de Windows (125 % / 150 %) y ventanas pequeñas (4.2.1)
if ESCENARIO == "escala":
    import tkinter.font as tkf
    from tkinter import ttk
    R = app.recientes
    e = float(os.environ.get("ESCALA", "1"))
    res["escala_detectada"] = app.escala
    res["minsize"] = list(raiz.minsize())
    res["inicial"] = [raiz.winfo_width(), raiz.winfo_height()]
    res["pantalla"] = [raiz.winfo_screenwidth(), raiz.winfo_screenheight()]
    pedida = os.environ.get("GEO", "min")                      # min = lo más pequeño que deja el programa; max = la pantalla entera menos la barra de tareas
    if pedida == "min":
        pedida = "%dx%d" % tuple(raiz.minsize())
    elif pedida == "max":
        pedida = "%dx%d" % (raiz.winfo_screenwidth(), raiz.winfo_screenheight() - 60)
    raiz.geometry(pedida + "+0+0")
    app.cuaderno.select(6)
    raiz.update()
    res["ventana_pedida"] = [int(n) for n in pedida.split("x")]
    res["ventana_real"] = [raiz.winfo_width(), raiz.winfo_height()]
    # el peor caso: aviso de copias + trabajo sin guardar + un documento con copias marcadas + ajustes y paneles abiertos
    a = res["a"]
    rec.almacen().registrar_fallo("copia", a, "grande", "El archivo es demasiado grande (400 MB; el límite es 300 MB).")
    rec.almacen().marcar_anteriores_a_censura(a, "Censurar")
    R.al_mostrar()
    esperar(lambda: R.arbol_docs.winfo_height() > 1, 5)
    for i in R.arbol_docs.get_children():
        if R.arbol_docs.item(i, "values")[0].startswith("informe_a.pdf"):
            R.arbol_docs.selection_set(i)
    raiz.update()
    cuaderno = app.cuaderno

    def pestanas():
        vistas = {}
        for y in range(2, 22, 4):
            for x in range(0, cuaderno.winfo_width(), 2):
                i = cuaderno.tk.call(cuaderno._w, "identify", "tab", x, y)
                if i != "":
                    vistas.setdefault(int(i), [x, x])[1] = x
        return {"indices": sorted(vistas), "borde_derecho": max((v[1] for v in vistas.values()), default=0),
                "ancho_cuaderno": cuaderno.winfo_width(), "nivel": getattr(app, "nivel_pestanas", None),
                "textos": [cuaderno.tab(i, "text") for i in range(cuaderno.index("end"))],
                "disponible": cuaderno.winfo_width() - 2 * app.px(10),
                "anchos": [app._ancho_pestanas(n) for n in range(len(P.NIVELES_PESTANAS))],
                "niveles": [dict(n) for n in P.NIVELES_PESTANAS],
                "relleno_real": [int(x) for x in __import__("re").findall(r"\d+", str(ttk.Style().lookup("TNotebook.Tab", "padding")))],
                "relleno_esperado": [[app.px(n["padx"]), app.px(n["pady"])] for n in P.NIVELES_PESTANAS]}

    def medir_pestana(abiertos):
        raiz.update()
        visor, cuerpo = R.desplazable.lienzo, R.cuerpo
        lineas = {}
        for nombre in ("arbol_docs", "arbol_versiones", "arbol_trabajo"):
            arbol = getattr(R, nombre)
            fuente = tkf.Font(font=ttk.Style().lookup("Treeview", "font"))
            lineas[nombre] = {"rowheight": int(ttk.Style().lookup("Treeview", "rowheight") or 0), "linespace": fuente.metrics("linespace"),
                              "alto": arbol.winfo_height()}
        apretados = []

        def recorrer(wd):
            for h in wd.winfo_children():
                if h.winfo_class() in ("TButton", "TCheckbutton", "TRadiobutton", "TEntry") and h.winfo_ismapped():
                    if h.winfo_width() < h.winfo_reqwidth() - 1:
                        apretados.append(f"{h.winfo_class()}:{h.cget('text') if h.winfo_class() != 'TEntry' else ''}")
                recorrer(h)
        recorrer(cuerpo)
        anchos = []

        def anchos_de(wd, nivel=0):
            for h in wd.winfo_children():
                if h.winfo_reqwidth() >= cuerpo.winfo_reqwidth() * 0.35 and h.winfo_ismapped():
                    texto = str(h.cget("text"))[:30] if "text" in h.keys() else ""
                    anchos.append("  " * nivel + f"{h.winfo_class()} req={h.winfo_reqwidth()} real={h.winfo_width()} {texto}")
                anchos_de(h, nivel + 1)
        anchos_de(cuerpo)
        derecha = visor.winfo_rootx() + visor.winfo_width()
        cortados = []

        def salidos(wd):
            for h in wd.winfo_children():
                if h.winfo_ismapped() and h.winfo_class() in ("TButton", "TCheckbutton", "TRadiobutton", "TEntry", "Treeview",
                                                               "TScrollbar", "TLabel"):
                    if h.winfo_rootx() + h.winfo_width() > derecha + 1:
                        cortados.append(f"{h.winfo_class()}:{str(h.cget('text'))[:25] if 'text' in h.keys() else ''}"
                                        f" +{h.winfo_rootx() + h.winfo_width() - derecha}px")
                salidos(h)
        salidos(cuerpo)
        geometria = {"visor": [visor.winfo_rootx(), visor.winfo_width()], "cuerpo": [cuerpo.winfo_rootx(), cuerpo.winfo_width()],
                     "item": list(visor.coords(R.desplazable._ventana)), "xview": list(visor.xview()),
                     "scrollregion": str(visor.cget("scrollregion")), "marco": [R.marco.winfo_rootx(), R.marco.winfo_width()],
                     "barra": bool(R.desplazable.barra.winfo_ismapped()),
                     "item_width": visor.itemcget(R.desplazable._ventana, "width"), "item_height": visor.itemcget(R.desplazable._ventana, "height"),
                     "cuerpo_h": cuerpo.winfo_height(), "visor_h": visor.winfo_height(), "con_barra": R.desplazable.con_barra,
                     "bbox": list(visor.bbox("all") or []), "reqw": cuerpo.winfo_reqwidth(), "tipo": cuerpo.winfo_class(),
                     "ancho_tras_forzar": (visor.update_idletasks(), raiz.update(), cuerpo.winfo_width())[2]}
        antes = visor.yview()
        visor.yview_moveto(1.0)
        raiz.update()
        abajo = visor.yview()
        ultimo = R.botones["borrar_todo_datos"] if R.botones["borrar_todo_datos"].winfo_ismapped() else R.botones["ajustes"]
        alcanzable = (ultimo.winfo_rooty() + ultimo.winfo_height() <= visor.winfo_rooty() + visor.winfo_height() + 2)
        visor.yview_moveto(0)
        raiz.update()
        return {"ancho_visor": visor.winfo_width(), "alto_visor": visor.winfo_height(), "pedido_ancho": cuerpo.winfo_reqwidth(),
                "pedido_alto": cuerpo.winfo_reqheight(), "barra_visible": bool(R.desplazable.barra.winfo_ismapped()),
                "se_puede_bajar": abajo != antes, "ultimo_boton_alcanzable": alcanzable, "apretados": apretados, "arboles": lineas, "anchos": anchos, "cortados_a_la_derecha": cortados, "geometria": geometria,
                "banner_avisos": bool(R.marco_avisos.winfo_ismapped()), "banner_trabajo": bool(R.marco_trabajo.winfo_ismapped()),
                "abiertos": abiertos}

    if os.environ.get("SONDA"):                                  # SONDA
        exec(open(os.environ["SONDA"], encoding="utf-8").read())
    def encabezado():
        raiz.update()
        derecha = raiz.winfo_rootx() + raiz.winfo_width()
        b = app.btn_programa
        sub = app.lbl_subtitulo
        return {"boton_dentro": b.winfo_rootx() + b.winfo_width() <= derecha + 1, "boton_entero": b.winfo_width() >= b.winfo_reqwidth(),
                "subtitulo_visible": bool(sub.winfo_ismapped()), "subtitulo_entero": sub.winfo_width() >= sub.winfo_reqwidth(),
                "subtitulo": str(sub.cget("text"))}

    intento("pestanas", pestanas)
    intento("encabezado", encabezado)
    intento("cerrado", lambda: medir_pestana(False))
    R.alternar_ajustes()
    raiz.update()
    intento("ajustes_abiertos", lambda: medir_pestana("ajustes"))
    R.botones["condiciones"].invoke()
    R.botones["privacidad"].invoke()
    raiz.update()
    intento("todo_abierto", lambda: medir_pestana("todo"))

# ------------------------------------------------------------------ la ventana más pequeña que permite el programa (minsize 900×600)
if ESCENARIO == "minimo":
    R = app.recientes
    a, w = res["a"], res["w"]
    raiz.geometry("900x600+0+0")
    app.cuaderno.select(6)
    raiz.update()
    R.al_mostrar()
    esperar(lambda: R.arbol_docs.winfo_height() > 1, 5)
    raiz.update()

    def medir():
        raiz.update()
        marco_abajo = R.marco.winfo_rooty() + R.marco.winfo_height()
        marco_der = R.marco.winfo_rootx() + R.marco.winfo_width()
        recortados = []

        def recorrer(wd):
            for h in wd.winfo_children():
                if h.winfo_class() in ("TButton", "Treeview", "TEntry", "TCheckbutton") and h.winfo_ismapped():
                    if h.winfo_rooty() + h.winfo_height() > marco_abajo + 2 or h.winfo_rootx() + h.winfo_width() > marco_der + 2:
                        recortados.append(f"{h.winfo_class()}:{h.cget('text') if h.winfo_class() == 'TButton' else ''}")
                recorrer(h)
        recorrer(R.marco)
        return {"docs_alto": R.arbol_docs.winfo_height(), "versiones_alto": R.arbol_versiones.winfo_height(),
                "banner": bool(R.marco_trabajo.winfo_ismapped()), "recortados": recortados}

    intento("con_banner", medir)
    elegir_fila = [i for i in R.arbol_docs.get_children() if R.arbol_docs.item(i, "values")[0].startswith("informe_a.pdf")]
    if elegir_fila:
        R.arbol_docs.selection_set(elegir_fila[0])
        raiz.update()
    intento("con_banner_y_documento_elegido", medir)
    almacen.quitar_trabajo(w)
    R.refrescar()
    intento("sin_banner", medir)
    intento("ajustes_a_la_vista_por_defecto", lambda: bool(R.marco_ajustes.winfo_ismapped()))
    intento("uso_siempre_visible", lambda: bool(R.etiqueta_uso.winfo_ismapped()))
    intento("alternar_ajustes_1", lambda: R.botones["ajustes"].invoke())
    raiz.update()
    intento("ajustes_tras_abrirlos", lambda: bool(R.marco_ajustes.winfo_ismapped()))
    intento("campos_de_ajustes_visibles", lambda: [bool(h.winfo_ismapped()) for h in (R.entrada_versiones, R.entrada_dias, R.entrada_mb)])
    intento("alternar_ajustes_2", lambda: R.botones["ajustes"].invoke())
    raiz.update()
    intento("ajustes_tras_cerrarlos", lambda: bool(R.marco_ajustes.winfo_ismapped()))

# ------------------------------------------------------------------ cuánto trabajo repite la pestaña al refrescar (4.2.1)
# Con 10.000 documentos (20.000 copias) la pestaña se quedaba congelada 8-23 s: leía TODAS las copias cuatro veces por refresco
# (versiones, uso, lista de documentos) y además armaba el panel de privacidad aunque estuviera cerrado.
if ESCENARIO == "refresco":
    import recuperacion_pdf as _rec
    R = app.recientes
    app.cuaderno.select(6)
    raiz.update()
    R.al_mostrar()
    raiz.update()
    CUENTA = {"versiones_de_todo": 0, "revisar_privacidad": 0, "condiciones": 0, "limpiar": 0}
    _orig = {n: getattr(_rec.Almacen, n) for n in ("versiones", "revisar_privacidad", "condiciones", "limpiar")}

    def _espia(nombre, clave, solo_sin_ruta=False):
        def f(self, *a, **k):
            if not solo_sin_ruta or (not a and not k.get("ruta")):
                CUENTA[clave] += 1
            return _orig[nombre](self, *a, **k)
        return f

    _rec.Almacen.versiones = _espia("versiones", "versiones_de_todo", solo_sin_ruta=True)
    _rec.Almacen.revisar_privacidad = _espia("revisar_privacidad", "revisar_privacidad")
    _rec.Almacen.condiciones = _espia("condiciones", "condiciones")
    _rec.Almacen.limpiar = _espia("limpiar", "limpiar")

    def contar(accion):
        for k in CUENTA:
            CUENTA[k] = 0
        accion()
        raiz.update()
        return dict(CUENTA)

    def paneles_cerrados():
        for clave in ("condiciones", "privacidad"):
            if R.paneles[clave][0].winfo_manager():
                R._alternar_panel(clave)
        raiz.update()

    paneles_cerrados()
    intento("refresco_con_paneles_cerrados", lambda: contar(R.refrescar))
    intento("uso_y_lista_coinciden", lambda: {"uso": R.var_uso.get(), "documentos": len(R.arbol_docs.get_children()),
                                              "copias_reales": len(almacen.versiones()),
                                              "uso_real": __import__("motor_pdf").tamano_legible(almacen.uso_bytes())})
    R._alternar_panel("privacidad")
    raiz.update()
    intento("refresco_con_privacidad_abierta", lambda: contar(R.refrescar))
    intento("texto_de_privacidad_abierta", lambda: R.paneles["privacidad"][1].cget("text"))
    paneles_cerrados()

    def con_ajuste(**k):
        R.var_si_falla.set(k.get("si_falla", R.var_si_falla.get()))
        R.var_versiones.set(str(k.get("max_versiones", R.var_versiones.get())))
        R.var_mb_archivo.set(str(k.get("max_mb_archivo", R.var_mb_archivo.get())))
        R.aplicar_ajustes()

    intento("ajuste_que_no_poda", lambda: contar(lambda: con_ajuste(si_falla="detener", max_mb_archivo=250)))
    intento("ajuste_que_no_poda_guardado", lambda: {k: almacen.ajustes()[k] for k in ("si_falla_copia", "max_mb_archivo")})
    intento("copias_de_a_antes", lambda: len(almacen.versiones(res["a"])))
    intento("ajuste_que_baja_el_limite", lambda: contar(lambda: con_ajuste(max_versiones=1)))
    intento("copias_de_a_despues", lambda: len(almacen.versiones(res["a"])))
    intento("uso_tras_podar", lambda: R.var_uso.get())
    intento("copias_reales_tras_podar", lambda: len(almacen.versiones()))

print("RESULTADO_JSON " + json.dumps(res, ensure_ascii=False, default=str), flush=True)      # flush: con os._exit en Windows lo no vaciado se pierde
try:
    tk.Tk.destroy(raiz)
except Exception:
    pass
os._exit(0)
