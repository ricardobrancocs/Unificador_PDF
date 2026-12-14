import os, shutil, subprocess, sys, tempfile
SRC = "/home/claude/UnificadorPDF_4"
orig = open(f"{SRC}/recuperacion_pdf.py", encoding="utf-8").read()
MUT = {
 "sin dedupe 'igual'": ('if anteriores and anteriores[0]["sha256"] == sha:', 'if False:'),
 "sin limite de edad": ('m["fecha"] < limite_edad or n >= ajustes["max_versiones"]', 'n >= ajustes["max_versiones"]'),
 "max_versiones +1": ('n >= ajustes["max_versiones"])', 'n > ajustes["max_versiones"])'),
 "presupuesto ignora protegida": ('                    if m["id"] == protegida:\n                        continue\n                    a_borrar.add', '                    a_borrar.add'),
 "orden presupuesto (mas nuevas primero)": ('for m in reversed(restantes):', 'for m in restantes:'),
 "restaurar sin respaldo del actual": ('if os.path.isfile(destino):\n            fecha', 'if False:\n            fecha'),
 "verificar sin huella": ('if _huella(meta_ruta) != meta["sha256"]:', 'if False:'),
 "copiar atomico sin comprobar huella": ('if sha != huella_esperada:', 'if False:'),
 "recientes sin dedupe": ('if _clave(d["ruta"]) != clave]\n                lista.insert', 'if True]\n                lista.insert'),
 "recientes sin tope": ('lista[:ajustes["max_recientes"]])', 'lista)'),
 "recordar ignorado": ('if not ajustes["recordar"] or not _es_ruta_absoluta(ruta):', 'if not _es_ruta_absoluta(ruta):'),
 "copias ignorado": ('if not ignorar_apagado and not ajustes["copias"]:', 'if False:'),
 "sin limite de archivo grande": ('if tam > limite:', 'if False:'),
 "id sin validar": ('if not isinstance(id_, str) or not _ID_VALIDO.match(id_) or id_.startswith(".."):', 'if not isinstance(id_, str):'),
 "no pisar: sobrescribir ignorado": ('if os.path.exists(destino) and not sobrescribir:', 'if False:'),
 "trabajo sin quitar al vaciar": ('        if not ediciones:\n            self.quitar_trabajo(ruta)\n            return True', '        if not ediciones:\n            return True'),
 "cambio_el_pdf siempre False": ('cambio = st.st_size != d.get("tam") or st.st_mtime_ns != d.get("mtime_ns")', 'cambio = False'),
 "restos .tmp siempre": ('if os.path.getmtime(ruta) < limite:', 'if True:'),
 "restos .tmp nunca": ('if os.path.getmtime(ruta) < limite:', 'if False:'),
 "poda tras restaurar antes de copiar": ('        self._copiar_atomico(copia, destino, meta["sha256"])\n        self.limpiar(protegida=conservada)', '        self.limpiar(protegida=conservada)\n        self._copiar_atomico(copia, destino, meta["sha256"])'),
 "poda global siempre (lento)": ('if (self._uso_estimado is None or', 'if (True or self._uso_estimado is None or'),
 "ajustes absurdos sin corregir": ('return max(minimo, min(maximo, valor))', 'return valor'),
 "bool aceptado como entero": ('if isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor != valor:', 'if not isinstance(valor, (int, float)):'),
 "importar sin borrar viejo": ('        _quitar_si_existe(archivo_json)                  # se importó', '        pass                  # se importó'),
 "forzar ignorado": ('if codigo in ("grande", "error") and not forzar:', 'if codigo in ("grande", "error"):'),
}
vivos = []
for nombre, (a, b) in MUT.items():
    if orig.count(a) != 1:
        print(f"?? {nombre}: patron aparece {orig.count(a)} veces"); continue
    d = tempfile.mkdtemp(prefix="mut_")
    shutil.copy(f"{SRC}/plataforma.py", d)
    open(f"{d}/recuperacion_pdf.py", "w", encoding="utf-8").write(orig.replace(a, b))
    env = dict(os.environ, UNIFICADOR_CODIGO=d, HOME=tempfile.mkdtemp())
    r = subprocess.run(["/tmp/v128/bin/python", "-W", "error", "-m", "unittest", "discover", "-s", f"{SRC}/pruebas_recuperacion", "-p", "test_almacen.py"],
                       capture_output=True, text=True, env=env, cwd=d)
    cola = (r.stderr.strip().splitlines() or [""])[-1]
    matado = r.returncode != 0
    print(("MATADO " if matado else "VIVO   ") + nombre + "  -> " + cola)
    if not matado: vivos.append(nombre)
    shutil.rmtree(d, True)
print("vivos:", vivos)
