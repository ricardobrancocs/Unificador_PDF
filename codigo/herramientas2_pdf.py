# -*- coding: utf-8 -*-
"""
Herramientas (parte 2): PDF a PDF/A · Recortar · Formularios · HTML a PDF.
Todo se hace en el equipo. Lo único que usa internet es «HTML a PDF» cuando el usuario escribe una
dirección web: entonces se descarga ESA página (y sus imágenes) para convertirla.
"""

import math
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter

import motor_pdf as m
from motor_pdf import ArchivoInvalido, pymupdf

CARPETA_APP = os.path.dirname(os.path.abspath(__file__))
MM = 72 / 25.4


def _rango_paginas(texto, total):
    """'' o 'todas' -> todas; si no, '1-3, 5' -> [0, 1, 2, 4]."""
    if not (texto or "").strip() or texto.strip().lower() == "todas":
        return list(range(total))
    paginas = []
    for a, b in m.parsear_paginas(texto, total):
        paginas += [k for k in range(a, b + 1) if k not in paginas]
    return paginas


# ============================================================================ PDF a PDF/A
NIVELES_PDFA = {"auto": "Automático", "1": "PDF/A-1b", "2": "PDF/A-2b", "3": "PDF/A-3b"}

# Intención de salida sRGB (el perfil va dentro de Ghostscript): obligatoria en PDF/A.
_DEF_PDFA = """%!
/ICCProfile (%rom%iccprofiles/srgb.icc) def
[/_objdef {icc_PDFA} /type /stream /OBJ pdfmark
[{icc_PDFA} << /N 3 >> /PUT pdfmark
[{icc_PDFA} ICCProfile (r) file /PUT pdfmark
[/_objdef {OutputIntent_PDFA} /type /dict /OBJ pdfmark
[{OutputIntent_PDFA} << /Type /OutputIntent /S /GTS_PDFA1 /DestOutputProfile {icc_PDFA}
  /OutputConditionIdentifier (sRGB) /Info (sRGB IEC61966-2.1) >> /PUT pdfmark
[{Catalog} << /OutputIntents [ {OutputIntent_PDFA} ] >> /PUT pdfmark
"""


def ruta_ghostscript():
    """Ghostscript que va dentro del programa (carpeta «gs»); en Linux, el del sistema (para pruebas)."""
    candidatos = [os.environ.get("UNIFICADOR_GS")]
    if os.name == "nt":
        candidatos += [os.path.join(CARPETA_APP, "gs", "bin", "gswin64c.exe"),
                       os.path.join(CARPETA_APP, "gs", "gswin64c.exe")]
    else:
        candidatos += [os.path.join(CARPETA_APP, "gs", "gs"), shutil.which("gs")]
    for c in candidatos:
        if c and os.path.isfile(c):
            return c
    return None


def _resumen_pdf(doc):
    """Lo que hay que conservar: para comparar antes / después."""
    r = {"enlaces": 0, "notas": 0, "campos": 0, "marcadores": len(doc.get_toc(simple=True)),
         "adjuntos": len(doc.embfile_names())}
    for p in doc:
        r["enlaces"] += len(p.get_links())
        for _x, tipo, _id in p.annot_xrefs():
            if tipo == pymupdf.PDF_ANNOT_WIDGET:
                r["campos"] += 1
            elif tipo not in (pymupdf.PDF_ANNOT_LINK, pymupdf.PDF_ANNOT_POPUP):
                r["notas"] += 1
    return r


def _preparar_para_pdfa(doc):
    """PDF/A exige que las notas se impriman y no estén ocultas (si no, Ghostscript las descarta)."""
    for p in doc:
        for xref, tipo, _id in p.annot_xrefs():
            if tipo == pymupdf.PDF_ANNOT_POPUP:
                continue
            t, f = doc.xref_get_key(xref, "F")
            f = int(f) if t == "int" else 0
            doc.xref_set_key(xref, "F", str((f | 4) & ~(1 | 2 | 32 | 256)))


def _numeros(valor):
    return [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", valor or "")]


def _nombres_arbol(doc, xref, nivel=0):
    """Hojas de un árbol de nombres (Kids/Names) como texto «(nombre) n 0 R …»."""
    t, nombres = doc.xref_get_key(xref, "Names")
    if t == "array":
        return [nombres[1:-1].strip()]
    t, hijos = doc.xref_get_key(xref, "Kids")
    salida = []
    if t == "array" and nivel < 20:
        for ref in re.findall(r"(\d+) 0 R", hijos):
            salida += _nombres_arbol(doc, int(ref), nivel + 1)
    return salida


def _ajustar_salida_pdfa(ruta):
    """
    Retoques que no tocan el contenido:
      · Ghostscript escribe las apariencias de las notas con un factor ×10 en la matriz; algunos visores
        (entre ellos MuPDF) dibujan así las notas «de tamaño fijo» 10 veces más grandes. Se normaliza: el
        recuadro (BBox) queda en medidas reales y la matriz, neutra; el dibujo es exactamente el mismo.
      · Los adjuntos se dejan en una lista simple (más compatible).
    """
    doc = pymupdf.open(ruta)
    cambios = False
    try:
        for p in doc:
            for xref, tipo, _id in p.annot_xrefs():
                t, ap = doc.xref_get_key(xref, "AP/N")
                if t != "xref":
                    continue
                n = int(ap.split()[0])
                caja = _numeros(doc.xref_get_key(n, "BBox")[1])
                rect = _numeros(doc.xref_get_key(xref, "Rect")[1])
                tm, mat = doc.xref_get_key(n, "Matrix")
                mat = _numeros(mat) if tm == "array" else [1, 0, 0, 1, 0, 0]
                if len(caja) != 4 or len(rect) != 4 or len(mat) != 6 or mat[1] or mat[2]:
                    continue
                bw, bh = abs(caja[2] - caja[0]), abs(caja[3] - caja[1])
                rw, rh = abs(rect[2] - rect[0]), abs(rect[3] - rect[1])
                if bw <= 0 or bh <= 0 or rw <= 0 or rh <= 0:
                    continue
                neutra = abs(mat[0] - 1) + abs(mat[3] - 1) + abs(mat[4]) + abs(mat[5]) < 1e-6
                if neutra and abs(bw - rw) < 0.5 and abs(bh - rh) < 0.5 and abs(caja[0]) + abs(caja[1]) < 1e-6:
                    continue   # ya está en medidas reales
                try:
                    flujo = doc.xref_stream(n)
                except Exception:
                    continue
                if flujo is None:
                    continue
                sx, sy = rw / bw, rh / bh   # el visor ya lo ajustaba así al recuadro de la nota
                previo = f"{sx:.8f} 0 0 {sy:.8f} {-caja[0] * sx:.6f} {-caja[1] * sy:.6f} cm\n".encode()
                doc.update_stream(n, previo + flujo)
                doc.xref_set_key(n, "BBox", f"[0 0 {rw:.4f} {rh:.4f}]")
                doc.xref_set_key(n, "Matrix", "[1 0 0 1 0 0]")
                cambios = True
        cat = doc.pdf_catalog()
        t, kids = doc.xref_get_key(cat, "Names/EmbeddedFiles/Kids")
        if t == "array":
            hojas = []
            for ref in re.findall(r"(\d+) 0 R", kids):
                hojas += _nombres_arbol(doc, int(ref))
            if hojas:
                doc.xref_set_key(cat, "Names/EmbeddedFiles/Names", "[" + " ".join(hojas) + "]")
                doc.xref_set_key(cat, "Names/EmbeddedFiles/Kids", "null")
                cambios = True
        if cambios:
            doc.saveIncr()
    finally:
        doc.close()


def _diferencia_visual(pa, pb, dpi=40):
    """Fracción de píxeles claramente distintos entre dos páginas (0 = iguales)."""
    import numpy as np
    a = pa.get_pixmap(dpi=dpi, alpha=False, colorspace=pymupdf.csGRAY)
    b = pb.get_pixmap(dpi=dpi, alpha=False, colorspace=pymupdf.csGRAY)
    if abs(a.width - b.width) > 1 or abs(a.height - b.height) > 1:
        return 1.0
    w, h = min(a.width, b.width), min(a.height, b.height)
    x = np.frombuffer(a.samples, np.uint8).reshape(a.height, a.width)[:h, :w].astype(np.int16)
    y = np.frombuffer(b.samples, np.uint8).reshape(b.height, b.width)[:h, :w].astype(np.int16)
    return float((abs(x - y) > 60).mean())


def _palabras(pagina, sin_campos=True):
    campos = [w.rect for w in pagina.widgets()] if sin_campos else []
    c = Counter()
    for x0, y0, x1, y1, w, *_ in pagina.get_text("words"):
        centro = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
        if not any(centro in r for r in campos):
            c[w] += 1
    return c


def _ejecutar_gs(argumentos, total, trabajo=None):
    """Ejecuta Ghostscript sin ventana, informando el avance por página. Devuelve (código, mensajes)."""
    extra = {}
    if os.name == "nt":
        extra["creationflags"] = 0x08000000   # CREATE_NO_WINDOW
    proc = subprocess.Popen(argumentos, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, **extra)
    cola = queue.Queue()

    def leer():
        for linea in proc.stdout:
            cola.put(linea.decode("utf-8", "replace").rstrip())
        cola.put(None)
    threading.Thread(target=leer, daemon=True).start()
    mensajes = []
    try:
        while True:
            if trabajo:
                trabajo.revisar()
            try:
                linea = cola.get(timeout=0.3)
            except queue.Empty:
                continue
            if linea is None:
                break
            hecho = re.fullmatch(r"Page (\d+)", linea.strip())
            if hecho:
                if trabajo:
                    trabajo.progreso(0.05 + 0.8 * int(hecho.group(1)) / max(1, total),
                                     f"Convirtiendo a PDF/A: página {hecho.group(1)} de {total}")
            elif linea.strip() and not linea.startswith(("Processing pages", "GPL Ghostscript 1", "Copyright",
                                                         "This software", "Loading")):
                mensajes.append(linea.strip())
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    return proc.wait(), mensajes


def convertir_pdfa(doc, destino, nivel="auto", trabajo=None, nombre=""):
    """
    Convierte un documento abierto a PDF/A (archivo de largo plazo) con Ghostscript, conservando todo lo que
    la norma permite. Después COMPARA el resultado con el original página por página.
    Devuelve un diccionario con lo que se hizo y lo que la norma obligó a cambiar.
    """
    gs = ruta_ghostscript()
    if not gs:
        raise ArchivoInvalido("falta el componente de conversión a PDF/A (Ghostscript)")
    antes = _resumen_pdf(doc)
    n = {"1": 1, "2": 2, "3": 3}.get(str(nivel)) or (3 if antes["adjuntos"] else 2)
    tmp = tempfile.mkdtemp(prefix="pdfa_")
    try:
        entrada, salida, definicion = (os.path.join(tmp, x) for x in ("entrada.pdf", "salida.pdf", "pdfa_def.ps"))
        _preparar_para_pdfa(doc)
        doc.save(entrada, garbage=1, encryption=pymupdf.PDF_ENCRYPT_NONE)
        with open(definicion, "w", encoding="ascii") as f:
            f.write(_DEF_PDFA)
        argumentos = [gs, f"-dPDFA={n}", "-dBATCH", "-dNOPAUSE", "-dSAFER", "-sDEVICE=pdfwrite",
                      "-sColorConversionStrategy=RGB", "-dPDFACompatibilityPolicy=1", "-dAutoRotatePages=/None",
                      "-dEmbedAllFonts=true", "-dSubsetFonts=true", "-dPassThroughJPEGImages=true",
                      "-dPassThroughJPXImages=true", "-dAutoFilterColorImages=false", "-dAutoFilterGrayImages=false",
                      "-dColorImageFilter=/FlateEncode", "-dGrayImageFilter=/FlateEncode",
                      "-dDownsampleColorImages=false", "-dDownsampleGrayImages=false",
                      "-dDownsampleMonoImages=false", f"-sOutputFile={salida}", definicion, entrada]
        if trabajo:
            trabajo.progreso(0.05, f"{nombre}: convirtiendo a PDF/A…")
        codigo, mensajes = _ejecutar_gs(argumentos, doc.page_count, trabajo)
        if codigo != 0 or not os.path.isfile(salida) or os.path.getsize(salida) < 100:
            detalle = next((x for x in reversed(mensajes) if "rror" in x), "")
            raise ArchivoInvalido("no se pudo convertir a PDF/A" + (f" ({detalle[:160]})" if detalle else ""))
        _ajustar_salida_pdfa(salida)

        # ---- verificación: nada importante debe perderse en silencio
        if trabajo:
            trabajo.progreso(0.88, f"{nombre}: comprobando que no falte nada…")
        info = {"nivel": f"PDF/A-{n}b", "paginas": doc.page_count, "avisos": [], "distintas": [],
                "texto_distinto": []}
        original = pymupdf.open(entrada)
        hecho = pymupdf.open(salida)
        try:
            if hecho.page_count != original.page_count:
                raise ArchivoInvalido(f"la conversión dio {hecho.page_count} páginas en vez de "
                                      f"{original.page_count}; no se guardó")
            despues = _resumen_pdf(hecho)
            for k in range(original.page_count):
                if trabajo:
                    trabajo.revisar()
                if _diferencia_visual(original[k], hecho[k]) > 0.004:
                    info["distintas"].append(k + 1)
                faltan = _palabras(original[k]) - _palabras(hecho[k], sin_campos=False)
                if sum(faltan.values()) > 0:
                    info["texto_distinto"].append(k + 1)
            sin_incrustar = {f[3] for p in hecho for f in p.get_fonts() if f[1] == "n/a"}
        finally:
            original.close()
            hecho.close()
        if antes["campos"]:
            info["avisos"].append(f"los {antes['campos']} campo(s) de formulario quedaron como texto fijo (se ven "
                                  "igual, pero ya no se pueden rellenar: PDF/A es para archivar)")
        for clave, texto in (("enlaces", "enlace(s)"), ("notas", "comentario(s)/nota(s)"),
                             ("marcadores", "marcador(es)"), ("adjuntos", "archivo(s) adjunto(s)")):
            if despues[clave] < antes[clave]:
                extra = " (PDF/A-2 no los permite: usa PDF/A-3b o «Automático»)" if clave == "adjuntos" and n < 3 else ""
                info["avisos"].append(f"se quitaron {antes[clave] - despues[clave]} {texto}{extra}")
        if info["distintas"]:
            info["avisos"].append("se ven distintas las páginas " + _lista_corta(info["distintas"]) +
                                  " (revísalas con «Ver»)")
        if info["texto_distinto"]:
            info["avisos"].append("cambió el texto seleccionable de las páginas " +
                                  _lista_corta(info["texto_distinto"]))
        if sin_incrustar:
            info["avisos"].append("hay fuentes que no se pudieron incrustar: " + ", ".join(sorted(sin_incrustar))[:120])
        m.reemplazar_archivo(salida, destino)
        return info
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _lista_corta(numeros, maximo=12):
    texto = ", ".join(str(x) for x in numeros[:maximo])
    return texto + (f" y {len(numeros) - maximo} más" if len(numeros) > maximo else "")


# ============================================================================ TIPOGRAFÍAS
_BASE = {"Helvetica (sin serifa)": ("helv", "hebo", "heit", "hebi"),
         "Times (con serifa)": ("tiro", "tibo", "tiit", "tibi"),
         "Courier (máquina de escribir)": ("cour", "cobo", "coit", "cobi")}
_SISTEMA = {"Arial": ("arial", "arialbd", "ariali", "arialbi"),
            "Calibri": ("calibri", "calibrib", "calibrii", "calibriz"),
            "Cambria": ("cambria", "cambriab", "cambriai", "cambriaz"),
            "Times New Roman": ("times", "timesbd", "timesi", "timesbi"),
            "Verdana": ("verdana", "verdanab", "verdanai", "verdanaz"),
            "Georgia": ("georgia", "georgiab", "georgiai", "georgiaz"),
            "Tahoma": ("tahoma", "tahomabd", "tahoma", "tahomabd"),
            "Trebuchet MS": ("trebuc", "trebucbd", "trebucit", "trebucbi"),
            "Segoe UI": ("segoeui", "segoeuib", "segoeuii", "segoeuiz"),
            "Consolas": ("consola", "consolab", "consolai", "consolaz"),
            "Courier New": ("cour", "courbd", "couri", "courbi"),
            "Impact": ("impact", "impact", "impact", "impact"),
            "Comic Sans MS": ("comic", "comicbd", "comic", "comicbd"),
            "DejaVu Sans": ("DejaVuSans", "DejaVuSans-Bold", "DejaVuSans-Oblique", "DejaVuSans-BoldOblique")}


def _carpetas_fuentes():
    if os.name == "nt":
        return [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")]
    return ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/liberation", "/usr/share/fonts"]


def _archivo_fuente(base):
    for c in _carpetas_fuentes():
        for ext in (".ttf", ".TTF", ".otf"):
            r = os.path.join(c, base + ext)
            if os.path.isfile(r):
                return r
    return None


def fuentes_disponibles():
    """Nombres de tipografías que se pueden elegir (las básicas siempre; las de Windows si están instaladas)."""
    nombres = list(_BASE)
    for n, archivos in _SISTEMA.items():
        if _archivo_fuente(archivos[0]):
            nombres.append(n)
    return nombres


class Fuente:
    def __init__(self, nombre="Helvetica (sin serifa)", negrita=False, cursiva=False):
        k = (1 if negrita else 0) + (2 if cursiva else 0)
        self.archivo = None
        if nombre in _SISTEMA and _archivo_fuente(_SISTEMA[nombre][0]):
            self.archivo = _archivo_fuente(_SISTEMA[nombre][k]) or _archivo_fuente(_SISTEMA[nombre][0])
        if self.archivo:
            self.nombre = "UP" + re.sub(r"\W", "", os.path.splitext(os.path.basename(self.archivo))[0])
            self._f = pymupdf.Font(fontfile=self.archivo)
        else:
            self.nombre = _BASE.get(nombre, _BASE["Helvetica (sin serifa)"])[k]
            self._f = None

    def largo(self, texto, tam):
        if self._f is not None:
            return self._f.text_length(texto, fontsize=tam)
        return pymupdf.get_text_length(texto, fontname=self.nombre, fontsize=tam)

    def args(self):
        return {"fontname": self.nombre, **({"fontfile": self.archivo} if self.archivo else {})}


def _lati1(texto):
    try:
        texto.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def _fuente_para(texto, nombre, negrita, cursiva):
    """Si el texto lleva letras que las tipografías básicas no tienen, se usa una del sistema que sí las tenga."""
    f = Fuente(nombre, negrita, cursiva)
    if f.archivo is None and not _lati1(texto):
        for alt in ("Arial", "Segoe UI", "DejaVu Sans", "Calibri"):
            if alt in fuentes_disponibles():
                return Fuente(alt, negrita, cursiva)
    return f


# ============================================================================ NÚMEROS DE PÁGINA
POSICIONES_9 = ["arriba-izquierda", "arriba-centro", "arriba-derecha", "centro-izquierda", "centro-centro",
                "centro-derecha", "abajo-izquierda", "abajo-centro", "abajo-derecha"]


def _caja_en_hoja(pagina, ancho, alto, posicion, margen):
    r = pagina.rect
    v, h = posicion.split("-")
    y0 = {"arriba": r.y0 + margen, "centro": (r.y0 + r.y1 - alto) / 2, "abajo": r.y1 - margen - alto}[v]
    x0 = {"izquierda": r.x0 + margen, "centro": (r.x0 + r.x1 - ancho) / 2, "derecha": r.x1 - margen - ancho}[h]
    return pymupdf.Rect(x0, y0, x0 + ancho, y0 + alto)


def numerar_avanzado(doc, o):
    """o: formato_numero, posicion, inicio, tamano, omitir_primera, fuente, negrita, cursiva, color, margen_mm."""
    formato = o.get("formato_numero", "Página {n} de {total}")
    tam = float(o.get("tamano", 10))
    inicio = int(o.get("inicio", 1))
    color = tuple(o.get("color", (0, 0, 0)))
    margen = float(o.get("margen_mm", 8.5)) * MM
    fuente = _fuente_para(formato, o.get("fuente", "Helvetica (sin serifa)"), o.get("negrita", False),
                          o.get("cursiva", False))
    total = doc.page_count
    for i, pagina in enumerate(doc):
        if o.get("omitir_primera") and i == 0:
            continue
        texto = formato.replace("{n}", str(i + inicio)).replace("{total}", str(total + inicio - 1))
        ancho = fuente.largo(texto, tam) + 8
        caja = _caja_en_hoja(pagina, ancho, tam * 1.9, o.get("posicion", "abajo-centro"), margen)
        destino = caja * pagina.derotation_matrix
        destino.normalize()
        pagina.insert_textbox(destino, texto, fontsize=tam, color=color, align=1, rotate=pagina.rotation,
                              **fuente.args())


# ============================================================================ MARCA DE AGUA
def _png_marca(ruta, ancho_px, opacidad, angulo):
    """
    Imagen de la marca lista: transparencia aplicada y girada. Devuelve (bytes PNG, ancho, alto).
    Solo usa PyMuPDF, numpy y OpenCV (que van incluidos en el programa).
    """
    import numpy as np
    import cv2
    try:
        pix = pymupdf.Pixmap(ruta)
        if pix.colorspace is None or pix.colorspace.n != 3 or pix.n - pix.alpha != 3:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        datos = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
    except Exception:
        try:
            crudo = cv2.imdecode(np.fromfile(ruta, np.uint8), cv2.IMREAD_UNCHANGED)
        except Exception:
            crudo = None
        if crudo is None:
            raise ArchivoInvalido("no se pudo leer la imagen de la marca de agua")
        if crudo.dtype != np.uint8:
            crudo = (crudo / 257).astype(np.uint8) if crudo.dtype == np.uint16 else crudo.astype(np.uint8)
        if crudo.ndim == 2:
            crudo = cv2.cvtColor(crudo, cv2.COLOR_GRAY2RGB)
        datos = cv2.cvtColor(crudo, cv2.COLOR_BGRA2RGBA if crudo.shape[2] == 4 else cv2.COLOR_BGR2RGB)
    if datos.shape[2] == 3:
        datos = np.dstack([datos, np.full(datos.shape[:2], 255, np.uint8)])
    k = ancho_px / datos.shape[1]
    nuevo_w, nuevo_h = max(2, int(round(datos.shape[1] * k))), max(2, int(round(datos.shape[0] * k)))
    im = cv2.resize(datos, (nuevo_w, nuevo_h), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    # premultiplicar (así los bordes girados no quedan con halo oscuro) y aplicar la transparencia
    f = im.astype(np.float32)
    alfa = f[:, :, 3:4] / 255.0
    f[:, :, :3] *= alfa
    if angulo % 360:
        rad = math.radians(angulo)
        w2 = int(math.ceil(abs(nuevo_w * math.cos(rad)) + abs(nuevo_h * math.sin(rad))))
        h2_ = int(math.ceil(abs(nuevo_w * math.sin(rad)) + abs(nuevo_h * math.cos(rad))))
        M = cv2.getRotationMatrix2D((nuevo_w / 2, nuevo_h / 2), angulo, 1.0)   # + = antihorario
        M[0, 2] += (w2 - nuevo_w) / 2
        M[1, 2] += (h2_ - nuevo_h) / 2
        f = cv2.warpAffine(f, M, (w2, h2_), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
                           borderValue=(0, 0, 0, 0))
        f = np.clip(f, 0, 255)
    # «f» está premultiplicado por su alfa; MuPDF también guarda los píxeles así. Solo hay que bajar el alfa
    # (y el color con él) por la transparencia pedida.
    f[:, :, :4] *= opacidad
    salida = np.clip(f + 0.5, 0, 255).astype(np.uint8)
    h_, w_ = salida.shape[:2]
    png = pymupdf.Pixmap(pymupdf.csRGB, w_, h_, salida.tobytes(), 1).tobytes("png")
    return png, w_, h_


def _png_texto(texto, fuente, tam, largo, color, opacidad, angulo, px_por_pt=4.0):
    """
    El texto de la marca como una imagen PNG con su propia transparencia, ya girada.
    Devuelve (bytes PNG, ancho_pt, alto_pt). El centro de la imagen es el centro del texto.

    Por qué no texto con transparencia: LibreOffice (y a veces Word) ignoran la transparencia de un TEXTO de PDF
    y lo muestran sólido y tapando el contenido; la transparencia de una IMAGEN sí la respetan todos los visores.
    Se dibuja a 4 píxeles por punto (288 ppp), nítido también al imprimir.
    """
    import numpy as np
    rad = math.radians(abs(angulo) % 180)
    w_c = abs(largo * math.cos(rad)) + abs(tam * math.sin(rad))
    h_c = abs(largo * math.sin(rad)) + abs(tam * math.cos(rad))
    relleno = tam * 0.6                                  # sobra para astas, colas y bordes suavizados
    ancho, alto = w_c + 2 * relleno, h_c + 2 * relleno
    k = min(px_por_pt, 3600.0 / max(ancho, alto))        # tope: 3600 píxeles por lado
    tmp = pymupdf.open()
    try:
        pg = tmp.new_page(width=ancho, height=alto)
        centro = pymupdf.Point(ancho / 2, alto / 2)
        pg.insert_text(pymupdf.Point(centro.x - largo / 2, centro.y + tam * 0.3), texto, fontsize=tam,
                       color=color, morph=(centro, pymupdf.Matrix(angulo)), **fuente.args())
        pm = pg.get_pixmap(matrix=pymupdf.Matrix(k, k), alpha=True)     # fondo transparente
        f = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, pm.n).astype(np.float32)
        w_, h_ = pm.width, pm.height
    finally:
        tmp.close()
    # MuPDF guarda los píxeles ya multiplicados por su alfa: bajar la transparencia es multiplicar todo por ella
    f *= opacidad
    salida = np.clip(f + 0.5, 0, 255).astype(np.uint8)
    png = pymupdf.Pixmap(pymupdf.csRGB, w_, h_, salida.tobytes(), 1).tobytes("png")
    return png, w_ / k, h_ / k


NOMBRE_MEZCLA = "UnifMult"          # estado gráfico «multiplicar» que se añade a la hoja cuando hace falta
UMBRAL_DEBAJO_VISIBLE = 0.85        # si se ve menos de esta parte de la marca puesta debajo, se mezcla por encima


def _registrar_mezcla(doc, pagina):
    """Añade a los recursos de la hoja el estado gráfico «multiplicar» y conserva los que ya tenía."""
    gs = "<</Type/ExtGState/BM/Multiply>>"
    tipo, valor = doc.xref_get_key(pagina.xref, "Resources")
    if tipo == "xref":
        dueno, ruta = int(valor.split()[0]), ""
    elif tipo == "dict":
        dueno, ruta = pagina.xref, "Resources/"
    else:
        raise ArchivoInvalido("la hoja no tiene recursos gráficos donde poner la marca de agua")
    tipo2, valor2 = doc.xref_get_key(dueno, ruta + "ExtGState")
    if tipo2 == "null":
        doc.xref_set_key(dueno, ruta + "ExtGState", f"<</{NOMBRE_MEZCLA} {gs}>>")
    elif tipo2 == "xref":
        doc.xref_set_key(int(valor2.split()[0]), NOMBRE_MEZCLA, gs)
    else:
        doc.xref_set_key(dueno, ruta + "ExtGState/" + NOMBRE_MEZCLA, gs)


def _mezclar_ultimo_contenido(doc, pagina):
    """Lo último que se dibujó en la hoja se mezcla «multiplicando»: tiñe el fondo y nunca aclara el texto negro."""
    ultimo = pagina.get_contents()[-1]
    doc.update_stream(ultimo, b"q /" + NOMBRE_MEZCLA.encode() + b" gs\n" + doc.xref_stream(ultimo) + b"\nQ\n")


def _debajo_tapada(pagina, colocaciones, mascaras, dpi=36):
    """
    ¿Puesta DEBAJO del contenido, la marca quedaría tapada por la propia hoja? colocaciones: [(rectángulo visible, PNG)].
    Se dibuja la hoja sobre fondo transparente: donde pinta algo (también si pinta blanco: fondo de página, celdas
    rellenas, escaneos) lo que hay debajo no se ve. Si se ve menos de UMBRAL_DEBAJO_VISIBLE de la marca, hay que
    ponerla por encima con mezcla «multiplicar» (se ve, pero el texto negro sigue negro).
    mascaras: diccionario que se conserva durante todo el documento (decodificar el PNG de la marca en cada hoja
    costaba casi todo el tiempo); su clave es el contenido de la imagen, no id(): un id se reutiliza y daría otra máscara.
    """
    import numpy as np
    import cv2
    r = pagina.rect
    dpi = min(dpi, 1200 * 72 / max(r.width, r.height))
    k = dpi / 72
    pm = pagina.get_pixmap(dpi=dpi, alpha=True)
    pintado = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, pm.n)[:, :, 3] > 200
    alto, ancho = pintado.shape
    visible = total = 0.0
    for caja, datos in colocaciones:
        w, h = max(1, round(caja.width * k)), max(1, round(caja.height * k))
        clave = (len(datos), hash(datos), w, h)
        if clave not in mascaras:
            im = pymupdf.Pixmap(datos)
            alfa = np.frombuffer(im.samples, np.uint8).reshape(im.height, im.width, im.n)[:, :, 3].astype(np.float32) / 255
            mascaras[clave] = cv2.resize(alfa, (w, h), interpolation=cv2.INTER_AREA)
        x0, y0 = round((caja.x0 - r.x0) * k), round((caja.y0 - r.y0) * k)
        ax0, ay0, ax1, ay1 = max(0, x0), max(0, y0), min(ancho, x0 + w), min(alto, y0 + h)
        if ax1 <= ax0 or ay1 <= ay0:
            continue
        mascara = mascaras[clave][ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0]
        total += float(mascara.sum())
        visible += float(mascara[~pintado[ay0:ay1, ax0:ax1]].sum())
    return total > 0 and visible / total < UMBRAL_DEBAJO_VISIBLE


def marca_avanzada(doc, o):
    """
    o: tipo ("texto"|"imagen"), texto, imagen, tamano (pt, texto) / ancho_pct (imagen), opacidad (0-1), color,
       angulo (grados, + = hacia arriba), posicion (9 posiciones o "mosaico"), fuente, negrita, cursiva,
       encima (True/False), margen_mm, paginas ("" = todas),
       vectorial (False por omisión: el texto va como imagen con transparencia, que LibreOffice/Word respetan;
       True = texto de verdad, seleccionable, pero esos visores pueden mostrarlo sin transparencia).
    «Debajo» (encima=False): la marca va realmente debajo del contenido. Si la hoja tiene fondo blanco, celdas
    rellenas o es un escaneo, ahí no se vería nada: en esas hojas la marca se pone por encima con mezcla
    «multiplicar» (se ve con la transparencia pedida y el texto negro sigue negro).
    """
    paginas = _rango_paginas(o.get("paginas", ""), doc.page_count)
    opac = max(0.02, min(1.0, float(o.get("opacidad", 0.2))))
    angulo = float(o.get("angulo", 45 if o.get("diagonal", True) else 0))
    posicion = o.get("posicion", "centro-centro")
    encima = o.get("encima", True)
    margen = float(o.get("margen_mm", 10)) * MM
    imagen_xref = None
    vectorial = bool(o.get("vectorial", False))
    imagenes_texto = {}
    mascaras = {}                       # máscaras de la marca para _debajo_tapada, compartidas por todas las hojas
    for k in paginas:
        pagina = doc[k]
        r = pagina.rect
        if o.get("tipo", "texto") == "imagen":
            ruta = o.get("imagen")
            if not ruta or not os.path.isfile(ruta):
                raise ArchivoInvalido("no se encontró la imagen de la marca de agua")
            ancho = r.width * max(5, min(150, float(o.get("ancho_pct", 50)))) / 100
            datos, w, h = _png_marca(ruta, ancho * 2, opac, angulo)   # 2 px por punto: nítida al imprimir
            w, h = w / 2, h / 2
            cajas = [pymupdf.Rect(c.x - w / 2, c.y - h / 2, c.x + w / 2, c.y + h / 2)
                     for c in _centros(pagina, w, h, posicion, margen)]
            mezcla = not encima and _debajo_tapada(pagina, [(caja, datos) for caja in cajas], mascaras)
            if mezcla:
                _registrar_mezcla(doc, pagina)
            for caja in cajas:
                d = caja * pagina.derotation_matrix
                d.normalize()
                kw = dict(rotate=pagina.rotation, overlay=encima or mezcla, keep_proportion=False)
                if imagen_xref:
                    kw["xref"] = imagen_xref
                else:
                    kw["stream"] = datos
                imagen_xref = pagina.insert_image(d, **kw)
                if mezcla:
                    _mezclar_ultimo_contenido(doc, pagina)
            continue
        texto = (o.get("texto") or "").strip()
        if not texto:
            raise ArchivoInvalido("falta el texto de la marca de agua")
        fuente = _fuente_para(texto, o.get("fuente", "Helvetica (sin serifa)"), o.get("negrita", False),
                              o.get("cursiva", False))
        tam = float(o.get("tamano", 60))
        largo = fuente.largo(texto, tam)
        tope = r.width * (0.95 if posicion != "mosaico" else 0.6)
        if abs(angulo) % 180 > 1:   # girado: cabe en la diagonal de la hoja
            tope = (r.width ** 2 + r.height ** 2) ** 0.5 * 0.8 if posicion == "centro-centro" else tope
        if largo > tope:
            tam, largo = tam * tope / largo, tope
        giro = pymupdf.Matrix(angulo)
        ang_caja = abs(angulo) % 180
        rad = abs(ang_caja) * 3.14159265 / 180
        w_c = abs(largo * math.cos(rad)) + abs(tam * math.sin(rad))
        h_c = abs(largo * math.sin(rad)) + abs(tam * math.cos(rad))
        color = tuple(o.get("color", (0.75, 0.1, 0.1)))
        clave = (round(tam, 3), round(largo, 2))
        centros = _centros(pagina, w_c, h_c, posicion, margen, paso=(largo * 1.5, tam * 4))
        mezcla = False
        if not vectorial or not encima:      # (el texto vectorial «encima» no necesita la imagen)
            if clave not in imagenes_texto:                      # una sola imagen por tamaño de hoja
                imagenes_texto[clave] = [_png_texto(texto, fuente, tam, largo, color, opac, angulo), None]
            (datos, w, h), _ = imagenes_texto[clave]
            cajas = [pymupdf.Rect(c.x - w / 2, c.y - h / 2, c.x + w / 2, c.y + h / 2) for c in centros]
            mezcla = not encima and _debajo_tapada(pagina, [(caja, datos) for caja in cajas], mascaras)
        if mezcla:
            _registrar_mezcla(doc, pagina)
        for i, c in enumerate(centros):
            if vectorial:
                inicio = pymupdf.Point(c.x - largo / 2, c.y + tam * 0.3)
                pagina.insert_text(inicio * pagina.derotation_matrix, texto, fontsize=tam,
                                   color=color, fill_opacity=opac,
                                   stroke_opacity=opac, overlay=encima or mezcla,
                                   morph=(c * pagina.derotation_matrix, _giro_visible(pagina, angulo)),
                                   rotate=pagina.rotation, **fuente.args())
                if mezcla:
                    _mezclar_ultimo_contenido(doc, pagina)
                continue
            (datos, w, h), xref = imagenes_texto[clave]
            d = cajas[i] * pagina.derotation_matrix
            d.normalize()
            kw = dict(rotate=pagina.rotation, overlay=encima or mezcla, keep_proportion=False)
            if xref:
                kw["xref"] = xref
            else:
                kw["stream"] = datos
            imagenes_texto[clave][1] = pagina.insert_image(d, **kw)
            if mezcla:
                _mezclar_ultimo_contenido(doc, pagina)


def _giro_visible(pagina, angulo):
    """Matriz de giro del texto: ángulo positivo = sube hacia la derecha, como se ve en pantalla."""
    return pymupdf.Matrix(angulo)


def _centros(pagina, w, h, posicion, margen, paso=None):
    """Centros (coordenadas visibles) donde dibujar una marca de w × h."""
    r = pagina.rect
    if posicion == "mosaico":
        px, py = paso or (w * 1.6, h * 1.6)
        px, py = max(px, w * 1.1), max(py, h * 1.1)
        centros, fila, y = [], 0, r.y0 - py / 2
        while y < r.y1 + py:
            x = r.x0 - px / 2 + (px / 2 if fila % 2 else 0)
            while x < r.x1 + px:
                centros.append(pymupdf.Point(x, y))
                x += px
            y += py
            fila += 1
        return [c for c in centros if -px < c.x < r.x1 + px and -py < c.y < r.y1 + py]
    caja = _caja_en_hoja(pagina, w, h, posicion if posicion in POSICIONES_9 else "centro-centro",
                         0 if posicion == "centro-centro" else margen)
    return [pymupdf.Point((caja.x0 + caja.x1) / 2, (caja.y0 + caja.y1) / 2)]


# ============================================================================ RECORTAR
_OSCURO = re.compile(rb"[\x00-\xf3]")     # píxel que no es blanco (umbral 244 de 255)
_OSCURO_FIN = re.compile(rb"[\x00-\xf3][\xf4-\xff]*\Z")


def caja_contenido(pagina, dpi=60):
    """Rectángulo (coordenadas visibles) que encierra todo lo que no es blanco; None si está en blanco."""
    pix = pagina.get_pixmap(dpi=dpi, alpha=False, colorspace=pymupdf.csGRAY, annots=True)
    w, h, datos = pix.width, pix.height, pix.samples
    x0, x1, y0, y1 = w, -1, None, None
    for f in range(h):
        fila = datos[f * w:(f + 1) * w]
        a = _OSCURO.search(fila)
        if not a:
            continue
        y0 = f if y0 is None else y0
        y1 = f
        x0 = min(x0, a.start())
        x1 = max(x1, _OSCURO_FIN.search(fila).start())
    if y0 is None:
        return None
    k = pagina.rect.width / w
    return pymupdf.Rect(x0 * k, y0 * k, (x1 + 1) * k, (y1 + 1) * k) & pagina.rect


def _aplicar_recorte(pagina, visible):
    """Recorta a un rectángulo en coordenadas visibles (CropBox: no se borra nada, solo se oculta)."""
    visible = pymupdf.Rect(visible) & pagina.rect
    if visible.is_empty or visible.width < 10 or visible.height < 10:
        return False
    r = visible * pagina.derotation_matrix
    r.normalize()
    caja = pagina.cropbox
    r = pymupdf.Rect(r.x0 + caja.x0, r.y0 + caja.y0, r.x1 + caja.x0, r.y1 + caja.y0) & pagina.mediabox
    if r.is_empty:
        return False
    pagina.set_cropbox(r)
    return True


def recortar_documento(doc, opciones):
    """
    opciones: modo ("auto" | "manual"), margen_mm (auto), arriba/abajo/izquierda/derecha (mm, manual),
              paginas (texto "1-3, 5" o vacío = todas), igual (auto: mismo recorte en todas las páginas).
    Devuelve cuántas páginas se recortaron.
    """
    paginas = _rango_paginas(opciones.get("paginas", ""), doc.page_count)
    hechas = 0
    if opciones.get("modo", "auto") == "manual":
        a, b, i, d = (max(0.0, float(opciones.get(k, 0))) * MM for k in ("arriba", "abajo", "izquierda", "derecha"))
        for k in paginas:
            p = doc[k]
            r = p.rect
            if _aplicar_recorte(p, pymupdf.Rect(r.x0 + i, r.y0 + a, r.x1 - d, r.y1 - b)):
                hechas += 1
        return hechas
    margen = max(0.0, float(opciones.get("margen_mm", 5))) * MM
    cajas = {k: caja_contenido(doc[k]) for k in paginas}
    if opciones.get("igual", True):
        # mismo recorte para las páginas del mismo tamaño (así el documento queda parejo)
        por_tamano = {}
        for k, c in cajas.items():
            if c is not None:
                clave = (round(doc[k].rect.width), round(doc[k].rect.height))
                por_tamano[clave] = c | por_tamano[clave] if clave in por_tamano else pymupdf.Rect(c)
        for k in cajas:
            clave = (round(doc[k].rect.width), round(doc[k].rect.height))
            cajas[k] = por_tamano.get(clave)
    for k, c in cajas.items():
        if c is None:
            continue
        p = doc[k]
        if _aplicar_recorte(p, (c + (-margen, -margen, margen, margen)) & p.rect):
            hechas += 1
    return hechas


# ============================================================================ FORMULARIOS
TIPOS_CAMPO = {pymupdf.PDF_WIDGET_TYPE_TEXT: "texto", pymupdf.PDF_WIDGET_TYPE_CHECKBOX: "casilla",
               pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON: "opcion", pymupdf.PDF_WIDGET_TYPE_COMBOBOX: "lista",
               pymupdf.PDF_WIDGET_TYPE_LISTBOX: "lista", pymupdf.PDF_WIDGET_TYPE_SIGNATURE: "firma",
               pymupdf.PDF_WIDGET_TYPE_BUTTON: "boton"}


def campos_formulario(doc):
    """Campos que se pueden rellenar: [{xref, pagina, nombre, tipo, valor, opciones, solo_lectura, estado_si}]."""
    campos = []
    for k, p in enumerate(doc):
        for w in p.widgets():
            tipo = TIPOS_CAMPO.get(w.field_type, "otro")
            if tipo in ("boton", "firma", "otro"):
                continue
            estado_si = None
            if tipo in ("casilla", "opcion"):
                try:
                    estado_si = w.on_state()
                except Exception:
                    estado_si = "Yes"
            valor = w.field_value
            if tipo in ("casilla", "opcion"):
                valor = valor not in (None, False, "", "Off") and str(valor) != "Off"
            campos.append({"xref": w.xref, "pagina": k, "nombre": w.field_name or f"campo_{len(campos) + 1}",
                           "etiqueta": w.field_label or "", "tipo": tipo, "valor": valor,
                           "opciones": list(w.choice_values or []) if tipo == "lista" else [],
                           "solo_lectura": bool(w.field_flags & pymupdf.PDF_FIELD_IS_READ_ONLY),
                           "estado_si": estado_si})
    return campos


def rellenar_formulario(doc, valores):
    """valores: {xref: texto | True/False}. Devuelve cuántos campos cambiaron."""
    cambiados = 0
    for p in doc:
        for w in p.widgets():
            if w.xref not in valores:
                continue
            v = valores[w.xref]
            tipo = TIPOS_CAMPO.get(w.field_type)
            if tipo in ("casilla", "opcion"):
                actual = w.field_value not in (None, False, "", "Off")
                if bool(v) == actual:
                    continue
                w.field_value = w.on_state() if v else "Off"
                if tipo == "casilla":
                    w.field_value = bool(v)
            else:
                if str(v) == str(w.field_value or ""):
                    continue
                w.field_value = str(v)
            w.update()
            cambiados += 1
    return cambiados


def aplanar_formulario(doc):
    """Convierte los campos en contenido fijo (se ven igual, ya no se editan). Devuelve cuántos había."""
    n = sum(1 for p in doc for _ in p.widgets())
    if n:
        doc.bake(annots=False, widgets=True)
    return n


def _nombre_campo(texto, usados, defecto):
    t = unicodedata.normalize("NFKC", texto or "").strip().strip(":·.-_ ").strip()
    t = re.sub(r"\s+", " ", t)[:40] or defecto
    nombre, k = t, 2
    while nombre.lower() in usados:
        nombre, k = f"{t} {k}", k + 1
    usados.add(nombre.lower())
    return nombre


def _libre(rect, ocupados, tolerancia=0.3):
    for o in ocupados:
        inter = rect & o
        if not inter.is_empty and inter.get_area() > tolerancia * min(rect.get_area(), o.get_area()):
            return False
    return True


def _texto_en(palabras, rect):
    return [w for w in palabras if pymupdf.Rect(w[:4]).intersects(rect)]


def _etiqueta_derecha(palabras, r, maximo=4):
    """Texto que acompaña a una casilla (a su derecha, en la misma línea)."""
    linea = sorted((w for w in palabras if w[0] >= r.x1 - 1 and w[1] < r.y1 and w[3] > r.y0), key=lambda w: w[0])
    texto, fin = [], r.x1
    for w in linea[:maximo]:
        if w[0] - fin > 18:
            break
        texto.append(w[4])
        fin = w[2]
    return " ".join(texto)


def detectar_campos_pagina(pagina):
    """
    Busca dónde se debería escribir: líneas «______», puntos «.......», líneas dibujadas con su etiqueta,
    cuadraditos para marcar y celdas vacías de tablas. Devuelve [(tipo, rect, etiqueta)] en coordenadas
    de la página sin girar.
    """
    hallados = []
    palabras = pagina.get_text("words")
    # 1) guiones bajos o puntos seguidos en el texto
    for bloque in pagina.get_text("rawdict").get("blocks", []):
        for linea in bloque.get("lines", []):
            chars = [c for s in linea.get("spans", []) for c in s.get("chars", [])]
            k = 0
            while k < len(chars):
                c = chars[k]["c"]
                if c in "_….":
                    j = k
                    while j + 1 < len(chars) and chars[j + 1]["c"] == c:
                        j += 1
                    largo = j - k + 1
                    if (c == "_" and largo >= 4) or (c == "." and largo >= 6) or (c == "…" and largo >= 3):
                        r = pymupdf.Rect(chars[k]["bbox"]) | pymupdf.Rect(chars[j]["bbox"])
                        alto = max(12.0, r.height * 1.15)
                        base = r.y1 if c == "_" else r.y1 - r.height * 0.15
                        campo = pymupdf.Rect(r.x0, base - alto, r.x1, base + 1)
                        etiqueta = "".join(ch["c"] for ch in chars[max(0, k - 40):k]).split("_")[-1].strip()
                        hallados.append(("texto", campo, etiqueta))
                    k = j + 1
                else:
                    k += 1
    # 2) líneas horizontales dibujadas (con una etiqueta al lado o debajo, y vacías encima)
    dibujos = pagina.get_drawings()
    verticales, horizontales, cuadros = [], [], []
    for d in dibujos:
        for it in d.get("items", []):
            if it[0] == "l":
                a, b = it[1], it[2]
                if abs(a.y - b.y) < 0.8 and abs(a.x - b.x) >= 40:
                    horizontales.append((min(a.x, b.x), max(a.x, b.x), (a.y + b.y) / 2))
                elif abs(a.x - b.x) < 0.8 and abs(a.y - b.y) > 3:
                    verticales.append((a.x, min(a.y, b.y), max(a.y, b.y)))
            elif it[0] == "re":
                r = pymupdf.Rect(it[1])
                if r.height <= 1.6 and r.width >= 40 and d.get("fill") is not None:
                    horizontales.append((r.x0, r.x1, (r.y0 + r.y1) / 2))
                elif 6 <= r.width <= 22 and abs(r.width - r.height) <= 2.5:
                    cuadros.append(r)
                elif r.width > 3 and r.height > 3:
                    verticales += [(r.x0, r.y0, r.y1), (r.x1, r.y0, r.y1)]
    ancho_hoja = pagina.rect.width
    for x0, x1, y in horizontales:
        if any(abs(vx - x0) < 2.5 or abs(vx - x1) < 2.5 for vx, vy0, vy1 in verticales if vy0 - 2 <= y <= vy1 + 2):
            continue   # es borde de una tabla o de un recuadro
        encima = pymupdf.Rect(x0 + 1, y - 13, x1 - 1, y - 0.8)
        if _texto_en(palabras, encima):
            continue   # ya tiene algo escrito (o es un subrayado)
        izq = [w for w in palabras if w[2] <= x0 + 4 and w[2] >= x0 - 160 and w[1] < y + 2 and w[3] > y - 16]
        debajo = [w for w in palabras if w[1] >= y and w[1] <= y + 14 and w[0] < x1 and w[2] > x0]
        if not izq and not debajo:
            continue
        if not izq and (x1 - x0) > ancho_hoja * 0.7:
            continue   # separador de página
        etiqueta = " ".join(w[4] for w in sorted(izq, key=lambda w: w[0])[-4:]) if izq else \
            " ".join(w[4] for w in sorted(debajo, key=lambda w: w[0])[:4])
        hallados.append(("texto", pymupdf.Rect(x0, y - 15, x1, y - 0.5), etiqueta))
    # 3) cuadraditos para marcar (dibujados o con un carácter ☐)
    for r in cuadros:
        if _texto_en(palabras, r + (1, 1, -1, -1)):
            continue
        hallados.append(("casilla", r, _etiqueta_derecha(palabras, r)))
    for w in palabras:
        for ch_i, ch in enumerate(w[4]):
            if ch in "☐□❑❒▢":
                ancho = (w[2] - w[0]) / max(1, len(w[4]))
                r = pymupdf.Rect(w[0] + ch_i * ancho, w[1], w[0] + (ch_i + 1) * ancho, w[3])
                lado = max(r.width, r.height * 0.75)
                c = pymupdf.Rect(r.x0, (r.y0 + r.y1 - lado) / 2, r.x0 + lado, (r.y0 + r.y1 + lado) / 2)
                hallados.append(("casilla", c, _etiqueta_derecha(palabras, c)))
    # 4) celdas vacías de tablas con su etiqueta a la izquierda o arriba
    try:
        tablas = pagina.find_tables().tables
    except Exception:
        tablas = []
    for t in tablas:
        try:
            contenido = t.extract()
            filas = t.rows
        except Exception:
            continue
        if not filas:
            continue
        encabezado = contenido[0] if contenido else []
        for fi, fila in enumerate(filas):
            for ci, celda in enumerate(fila.cells):
                if celda is None:
                    continue
                texto = (contenido[fi][ci] if fi < len(contenido) and ci < len(contenido[fi]) else "") or ""
                if texto.strip():
                    continue
                r = pymupdf.Rect(celda)
                if r.width < 15 or r.height < 8:
                    continue
                izquierda = next((contenido[fi][j] for j in range(ci - 1, -1, -1)
                                  if contenido[fi][j] and contenido[fi][j].strip()), "")
                arriba = encabezado[ci] if fi > 0 and ci < len(encabezado) and encabezado[ci] else ""
                etiqueta = (izquierda or arriba or "").replace("\n", " ").strip()
                if not etiqueta:
                    continue
                hallados.append(("texto", r + (1.5, 1.5, -1.5, -1.5), etiqueta))
    return hallados


def crear_campos(doc, resaltar=False, trabajo=None, nombre=""):
    """Detecta y crea los campos rellenables. Devuelve {"texto": n, "casilla": n}."""
    usados = {(w.field_name or "").lower() for p in doc for w in p.widgets()}
    cuenta = Counter()
    for k, p in enumerate(doc):
        if trabajo:
            trabajo.revisar()
            trabajo.progreso(k / max(1, doc.page_count), f"{nombre}: buscando campos en la página {k + 1}")
        ocupados = [pymupdf.Rect(w.rect) for w in p.widgets()]
        giro = p.rotation_matrix
        for tipo, rect, etiqueta in detectar_campos_pagina(p):
            if not _libre(rect, ocupados):
                continue
            ocupados.append(pymupdf.Rect(rect))
            w = pymupdf.Widget()
            visible = rect * giro   # los widgets se ubican en coordenadas visibles
            visible.normalize()
            w.rect = visible
            w.field_name = _nombre_campo(etiqueta, usados, f"campo {sum(cuenta.values()) + 1}")
            w.field_label = etiqueta[:60]
            w.border_width = 0
            w.border_color = None
            w.fill_color = (0.86, 0.92, 1.0) if resaltar else None
            if tipo == "casilla":
                w.field_type = pymupdf.PDF_WIDGET_TYPE_CHECKBOX
                w.field_value = False
            else:
                w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
                w.text_font = "Helv"
                w.text_fontsize = round(min(11, max(7, rect.height * 0.62)), 1)
                w.field_value = ""
            p.add_widget(w)
            cuenta[tipo] += 1
    return cuenta


# ============================================================================ HTML a PDF
TAMANOS_PAPEL = {"A4": "a4", "Carta": "letter", "Oficio": "legal", "A3": "a3"}
_CSS_BASE = "body { font-family: sans-serif; } img { max-width: 100%; } pre { white-space: pre-wrap; }"


def es_direccion_web(texto):
    t = (texto or "").strip()
    return bool(re.match(r"^(https?://|www\.)\S+$", t, re.I) or re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", t))


def _decodificar(datos, charset=None):
    meta = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", datos[:4000], re.I)
    for cs in (charset, meta.group(1).decode("ascii", "ignore") if meta else None, "utf-8"):
        if not cs:
            continue
        try:
            return datos.decode(cs)
        except (LookupError, UnicodeDecodeError):
            continue
    return datos.decode("cp1252", "replace")


def _bajar(url, limite=25 * 1024 * 1024, tiempo=25, bloquear_privados=False):
    """Baja UNA dirección http/https (nada de file://, ftp://…), con límite de tamaño."""
    partes = urllib.parse.urlparse(url)
    if partes.scheme.lower() not in ("http", "https") or not partes.hostname:
        raise ArchivoInvalido("solo se pueden abrir direcciones web http:// o https://")
    if bloquear_privados and m.host_es_privado(partes.hostname):
        raise ArchivoInvalido("esa dirección apunta a una red interna")
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) UnificadorPDF",
        "Accept": "text/html,application/xhtml+xml,image/*,*/*;q=0.8", "Accept-Language": "es,en;q=0.8"})
    with m.abridor_web(bloquear_privados=bloquear_privados).open(req, timeout=tiempo) as r:
        datos = r.read(limite + 1)
        if len(datos) > limite:
            raise ArchivoInvalido("la página es demasiado grande")
        return datos, r.geturl(), r.headers.get_content_charset(), r.headers.get_content_type()


_RE_RECURSO = re.compile(r"""(<img\b[^>]*?\bsrc\s*=\s*|<link\b[^>]*?\bhref\s*=\s*)(["'])(.*?)\2""", re.I | re.S)


def descargar_pagina(url, carpeta, trabajo=None):
    """Baja la página y sus imágenes y hojas de estilo a «carpeta». Devuelve (html, titulo, faltaron)."""
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    try:
        datos, final, charset, tipo = _bajar(url)
    except ArchivoInvalido:
        raise
    except Exception as e:
        raise ArchivoInvalido(f"no se pudo abrir la dirección ({getattr(e, 'reason', e)})")
    if tipo and "html" not in tipo and "xml" not in tipo:
        raise ArchivoInvalido(f"la dirección no es una página web (es {tipo})")
    html = _decodificar(datos, charset)
    base = re.search(r"<base\s[^>]*href=[\"']([^\"']+)", html, re.I)
    final = urllib.parse.urljoin(final, base.group(1)) if base else final
    recursos, faltaron, total_bytes = {}, 0, 0
    # Una página de internet no debe poder hacer que el programa mire tu red interna (router, impresoras…);
    # si la página que TÚ escribiste ya es de tu red, sus imágenes sí se permiten.
    desde_red_interna = bool(urllib.parse.urlparse(final).hostname and m.host_es_privado(urllib.parse.urlparse(final).hostname))

    def local(ref, es_css):
        nonlocal faltaron, total_bytes
        ref = ref.strip().replace("&amp;", "&")
        if not ref or ref.startswith(("data:", "javascript:", "#")) or len(recursos) >= 150:
            return None
        absoluta = urllib.parse.urljoin(final, ref)
        if absoluta in recursos:
            return recursos[absoluta]
        try:
            if trabajo:
                trabajo.revisar()
            contenido, _, cs, _tipo = _bajar(absoluta, limite=8 * 1024 * 1024, tiempo=15,
                                            bloquear_privados=not desde_red_interna)
            total_bytes += len(contenido)
            if total_bytes > 60 * 1024 * 1024:
                raise ValueError("demasiado")
            ext = os.path.splitext(urllib.parse.urlparse(absoluta).path)[1].lower()[:6]
            ext = ext if re.fullmatch(r"\.\w{1,5}", ext or "") else (".css" if es_css else ".img")
            archivo = f"r{len(recursos) + 1:03d}{ext}"
            if es_css:
                css = _decodificar(contenido, cs)
                css = re.sub(r"@import[^;]+;", "", css)
                contenido = css.encode("utf-8")
            with open(os.path.join(carpeta, archivo), "wb") as f:
                f.write(contenido)
            recursos[absoluta] = archivo
            return archivo
        except Exception:
            faltaron += 1
            recursos[absoluta] = None
            return None

    def cambiar(mt):
        etiqueta = mt.group(1).lower()
        es_link = etiqueta.startswith("<link")
        if es_link:
            entero = html[mt.start():html.find(">", mt.end()) + 1]
            if not re.search(r"rel\s*=\s*[\"']?[^\"'>]*stylesheet", entero, re.I):
                return mt.group(0)
        nuevo = local(mt.group(3), es_link)
        return f"{mt.group(1)}{mt.group(2)}{nuevo or mt.group(3)}{mt.group(2)}"
    html = _RE_RECURSO.sub(cambiar, html)
    titulo = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    titulo = re.sub(r"\s+", " ", titulo.group(1)).strip() if titulo else urllib.parse.urlparse(final).netloc
    return html, titulo, faltaron


def html_a_pdf(origen, destino, tamano="A4", horizontal=False, margen_mm=15, trabajo=None):
    """Convierte un archivo .html (o una dirección web) en PDF con enlaces. Devuelve {paginas, titulo, faltaron}."""
    tmp = None
    try:
        if es_direccion_web(origen) and not os.path.isfile(origen):
            tmp = tempfile.mkdtemp(prefix="web_")
            if trabajo:
                trabajo.progreso(0.05, "Descargando la página web…")
            html, titulo, faltaron = descargar_pagina(origen, tmp, trabajo)
            carpeta = tmp
        else:
            with open(origen, "rb") as f:
                html = _decodificar(f.read())
            carpeta = os.path.dirname(os.path.abspath(origen))
            titulo = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
            titulo = re.sub(r"\s+", " ", titulo.group(1)).strip() if titulo else os.path.basename(origen)
            faltaron = 0
        # sin programas (JavaScript) ni marcos: solo lo que se ve
        html = re.sub(r"(?is)<script\b.*?</script\s*>", "", html)
        html = re.sub(r"(?is)<(iframe|video|audio|object|embed)\b.*?(</\1\s*>|/>)", "", html)
        if trabajo:
            trabajo.progreso(0.5, "Armando las páginas…")
        hoja = pymupdf.paper_rect(TAMANOS_PAPEL.get(tamano, "a4") + ("-l" if horizontal else ""))
        mg = max(0, float(margen_mm)) * MM
        donde = hoja + (mg, mg, -mg, -mg)
        try:
            historia = pymupdf.Story(html=html, user_css=_CSS_BASE, archive=carpeta)
        except Exception as e:
            raise ArchivoInvalido(f"no se pudo leer el HTML ({e})")

        def cajas(_n, _lleno):
            return hoja, donde, None
        doc = historia.write_with_links(cajas)
        try:
            if doc.page_count == 0:
                raise ArchivoInvalido("la página no tiene contenido que se pueda imprimir")
            doc.set_metadata({"title": titulo[:200], "creator": "Unificador PDF"})
            doc.save(destino + ".tmp", garbage=3, deflate=True)
            paginas = doc.page_count
        finally:
            doc.close()
        m.reemplazar_archivo(destino + ".tmp", destino)
        return {"paginas": paginas, "titulo": titulo, "faltaron": faltaron}
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def nombre_para_web(direccion):
    p = urllib.parse.urlparse(direccion if "://" in direccion else "https://" + direccion)
    texto = (p.netloc + p.path).strip("/").replace("www.", "")
    texto = re.sub(r"[^\w.-]+", "_", texto)[:60].strip("_.") or "pagina_web"
    return texto
