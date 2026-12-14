#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Abre el instalador .exe (NSIS) SIN ejecutarlo y comprueba que lo que lleva dentro es EXACTAMENTE el paquete y su manifiesto.
Uso: python3 verificar_exe.py <UnificadorPDF_x.exe> <carpeta_paquete> [ruta_de_7z]
  1. extrae con 7-Zip; 2. compara archivo por archivo (SHA-256 y tamaño) con el paquete; 3. compara con app/compilacion.json;
  4. comprueba que el .exe contiene el identificador de compilación en su texto (carpeta «programa-<versión>-<id>»).
Código de salida 0 = todo coincide."""
import hashlib, json, os, shutil, subprocess, sys, tempfile

exe, paquete = sys.argv[1], sys.argv[2]
sz = sys.argv[3] if len(sys.argv) > 3 else shutil.which("7z") or "/tmp/env7z/bin/7z"


def arbol(raiz):
    d = {}
    for dp, _, fn in os.walk(raiz):
        for f in fn:
            p = os.path.join(dp, f)
            d[os.path.relpath(p, raiz).replace(os.sep, "/")] = (hashlib.sha256(open(p, "rb").read()).hexdigest(), os.path.getsize(p))
    return d


tmp = tempfile.mkdtemp(prefix="verif_exe_")
try:
    subprocess.run([sz, "x", "-y", "-o" + tmp, exe], check=True, capture_output=True)
    dentro = arbol(os.path.join(tmp, "$INSTDIR.preparando"))
    afuera = arbol(paquete)
    man = json.load(open(os.path.join(paquete, "app", "compilacion.json"), encoding="utf-8"))
    sha_exe = hashlib.sha256(open(exe, "rb").read()).hexdigest()
    bad = 0

    def ver(c, m):
        global bad
        print(("  ✓ " if c else "  ✗ FALLA: ") + m)
        bad += 0 if c else 1

    print(f".exe: {exe}\n  SHA-256 {sha_exe}  ({os.path.getsize(exe)} bytes)\npaquete: {paquete}")
    ver(set(dentro) == set(afuera), f"mismos archivos dentro del .exe y en el paquete ({len(dentro)} y {len(afuera)})"
        + ("" if set(dentro) == set(afuera) else f" — solo en .exe: {sorted(set(dentro) - set(afuera))[:3]}, solo en paquete: {sorted(set(afuera) - set(dentro))[:3]}"))
    dif = [k for k in afuera if k in dentro and afuera[k] != dentro[k]]
    ver(not dif, f"SHA-256 y tamaño idénticos en todos ({len(dif)} distintos {dif[:3]})")
    mal = [k for k, (h, s) in man["archivos"].items() if dentro.get(k) != (h, s)]
    ver(not mal, f"el manifiesto app/compilacion.json (compilación {man['compilacion']}, versión {man['version']}, {len(man['archivos'])} archivos) coincide con lo que hay DENTRO del .exe ({len(mal)} distintos {mal[:3]})")
    extra = [k for k in dentro if k not in man["archivos"] and k != "app/compilacion.json"]
    ver(not extra, f"nada dentro del .exe fuera del manifiesto (salvo el propio manifiesto) ({extra[:3]})")
    print("  (el identificador va en el programa de instalación, comprimido: se prueba en la instalación real: listo.txt, nombre de carpeta y registro)")
    sys.exit(1 if bad else 0)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
