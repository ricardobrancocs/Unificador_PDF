# -*- coding: utf-8 -*-
"""Identificador de compilación y comprobación de integridad del programa instalado (v3.3.1).

Por qué existe (hallazgo H-25 de la verificación del .exe 3.3): el instalador anterior daba por buena cualquier carpeta
«programa-3.3» que tuviera tres archivos, aunque contuviera código de OTRA compilación. Ahora:
  · cada compilación tiene un IDENTIFICADOR de 12 caracteres sacado del CONTENIDO del paquete (SHA-256 de la lista de
    archivos con sus hashes): el mismo contenido da siempre el mismo identificador y cualquier cambio lo modifica;
  · el instalador usa una carpeta propia por compilación («programa-<versión>-<identificador>») y solo abre una que
    declare exactamente esa compilación en «listo.txt»;
  · «app\\compilacion.json» lista todos los archivos con su SHA-256 y tamaño, y este módulo lo comprueba:
      - al abrir el programa (modo rápido: el código del programa por contenido y los archivos grandes por tamaño);
      - a pedido, sobre todo el paquete (modo completo):  python.exe -I app\\compilacion_pdf.py --completa
Este módulo solo usa la biblioteca estándar, no abre red y nunca lanza una excepción hacia el programa: si algo falla,
informa un estado y el programa sigue abriendo.
"""
import hashlib
import json
import os
import sys
from collections import namedtuple

FORMATO = 1
ID_LARGO = 12
NOMBRE_MANIFIESTO = "compilacion.json"
IGNORADOS = ("app/compilacion.json", "listo.txt")      # no se listan en el manifiesto (sin distinguir mayúsculas)
ARCHIVOS_DEL_INSTALADOR = ("desinstalar.exe",)         # SOLO en la raíz de la instalación: los crea el instalador, no son del paquete
SUFIJOS_DE_CODIGO = (".py", ".pyc", ".pyd", ".dll")    # en app\ y app\__pycache__ un archivo así que no esté en la lista es código ajeno
MIN_GRANDE = 1 << 20                                   # los archivos de 1 MiB o más se revisan por tamaño en el modo rápido
MAX_DIFERENCIAS_EN_RESUMEN = 15

Resultado = namedtuple("Resultado", "estado version compilacion diferencias revisados")
# estado: «ok» · «difiere» · «version_distinta» · «sin_manifiesto» · «manifiesto_invalido» · «fuente» (no es una
#         instalación del .exe: no se comprueba nada) · «error» (la comprobación misma falló: se ignora)


def hash_archivo(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def _rel(raiz, ruta):
    return os.path.relpath(ruta, raiz).replace(os.sep, "/")


def listar(raiz):
    """{ruta relativa con «/»: ruta completa} de todos los archivos del paquete, sin los que no se listan."""
    ignorados = {x.casefold() for x in IGNORADOS}
    salida = {}
    for dp, _dn, fn in os.walk(raiz):
        for n in fn:
            p = os.path.join(dp, n)
            rel = _rel(raiz, p)
            if rel.casefold() not in ignorados:
                salida[rel] = p
    return salida


def calcular_id(archivos):
    """archivos = {ruta: (sha256, tamaño)}. Identificador = 12 primeros hex de SHA-256 de las líneas
    «ruta_en_minúsculas<TAB>sha256<TAB>tamaño<LF>» ordenadas."""
    lineas = sorted(f"{rel.casefold()}\t{v[0]}\t{v[1]}\n" for rel, v in archivos.items())
    return hashlib.sha256("".join(lineas).encode("utf-8")).hexdigest()[:ID_LARGO]


def es_instalacion(raiz):
    """True si «raiz» es la carpeta de una instalación hecha por el .exe (tiene listo.txt y runtime\\)."""
    return os.path.isfile(os.path.join(raiz, "listo.txt")) and os.path.isdir(os.path.join(raiz, "runtime"))


def cargar_manifiesto(carpeta_app):
    """Lee y valida app\\compilacion.json. Lanza ValueError / OSError si no se puede."""
    with open(os.path.join(carpeta_app, NOMBRE_MANIFIESTO), "r", encoding="utf-8") as f:
        mf = json.load(f)
    if not isinstance(mf, dict) or mf.get("formato") != FORMATO:
        raise ValueError("formato desconocido")
    if not isinstance(mf.get("version"), str) or not isinstance(mf.get("compilacion"), str):
        raise ValueError("faltan la versión o la compilación")
    arch = mf.get("archivos")
    if not isinstance(arch, dict) or not arch:
        raise ValueError("falta la lista de archivos")
    for rel, v in arch.items():
        if not (isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and len(v[0]) == 64 and isinstance(v[1], int)):
            raise ValueError(f"entrada inválida: {rel}")
    return mf


def _ruta(raiz, rel):
    return os.path.join(raiz, *rel.split("/"))


def _comparar_archivo(raiz, rel, sha, tam, por_contenido):
    p = _ruta(raiz, rel)
    if not os.path.isfile(p):
        return f"falta: {rel}"
    try:
        if os.path.getsize(p) != tam:
            return f"tamaño distinto: {rel}"
        if por_contenido and hash_archivo(p) != sha:
            return f"contenido distinto: {rel}"
    except OSError as e:
        return f"no se pudo leer: {rel} ({e.__class__.__name__})"
    return None


def _es_regenerable(rel):
    """Un .pyc de __pycache__ fuera de app\\ lo puede crear Python solo; no se considera alteración."""
    r = rel.casefold()
    return r.endswith(".pyc") and "/__pycache__/" in r and not r.startswith("app/")


def _verificar(carpeta_app, completa, version_esperada):
    if not carpeta_app or not os.path.isdir(carpeta_app):
        return Resultado("fuente", None, None, [], 0)
    app = os.path.abspath(carpeta_app)
    raiz = os.path.dirname(app)
    if not es_instalacion(raiz):
        return Resultado("fuente", None, None, [], 0)
    if not os.path.isfile(os.path.join(app, NOMBRE_MANIFIESTO)):
        return Resultado("sin_manifiesto", None, None,
                         ["Falta app\\compilacion.json: esta carpeta no es una instalación completa."], 0)
    try:
        mf = cargar_manifiesto(app)
    except (OSError, ValueError) as e:
        return Resultado("manifiesto_invalido", None, None, [f"app\\compilacion.json no se puede leer ({e})."], 0)
    version, ident, archivos = mf["version"], mf["compilacion"], mf["archivos"]
    if version_esperada and version != version_esperada:
        return Resultado("version_distinta", version, ident,
                         [f"El manifiesto es de la versión {version} y el programa es la {version_esperada}."], 0)
    dif = []
    revisados = 0
    # listo.txt debe declarar exactamente esta versión y compilación
    try:
        with open(os.path.join(raiz, "listo.txt"), "r", encoding="utf-8", errors="replace") as f:
            dice = f.read().strip()
    except OSError:
        dice = ""
    if dice != f"{version} {ident}":
        dif.append(f"listo.txt no corresponde a esta compilación (dice «{dice}», debería decir «{version} {ident}»)")
    en_lista = {rel.casefold() for rel in archivos}
    if completa:
        for rel in sorted(archivos):
            sha, tam = archivos[rel]
            d = _comparar_archivo(raiz, rel, sha, tam, por_contenido=True)
            revisados += 1
            if d:
                dif.append(d)
        del_instalador = {x.casefold() for x in ARCHIVOS_DEL_INSTALADOR}
        for rel in listar(raiz):
            if rel.casefold() not in en_lista and not _es_regenerable(rel) and rel.casefold() not in del_instalador:
                dif.append(f"sobrante: {rel}")
    else:
        for rel in sorted(archivos):
            sha, tam = archivos[rel]
            r = rel.casefold()
            # código del programa: lo que está directamente en app\ y en app\__pycache__\ (por contenido)
            es_codigo = (r.startswith("app/") and r.count("/") == 1) or (r.startswith("app/__pycache__/") and r.count("/") == 2)
            if es_codigo:
                d = _comparar_archivo(raiz, rel, sha, tam, por_contenido=True)
            elif tam >= MIN_GRANDE:
                d = _comparar_archivo(raiz, rel, sha, tam, por_contenido=False)
            else:
                continue
            revisados += 1
            if d:
                dif.append(d)
        for sub in ("app", "app/__pycache__"):
            carpeta = _ruta(raiz, sub)
            try:
                nombres = os.listdir(carpeta)
            except OSError:
                continue
            for n in nombres:
                rel = f"{sub}/{n}"
                if n.lower().endswith(SUFIJOS_DE_CODIGO) and os.path.isfile(os.path.join(carpeta, n)) \
                        and rel.casefold() not in en_lista:
                    dif.append(f"sobrante: {rel}")
    return Resultado("difiere" if dif else "ok", version, ident, dif, revisados)


def verificar(carpeta_app, completa=False, version_esperada=None):
    """Comprueba la instalación cuya carpeta «app» es `carpeta_app`. No lanza excepciones: ver `Resultado`."""
    try:
        return _verificar(carpeta_app, completa, version_esperada)
    except Exception as e:  # noqa: BLE001 — la comprobación nunca debe impedir abrir el programa
        return Resultado("error", None, None, [f"La comprobación falló ({e.__class__.__name__})."], 0)


def resumen(res):
    """Texto en español, sin términos técnicos de Python, para mostrar o imprimir."""
    cab = "Unificador PDF — comprobación de la instalación\n"
    if res.version:
        cab += f"Versión: {res.version} · compilación: {res.compilacion}\n"
    if res.estado == "ok":
        return cab + f"Resultado: la instalación coincide con su compilación ({res.revisados} archivos revisados).\n"
    if res.estado == "fuente":
        return cab + "Resultado: no es una instalación hecha por el instalador; no se comprueba.\n"
    titulos = {"difiere": "la instalación NO coincide con su compilación",
               "version_distinta": "la versión no coincide",
               "sin_manifiesto": "falta el manifiesto de la compilación",
               "manifiesto_invalido": "el manifiesto de la compilación está dañado",
               "error": "no se pudo comprobar"}
    txt = cab + f"Resultado: {titulos.get(res.estado, res.estado)}.\n"
    for d in res.diferencias[:MAX_DIFERENCIAS_EN_RESUMEN]:
        txt += f"  - {d}\n"
    extra = len(res.diferencias) - MAX_DIFERENCIAS_EN_RESUMEN
    if extra > 0:
        txt += f"  … y {extra} más (ver registro.log).\n"
    return txt


def main(argv):
    completa = "--completa" in argv
    resto = [a for a in argv if not a.startswith("--")]
    carpeta = resto[0] if resto else os.path.dirname(os.path.abspath(__file__))
    version = None
    try:
        import re
        with open(os.path.join(carpeta, "unificador_pdf.py"), "r", encoding="utf-8") as f:
            m = re.search(r'^APP_VERSION = "([^"]+)"', f.read(), re.M)
        version = m.group(1) if m else None
    except OSError:
        pass
    res = verificar(carpeta, completa=completa, version_esperada=version)
    sys.stdout.write(resumen(res))
    return 0 if res.estado in ("ok", "fuente") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
