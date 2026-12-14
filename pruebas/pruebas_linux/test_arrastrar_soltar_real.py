"""
Arrastrar y soltar ARCHIVOS de verdad, entre dos ventanas, en X11 (Xvfb): un ratón sintético (xdotool, extensión XTEST) agarra
una ventana «origen» y la suelta sobre una ventana «destino»; el destino recibe la lista de rutas por XDND (tkdnd) y se
interpreta igual que lo hace el programa (tk.splitlist(evento.data)).

El origen imita a un gestor de archivos: envía «text/uri-list» con los nombres codificados (%20, %25, %23, UTF-8) como
exige el formato (RFC 2483). Ojo: el lado EMISOR de tkdnd NO codifica (pone «file://» + la ruta cruda) y el receptor
parte por espacios, así que un origen sin codificar rompe los nombres con espacios; un gestor real sí los codifica.

Qué demuestra: que tkdnd carga con el Tk en uso, que no aborta y que lo recibido son las rutas, incluidas las que tienen
espacios, tildes, % y #. Qué NO demuestra: soltar desde Nautilus/Dolphin/Thunar ni en Wayland puro (otro cliente de origen).

Python que se prueba: el que ejecuta la prueba, o el indicado en UNIFICADOR_PYTHON (p. ej. el del paquete instalado).
Se omite si no hay pantalla X o falta xdotool.
"""
import json
import os
import shutil
from urllib.parse import quote
import subprocess
import sys
import tempfile
import time
import unittest

PANTALLA = os.environ.get("DISPLAY", "")
PYTHON = os.environ.get("UNIFICADOR_PYTHON") or sys.executable

HIJO = r'''
import json, sys, tkinter as tk
from tkinterdnd2 import DND_FILES, TkinterDnD
salida, listo, rutas = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
raiz = tk.Tk(); TkinterDnD._require(raiz)
raiz.title("ORIGEN"); raiz.geometry("300x200+0+0")
o = tk.Label(raiz, text="ORIGEN", bg="#cfe", width=40, height=12); o.pack(fill="both", expand=True)
o.drag_source_register(1, DND_FILES)
o.dnd_bind("<<DragInitCmd>>", lambda e: (("copy",), (DND_FILES,), tuple(rutas)))
dest = tk.Toplevel(raiz); dest.title("DESTINO"); dest.geometry("300x200+400+0")
d = tk.Label(dest, text="DESTINO", bg="#fec", width=40, height=12); d.pack(fill="both", expand=True)
d.drop_target_register(DND_FILES)
def soltado(e):
    with open(salida, "w", encoding="utf-8") as f:
        json.dump(list(raiz.tk.splitlist(e.data)), f)
    raiz.after(300, raiz.destroy)
    return e.action
d.dnd_bind("<<Drop>>", soltado)
raiz.update(); dest.update()
open(listo, "w").write("ok")
raiz.after(25000, raiz.destroy)
raiz.mainloop()
'''


def _hay_pantalla():
    return bool(PANTALLA) and shutil.which("xdotool") and subprocess.run(
        ["xdotool", "getdisplaygeometry"], capture_output=True, env=dict(os.environ, DISPLAY=PANTALLA)).returncode == 0


@unittest.skipUnless(_hay_pantalla(), "hace falta una pantalla X (DISPLAY) y xdotool")
class ArrastrarYSoltarArchivos(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="dnd_")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def xdo(self, *args):
        subprocess.run(["xdotool", *args], check=True, env=dict(os.environ, DISPLAY=PANTALLA), timeout=20)

    def soltar(self, rutas):
        salida, listo = os.path.join(self.dir, "recibido.json"), os.path.join(self.dir, "listo")
        proc = subprocess.Popen([PYTHON, "-I", "-c", HIJO, salida, listo, json.dumps(rutas)],
                                env=dict(os.environ, DISPLAY=PANTALLA), stderr=subprocess.PIPE, text=True)
        def cerrar():                                      # no dejar el proceso vivo ni el pipe de errores abierto
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            proc.stderr.close()
        self.addCleanup(cerrar)
        limite = time.time() + 20
        while not os.path.exists(listo) and proc.poll() is None and time.time() < limite:
            time.sleep(0.2)
        self.assertTrue(os.path.exists(listo), f"las ventanas no se abrieron: {proc.stderr.read() if proc.poll() is not None else ''}")
        time.sleep(0.5)
        # agarrar el centro del origen (150,100) y llevarlo, a pasos, al centro del destino (550,100)
        self.xdo("mousemove", "150", "100")
        time.sleep(0.2)
        self.xdo("mousedown", "1")
        for x in range(160, 560, 40):
            self.xdo("mousemove", str(x), "100")
            time.sleep(0.12)
        time.sleep(0.4)
        self.xdo("mouseup", "1")
        limite = time.time() + 12
        while not os.path.exists(salida) and proc.poll() is None and time.time() < limite:
            time.sleep(0.2)
        proc.wait(timeout=15) if proc.poll() is None else None
        self.assertEqual(proc.returncode, 0, f"el proceso terminó mal: {proc.stderr.read()}")
        self.assertTrue(os.path.exists(salida), "el destino no recibió nada")
        with open(salida, encoding="utf-8") as f:
            return json.load(f)

    def test_se_reciben_las_rutas_soltadas(self):
        rutas = [os.path.join(self.dir, n) for n in
                 ("simple.pdf", "con espacios y ñandú.pdf", "100% real #1 (copia).pdf")]
        uris = ["file://" + quote(r) for r in rutas]          # lo que envía un gestor de archivos real
        self.assertEqual(self.soltar(uris), rutas)


if __name__ == "__main__":
    unittest.main()
