"""Capturas de «7 · Recientes» (4.2.1) en Linux (Xvfb) con la escala de Windows simulada (tk scaling). Uso: capturar_escala.py ANCHOxALTO ESCALA CARPETA"""
import os, sys, tempfile, time, subprocess, json
sys.path.insert(0, "/home/claude/UnificadorPDF_4")
casa = tempfile.mkdtemp()
os.environ.update(HOME=casa, XDG_CONFIG_HOME=casa + "/c", XDG_DATA_HOME=casa + "/d", UNIFICADOR_RECUPERACION=casa + "/almacen")
import tkinter as tk
from tkinter import messagebox
for n in ("showinfo", "showwarning", "showerror", "askyesno", "askyesnocancel"):
    setattr(messagebox, n, lambda *a, **k: None if n == "askyesnocancel" else False)
import plataforma as P, unificador_pdf as u, pymupdf
geo, escala, sal = sys.argv[1], float(sys.argv[2]), sys.argv[3]
os.makedirs(sal, exist_ok=True)
docs = casa + "/Documentos"; os.makedirs(docs)
def hacer(nombre, texto, paginas=1):
    r = os.path.join(docs, nombre); d = pymupdf.open()
    for i in range(paginas):
        p = d.new_page(width=400, height=300); p.insert_text((40, 80), f"{texto} {i + 1}", fontsize=14)
    d.save(r); d.close(); return r
raiz = tk.Tk(); raiz.withdraw()
raiz.tk.call("tk", "scaling", escala * 96 / 72)
if os.environ.get("PANTALLA"):
    _pw, _ph = (int(n) for n in os.environ["PANTALLA"].split("x"))
    tk.Misc.winfo_screenwidth = lambda self: _pw
    tk.Misc.winfo_screenheight = lambda self: _ph
P.iniciar_fuentes(raiz)
app = u.Aplicacion(raiz, None); raiz.deiconify()
if geo == "min":
    geo = "%dx%d" % tuple(raiz.minsize())
raiz.geometry(geo + "+0+0")
def espera(s=1.0):
    t = time.time()
    while time.time() - t < s: raiz.update(); time.sleep(0.05)
espera(2.0)
al = app.almacen()
contrato = hacer("contrato_cliente.pdf", "Contrato v1", 2)
informe = hacer("informe_mensual.pdf", "Informe", 3)
al.anotar_reciente(informe, "Unir"); al.anotar_reciente(contrato, "Editar")
al.guardar_version(contrato, "Editar")
d = pymupdf.open(contrato); d[0].insert_text((40, 140), "cambio 2", fontsize=12); d.saveIncr(); d.close()
al.guardar_version(contrato, "Unir")
EDIC = {"tipo": "texto", "pagina": 0, "rect": [40, 120, 300, 150], "texto": "recuperame", "color": [0, 0, 0], "tamano": 14.0, "fuente": "helv", "negrita": False}
al.guardar_trabajo(hacer("propuesta_sin_guardar.pdf", "Propuesta"), [EDIC], 0)
al.registrar_fallo("copia", informe, "grande", "El archivo es demasiado grande (400 MB; el límite es 300 MB).")
app.cuaderno.select(6); raiz.update(); app.recientes.al_mostrar(); espera(1.0)
R = app.recientes
for iid in R.arbol_docs.get_children():
    if "contrato" in R.arbol_docs.item(iid, "values")[0]:
        R.arbol_docs.selection_set(iid); break
espera(0.8)
def foto(nombre):
    subprocess.run(["import", "-window", hex(raiz.winfo_id()), f"{sal}/{nombre}.png"], check=True)
base = f"{geo}_{int(escala * 100)}"
foto(f"{base}_1_cerrado")
R.alternar_ajustes(); R._alternar_panel("condiciones"); R._alternar_panel("privacidad"); espera(0.8)
foto(f"{base}_2_ajustes_arriba")
R.desplazable.lienzo.yview_moveto(1.0); espera(0.5)
foto(f"{base}_3_ajustes_abajo")
print(json.dumps({"geo": geo, "escala": escala, "nivel_pestanas": app.nivel_pestanas, "barra": R.desplazable.con_barra,
                  "textos": [app.cuaderno.tab(i, "text") for i in range(7)]}, ensure_ascii=False))
raiz.destroy()
