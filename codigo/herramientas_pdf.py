# -*- coding: utf-8 -*-
"""
Herramientas extra (sin internet salvo la descarga única del modelo de traducción):
  reparar · OCR · censurar · comparar · PDF a Markdown · resumir · traducir
Las funciones reciben documentos ya abiertos o rutas; motor_pdf.ejecutar_herramienta las llama.
"""

import difflib
import html
import json
import math
import os
import re
import shutil
import tempfile
import unicodedata
import hashlib
import zipfile
from collections import Counter

import motor_pdf as m
from motor_pdf import ArchivoInvalido, pymupdf

CARPETA_APP = os.path.dirname(os.path.abspath(__file__))
# El motor de traducción usa OpenMP de Intel: fijar hilos a núcleos falla en algunos equipos (y en Wine).
os.environ.setdefault("KMP_AFFINITY", "disabled")
os.environ.setdefault("KMP_WARNINGS", "0")


def _sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


# ============================================================================ REPARAR
def reparar_pdf(ruta, destino):
    """
    Recupera lo que se pueda de un PDF dañado y lo guarda limpio en «destino».
    Devuelve {"paginas", "perdidas", "acciones"}.
    """
    with open(ruta, "rb") as f:
        datos = f.read()
    if not datos:
        raise ArchivoInvalido("el archivo está vacío (0 bytes): no hay nada que recuperar")
    acciones = []
    inicio = datos.find(b"%PDF-")
    if inicio > 0:
        datos = datos[inicio:]
        acciones.append(f"se quitaron {inicio} bytes extraños al inicio")
    elif inicio < 0:
        if b" obj" not in datos[:2_000_000]:
            raise ArchivoInvalido("no es un PDF o está totalmente dañado: no se encontró nada recuperable")
        datos = b"%PDF-1.7\n" + datos
        acciones.append("se reconstruyó el encabezado")
    pymupdf.TOOLS.reset_mupdf_warnings()
    pymupdf.TOOLS.mupdf_display_errors(False)   # los avisos internos de MuPDF no ensucian el registro
    pymupdf.TOOLS.mupdf_display_warnings(False)
    try:
        doc = pymupdf.open("pdf", datos)
    except Exception:
        pymupdf.TOOLS.mupdf_display_errors(True)
        raise ArchivoInvalido("está demasiado dañado: no se pudo recuperar nada")
    try:
        if doc.needs_pass:
            raise ArchivoInvalido("tiene contraseña: quítala primero con «Quitar contraseña»")
        if doc.is_repaired:
            acciones.append("se reconstruyó el índice interno del archivo")
        # Árbol de páginas roto: se vuelve a armar con todas las páginas que existan en el archivo
        objetos_pagina = []
        for x in range(1, doc.xref_length()):
            try:
                if doc.xref_get_key(x, "Type") == ("name", "/Page"):
                    objetos_pagina.append(x)
            except Exception:
                pass
        if doc.page_count < len(objetos_pagina):
            antes = doc.page_count
            raiz = doc.pdf_catalog()
            tipo, valor = doc.xref_get_key(raiz, "Pages")
            paginas_xref = int(valor.split()[0]) if tipo == "xref" else 0
            if not paginas_xref or doc.xref_get_key(paginas_xref, "Type")[1] not in ("/Pages", "null"):
                paginas_xref = doc.get_new_xref()
                doc.update_object(paginas_xref, "<< /Type /Pages >>")
                doc.xref_set_key(raiz, "Pages", f"{paginas_xref} 0 R")
            doc.xref_set_key(paginas_xref, "Type", "/Pages")
            doc.xref_set_key(paginas_xref, "Kids", "[" + " ".join(f"{x} 0 R" for x in objetos_pagina) + "]")
            doc.xref_set_key(paginas_xref, "Count", str(len(objetos_pagina)))
            for x in objetos_pagina:
                doc.xref_set_key(x, "Parent", f"{paginas_xref} 0 R")
                if doc.xref_get_key(x, "MediaBox")[0] == "null":
                    doc.xref_set_key(x, "MediaBox", "[0 0 595 842]")
            arreglado = doc.tobytes()
            doc.close()
            doc = pymupdf.open("pdf", arreglado)
            acciones.append(f"se rearmó la lista de páginas ({antes} → {doc.page_count})")
        if doc.page_count == 0:
            raise ArchivoInvalido("no quedó ninguna página legible")
        # Se revisa cada página; las ilegibles se quitan y TODO lo demás se conserva tal cual
        # (marcadores, enlaces, notas, formularios, adjuntos y metadatos)
        perdidas = []
        for i in range(doc.page_count):
            try:
                pagina = doc[i]
                pagina.get_text()
                pagina.get_pixmap(matrix=pymupdf.Matrix(0.1, 0.1))
            except Exception:
                perdidas.append(i + 1)
        if len(perdidas) == doc.page_count:
            raise ArchivoInvalido("ninguna página se pudo leer")
        nuevo = doc
        if perdidas:
            try:
                doc.select([i for i in range(doc.page_count) if i + 1 not in perdidas])
            except Exception:   # si ni siquiera se puede reordenar, se copian las páginas buenas una a una
                nuevo = pymupdf.open()
                for i in range(doc.page_count):
                    if i + 1 not in perdidas:
                        try:
                            nuevo.insert_pdf(doc, from_page=i, to_page=i)
                        except Exception:
                            pass
                m.copiar_adjuntos(m.adjuntos_de(doc), nuevo)
                m.copiar_metadatos(doc, nuevo)
        if pymupdf.TOOLS.mupdf_warnings():
            acciones.append("se corrigieron errores internos de contenido")
        tmp = destino + ".tmp"
        try:
            nuevo.save(tmp, garbage=3, deflate=True, clean=True)
        except Exception:
            nuevo.save(tmp, garbage=3, deflate=True)
        paginas = nuevo.page_count
        if nuevo is not doc:
            nuevo.close()
        m.reemplazar_archivo(tmp, destino)
        return {"paginas": paginas, "perdidas": perdidas, "acciones": acciones}
    finally:
        doc.close()
        pymupdf.TOOLS.reset_mupdf_warnings()
        pymupdf.TOOLS.mupdf_display_errors(True)


# ============================================================================ OCR
IDIOMAS_OCR = {"spa+eng": "Español + inglés", "spa": "Español", "eng": "Inglés"}


def carpeta_tessdata(precision="alta"):
    """Carpeta con los datos de reconocimiento (incluidos con el programa)."""
    for sub in (("alta", "rapida") if precision == "alta" else ("rapida", "alta")):
        c = os.path.join(CARPETA_APP, "tessdata", sub)
        if os.path.isfile(os.path.join(c, "spa.traineddata")):
            return c
    try:
        c = pymupdf.get_tessdata()
        if c and os.path.isdir(c):
            return c
    except Exception:
        pass
    raise ArchivoInvalido("faltan los datos de reconocimiento de texto (carpeta «tessdata»)")


_PALABRA = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{3,}")
_VOCALES = set("aeiouáéíóúüAEIOUÁÉÍÓÚÜyY")


def _puntaje_texto(texto):
    """Qué tan «legible» salió un reconocimiento: palabras reales y números limpios suman; las mezclas
    raras de letras, números y signos (lo que sale al leer una página de costado) restan."""
    paradas = _PARADAS["es"] | _PARADAS["en"]
    fichas = [w.strip(".,:;()¿?¡!\"'«»-") for w in texto.split()]
    fichas = [w for w in fichas if w]
    alfa = [w for w in fichas if re.fullmatch(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", w) and len(w) >= 2
            and any(c in _VOCALES for c in w)]
    numeros = [w for w in fichas if re.fullmatch(r"\d+(?:[.,]\d+)*%?", w)]
    sucias = len(fichas) - len(alfa) - len(numeros)
    vacias = sum(1 for w in alfa if _sin_tildes(w.lower()) in paradas)
    return 3 * vacias + len(alfa) + 0.5 * len(numeros) - 2 * sucias


def _ocr_bytes(pix, idioma, tessdata):
    return pix.pdfocr_tobytes(compress=True, language=idioma, tessdata=tessdata)


def texto_danado(texto):
    """El texto de la página existe pero sale como basura al copiarlo (fuentes mal codificadas)."""
    fichas = texto.split()
    return len(fichas) >= 5 and _puntaje_texto(texto) < 0.25 * len(fichas)


def necesita_ocr(pagina):
    """Página escaneada: casi sin texto pero con imágenes."""
    if len(pagina.get_text().strip()) >= 40:
        return False
    return bool(pagina.get_images(full=False)) or bool(pagina.get_drawings())


def enderezar(pagina, idioma, tessdata_rapida):
    """Si la página está de costado o al revés, la gira para que se lea derecha. Devuelve los grados."""
    z = 110 / 72

    def puntaje(giro):
        pix = pagina.get_pixmap(matrix=pymupdf.Matrix(z, z).prerotate(giro), alpha=False)
        d = pymupdf.open("pdf", _ocr_bytes(pix, idioma, tessdata_rapida))
        try:
            return _puntaje_texto(d[0].get_text())
        finally:
            d.close()

    base = puntaje(0)
    if base >= 20:
        return 0
    mejor, giro = base, 0
    for g in (90, 270, 180):
        p = puntaje(g)
        if p > mejor:
            mejor, giro = p, g
    if giro and mejor >= 6 and mejor >= base + 10:
        pagina.set_rotation((pagina.rotation + giro) % 360)
        return giro
    return 0


def ocr_pagina(pagina, idioma, tessdata, dpi=300):
    """Agrega una capa de texto invisible (seleccionable y buscable) SIN tocar la imagen original."""
    pix = pagina.get_pixmap(dpi=dpi, alpha=False)
    ocr = pymupdf.open("pdf", _ocr_bytes(pix, idioma, tessdata))
    try:
        op = ocr[0]
        palabras = len(op.get_text("words"))
        if not palabras:
            return 0
        op.add_redact_annot(op.rect)   # se quita la imagen de la página de OCR: solo queda el texto
        op.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                            text=pymupdf.PDF_REDACT_TEXT_NONE)
        destino = pagina.rect * pagina.derotation_matrix
        destino.normalize()
        pagina.show_pdf_page(destino, ocr, 0, rotate=pagina.rotation)
        return palabras
    finally:
        ocr.close()


def ocr_documento(doc, opciones, trabajo=None, nombre=""):
    """Devuelve {"paginas_ocr", "palabras", "enderezadas"}."""
    idioma = opciones.get("idioma", "spa+eng")
    tessdata = carpeta_tessdata(opciones.get("precision", "alta"))
    rapida = carpeta_tessdata("rapida")
    todas = opciones.get("todas", False)
    total, hechas, palabras, enderezadas = doc.page_count, 0, 0, []
    for i, pagina in enumerate(doc):
        if trabajo:
            trabajo.revisar()
            trabajo.progreso(i / total, f"{nombre}: reconociendo texto, página {i + 1} de {total}")
        if not necesita_ocr(pagina):
            if not (todas and texto_danado(pagina.get_text())):
                continue   # una página con texto correcto NUNCA se toca
            # su texto sale como basura al copiarlo: se quita SOLO ese texto y se reconoce de nuevo
            pagina.add_redact_annot(pagina.rect * pagina.derotation_matrix, fill=False)
            pagina.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                                    graphics=pymupdf.PDF_REDACT_LINE_ART_NONE, text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        if opciones.get("enderezar", True) and enderezar(pagina, idioma, rapida):
            enderezadas.append(i + 1)
        palabras += ocr_pagina(pagina, idioma, tessdata)
        hechas += 1
    return {"paginas_ocr": hechas, "palabras": palabras, "enderezadas": enderezadas}


# ============================================================================ CENSURAR
PATRONES_CENSURA = {
    "correos": ("Correos electrónicos", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "telefonos": ("Teléfonos", r"(?<![\d\w.,])(?:\+?51[\s.-]?)?9\d{2}[\s.-]?\d{3}[\s.-]?\d{3}(?![\d]|[.,]\d)"
                                r"|\(0?\d{1,2}\)[\s.-]?\d{3}[\s.-]?\d{3,4}(?![\d]|[.,]\d)"
                                r"|(?<![\d\w.,])0\d{1,2}[\s-]\d{3}[\s-]?\d{3,4}(?![\d]|[.,]\d)"),
    "dni": ("DNI (8 dígitos)", r"(?<![\d\w.,/-])\d{8}(?![\d\w]|[.,]\d)"),
    "ruc": ("RUC (11 dígitos)", r"(?<![\d\w])(?:10|15|17|20)\d{9}(?![\d\w])"),
    "tarjetas": ("Números de tarjeta", r"(?<![\d])(?:\d[ -]?){12,18}\d(?![\d])"),
}


def _luhn(numero):
    digitos = [int(c) for c in numero if c.isdigit()]
    if not 13 <= len(digitos) <= 19:
        return False
    total = 0
    for i, dgt in enumerate(reversed(digitos)):
        if i % 2:
            dgt *= 2
            if dgt > 9:
                dgt -= 9
        total += dgt
    return total % 10 == 0


def buscar_para_censurar(pagina, terminos, patrones):
    """Rectángulos (coordenadas de la página sin girar) de todo lo que se debe censurar."""
    rects = []
    texto = pagina.get_text()
    if terminos:
        palabras = pagina.get_text("words", sort=True)
        claves = [_norm_palabra(w[4]) for w in palabras]
        for t in terminos:
            buscado = [_norm_palabra(x) for x in t.split() if _norm_palabra(x)]
            if not buscado:
                continue
            n = len(buscado)
            for i in range(len(claves) - n + 1):   # solo palabras completas: «Ana» no toca «Mariana»
                if claves[i:i + n] == buscado:
                    grupo = []   # una caja por renglón para cada coincidencia
                    for w in palabras[i:i + n]:
                        r = pymupdf.Rect(w[:4])
                        if grupo and abs(grupo[-1].y0 - r.y0) < r.height * 0.5:
                            grupo[-1] |= r
                        else:
                            grupo.append(r)
                    rects += grupo
    for clave in patrones:
        for coincidencia in set(re.findall(PATRONES_CENSURA[clave][1], texto)):
            if clave == "tarjetas" and not _luhn(coincidencia):
                continue
            rects += pagina.search_for(coincidencia.strip())
    return rects


def _color_de_relleno(valor):
    """Color (r, g, b) de 0 a 1 para los recuadros de «Censurar». Con cualquier valor raro devuelve NEGRO: ante la
    duda el dato nunca debe quedar a la vista."""
    negro = (0.0, 0.0, 0.0)
    if isinstance(valor, (str, bytes)) or not hasattr(valor, "__iter__"):
        return negro
    try:
        r, g, b = (float(c) for c in valor)
    except (TypeError, ValueError):
        return negro
    return (r, g, b) if all(0.0 <= c <= 1.0 for c in (r, g, b)) else negro


def censurar_pagina(pagina, rects, relleno=(0, 0, 0)):
    """Borra de verdad las letras y lo que haya debajo, y pone recuadros del color pedido (negros si no se pide otro;
    las líneas se conservan). Con blanco no se nota que hubo algo, pero el dato se elimina igual."""
    if not rects:
        return 0
    relleno = _color_de_relleno(relleno)
    zonas = [pymupdf.Rect(r) for r in rects]
    puntos = []
    for bloque in pagina.get_text("rawdict").get("blocks", []):
        for linea in bloque.get("lines", []):
            for span in linea.get("spans", []):
                for c in span.get("chars", []):
                    b = pymupdf.Rect(c["bbox"])
                    centro = pymupdf.Point((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2)
                    if any(centro in z for z in zonas):
                        puntos.append(centro)
    for c in puntos:
        pagina.add_redact_annot(pymupdf.Rect(c.x - 0.15, c.y - 0.15, c.x + 0.15, c.y + 0.15), fill=False)
    if puntos:
        pagina.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                                text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    for z in zonas:
        pagina.add_redact_annot(z + (-0.5, -0.5, 0.5, 0.5), fill=relleno)
    pagina.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                            text=pymupdf.PDF_REDACT_TEXT_NONE)
    return len(zonas)


def censurar_documento(doc, opciones):
    terminos = [t for t in re.split(r"[\n;]+", opciones.get("terminos", "")) if t.strip()]
    patrones = [p for p in opciones.get("patrones", []) if p in PATRONES_CENSURA]
    relleno = _color_de_relleno(opciones.get("relleno"))
    total = 0
    for pagina in doc:
        total += censurar_pagina(pagina, buscar_para_censurar(pagina, terminos, patrones), relleno)
    if opciones.get("metadatos", True):
        doc.set_metadata({})
        try:
            doc.del_xml_metadata()
        except Exception:
            pass
    return total


# ============================================================================ COMPARAR
def _norm_palabra(w):
    return _sin_tildes(w.lower()).strip(".,;:()[]¿?¡!\"'«»")


def _palabras(doc):
    lista = []
    for n, pagina in enumerate(doc):
        for w in pagina.get_text("words", sort=True):
            lista.append((_norm_palabra(w[4]), n, pymupdf.Rect(w[:4]) * pagina.rotation_matrix, w[4]))
    return lista


def _unir_rects(rects):
    """Une los rectángulos de palabras seguidas de un mismo renglón."""
    salida = []
    for r in sorted(rects, key=lambda r: (round(r.y0), r.x0)):
        if salida and abs(salida[-1].y0 - r.y0) < 3 and r.x0 - salida[-1].x1 < 8:
            salida[-1] |= r
        else:
            salida.append(pymupdf.Rect(r))
    return salida


def _diferencias_visuales(pa, pb):
    """Zonas distintas entre dos páginas (para escaneos sin texto)."""
    z = 40 / 72
    ia = pa.get_pixmap(matrix=pymupdf.Matrix(z, z), colorspace=pymupdf.csGRAY, alpha=False)
    ib = pb.get_pixmap(matrix=pymupdf.Matrix(z, z), colorspace=pymupdf.csGRAY, alpha=False)
    w, h = min(ia.width, ib.width), min(ia.height, ib.height)
    sa, sb = ia.samples, ib.samples
    celda = 6
    zonas = []
    for cy in range(0, h, celda):
        for cx in range(0, w, celda):
            dif = 0
            for y in range(cy, min(cy + celda, h)):
                fa, fb = y * ia.width, y * ib.width
                for x in range(cx, min(cx + celda, w)):
                    if abs(sa[fa + x] - sb[fb + x]) > 60:
                        dif += 1
            if dif >= 3:
                zonas.append(pymupdf.Rect(cx / z, cy / z, (cx + celda) / z, (cy + celda) / z))
    unidas = []
    for r in zonas:
        for u in unidas:
            if (u + (-6, -6, 6, 6)).intersects(r):
                u |= r
                break
        else:
            unidas.append(r)
    return unidas


def _juntar_cambios(operaciones, hueco=2):
    """«15 de marzo» → «30 de abril» es UN cambio aunque «de» no cambie: se juntan los cambios separados
    por 1-2 palabras iguales. Devuelve [(i1, i2, j1, j2, iguales_a, iguales_b)]; las palabras «iguales»
    quedan dentro del cambio pero no se resaltan."""
    grupos, igual = [], None
    for op, i1, i2, j1, j2 in operaciones:
        if op == "equal":
            igual = (i1, i2, j1, j2) if i2 - i1 <= hueco else None
            continue
        if grupos and igual:
            g = grupos[-1]
            g[1], g[3] = i2, j2
            g[4].update(range(igual[0], igual[1]))
            g[5].update(range(igual[2], igual[3]))
        else:
            grupos.append([i1, i2, j1, j2, set(), set()])
        igual = None
    return grupos


def comparar_pdfs(ruta_a, ruta_b, destino, trabajo=None):
    """Informe PDF: original a la izquierda, nueva versión a la derecha, con los cambios resaltados."""
    a, _ = m.abrir_como_pdf(ruta_a)
    b, _ = m.abrir_como_pdf(ruta_b)
    try:
        if trabajo:
            trabajo.progreso(0.05, "Leyendo el texto de los dos documentos…")
        pa, pb = _palabras(a), _palabras(b)
        marcas_a, marcas_b = {}, {}
        cambios = []
        sm = difflib.SequenceMatcher(None, [w[0] for w in pa], [w[0] for w in pb], autojunk=False)
        for i1, i2, j1, j2, iguales_a, iguales_b in _juntar_cambios(sm.get_opcodes()):
            for k in range(i1, i2):
                if k not in iguales_a:
                    marcas_a.setdefault(pa[k][1], []).append(pa[k][2])
            for k in range(j1, j2):
                if k not in iguales_b:
                    marcas_b.setdefault(pb[k][1], []).append(pb[k][2])
            antes = " ".join(w[3] for w in pa[i1:i2])
            despues = " ".join(w[3] for w in pb[j1:j2])
            op = "insert" if i1 == i2 else "delete" if j1 == j2 else "replace"
            pagina = (pb[j1][1] if j1 < len(pb) else pa[i1][1] if i1 < len(pa) else 0) + 1
            cambios.append((op, pagina, antes, despues))
        eliminadas = sum(i2 - i1 for op, i1, i2, _, _ in sm.get_opcodes() if op in ("delete", "replace"))
        agregadas = sum(j2 - j1 for op, _, _, j1, j2 in sm.get_opcodes() if op in ("insert", "replace"))
        # páginas sin texto (escaneos): comparación visual
        visuales = 0
        for i in range(min(a.page_count, b.page_count)):
            if len(a[i].get_text().strip()) < 20 and len(b[i].get_text().strip()) < 20:
                zonas = _diferencias_visuales(a[i], b[i])
                if zonas:
                    visuales += 1
                    marcas_a.setdefault(i, []).extend(zonas)
                    marcas_b.setdefault(i, []).extend(zonas)
        informe = pymupdf.open()
        n = max(a.page_count, b.page_count)
        _portada_comparacion(informe, ruta_a, ruta_b, a, b, cambios, eliminadas, agregadas, visuales, marcas_a, marcas_b)
        for i in range(n):
            if trabajo:
                trabajo.revisar()
                trabajo.progreso(0.2 + 0.75 * i / n, f"Armando la comparación: página {i + 1} de {n}")
            _pagina_comparacion(informe, a, b, i, marcas_a.get(i, []), marcas_b.get(i, []))
        tmp = destino + ".tmp"
        informe.save(tmp, garbage=3, deflate=True)
        informe.close()
        m.reemplazar_archivo(tmp, destino)
        return {"cambios": len(cambios), "eliminadas": eliminadas, "agregadas": agregadas,
                "paginas_con_cambios": len(set(marcas_a) | set(marcas_b)), "visuales": visuales}
    finally:
        a.close()
        b.close()


ROJO, VERDE, AZUL = (0.86, 0.15, 0.15), (0.1, 0.6, 0.25), (0.12, 0.31, 0.47)


def _portada_comparacion(informe, ruta_a, ruta_b, a, b, cambios, eliminadas, agregadas, visuales, marcas_a, marcas_b):
    filas = []
    for op, pag, antes, despues in cambios[:300]:
        corto = lambda t: html.escape(t if len(t) <= 90 else t[:87] + "…")
        if op == "replace":
            txt = f'<span style="color:#C62828"><s>{corto(antes)}</s></span> → <span style="color:#1B7F3B">{corto(despues)}</span>'
        elif op == "delete":
            txt = f'<span style="color:#C62828">Se quitó: <s>{corto(antes)}</s></span>'
        else:
            txt = f'<span style="color:#1B7F3B">Se agregó: {corto(despues)}</span>'
        filas.append(f"<p style='margin:0 0 5px 0'><span style='color:#5F6B7A'>Pág. {pag}:</span> {txt}</p>")
    mas = f"<p style='color:#5F6B7A'>… y {len(cambios) - 300} cambios más.</p>" if len(cambios) > 300 else ""
    sin = "<p><b>No se encontraron diferencias de texto.</b></p>" if not cambios else ""
    resumen = (f"<h1 style='color:#1F4E79;font-size:20px'>Comparación de documentos</h1>"
               f"<p><b>Original:</b> {html.escape(os.path.basename(ruta_a))} ({a.page_count} págs.)<br>"
               f"<b>Nueva versión:</b> {html.escape(os.path.basename(ruta_b))} ({b.page_count} págs.)</p>"
               f"<p><span style='color:#C62828'>■ Rojo</span>: lo que se quitó o cambió en el original. "
               f"<span style='color:#1B7F3B'>■ Verde</span>: lo nuevo en la nueva versión.</p>"
               f"<p><b>{len(cambios)}</b> cambios · <b>{eliminadas}</b> palabras quitadas · <b>{agregadas}</b> agregadas"
               + (f" · <b>{visuales}</b> páginas escaneadas con diferencias visuales" if visuales else "")
               + f" · páginas con cambios: <b>{len(set(marcas_a) | set(marcas_b))}</b></p>"
               f"{sin}<div style='font-size:10px'>{''.join(filas)}</div>{mas}")
    _html_en_paginas(informe, resumen, ancho=595, alto=842, css="body{font-family:sans-serif;font-size:11px}")


def _html_en_paginas(doc, contenido, ancho=595, alto=842, css=""):
    """Escribe HTML en una o más páginas nuevas (con saltos automáticos)."""
    import io
    historia = pymupdf.Story(html=contenido, user_css=css)
    marco = pymupdf.Rect(40, 40, ancho - 40, alto - 40)
    memoria = io.BytesIO()
    escritor = pymupdf.DocumentWriter(memoria)
    hay_mas = True
    while hay_mas:
        dispositivo = escritor.begin_page(pymupdf.Rect(0, 0, ancho, alto))
        hay_mas, _ = historia.place(marco)
        historia.draw(dispositivo)
        escritor.end_page()
    escritor.close()
    with pymupdf.open("pdf", memoria.getvalue()) as hecho:
        doc.insert_pdf(hecho)


def _pagina_comparacion(informe, a, b, i, marcas_a, marcas_b):
    pa = a[i] if i < a.page_count else None
    pb = b[i] if i < b.page_count else None
    ref = pa or pb
    w = max(pa.rect.width if pa else 0, pb.rect.width if pb else 0)
    h = max(pa.rect.height if pa else 0, pb.rect.height if pb else 0)
    margen, cab = 18, 30
    pagina = informe.new_page(width=w * 2 + margen * 3, height=h + cab + margen)
    for k, (fuente, doc, marcas, color, titulo) in enumerate(
            ((pa, a, marcas_a, ROJO, "Original"), (pb, b, marcas_b, VERDE, "Nueva versión"))):
        x0 = margen + k * (w + margen)
        estado = f" — {len(_unir_rects(marcas))} cambio(s)" if marcas else " — sin cambios"
        pagina.insert_text((x0, 20), f"{titulo} · página {i + 1}" + (estado if fuente else " — (no existe)"),
                           fontsize=10, color=color if marcas else (0.37, 0.42, 0.48))
        caja = pymupdf.Rect(x0, cab, x0 + w, cab + h)
        pagina.draw_rect(caja, color=(0.75, 0.78, 0.82), width=0.5)
        if not fuente:
            continue
        destino = pymupdf.Rect(x0, cab, x0 + fuente.rect.width, cab + fuente.rect.height)
        pagina.show_pdf_page(destino, doc, i)
        for r in _unir_rects(marcas):
            z = pymupdf.Rect(r.x0 + x0, r.y0 + cab, r.x1 + x0, r.y1 + cab) + (-1, -1, 1, 1)
            pagina.draw_rect(z, color=color, fill=color, fill_opacity=0.22, width=0.8, stroke_opacity=0.9)


# ============================================================================ MARKDOWN
def pdf_a_markdown(doc, trabajo=None, nombre=""):
    import pymupdf4llm
    if trabajo:
        trabajo.progreso(0.05, f"{nombre}: analizando títulos…")
    encabezados = pymupdf4llm.IdentifyHeaders(doc)
    partes = []
    for i in range(doc.page_count):
        if trabajo:
            trabajo.revisar()
            trabajo.progreso(0.1 + 0.9 * i / doc.page_count, f"{nombre}: página {i + 1} de {doc.page_count}")
        partes.append(pymupdf4llm.to_markdown(doc, pages=[i], hdr_info=encabezados, show_progress=False))
    texto = "\n".join(partes).strip()
    return texto + "\n"


# ============================================================================ RESUMIR (sin IA generativa)
_PARADAS = {
    "es": set("""a al algo algunas algunos ante antes como con contra cual cuales cuando de del desde donde dos el
        ella ellas ellos en entre era eran es esa esas ese eso esos esta estaba estas este esto estos fue fueron ha
        han hasta hay la las le les lo los mas me mi mis muy no nos o otra otras otro otros para pero poco por porque
        que quien se ser si sin sobre son su sus tambien tanto te tiene tienen todo todos tu un una uno unos y ya yo
        cada solo sea sido segun ademas asi aun bien cual debe deben puede pueden mismo misma entonces mientras
        durante tras hacia esa aquel aquella aqui alli vez veces""".split()),
    "en": set("""a about above after again all also an and any are as at be because been before being between both
        but by can could did do does doing down during each few for from further had has have having he her here
        hers him his how i if in into is it its itself just me more most my no nor not now of off on once only or
        other our out over own same she should so some such than that the their them then there these they this
        those through to too under until up very was we were what when where which while who whom why will with
        would you your may might must shall""".split()),
}


def detectar_idioma(texto):
    palabras = [_sin_tildes(w.lower()) for w in re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", texto[:20000])]
    es = sum(1 for w in palabras if w in _PARADAS["es"])
    en = sum(1 for w in palabras if w in _PARADAS["en"])
    return "es" if es >= en else "en"


def _parrafos(doc):
    """Párrafos del documento (bloques de texto unidos, sin cortes de línea ni guiones)."""
    salida = []
    for n, pagina in enumerate(doc):
        for b in pagina.get_text("blocks", sort=True):
            if b[6] != 0:
                continue
            t = unicodedata.normalize("NFKC", b[4])   # ligaduras «ﬁ», «ﬂ» -> «fi», «fl»
            t = re.sub(r"-\n(?=[a-záéíóúñ])", "", t)
            t = re.sub(r"\s*\n\s*", " ", t).strip()
            if t:
                salida.append((n, t))
    return salida


_FIN_ORACION = re.compile(r"(?<=[.!?…])\s+(?=[\"“«(¿¡]?[A-ZÁÉÍÓÚÑ0-9])")


def _raiz(w):
    w = _sin_tildes(w.lower())
    return w[:6] if len(w) > 6 else w.rstrip("s")


def resumir(doc, longitud="medio"):
    """Resumen extractivo: las oraciones más representativas, en su orden, más los temas clave."""
    parrafos = _parrafos(doc)
    texto_total = " ".join(t for _, t in parrafos)
    idioma = detectar_idioma(texto_total)
    paradas = _PARADAS[idioma]
    oraciones = []   # (indice, pagina, texto, primera_del_parrafo)
    for n, t in parrafos:
        for k, o in enumerate(_FIN_ORACION.split(t)):
            o = o.strip()
            palabras = o.split()
            if not 6 <= len(palabras) <= 70:
                continue
            letras = sum(c.isalpha() for c in o)
            if letras < len(o) * 0.55:   # filas de tablas, listas de números…
                continue
            oraciones.append((len(oraciones), n, o, k == 0))
    if not oraciones:
        raise ArchivoInvalido("no tiene texto suficiente para resumir (si es un escaneo, usa antes «OCR»)")

    def contenido(o):
        return [_raiz(w) for w in re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{3,}", o)
                if _sin_tildes(w.lower()) not in paradas]

    frec = Counter(r for _, _, o, _ in oraciones for r in contenido(o))
    puntajes = {}
    for i, n, o, primera in oraciones:
        raices = contenido(o)
        if not raices:
            continue
        base = sum(math.log(1 + frec[r]) for r in set(raices)) / (len(raices) ** 0.6)
        if i < 3:
            base *= 1.25
        elif primera:
            base *= 1.1
        puntajes[i] = base
    cantidad = {"corto": max(3, min(6, round(len(oraciones) * 0.05))),
                "medio": max(5, min(14, round(len(oraciones) * 0.10))),
                "largo": max(8, min(30, round(len(oraciones) * 0.20)))}.get(longitud, 8)
    elegidas, conjuntos = [], []
    for i in sorted(puntajes, key=puntajes.get, reverse=True):
        c = set(contenido(oraciones[i][2]))
        if any(len(c & otro) / max(1, len(c | otro)) > 0.5 for otro in conjuntos):
            continue
        elegidas.append(i)
        conjuntos.append(c)
        if len(elegidas) >= cantidad:
            break
    elegidas.sort()
    # temas clave: pares de palabras frecuentes y palabras sueltas, con su forma original
    formas = Counter()
    pares = Counter()
    for o in dict.fromkeys(o for _, _, o, _ in oraciones):   # cada oración distinta cuenta una vez
        ws = [w for w in re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{3,}", o)]
        utiles = [w for w in ws if _sin_tildes(w.lower()) not in paradas]
        formas.update(w.lower() for w in utiles)
        for x, y in zip(ws, ws[1:]):
            if _sin_tildes(x.lower()) not in paradas and _sin_tildes(y.lower()) not in paradas:
                pares[f"{x.lower()} {y.lower()}"] += 1
    temas = [p for p, c in pares.most_common(8) if c >= 2]
    for w, _ in formas.most_common(30):
        if len(temas) >= 10:
            break
        if not any(w in t for t in temas):
            temas.append(w)
    palabras = len(texto_total.split())
    return {"idioma": idioma, "oraciones": [(oraciones[i][1] + 1, oraciones[i][2]) for i in elegidas],
            "temas": temas[:10], "paginas": doc.page_count, "palabras": palabras,
            "minutos": max(1, round(palabras / 200))}


def guardar_resumen(res, nombre_doc, destino):
    ext = os.path.splitext(destino)[1].lower()
    es = res["idioma"] == "es"
    titulo = f"Resumen de «{nombre_doc}»"
    datos = (f"{res['paginas']} páginas · {res['palabras']:,} palabras · lectura completa: unos {res['minutos']} min · "
             f"idioma: {'español' if es else 'inglés'}").replace(",", " ")
    if ext == ".txt":
        with open(destino, "w", encoding="utf-8") as f:
            f.write(titulo + "\n" + "=" * len(titulo) + "\n" + datos + "\n\nRESUMEN\n")
            for pag, o in res["oraciones"]:
                f.write(f"- {o}  (pág. {pag})\n")
            f.write("\nTEMAS CLAVE\n" + ", ".join(res["temas"]) + "\n")
        return
    if ext == ".docx":
        import docx
        d = docx.Document()
        d.add_heading(titulo, level=1)
        d.add_paragraph(datos).italic = True
        d.add_heading("Resumen", level=2)
        for pag, o in res["oraciones"]:
            p = d.add_paragraph(style="List Bullet")
            p.add_run(o)
            r = p.add_run(f"  (pág. {pag})")
            r.italic = True
        d.add_heading("Temas clave", level=2)
        d.add_paragraph(", ".join(res["temas"]))
        d.add_paragraph("Resumen automático: son las frases más importantes del documento, tal como aparecen en él.")
        d.save(destino)
        return
    cuerpo = (f"<h1 style='color:#1F4E79;font-size:18px'>{html.escape(titulo)}</h1>"
              f"<p style='color:#5F6B7A'>{html.escape(datos)}</p><h2 style='font-size:14px'>Resumen</h2><ul>"
              + "".join(f"<li style='margin-bottom:6px'>{html.escape(o)} <span style='color:#8A94A3'>(pág. {p})</span></li>"
                        for p, o in res["oraciones"])
              + "</ul><h2 style='font-size:14px'>Temas clave</h2><p>"
              + " · ".join(f"<b>{html.escape(t)}</b>" for t in res["temas"])
              + "</p><p style='color:#8A94A3;font-size:9px'>Resumen automático: son las frases más importantes del "
                "documento, tal como aparecen en él.</p>")
    salida = pymupdf.open()
    _html_en_paginas(salida, cuerpo, css="body{font-family:sans-serif;font-size:11px;line-height:1.35}")
    tmp = destino + ".tmp"
    salida.save(tmp, garbage=3, deflate=True)
    salida.close()
    m.reemplazar_archivo(tmp, destino)


# ============================================================================ TRADUCIR (modelos sin internet)
ESPEJOS_MODELOS = [
    "https://argos-net.com/v1/{nombre}.argosmodel",
    "https://data.argosopentech.com/argospm/v1/{nombre}.argosmodel",
    "https://pub-dbae765fb25a4114aac1c88b90e94178.r2.dev/v1/{nombre}.argosmodel",
]
PAQUETES = {("en", "es"): "translate-en_es-1_0", ("es", "en"): "translate-es_en-1_0"}
TAMANO_APROX_MB = {("en", "es"): 90, ("es", "en"): 90}


def carpeta_modelos():
    import plataforma
    return os.path.join(plataforma.carpeta_datos_local(), "UnificadorPDF", "modelos")


def modelo_instalado(origen, destino):
    c = os.path.join(carpeta_modelos(), f"{origen}_{destino}")
    ok = os.path.isfile(os.path.join(c, "model", "model.bin")) and os.path.isfile(os.path.join(c, "sentencepiece.model"))
    return c if ok else None


# --- Límites contra archivos .zip maliciosos («bombas» de descompresión y desbordes de ruta) ---------------------
LIMITE_MODELO_COMPRIMIDO = 400 * 1024 * 1024        # lo que se descarga / se acepta importar
LIMITE_MODELO_DESCOMPRIMIDO = 1536 * 1024 * 1024    # suma de todo lo que se escribiría en disco
LIMITE_ARCHIVO_INTERNO = 1024 * 1024 * 1024
LIMITE_ENTRADAS_ZIP = 400
LIMITE_METADATA = 256 * 1024
RAZON_COMPRESION_MAX = 400                          # un archivo que «crece» más de 400 veces es sospechoso
# SHA-256 de modelos oficiales. Está vacío A PROPÓSITO: el índice de modelos de Argos no publica sumas de
# verificación firmadas, y no se inventa un valor «de confianza». Si algún día se publican, se agregan aquí
# («translate-en_es-1_0»: «<64 hex>») y se exigen automáticamente. Mientras tanto: ver sha256_esperado y
# el archivo .sha256 opcional junto al modelo (instalar_modelo_desde_archivo).
SHA256_CONOCIDOS = {}
_COMPONENTE_SEGURO = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.+() -]{0,100}$")
_RESERVADOS_WINDOWS = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                       *(f"lpt{i}" for i in range(1, 10))}
_PERMITIDOS_RAIZ = {"metadata.json", "sentencepiece.model"}     # + todo lo que cuelga de «model/»


def _partes_seguras(nombre):
    """
    Devuelve la lista de componentes de una ruta DENTRO del .zip si es segura, o None si no lo es:
    nada de rutas absolutas, letras de unidad, «\\», «..», nombres reservados de Windows ni caracteres raros.
    """
    if not nombre or "\x00" in nombre or "\\" in nombre or nombre.startswith("/") or re.match(r"^[A-Za-z]:", nombre):
        return None
    partes = nombre.rstrip("/").split("/")
    for p in partes:
        if p in ("", ".", "..") or not _COMPONENTE_SEGURO.match(p) or p.endswith((".", " ")):
            return None
        if p.split(".")[0].lower() in _RESERVADOS_WINDOWS:
            return None
    return partes


def sha256_archivo(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def _sha256_declarado(archivo):
    """SHA-256 que acompaña al modelo: archivo «<modelo>.sha256» (formato de sha256sum) o None."""
    for lado in (archivo + ".sha256", os.path.splitext(archivo)[0] + ".sha256"):
        try:
            with open(lado, "r", encoding="utf-8", errors="replace") as f:
                hallado = re.search(r"\b([0-9a-fA-F]{64})\b", f.read(4096))
            if hallado:
                return hallado.group(1).lower()
        except OSError:
            continue
    return None


def _validar_zip_modelo(z):
    """Revisa TODO el contenido del .zip antes de escribir nada. Devuelve (info del metadata, raiz, [(info, partes)])."""
    infos = z.infolist()
    if len(infos) > LIMITE_ENTRADAS_ZIP:
        raise ArchivoInvalido("el modelo trae demasiados archivos; podría ser malicioso")
    nombres = [i.filename for i in infos]
    if len(set(nombres)) != len(nombres):
        raise ArchivoInvalido("el modelo repite nombres de archivo; podría ser malicioso")
    total = 0
    for i in infos:
        modo = (i.external_attr >> 16) & 0o170000
        if modo and modo not in (0o100000, 0o040000):          # solo archivos y carpetas normales
            raise ArchivoInvalido("el modelo contiene enlaces o archivos especiales; no se instala")
        if i.flag_bits & 0x1:
            raise ArchivoInvalido("el modelo está cifrado; no es un modelo de traducción válido")
        if i.is_dir():
            continue
        if _partes_seguras(i.filename) is None:
            raise ArchivoInvalido("el modelo contiene rutas peligrosas; no se instala")
        if i.file_size > LIMITE_ARCHIVO_INTERNO:
            raise ArchivoInvalido("el modelo contiene un archivo demasiado grande")
        if i.file_size > (1 << 20) and i.file_size > max(1, i.compress_size) * RAZON_COMPRESION_MAX:
            raise ArchivoInvalido("el modelo parece una bomba de descompresión; no se instala")
        total += i.file_size
    if total > LIMITE_MODELO_DESCOMPRIMIDO:
        raise ArchivoInvalido("el modelo ocuparía demasiado espacio al descomprimirse")
    metas = [i for i in infos if not i.is_dir() and i.filename.split("/")[-1] == "metadata.json"
             and i.filename.count("/") <= 1]
    if not metas:
        raise ArchivoInvalido("al modelo le falta «metadata.json»")
    meta = metas[0]
    if meta.file_size > LIMITE_METADATA:
        raise ArchivoInvalido("«metadata.json» es demasiado grande")
    try:
        info = json.loads(z.read(meta).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ArchivoInvalido("«metadata.json» no es válido")
    if not isinstance(info, dict):
        raise ArchivoInvalido("«metadata.json» no es válido")
    raiz = meta.filename.rsplit("/", 1)[0] + "/" if "/" in meta.filename else ""
    permitidos = []
    for i in infos:
        if i.is_dir() or not i.filename.startswith(raiz):
            continue
        rel = i.filename[len(raiz):]
        partes = rel.split("/")
        if (len(partes) == 1 and partes[0] in _PERMITIDOS_RAIZ) or (len(partes) == 2 and partes[0] == "model"):
            permitidos.append((i, partes))        # lo demás (stanza, README…) simplemente no se extrae
    return info, permitidos


def instalar_modelo_desde_archivo(archivo, sha256_esperado=None):
    """
    Instala un .argosmodel (zip). Devuelve (origen, destino).
    Seguridad: se valida todo el .zip ANTES de escribir; solo se extraen los archivos que el modelo necesita,
    siempre dentro de una carpeta temporal propia; se limitan tamaño, cantidad y razón de compresión; y si hay
    un SHA-256 conocido (parámetro, tabla SHA256_CONOCIDOS o archivo .sha256 al lado) debe coincidir.
    """
    try:
        if os.path.getsize(archivo) > LIMITE_MODELO_COMPRIMIDO:
            raise ArchivoInvalido("ese archivo es demasiado grande para ser un modelo de traducción")
    except OSError:
        raise ArchivoInvalido("no se pudo leer ese archivo")
    huella = sha256_archivo(archivo)
    esperado = (sha256_esperado or _sha256_declarado(archivo) or "").lower() or None
    if esperado and esperado != huella:
        raise ArchivoInvalido("la suma SHA-256 del modelo no coincide: el archivo está dañado o fue alterado")
    try:
        z = zipfile.ZipFile(archivo)
    except (zipfile.BadZipFile, OSError):
        raise ArchivoInvalido("ese archivo no es un modelo de traducción válido (.argosmodel)")
    tmp = None
    try:
        with z:
            info, permitidos = _validar_zip_modelo(z)
            origen, destino = info.get("from_code"), info.get("to_code")
            if not (isinstance(origen, str) and isinstance(destino, str)) or (origen, destino) not in PAQUETES:
                raise ArchivoInvalido(f"ese modelo traduce {str(origen)[:12]}→{str(destino)[:12]}; "
                                      "aquí se usan español↔inglés")
            conocido = SHA256_CONOCIDOS.get(PAQUETES[(origen, destino)])
            if conocido and conocido.lower() != huella:
                raise ArchivoInvalido("la suma SHA-256 del modelo no coincide con la oficial")
            final = os.path.join(carpeta_modelos(), f"{origen}_{destino}")
            os.makedirs(carpeta_modelos(), exist_ok=True)
            necesario = sum(i.file_size for i, _p in permitidos)
            if shutil.disk_usage(carpeta_modelos()).free < necesario + 64 * 1024 * 1024:
                raise ArchivoInvalido("no hay espacio suficiente en el disco para instalar el modelo")
            tmp = final + ".instalando"
            shutil.rmtree(tmp, ignore_errors=True)
            os.makedirs(tmp)
            base_real = os.path.realpath(tmp)
            escrito = 0
            for i, partes in permitidos:
                ruta = os.path.join(tmp, *partes)
                os.makedirs(os.path.dirname(ruta), exist_ok=True)
                try:
                    dentro = os.path.commonpath([base_real, os.path.realpath(os.path.dirname(ruta))]) == base_real
                except ValueError:
                    dentro = False
                if not dentro:
                    raise ArchivoInvalido("el modelo intenta escribir fuera de su carpeta; no se instala")
                with z.open(i) as fo, open(ruta, "wb") as fd:
                    while True:
                        bloque = fo.read(1 << 20)
                        if not bloque:
                            break
                        escrito += len(bloque)
                        if escrito > LIMITE_MODELO_DESCOMPRIMIDO:
                            raise ArchivoInvalido("el modelo ocuparía demasiado espacio al descomprimirse")
                        fd.write(bloque)
        if not (os.path.isfile(os.path.join(tmp, "model", "model.bin")) and
                os.path.isfile(os.path.join(tmp, "sentencepiece.model"))):
            raise ArchivoInvalido("el modelo está incompleto")
        with open(os.path.join(tmp, "instalado.json"), "w", encoding="utf-8") as f:
            json.dump({"sha256_del_archivo": huella, "origen": origen, "destino": destino}, f)
        previo = final + ".anterior"
        shutil.rmtree(previo, ignore_errors=True)
        if os.path.isdir(final):
            os.replace(final, previo)
        try:
            os.replace(tmp, final)
        except OSError:
            if os.path.isdir(previo) and not os.path.isdir(final):
                os.replace(previo, final)      # que un fallo no deje al usuario sin su modelo anterior
            raise
        shutil.rmtree(previo, ignore_errors=True)
        tmp = None
    except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, NotImplementedError, EOFError):
        raise ArchivoInvalido("el modelo está dañado o usa un formato no admitido")
    except OSError as e:
        raise ArchivoInvalido(f"no se pudo instalar el modelo ({e.strerror or e})")
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    ULTIMA_HUELLA_MODELO["sha256"] = huella
    return origen, destino


ULTIMA_HUELLA_MODELO = {"sha256": ""}


SOLO_HTTPS = True      # los modelos solo se bajan por HTTPS. (Las pruebas con un servidor local lo ponen en False.)


def descargar_modelo(origen, destino, trabajo, espejos=None, _solo_https=None):
    """Descarga (una sola vez) el modelo de traducción y lo instala. Solo HTTPS, con tope de tamaño."""
    import urllib.request
    solo_https = SOLO_HTTPS if _solo_https is None else _solo_https
    nombre = PAQUETES[(origen, destino)]
    os.makedirs(carpeta_modelos(), exist_ok=True)
    tmp = os.path.join(carpeta_modelos(), nombre + ".descarga")
    errores = []
    for plantilla in (espejos or ESPEJOS_MODELOS):
        url = plantilla.format(nombre=nombre)
        try:
            if solo_https and not url.lower().startswith("https://"):
                raise ArchivoInvalido("solo se descargan modelos por HTTPS")
            req = urllib.request.Request(url, headers={"User-Agent": "UnificadorPDF"})
            abridor = m.abridor_web(solo_https=solo_https)
            with abridor.open(req, timeout=30) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                if total > LIMITE_MODELO_COMPRIMIDO:
                    raise ArchivoInvalido("el archivo anunciado es demasiado grande")
                bajado = 0
                while True:
                    trabajo.revisar()
                    bloque = r.read(1 << 18)
                    if not bloque:
                        break
                    bajado += len(bloque)
                    if bajado > LIMITE_MODELO_COMPRIMIDO:
                        raise ArchivoInvalido("la descarga supera el tamaño máximo permitido")
                    f.write(bloque)
                    if total:
                        trabajo.progreso(bajado / total * 0.95, f"Descargando el modelo de traducción: "
                                                                 f"{m.tamano_legible(bajado)} de {m.tamano_legible(total)}")
            trabajo.progreso(0.97, "Instalando el modelo…")
            instalar_modelo_desde_archivo(tmp)
            trabajo.log(f"• Modelo instalado. SHA-256 del archivo descargado: {ULTIMA_HUELLA_MODELO['sha256']}", "info")
            return
        except m.Cancelado:
            raise
        except Exception as e:
            errores.append(f"{url.split('/')[2]}: {e}")
        finally:
            m.borrar_silencioso(tmp)
    raise ArchivoInvalido("no se pudo descargar el modelo de traducción (¿hay internet?). Detalle: "
                          + "; ".join(errores)[:300])


class Traductor:
    def __init__(self, origen, destino):
        import ctranslate2
        import sentencepiece
        carpeta = modelo_instalado(origen, destino)
        if not carpeta:
            raise ArchivoInvalido("el modelo de traducción no está instalado")
        hilos = max(1, min(8, (os.cpu_count() or 2)))
        self.modelo = ctranslate2.Translator(os.path.join(carpeta, "model"), device="cpu", compute_type="int8",
                                             inter_threads=1, intra_threads=hilos)
        self.sp = sentencepiece.SentencePieceProcessor(model_file=os.path.join(carpeta, "sentencepiece.model"))
        self.cache = {}

    @staticmethod
    def _oraciones(texto):
        partes = re.split(r"(?<=[.!?;:…])\s+", texto.strip())
        salida = []
        for p in partes:   # oraciones muy largas se cortan para no perder calidad
            palabras = p.split()
            while len(palabras) > 80:
                salida.append(" ".join(palabras[:80]))
                palabras = palabras[80:]
            if palabras:
                salida.append(" ".join(palabras))
        return salida

    def traducir(self, textos):
        """Lista de textos -> lista de textos traducidos (por oraciones, en lotes)."""
        piezas, mapa = [], []
        for i, t in enumerate(textos):
            for o in self._oraciones(t):
                mapa.append(i)
                piezas.append(o)
        pendientes = [o for o in dict.fromkeys(piezas) if o not in self.cache and re.search(r"[A-Za-zÁ-ú]{2,}", o)]
        for k in range(0, len(pendientes), 24):
            lote = pendientes[k:k + 24]
            tokens = [self.sp.encode(o, out_type=str) for o in lote]
            resultados = self.modelo.translate_batch(
                tokens, beam_size=2, max_batch_size=24, replace_unknowns=True,
                max_decoding_length=max(16, int(max(len(t) for t in tokens) * 2.2) + 8))
            for o, r in zip(lote, resultados):
                self.cache[o] = self.sp.decode(r.hypotheses[0]).strip()
        salida = [[] for _ in textos]
        for i, o in zip(mapa, piezas):
            salida[i].append(self.cache.get(o, o))
        return [" ".join(s) for s in salida]


def _color_hex(c):
    return "#%06x" % (c if isinstance(c, int) else 0)


def _unidades_de_pagina(pagina):
    """Qué se traduce en una página: párrafos enteros (para que las oraciones tengan sentido) y, en tablas,
    cada celda por separado. Las celdas solo con números no se tocan."""
    # dirección del texto que se lee derecho, en coordenadas de la página sin girar
    dx, dy = {0: (1, 0), 90: (0, -1), 180: (-1, 0), 270: (0, 1)}[pagina.rotation % 360]

    def hueco(prev, c):   # espacio entre dos letras seguidas, en el sentido de la lectura
        a, b = prev["bbox"], c["bbox"]
        return {(1, 0): b[0] - a[2], (-1, 0): a[0] - b[2], (0, 1): b[1] - a[3], (0, -1): a[1] - b[3]}[(dx, dy)]

    unidades = []
    for b in pagina.get_text("rawdict").get("blocks", []):
        if b.get("type") != 0 or not b.get("lines"):
            continue
        lineas = b["lines"]
        if tuple(round(v) for v in lineas[0].get("dir", (1, 0))) != (dx, dy):
            continue   # texto vertical: se deja como está
        spans = [sp for l in lineas for sp in l["spans"] if "".join(c["c"] for c in sp["chars"]).strip()]
        if not spans:
            continue
        principal = max(spans, key=lambda sp: len(sp["chars"]))
        tam = principal["size"]
        fuente = principal.get("font", "").lower()
        estilo = {"tamano": tam, "color": _color_hex(principal.get("color", 0)),
                  "negrita": bool(principal.get("flags", 0) & 16) or "bold" in fuente,
                  "serif": "times" in fuente or ("serif" in fuente and "sans" not in fuente)}
        celdas_por_linea = []
        for l in lineas:
            chars = [c for sp in l["spans"] for c in sp["chars"]]
            celdas, actual, previo = [], [], None
            for c in chars:
                if previo is not None and c["c"].strip() and hueco(previo, c) > max(6.0, tam * 1.2):
                    celdas.append(actual)
                    actual = []
                actual.append(c)
                if c["c"].strip():
                    previo = c
            if actual:
                celdas.append(actual)
            celdas_por_linea.append([c for c in celdas if "".join(x["c"] for x in c).strip()])
        # renglones uno al lado del otro (misma altura) = celdas de una tabla
        def franja(l):
            x0, y0, x1, y1 = l["bbox"]
            return (y0, y1) if dx else (x0, x1)
        lado_a_lado = False
        for i, la in enumerate(lineas):
            a0, a1 = franja(la)
            for lb in lineas[i + 1:]:
                b0, b1 = franja(lb)
                if min(a1, b1) - max(a0, b0) > 0.5 * min(a1 - a0, b1 - b0):
                    lado_a_lado = True
                    break
            if lado_a_lado:
                break
        es_tabla = lado_a_lado or any(len(c) > 1 for c in celdas_por_linea)
        if es_tabla:
            grupos = [(c, None) for celdas in celdas_por_linea for c in celdas]
        else:
            textos = ["".join(x["c"] for c in celdas for x in c).strip() for celdas in celdas_por_linea]
            grupos = [(None, " ".join(t for t in textos if t))]
        for chars, texto in grupos:
            if chars is not None:
                texto = "".join(x["c"] for x in chars).strip()
            texto = re.sub(r"(\w)- (?=[a-záéíóúñ])", r"\1", re.sub(r"\s+", " ", texto))
            if not re.search(r"[A-Za-zÁ-ú]{2,}", texto):
                continue   # números, fechas, códigos: se dejan tal cual
            if chars is not None:
                visibles = [x for x in chars if x["c"].strip()]
                rect = pymupdf.Rect(visibles[0]["bbox"])
                for x in visibles[1:]:
                    rect |= pymupdf.Rect(x["bbox"])
            else:
                rect = pymupdf.Rect(b["bbox"])
            unidades.append(dict(estilo, rect=rect, texto=texto))
    return unidades


def traducir_documento(doc, traductor, trabajo=None, nombre="", paginas=None):
    """Reemplaza el texto por su traducción, en el mismo lugar y con un estilo parecido."""
    lista = list(paginas) if paginas is not None else list(range(doc.page_count))
    traducidos = 0
    for k, num in enumerate(lista):
        pagina = doc[num]
        if trabajo:
            trabajo.revisar()
            trabajo.progreso(k / len(lista), f"{nombre}: traduciendo la página {num + 1} de {doc.page_count}")
        unidades = _unidades_de_pagina(pagina)
        if not unidades:
            continue
        resultados = traductor.traducir([u["texto"] for u in unidades])
        # 1) quitar el texto original (solo esas letras: líneas, fondos, imágenes y números quedan)
        visibles = []
        for u in unidades:
            r = u["rect"] * pagina.rotation_matrix
            r.normalize()
            visibles.append({"tipo": "cambiar", "rect": tuple(r)})
        m._borrar_en_pagina(pagina, visibles)
        # 2) escribir la traducción en el mismo lugar (se achica si no entra)
        for u, t in zip(unidades, resultados):
            estilo = (f"font-size:{u['tamano']:.1f}px;color:{u['color']};"
                      f"font-family:{'serif' if u['serif'] else 'sans-serif'};"
                      f"font-weight:{'bold' if u['negrita'] else 'normal'};margin:0;line-height:1.15")
            visible = u["rect"] * pagina.rotation_matrix
            visible.normalize()
            visible = visible + (0, 0, u["tamano"] * 0.5, u["tamano"] * 0.3)
            rect = visible * pagina.derotation_matrix
            rect.normalize()
            try:
                pagina.insert_htmlbox(rect, f"<p style='{estilo}'>{html.escape(t)}</p>", rotate=pagina.rotation)
                traducidos += 1
            except Exception:
                pass
    return traducidos
