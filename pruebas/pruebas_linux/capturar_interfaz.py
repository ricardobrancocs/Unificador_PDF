"""
Arranca la aplicación REAL (bajo un servidor gráfico virtual en Linux), recorre todas las pestañas, guarda una captura de
cada una y avisa de los textos que quedarían CORTADOS (un widget con menos espacio del que necesita).

    DISPLAY=:77 python capturar_interfaz.py --salida capturas [--fuentes "DejaVu Sans,DejaVu Sans Mono"]

--fuentes limita las familias disponibles para simular el peor caso (p. ej. un sistema que solo trae DejaVu).
Devuelve 0 si no hay textos cortados, 1 si los hay.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
sys.path.insert(0, CODIGO)

import tkinter as tk                                   # noqa: E402

CON_TEXTO = {"Label", "Button", "Checkbutton", "Radiobutton", "Menubutton",
             "TLabel", "TButton", "TCheckbutton", "TRadiobutton", "TMenubutton"}


def recorrer(w):
    for h in w.winfo_children():
        yield h
        yield from recorrer(h)


def cortados(raiz):
    malos = []
    for w in recorrer(raiz):
        try:
            if w.winfo_class() not in CON_TEXTO or not w.winfo_ismapped():
                continue
            ancho, alto, pide_a, pide_h = w.winfo_width(), w.winfo_height(), w.winfo_reqwidth(), w.winfo_reqheight()
            if ancho + 1 < pide_a or alto + 1 < pide_h:
                try:
                    texto = str(w.cget("text"))
                except tk.TclError:
                    texto = ""
                malos.append({"clase": w.winfo_class(), "texto": texto[:60], "tiene": [ancho, alto], "necesita": [pide_a, pide_h]})
        except tk.TclError:
            pass
    return malos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--salida", required=True)
    ap.add_argument("--fuentes", default="", help="familias disponibles separadas por coma (simula un sistema pobre)")
    ap.add_argument("--sin-capturas", action="store_true", help="solo detectar textos cortados (no hace falta ImageMagick)")
    ap.add_argument("--dnd", action="store_true", help="activa arrastrar y soltar (tkinterdnd2) como el programa real")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    casa = tempfile.mkdtemp(prefix="gui_casa_")
    os.environ.update(HOME=casa, XDG_CONFIG_HOME=os.path.join(casa, "c"), XDG_DATA_HOME=os.path.join(casa, "d"))

    import plataforma as P
    import unificador_pdf as u
    raiz = tk.Tk()
    raiz.withdraw()
    P.iniciar_fuentes(raiz)
    if a.fuentes:
        P._estado_fuentes["disponibles"] = {f.strip() for f in a.fuentes.split(",")}
    dnd = None
    if a.dnd:
        from tkinterdnd2 import DND_FILES, TkinterDnD
        TkinterDnD._require(raiz)
        dnd = DND_FILES
    app = u.Aplicacion(raiz, dnd)
    raiz.deiconify()
    informe = {"fuente_ui": P.fuente("Segoe UI", 10), "fuente_negrita": P.fuente("Segoe UI Semibold", 10),
               "fuente_mono": P.fuente("Consolas", 9), "pestanas": []}
    for i, pest in enumerate(app.cuaderno.tabs()):
        app.cuaderno.select(i)
        for _ in range(6):
            raiz.update()
            time.sleep(0.08)
        titulo = app.cuaderno.tab(pest, "text").strip()
        archivo = os.path.join(a.salida, f"pestana_{i + 1}.png")
        if not a.sin_capturas:
            subprocess.run(["import", "-window", hex(raiz.winfo_id()), archivo], check=True, timeout=60)
        informe["pestanas"].append({"titulo": titulo, "captura": archivo, "cortados": cortados(raiz)})
    with open(os.path.join(a.salida, "informe.json"), "w", encoding="utf-8") as f:
        json.dump(informe, f, ensure_ascii=False, indent=1)
    total = sum(len(p["cortados"]) for p in informe["pestanas"])
    print(json.dumps({k: informe[k] for k in ("fuente_ui", "fuente_negrita", "fuente_mono")}, ensure_ascii=False))
    for p in informe["pestanas"]:
        print(f"  {p['titulo']:<28} cortados: {len(p['cortados'])}")
        for c in p["cortados"]:
            print("      ", c)
    print("TOTAL cortados:", total)
    raiz.destroy()
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
