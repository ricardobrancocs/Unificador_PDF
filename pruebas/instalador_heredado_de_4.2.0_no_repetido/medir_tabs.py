import os, sys, tempfile
sys.path.insert(0, "/home/claude/UnificadorPDF_4")
casa = tempfile.mkdtemp()
os.environ.update(HOME=casa, XDG_CONFIG_HOME=casa + "/c", XDG_DATA_HOME=casa + "/d", UNIFICADOR_RECUPERACION=casa + "/almacen")
import tkinter as tk, tkinter.font as tkf
from tkinter import messagebox
for n in ("showinfo", "showwarning", "showerror", "askyesno", "askyesnocancel"):
    setattr(messagebox, n, lambda *a, **k: None)
import plataforma as P, unificador_pdf as u
raiz = tk.Tk(); raiz.withdraw(); P.iniciar_fuentes(raiz)
app = u.Aplicacion(raiz, None); raiz.deiconify(); raiz.geometry(sys.argv[1] + "+0+0"); raiz.update()
cu = app.cuaderno
st = u.ttk.Style()
fuente = tkf.Font(font=st.lookup("TNotebook.Tab", "font"))
pad = st.lookup("TNotebook.Tab", "padding")
tot = 0
for i in range(cu.index("end")):
    t = cu.tab(i, "text"); w = fuente.measure(t); bb = cu.bbox(i)
    print(repr(t), "texto", w, "ancho real", bb[2]); tot += w
print("fuente", fuente.actual(), "padding", pad, "suma texto", tot, "ancho del cuaderno", cu.winfo_width(), "suma anchos reales", sum(cu.bbox(i)[2] for i in range(cu.index('end'))))
raiz.destroy()
