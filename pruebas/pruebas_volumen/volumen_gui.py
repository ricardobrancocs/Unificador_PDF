"""La pestaña «7 · Recientes» con la aplicación REAL y la carpeta de recuperación llena (4.2.1): N documentos con 2 copias cada uno,
la lista de recientes al tope (1000), trabajo sin guardar de N/10 documentos y avisos de la sesión.

Mide cuánto tarda en actualizarse la pestaña (lo que ve la persona al abrirla, al elegir un documento y al cambiar un ajuste),
cuántas filas muestra y cuánta memoria usa. Necesita pantalla (DISPLAY; en Linux, Xvfb).

Uso:  python volumen_gui.py N [--salida resultados.json]
"""
import argparse
import os
import shutil
import sys
import time
import tracemalloc

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _comun as C  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("n", type=int)
ap.add_argument("--salida")
ap.add_argument("--dir", help="carpeta reutilizable: si ya tiene la carpeta de recuperación poblada, no se vuelve a poblar (ni se borra al final)")
ap.add_argument("--perfil", action="store_true", help="muestra dónde se va el tiempo de refrescar() (cProfile)")
args = ap.parse_args()
N = args.n
raiz = args.dir or C.carpeta_temporal(f"gui{N}_")
os.makedirs(raiz, exist_ok=True)
POBLADA = os.path.exists(os.path.join(raiz, "poblada.ok"))
casa = os.path.join(raiz, "casa")
os.makedirs(casa, exist_ok=True)
os.environ.update(HOME=casa, XDG_CONFIG_HOME=casa + "/c", XDG_DATA_HOME=casa + "/d", APPDATA=casa + "/c", LOCALAPPDATA=casa + "/d",
                  UNIFICADOR_RECUPERACION=os.path.join(raiz, "almacen"))
import tkinter as tk  # noqa: E402
from tkinter import messagebox  # noqa: E402

for _n in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askyesnocancel"):
    setattr(messagebox, _n, lambda *a, **k: None)
import plataforma as P  # noqa: E402
import recuperacion_pdf as rec  # noqa: E402

cron = C.Cronometro()
res = {"n": N, "entorno": C.entorno(), "tiempos_s": cron.t, "comprobaciones": {}}
ok = res["comprobaciones"]
al = rec.almacen()
al.guardar_ajustes({"max_recientes": 1000, "max_versiones": 5})
plantilla = C.pdf_plantilla()
docs = os.path.join(raiz, "docs")
os.makedirs(docs, exist_ok=True)
rutas = [os.path.join(docs, f"doc_{i:05d}.pdf") for i in range(N)]
EDIC = [{"tipo": "texto", "pagina": 0, "rect": [10, 10, 100, 30], "texto": "x", "color": [0, 0, 0], "tamano": 12.0, "fuente": "helv", "negrita": False}]
if not POBLADA:
    with cron.medir("poblar_carpeta_de_recuperacion"):
        for i, r in enumerate(rutas):
            C.escribir(r, C.contenido(plantilla, i, 0))
            al.guardar_version(r, "Rotar")
            C.escribir(r, C.contenido(plantilla, i, 1))
            al.guardar_version(r, "Unir")
            C.escribir(r, C.contenido(plantilla, i, 2))
        for r in rutas[-1000:]:
            al.anotar_reciente(r, "Unir")
        for r in rutas[: max(1, N // 10)]:
            al.guardar_trabajo(r, EDIC, 0)
            open(os.path.join(raiz, 'poblada.ok'), 'w').write('ok')
for r in rutas[:30]:                      # los avisos de la sesión viven en memoria: se registran en cada ejecución
    al.registrar_fallo("copia", r, "grande", "El archivo es demasiado grande (400 MB; el límite es 300 MB).")
res["copias"] = len(al.versiones())

tracemalloc.start()
raiz_tk = tk.Tk()
raiz_tk.withdraw()
P.iniciar_fuentes(raiz_tk)
import unificador_pdf as u  # noqa: E402

app = u.Aplicacion(raiz_tk, None)
raiz_tk.deiconify()
raiz_tk.geometry("1280x900+0+0")


def espera(s):
    t = time.time()
    while time.time() - t < s:
        raiz_tk.update()
        time.sleep(0.02)


espera(1.5)
R = app.recientes
app.cuaderno.select(6)
with cron.medir("abrir_la_pestana_armar_la_lista"):
    R.al_mostrar()
with cron.medir("abrir_la_pestana_dibujar"):
    raiz_tk.update()
if args.perfil:
    import cProfile
    import pstats
    pr = cProfile.Profile()
    pr.enable()
    R.refrescar()
    pr.disable()
    pstats.Stats(pr).sort_stats("cumulative").print_stats(22)
else:
    with cron.medir("refrescar_armar_la_lista"):
        R.refrescar()
with cron.medir("refrescar_dibujar"):
    raiz_tk.update()
filas = len(R.arbol_docs.get_children())
res["filas_en_la_lista_de_documentos"] = filas
ok["la_lista_muestra_algo_acotado"] = 0 < filas <= max(1000, N) + 50
fila = R.arbol_docs.get_children()[0]
with cron.medir("elegir_un_documento"):
    R.arbol_docs.selection_set(fila)
    raiz_tk.update()
ok["al_elegir_se_ven_sus_versiones"] = len(R.arbol_versiones.get_children()) == 2
with cron.medir("cambiar_un_ajuste_y_refrescar"):
    R.var_mb_archivo.set("250")
    R.aplicar_ajustes()
    raiz_tk.update()
with cron.medir("abrir_condiciones_y_privacidad"):
    R.alternar_ajustes()
    R._alternar_panel("condiciones")
    R._alternar_panel("privacidad")
    raiz_tk.update()
ok["los_avisos_de_la_sesion_se_ven"] = bool(R.marco_avisos.winfo_ismapped())
ok["el_trabajo_sin_guardar_se_ve"] = bool(R.marco_trabajo.winfo_ismapped()) and len(R.arbol_trabajo.get_children()) == max(1, N // 10)
res["memoria"] = {"python_pico_mb": round(tracemalloc.get_traced_memory()[1] / C.MB, 1), "rss_max_mb": C.maxrss_mb()}
res["todo_ok"] = all(ok.values())
if args.salida:
    C.guardar_json(args.salida, res)
print(f"== pestana Recientes con {N} documentos ({res['copias']} copias) · {res['entorno']['etiqueta']}")
for k, v in cron.t.items():
    print(f"  {k:<40} {v}")
print(f"  filas en la lista de documentos: {filas}; memoria {res['memoria']}")
fallas = [k for k, v in ok.items() if not v]
print("  comprobaciones:", "TODAS OK" if not fallas else f"FALLAN {fallas}")
try:
    tk.Tk.destroy(raiz_tk)
except Exception:
    pass
if not args.dir:
    shutil.rmtree(raiz, ignore_errors=True)
os._exit(0 if res["todo_ok"] else 1)
