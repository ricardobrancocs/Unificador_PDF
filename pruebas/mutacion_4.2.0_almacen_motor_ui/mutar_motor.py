import os, shutil, subprocess, tempfile, glob
SRC = "/home/claude/UnificadorPDF_4"
orig = open(f"{SRC}/motor_pdf.py", encoding="utf-8").read()
MUT = {
 "censurar copia": ('    if h == "censurar":                      # no se guarda', '    if False:                      # no se guarda'),
 "tapar copia": ('if any(e.get("tipo") == "tapar" for e in ediciones):', 'if False:'),
 "tapar solo si todas": ('if any(e.get("tipo") == "tapar" for e in ediciones):', 'if ediciones and all(e.get("tipo") == "tapar" for e in ediciones):'),
 "vista previa copia": ('    with sin_copia_de_seguridad():\n        return _vista_previa_herramienta', '    if True:\n        return _vista_previa_herramienta'),
 "sin_copia ignorada": ('if getattr(_CONTEXTO_COPIA, "sin_copia", 0) or not os.path.isfile(destino):', 'if not os.path.isfile(destino):'),
 "contexto global (no por hilo)": ('_CONTEXTO_COPIA = threading.local()', '_CONTEXTO_COPIA = type("G", (), {})()'),
 "sin_copia no restaura": ('    finally:\n        _CONTEXTO_COPIA.sin_copia = antes', '    finally:\n        _CONTEXTO_COPIA.sin_copia = antes + 1'),
 "sin existencia": ('or not os.path.isfile(destino):\n        return\n    trabajo', ':\n        return\n    trabajo'),
 "copia tras reemplazar": ('    _copia_previa(destino)\n    for intento in range(3):', '    for intento in range(3):'),
 "sin motivo": ('getattr(_CONTEXTO_COPIA, "motivo", None) or MOTIVO_COPIA_GENERICO', 'MOTIVO_COPIA_GENERICO'),
 "sin aviso grande": ('if meta is None and almacen.ultimo_codigo in ("grande", "error") and trabajo is not None:', 'if False:'),
 "aviso siempre": ('if meta is None and almacen.ultimo_codigo in ("grande", "error") and trabajo is not None:', 'if meta is None and trabajo is not None:'),
 "excepcion se propaga": ('    except Exception as e:                       # la copia es un extra', '    except ZeroDivisionError as e:                       # la copia es un extra'),
 "ejecutar_trabajo sin motivo": ('    with motivo_de_copia(motivo_de_operacion(opciones), trabajo):\n        return _ejecutar_trabajo', '    if True:\n        return _ejecutar_trabajo'),
 "motivo editar": ('"editar": "Editar"', '"editar": "Edicion"'),
 "herramienta sin nombre": ('return "Herramienta: " + _NOMBRES_HERRAMIENTA.get(h, h.capitalize())', 'return "Herramienta"'),
}
vivos = []
for nombre, (a, b) in MUT.items():
    if orig.count(a) != 1:
        print(f"?? {nombre}: patron {orig.count(a)} veces"); continue
    d = tempfile.mkdtemp(prefix="mutm_")
    for f in glob.glob(f"{SRC}/*.py"):
        shutil.copy(f, d)
    open(f"{d}/motor_pdf.py", "w", encoding="utf-8").write(orig.replace(a, b))
    env = dict(os.environ, UNIFICADOR_CODIGO=d, HOME=tempfile.mkdtemp())
    r = subprocess.run(["/tmp/v128/bin/python", "-W", "error", "-m", "unittest", "discover", "-s", f"{SRC}/pruebas_recuperacion", "-p", "test_enganche_motor.py"],
                       capture_output=True, text=True, env=env, cwd=d)
    cola = (r.stderr.strip().splitlines() or [""])[-1]
    print(("MATADO " if r.returncode else "VIVO   ") + nombre + "  -> " + cola)
    if not r.returncode: vivos.append(nombre)
    shutil.rmtree(d, True)
print("vivos:", vivos)
