"""Comprueba que «Censurar» recuerda el color elegido: arranca con el color guardado en la configuración y, al aplicar, lo guarda."""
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
import plataforma as P                                  # noqa: E402
import unificador_pdf as u                              # noqa: E402

for _n in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askyesnocancel"):
    setattr(messagebox, _n, lambda *a, **k: False)
PDF = sys.argv[1]
guardado_antes = sys.argv[2]
os.makedirs(os.path.dirname(u.ARCHIVO_CONFIG), exist_ok=True)
with open(u.ARCHIVO_CONFIG, "w", encoding="utf-8") as f:
    json.dump({"censura_color": guardado_antes}, f)

res = {}
raiz = tk.Tk()
raiz.withdraw()
P.iniciar_fuentes(raiz)
app = u.Aplicacion(raiz, None)
raiz.deiconify()
t = time.time()
while time.time() - t < 1.5:
    raiz.update()
    time.sleep(0.05)
app._vista_previa_herramienta = lambda opciones, continuar, traductor=None: None
app.herr_rutas = [PDF]
app.var_herr.set("censurar")
app._herr_cambio()
raiz.update()
res["color_al_abrir"] = app.var_censura_color.get()
app.txt_censura.insert("1.0", "Perez")
app.var_censura_color.set("Rojo")
app.iniciar_herramienta()
res["color_guardado_en_la_configuracion"] = app.cfg.get("censura_color")
print("RESULTADO_JSON " + json.dumps(res, ensure_ascii=False))
raiz.destroy()
