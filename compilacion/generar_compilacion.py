# -*- coding: utf-8 -*-
"""Genera app/compilacion.json (identificador de compilación + SHA-256 de cada archivo) para el paquete del .exe.

Uso:  python3.12 generar_compilacion.py <carpeta_paquete> [--prohibidos lista.txt] [--comprobar]
  (sin opciones)   calcula y escribe <paquete>/app/compilacion.json; la última línea impresa es «ID=<identificador>»
  --prohibidos F   F lista rutas (relativas al paquete, una por línea, «#» comenta, sin distinguir mayúsculas; admite * y ?)
                   que NO deben existir; si alguna existe se cancela sin escribir nada (código 3). Sirve para que lo que se
                   quitó en 3.3.1 (H-26) no vuelva a colarse al reconstruir.
  (siempre)        exige que cada app/*.py tenga su .pyc «unchecked-hash» con el hash de ESE .py (código 4 si no) y Python 3.12
  --comprobar      no escribe nada: recalcula y exige que el compilacion.json existente corresponda EXACTAMENTE al paquete
                   (código 1 si no). Se ejecuta justo antes de empaquetar con makensis.
Usa el mismo módulo compilacion_pdf.py que viaja dentro del programa (una sola implementación).
"""
import fnmatch
import importlib.util
import json
import os
import re
import sys


def cargar_modulo(paquete):
    ruta = os.path.join(paquete, "app", "compilacion_pdf.py")
    if not os.path.isfile(ruta):
        sys.exit(f"ERROR: falta {ruta}")
    espec = importlib.util.spec_from_file_location("compilacion_pdf", ruta)
    mod = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(mod)
    return mod


def version_del_programa(paquete):
    with open(os.path.join(paquete, "app", "unificador_pdf.py"), "r", encoding="utf-8") as f:
        m = re.search(r'^APP_VERSION = "([^"]+)"', f.read(), re.M)
    if not m:
        sys.exit("ERROR: no se encontró APP_VERSION en unificador_pdf.py")
    return m.group(1)


def prohibidos_presentes(paquete, lista):
    patrones = []
    with open(lista, "r", encoding="utf-8") as f:
        for linea in f:
            linea = linea.split("#", 1)[0].strip()
            if linea:
                patrones.append(linea.casefold().strip("/"))
    hallados = []
    for dp, dn, fn in os.walk(paquete):
        for n in dn + fn:
            rel = os.path.relpath(os.path.join(dp, n), paquete).replace(os.sep, "/")
            if any(fnmatch.fnmatchcase(rel.casefold(), p) for p in patrones):
                hallados.append(rel)
    return sorted(hallados)


TAG_PYC = "cpython-312"      # el runtime incluido es Python 3.12


def pyc_desactualizados(paquete):
    """Con «unchecked-hash» Python NO vuelve a mirar el .py: un .pyc viejo se ejecutaría en su lugar (el problema de H-25 a
    nivel de módulo). Cada app/<módulo>.py debe tener su .pyc, compilado como «unchecked-hash», con el hash de ESE .py
    dentro. Se calcula con el MISMO Python 3.12 que usa el programa (el hash depende de la versión del intérprete)."""
    import importlib.util
    malos = []
    app = os.path.join(paquete, "app")
    for n in sorted(os.listdir(app)):
        if not n.endswith(".py"):
            continue
        pyc = os.path.join(app, "__pycache__", f"{n[:-3]}.{TAG_PYC}.pyc")
        if not os.path.isfile(pyc):
            malos.append(f"falta el .pyc de {n}")
            continue
        with open(pyc, "rb") as f:
            cab = f.read(16)
        with open(os.path.join(app, n), "rb") as f:
            hash_fuente = importlib.util.source_hash(f.read())
        if cab[:4] != importlib.util.MAGIC_NUMBER:
            malos.append(f"el .pyc de {n} es de otra versión de Python")
        elif int.from_bytes(cab[4:8], "little") != 1:
            malos.append(f"el .pyc de {n} no es «unchecked-hash» (bandera {int.from_bytes(cab[4:8], 'little')})")
        elif cab[8:16] != hash_fuente:
            malos.append(f"el .pyc de {n} NO corresponde al .py actual (recompila: python3.12 -m compileall -q -f "
                         f"--invalidation-mode unchecked-hash app/{n})")
    return malos


def calcular(paquete, C):
    archivos = {}
    for rel, ruta in C.listar(paquete).items():
        archivos[rel] = [C.hash_archivo(ruta), os.path.getsize(ruta)]
    return archivos


def escribir_manifiesto(ruta, version, ident, archivos):
    """Una línea por archivo (se puede comparar con diff). Se escribe en un temporal y se renombra."""
    lineas = ['{', f' "formato": 1,', f' "programa": "Unificador PDF",', f' "version": {json.dumps(version)},',
              f' "compilacion": {json.dumps(ident)},', ' "algoritmo": "sha256",', ' "archivos": {']
    items = sorted(archivos.items())
    for i, (rel, (sha, tam)) in enumerate(items):
        lineas.append(f'  {json.dumps(rel, ensure_ascii=False)}: [{json.dumps(sha)}, {tam}]' + ("," if i < len(items) - 1 else ""))
    lineas += [' }', '}']
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lineas) + "\n")
    os.replace(tmp, ruta)


def main(argv):
    if not argv or argv[0].startswith("--"):
        sys.exit(__doc__)
    paquete = os.path.abspath(argv[0])
    opciones = argv[1:]
    lista = opciones[opciones.index("--prohibidos") + 1] if "--prohibidos" in opciones else None
    if not os.path.isdir(os.path.join(paquete, "app")):
        sys.exit(f"ERROR: {paquete} no parece un paquete (falta app/)")
    C = cargar_modulo(paquete)
    if lista:
        malos = prohibidos_presentes(paquete, lista)
        if malos:
            print("PROHIBIDO: estas rutas no deben estar en el paquete (ver", lista + "):")
            for m in malos[:30]:
                print("  ", m)
            if len(malos) > 30:
                print(f"   … y {len(malos) - 30} más")
            return 3
    if sys.version_info[:2] != (3, 12):
        print(f"ERROR: ejecuta este generador con Python 3.12 (el mismo del programa); este es {sys.version.split()[0]}.")
        return 4
    viejos = pyc_desactualizados(paquete)
    if viejos:
        print("LOS .pyc DEL PROGRAMA NO ESTÁN AL DÍA (con «unchecked-hash» Python usaría el código viejo):")
        for m in viejos:
            print("  ", m)
        return 4
    version = version_del_programa(paquete)
    archivos = calcular(paquete, C)
    ident = C.calcular_id(archivos)
    destino = os.path.join(paquete, "app", C.NOMBRE_MANIFIESTO)
    if "--comprobar" in opciones:
        try:
            mf = C.cargar_manifiesto(os.path.join(paquete, "app"))
        except (OSError, ValueError) as e:
            print(f"ERROR: no hay un compilacion.json válido ({e})")
            return 1
        malas = []
        if mf["version"] != version:
            malas.append(f"versión: el manifiesto dice {mf['version']} y el programa {version}")
        if mf["compilacion"] != ident:
            malas.append(f"identificador: el manifiesto dice {mf['compilacion']} y el paquete da {ident}")
        for rel in sorted(set(mf["archivos"]) | set(archivos)):
            a, b = mf["archivos"].get(rel), archivos.get(rel)
            if a is None:
                malas.append(f"sobrante (no está en el manifiesto): {rel}")
            elif b is None:
                malas.append(f"falta: {rel}")
            elif list(a) != list(b):
                malas.append(f"distinto: {rel}")
        if malas:
            print("EL PAQUETE NO CORRESPONDE A SU MANIFIESTO:")
            for m in malas[:30]:
                print("  ", m)
            return 1
        print(f"Paquete y manifiesto coinciden ({len(archivos)} archivos).")
        print("ID=" + ident)
        return 0
    escribir_manifiesto(destino, version, ident, archivos)
    print(f"Versión {version} · {len(archivos)} archivos · {sum(v[1] for v in archivos.values()) / 2**20:.1f} MiB")
    print("ID=" + ident)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
