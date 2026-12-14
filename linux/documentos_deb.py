"""
Genera los documentos de componentes y licencias del paquete .deb a partir de lo que REALMENTE quedó instalado
(metadatos de cada paquete de Python, archivos de licencia incluidos en cada uno, SHA-256 de cada rueda y de cada archivo de
tessdata). Se ejecuta con el Python que va dentro del paquete (python -I), con los datos en variables de entorno.
"""
import hashlib
import importlib.metadata as md
import os
import re
import shutil

E = os.environ
DOC, RUEDAS, FUENTES, RAIZ = E["DOC"], E["RUEDAS"], E["FUENTES"], E["RAIZ"]


def sha(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def norm(n):
    return re.sub(r"[-_.]+", "-", n).lower()


def licencia(meta):
    for campo in ("License-Expression",):
        if meta.get(campo):
            return meta[campo].strip()
    lic = (meta.get("License") or "").strip().splitlines()
    if lic and len(lic[0]) < 90:
        return lic[0]
    cls = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    return "; ".join(cls) if cls else "(ver el archivo de licencia incluido)"


ruedas = {}
for r in sorted(os.listdir(RUEDAS)):
    if r.endswith(".whl"):
        n, v = r.split("-")[0], r.split("-")[1]
        ruedas[(norm(n), v)] = r

filas, copiados = [], 0
for d in sorted(md.distributions(), key=lambda d: norm(d.metadata["Name"])):
    nombre, version = norm(d.metadata["Name"]), d.version
    rueda = ruedas.get((nombre, version))
    destino = os.path.join(DOC, "licencias", f"{nombre}-{version}")
    for f in d.files or []:
        base = os.path.basename(str(f))
        if re.match(r"(?i)(licen[sc]e|copying|notice|authors)", base) or "/licenses/" in str(f).replace("\\", "/"):
            origen = d.locate_file(f)
            if os.path.isfile(origen):
                os.makedirs(destino, exist_ok=True)
                shutil.copyfile(origen, os.path.join(destino, base))
                copiados += 1
    filas.append((nombre, version, rueda or "(no encontrada)", sha(os.path.join(RUEDAS, rueda)) if rueda else "-",
                  licencia(d.metadata), d.metadata.get("Home-page") or "", os.path.isdir(destino)))

lineas = [
    f"UNIFICADOR PDF {E['VERSION']} para Linux (.deb) — COMPONENTES",
    "=" * 78, "",
    "Todo lo que lleva el paquete, con su versión y su SHA-256, para poder comprobarlo. Lo que NO lleva (y se instala del",
    "sistema): Ghostscript (paquete «ghostscript»), Tcl/Tk 8.6 (paquetes «libtcl8.6» y «libtk8.6», que dibujan la ventana con",
    "las fuentes del sistema) y, si lo quieres, LibreOffice (paquetes «libreoffice-*»).", "",
    "1. INTÉRPRETE DE PYTHON (propio; no usa el Python del sistema)",
    f"   CPython {E['PYV']}  — proyecto «python-build-standalone», publicación {E['PBS_ETIQUETA']}",
    f"   Archivo: {E['PBS_ARCHIVO']}",
    f"   SHA-256: {E['PBS_SHA256']}   (coincide con el SHA256SUMS publicado por el proyecto)",
    f"   Origen:  {E['PBS_URL']}", "",
    "2. BIBLIOTECAS DE PYTHON (versiones fijadas en requirements.txt; las mismas que lleva el instalador de Windows)",
]
for nombre, version, rueda, h, lic, home, hay_texto in filas:
    lineas += [f"   {nombre}=={version}", f"      rueda: {rueda}", f"      SHA-256: {h}", f"      licencia: {lic}"
               + ("" if hay_texto else "   (sin archivo de licencia dentro de la rueda)")]
lineas += ["", "3. DATOS DE RECONOCIMIENTO DE TEXTO (OCR, Tesseract; licencia Apache-2.0)"]
tess = os.path.join(FUENTES, "tessdata")
for raiz, _d, archivos in sorted(os.walk(tess)):
    for a in sorted(archivos):
        lineas.append(f"   tessdata/{os.path.relpath(os.path.join(raiz, a), tess)}   SHA-256 {sha(os.path.join(raiz, a))}")
lineas += ["", "Los textos completos de las licencias están en /usr/share/doc/unificador-pdf/licencias/."]
open(os.path.join(DOC, "COMPONENTES.txt"), "w", encoding="utf-8").write("\n".join(lineas) + "\n")

agpl = [f"{n}=={v}" for n, v, _r, _h, lic, _hm, _t in filas if "AGPL" in lic.upper() or "AFFERO" in lic.upper()]
copyright_txt = f"""Unificador PDF {E['VERSION']} — aviso de derechos y licencias
================================================================

PROGRAMA
  Unificador PDF (los archivos .py de /usr/lib/unificador-pdf/app/): uso libre y gratuito, igual que la versión de Windows.
  El código va incluido TAL CUAL, como archivos .py legibles (no hay nada ofuscado ni compilado aparte).

COMPONENTES DE TERCEROS
  Cada componente conserva su propia licencia. La lista completa, con versiones y SHA-256, está en COMPONENTES.txt, y el
  texto de cada licencia en /usr/share/doc/unificador-pdf/licencias/<componente>/.

  - PyMuPDF (lectura, edición y dibujo de PDF; también el OCR): se distribuye bajo la GNU AGPL v3 (Artifex ofrece además una
    licencia comercial). Código fuente de PyMuPDF: https://github.com/pymupdf/PyMuPDF
    Componentes de este paquete cuya licencia declarada incluye AGPL: {', '.join(agpl) or '(ninguno detectado)'}.
    La AGPL exige ofrecer el código fuente del conjunto a quien reciba el programa y mantener esa misma licencia para el
    conjunto; como el programa se entrega como .py legible, el código está disponible, pero ESO NO SUSTITUYE una revisión
    legal si vas a repartirlo públicamente.
  - CPython: licencia PSF (permisiva). Origen: https://github.com/astral-sh/python-build-standalone
    Tcl/Tk: licencia Tcl/Tk (permisiva); no va en el paquete, lo aporta la distribución (libtcl8.6, libtk8.6).
  - El resto (numpy, opencv, lxml, ctranslate2, sentencepiece, python-docx, openpyxl, pdf2docx, fonttools, PyYAML, fire, ...):
    ver COMPONENTES.txt (cada una declara su licencia).
  - Datos de OCR (tessdata): Apache-2.0, proyecto Tesseract.

  Ghostscript (AGPL) y LibreOffice (MPL/LGPL) NO van dentro: son paquetes del sistema que este paquete solicita.
"""
open(os.path.join(DOC, "copyright"), "w", encoding="utf-8").write(copyright_txt)
print(f"documentos: {len(filas)} componentes, {copiados} archivos de licencia copiados; AGPL en: {agpl}")
