import os, shutil, subprocess, tempfile, glob, sys
SRC = "/home/claude/UnificadorPDF_4"
MUT = {
 # (archivo, patrón, reemplazo)
 "restaurar sin guardia del editor": ("pestana_recientes.py", "if abierto and _clave(abierto) == _clave(v[\"ruta\"]):", "if False:"),
 "restaurar sin confirmar": ("pestana_recientes.py", "if not self.app.confirmar(f\"Vas a devolver", "if False and not self.app.confirmar(f\"Vas a devolver"),
 "recuperar sin las ediciones": ("pestana_recientes.py", "self.app.abrir_en_editor(t[\"ruta\"], t[\"ediciones\"], t[\"pagina\"])", "self.app.abrir_en_editor(t[\"ruta\"])"),
 "docs solo-copias ignorados": ("pestana_recientes.py", "            if d is None:\n                ruta = v[\"ruta\"]", "            if d is None:\n                continue\n                ruta = v[\"ruta\"]"),
 "descartar sin confirmar": ("pestana_recientes.py", "if self.app.confirmar(f\"¿Descartar los cambios", "if True or self.app.confirmar(f\"¿Descartar los cambios"),
 "vaciar sin confirmar": ("pestana_recientes.py", "if self.app.confirmar(\"¿Vaciar la lista de documentos recientes?", "if True or self.app.confirmar(\"¿Vaciar la lista de documentos recientes?"),
 "borrar todo sin confirmar": ("pestana_recientes.py", "if not self.app.confirmar(f\"¿Borrar TODAS", "if False and not self.app.confirmar(f\"¿Borrar TODAS"),
 "ajustes no vuelven al valor": ("pestana_recientes.py", "        self.var_dias.set(str(nuevos[\"dias\"]))\n        self.var_mb", "        self.var_mb"),
 "ajustes sin limpiar": ("pestana_recientes.py", "            al.limpiar()                       # si bajó", "            pass                       # si bajó"),
 "botones de version siempre activos": ("pestana_recientes.py", "            poner(clave, hay_version)", "            poner(clave, True)"),
 "copia en otro sitio pisa sin preguntar a nadie (sobrescribir=False)": ("pestana_recientes.py", "copiar_version_a(v[\"id\"], destino, sobrescribir=True)", "copiar_version_a(v[\"id\"], destino)"),
 "banner siempre oculto": ("pestana_recientes.py", "            self.marco_trabajo.grid()\n", "            self.marco_trabajo.grid_remove()\n"),
 "cancelar descarta": ("unificador_pdf.py", "        elif r is False:\n            al.quitar_trabajo(t[\"ruta\"])", "        else:\n            al.quitar_trabajo(t[\"ruta\"])"),
 "no descarta con No": ("unificador_pdf.py", "        elif r is False:\n            al.quitar_trabajo(t[\"ruta\"])", "        elif r is False:\n            pass"),
 "muchas salidas sin tope": ("unificador_pdf.py", "if os.path.isfile(r)][:10]", "if os.path.isfile(r)]"),
 "terminar no anota": ("unificador_pdf.py", "        self._anotar_recientes(salidas, opciones)\n", ""),
 "no limpia pdf inexistente": ("unificador_pdf.py", "                    al.quitar_trabajo(t[\"ruta\"])                          # sin el PDF", "                    pass                          # sin el PDF"),
 "sin importar el archivo viejo": ("unificador_pdf.py", "            al.importar_recuperacion_antigua(ARCHIVO_RECUPERACION)", "            pass"),
 "al cambiar de documento no limpia el anterior": ("editor_pdf.py", "            self.app.guardar_recuperacion(self.ruta, None)\n        self.ruta, self.tamanos, self.pagina = ruta, tamanos, 0", "            pass\n        self.ruta, self.tamanos, self.pagina = ruta, tamanos, 0"),
 "cambiar de documento limpia tambien el mismo": ("editor_pdf.py", "and os.path.normcase(self.ruta) != os.path.normcase(ruta):\n            # se aceptó", "and True:\n            # se aceptó"),
 "salir borra lo pendiente": ("unificador_pdf.py", "        guardar_config(self.cfg)\n        self.raiz.destroy()\n\n\ndef main():", "        if self.editor.modificado and self.editor.ruta:\n            self.guardar_recuperacion(self.editor.ruta, None)\n        guardar_config(self.cfg)\n        self.raiz.destroy()\n\n\ndef main():"),
 "editor cerrar no limpia": ("editor_pdf.py", "        self.app.guardar_recuperacion(self.ruta, None)          # cerrar el documento", "        pass          # cerrar el documento"),
 "editor guardado no limpia": ("editor_pdf.py", "        self.app.guardar_recuperacion(self.ruta, None)          # los cambios ya", "        pass          # los cambios ya"),
 "editor no anota reciente": ("editor_pdf.py", "        self.app.anotar_reciente(ruta, \"Editar\")", "        pass"),
 "no avisa del pdf cambiado": ("unificador_pdf.py", "        if t[\"cambio_el_pdf\"]:\n            texto +=", "        if False:\n            texto +="),
 "no dice que hay mas": ("unificador_pdf.py", "        if len(pendientes) > 1:", "        if False:"),
 "ajustes desplegados al empezar": ("pestana_recientes.py", "        self.marco_ajustes.grid_remove()\n        ttk.Checkbutton(self.marco_ajustes, text=\"Guardar una copia", "        ttk.Checkbutton(self.marco_ajustes, text=\"Guardar una copia"),
 "boton de ajustes no despliega": ("pestana_recientes.py", "        else:\n            self.marco_ajustes.grid()\n            self.botones[\"ajustes\"].configure(text=\"⚙  Ajustes  ▾\")", "        else:\n            pass"),
 "aviso de trabajo con lista alta": ("pestana_recientes.py", "(\"cuando\", \"Cuándo\", 130, False)], 2)", "(\"cuando\", \"Cuándo\", 130, False)], 8)"),
 "boton con texto largo": ("pestana_recientes.py", "\"Guardar copia…\", self.guardar_copia_de_seleccionada", "\"Guardar una copia de esta versión en otro sitio…\", self.guardar_copia_de_seleccionada"),
 "pestana sin accion principal": ("unificador_pdf.py", "        elif actual == 6 and self.recientes is not None:\n            self.recientes.abrir_seleccionado()\n", ""),
}
sel = sys.argv[1:] 
vivos = []
for nombre, (arch, a, b) in MUT.items():
    if sel and not any(x in nombre for x in sel): continue
    orig = open(f"{SRC}/{arch}", encoding="utf-8").read()
    if orig.count(a) != 1:
        print(f"?? {nombre}: patron {orig.count(a)} veces"); continue
    d = tempfile.mkdtemp(prefix="mutu_")
    for f in glob.glob(f"{SRC}/*.py") + [f"{SRC}/icono.png", f"{SRC}/icono.ico"]:
        if os.path.exists(f): shutil.copy(f, d)
    open(f"{d}/{arch}", "w", encoding="utf-8").write(orig.replace(a, b))
    env = dict(os.environ, UNIFICADOR_CODIGO=d, HOME=tempfile.mkdtemp(), DISPLAY=":77")
    r = subprocess.run(["/tmp/v128/bin/python", "-W", "error", "-m", "unittest", "discover", "-s", f"{SRC}/pruebas_recuperacion", "-p", "test_recientes_gui.py"],
                       capture_output=True, text=True, env=env, cwd=d, timeout=600)
    cola = (r.stderr.strip().splitlines() or [""])[-1]
    print(("MATADO " if r.returncode else "VIVO   ") + nombre + "  -> " + cola, flush=True)
    if not r.returncode: vivos.append(nombre)
    shutil.rmtree(d, True)
print("vivos:", vivos)
