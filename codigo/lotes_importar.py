"""
Importación masiva de archivos y carpetas completas (motor masivo, Fase 1).

Qué hace:
  · Recorre carpetas de forma ITERATIVA (sin recursión: no hay límite de profundidad por la pila de Python) y
    PEREZOSA (un generador: nunca arma la lista completa en memoria).
  · NO abre los archivos ni cuenta páginas ni convierte nada: solo lee nombre, tamaño y fechas. Abrir miles de
    documentos al importar sería trabajo pesado escondido (así lo hace la lista de la v3.3.1).
  · No sigue enlaces simbólicos ni uniones: un enlace mal puesto podría llevar fuera de la carpeta elegida o formar
    ciclos infinitos.
  · Filtros: extensión, tamaño, fecha de modificación y de creación, nombre (incluir/excluir con comodines).
  · Omite temporales de Office (~$…), Thumbs.db, desktop.ini, ocultos y archivos «solo en la nube» de OneDrive
    (abrirlos haría que Windows los descargue: una conexión que el usuario no pidió).
  · Una carpeta sin permiso no detiene el recorrido: se informa y se sigue.
  · Escribe en la base por lotes (una transacción cada 500) y se puede cancelar en cualquier momento; lo ya
    importado se conserva.
"""
import fnmatch
import os
import time

PREFIJOS_PROPIOS = ("~UnificadorPDF",)          # carpetas de preparación del propio motor: nunca se importan
NOMBRES_TEMPORALES = {"thumbs.db", "desktop.ini", ".ds_store"}
ATR_OCULTO, ATR_SISTEMA = 0x2, 0x4
ATR_NUBE = 0x400000 | 0x40000 | 0x1000          # RECALL_ON_DATA_ACCESS | RECALL_ON_OPEN | OFFLINE
LARGO_RUTA_SEGURO = 240                         # a partir de aquí en Windows se usa el prefijo \\?\


def ruta_larga(ruta):
    """En Windows, las rutas de ~260 caracteres o más necesitan el prefijo \\\\?\\ para poder abrirse."""
    if os.name != "nt":
        return ruta
    ruta = os.path.abspath(ruta)
    if len(ruta) < LARGO_RUTA_SEGURO or ruta.startswith("\\\\?\\"):
        return ruta
    if ruta.startswith("\\\\"):
        return "\\\\?\\UNC\\" + ruta[2:]
    return "\\\\?\\" + ruta


def atributos(entrada, st):
    """Atributos de Windows del archivo (0 en otros sistemas). Aparte para poder simularlos en las pruebas."""
    return getattr(st, "st_file_attributes", 0)


def normalizar_filtros(filtros):
    f = {"extensiones": None, "tam_min": None, "tam_max": None, "modif_desde": None, "modif_hasta": None,
         "creado_desde": None, "creado_hasta": None, "incluir": [], "excluir": [], "subcarpetas": True,
         "profundidad_max": None, "incluir_ocultos": False, "omitir_nube": True}
    desconocidos = set(filtros) - set(f)
    if desconocidos:
        raise ValueError(f"filtro desconocido: {sorted(desconocidos)}")
    f.update(filtros)
    if f["extensiones"] is not None:
        f["extensiones"] = sorted({("." + e.lower().lstrip(".")) for e in f["extensiones"]})
    f["incluir"] = [p.lower() for p in f["incluir"]]
    f["excluir"] = [p.lower() for p in f["excluir"]]
    return f


def _depurar_origenes(origenes, subcarpetas):
    """Quita repetidos y, si se recorren subcarpetas, lo que ya queda dentro de otra carpeta elegida."""
    vistos, lista = set(), []
    for o in origenes:
        a = os.path.abspath(o)
        k = os.path.normcase(a)
        if k not in vistos:
            vistos.add(k)
            lista.append((k, a))
    if not subcarpetas:
        return [a for _, a in lista]
    carpetas = [k for k, a in lista if os.path.isdir(a)]
    salida = []
    for k, a in lista:
        if any(k != c and k.startswith(c.rstrip(os.sep) + os.sep) for c in carpetas):
            continue
        salida.append(a)
    return salida


def _es_temporal(nombre):
    n = nombre.lower()
    return nombre.startswith("~$") or n in NOMBRES_TEMPORALES or n.endswith(".tmp") or nombre.startswith(PREFIJOS_PROPIOS)


def _es_oculto(nombre, atr):
    return nombre.startswith(".") or bool(atr & (ATR_OCULTO | ATR_SISTEMA))


def _evaluar(entrada, st, f):
    """Devuelve None si el archivo pasa todos los filtros, o el motivo por el que se descarta."""
    nombre = entrada.name
    if _es_temporal(nombre):
        return "temporal"
    atr = atributos(entrada, st)
    if not f["incluir_ocultos"] and _es_oculto(nombre, atr):
        return "oculto"
    if f["omitir_nube"] and atr & ATR_NUBE:
        return "nube"
    if f["extensiones"] is not None and os.path.splitext(nombre)[1].lower() not in f["extensiones"]:
        return "extension"
    bajo = nombre.lower()
    if f["incluir"] and not any(fnmatch.fnmatchcase(bajo, p) for p in f["incluir"]):
        return "nombre"
    if any(fnmatch.fnmatchcase(bajo, p) for p in f["excluir"]):
        return "nombre"
    if f["tam_min"] is not None and st.st_size < f["tam_min"]:
        return "tamano_min"
    if f["tam_max"] is not None and st.st_size > f["tam_max"]:
        return "tamano_max"
    if f["modif_desde"] is not None and st.st_mtime < f["modif_desde"]:
        return "fecha"
    if f["modif_hasta"] is not None and st.st_mtime > f["modif_hasta"]:
        return "fecha"
    if f["creado_desde"] is not None or f["creado_hasta"] is not None:
        creado = getattr(st, "st_birthtime", st.st_ctime)
        if f["creado_desde"] is not None and creado < f["creado_desde"]:
            return "fecha"
        if f["creado_hasta"] is not None and creado > f["creado_hasta"]:
            return "fecha"
    return None


def recorrer(origenes, filtros, cancelar=None):
    """Generador de eventos:
         ("archivo", ruta, tam, mtime_ns, ext)   archivo que pasa los filtros
         ("descartado", motivo, ruta)            archivo o carpeta que no se toma
         ("sin_acceso", ruta, mensaje)           carpeta o archivo que no se pudo leer
         ("carpeta", ruta)                       se entró en una carpeta
    """
    for origen in _depurar_origenes(origenes, filtros["subcarpetas"]):
        if cancelar is not None and cancelar.is_set():
            return
        if os.path.islink(origen):
            yield ("descartado", "enlace", origen)
            continue
        if os.path.isfile(origen):
            try:
                st = os.stat(ruta_larga(origen))
            except OSError as e:
                yield ("sin_acceso", origen, str(e))
                continue
            motivo = _evaluar(_Nombre(origen), st, filtros)
            if motivo:
                yield ("descartado", motivo, origen)
            else:
                yield ("archivo", ruta_larga(origen), st.st_size, st.st_mtime_ns, os.path.splitext(origen)[1].lower())
            continue
        if not os.path.isdir(origen):
            yield ("sin_acceso", origen, "no existe o no se puede leer")
            continue
        pila = [(origen, 0)]
        while pila:
            carpeta, nivel = pila.pop()
            if cancelar is not None and cancelar.is_set():
                return
            try:
                with os.scandir(ruta_larga(carpeta)) as it:
                    entradas = sorted(it, key=lambda e: e.name.casefold())
            except OSError as e:
                yield ("sin_acceso", carpeta, str(e))
                continue
            yield ("carpeta", carpeta)
            subcarpetas = []
            for e in entradas:
                if cancelar is not None and cancelar.is_set():
                    return
                ruta = os.path.join(carpeta, e.name)
                try:
                    es_enlace = e.is_symlink() or getattr(e, "is_junction", lambda: False)()
                    if es_enlace:
                        yield ("descartado", "enlace", ruta)
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if _es_temporal(e.name) or (not filtros["incluir_ocultos"] and e.name.startswith(".")):
                            yield ("descartado", "temporal" if _es_temporal(e.name) else "oculto", ruta)
                        elif filtros["subcarpetas"] and (filtros["profundidad_max"] is None
                                                         or nivel < filtros["profundidad_max"]):
                            subcarpetas.append((ruta, nivel + 1))
                        continue
                    if not e.is_file(follow_symlinks=False):
                        continue
                    st = e.stat(follow_symlinks=False)
                except OSError as err:
                    yield ("sin_acceso", ruta, str(err))
                    continue
                motivo = _evaluar(e, st, filtros)
                if motivo:
                    yield ("descartado", motivo, ruta)
                else:
                    yield ("archivo", ruta, st.st_size, st.st_mtime_ns, os.path.splitext(e.name)[1].lower())
            pila.extend(reversed(subcarpetas))      # así las subcarpetas salen en orden alfabético


class _Nombre:
    """Lo mínimo de un DirEntry para evaluar un archivo elegido a mano."""

    def __init__(self, ruta):
        self.name = os.path.basename(ruta)


class _Resumen:
    def __init__(self):
        self.d = {"carpetas": 0, "vistos": 0, "aceptados": 0, "nuevos": 0, "repetidos": 0, "descartados": {},
                  "sin_acceso": [], "n_sin_acceso": 0, "bytes": 0, "por_extension": {}, "cancelado": False}
        self._ext = {}

    def evento(self, ev):
        d = self.d
        if ev[0] == "archivo":
            d["vistos"] += 1
            d["aceptados"] += 1
            d["bytes"] += ev[2]
            x = self._ext.setdefault(ev[4], [0, 0])
            x[0] += 1
            x[1] += ev[2]
        elif ev[0] == "descartado":
            d["vistos"] += 1
            d["descartados"][ev[1]] = d["descartados"].get(ev[1], 0) + 1
        elif ev[0] == "sin_acceso":
            d["n_sin_acceso"] += 1
            if len(d["sin_acceso"]) < 50:
                d["sin_acceso"].append(ev[1])
        elif ev[0] == "carpeta":
            d["carpetas"] += 1

    def final(self):
        self.d["por_extension"] = {k: (v[0], v[1]) for k, v in sorted(self._ext.items())}
        return self.d


def _bucle(origenes, filtros, cancelar, emitir, cada, al_aceptar=None, al_terminar_lote=None, lote=500):
    res = _Resumen()
    ultimo = time.monotonic()
    pendientes = []
    for ev in recorrer(origenes, filtros, cancelar):
        res.evento(ev)
        if ev[0] == "archivo" and al_aceptar is not None:
            pendientes.append((ev[1], ev[2], ev[3]))
            if len(pendientes) >= lote:
                al_terminar_lote(pendientes)
                pendientes = []
        if emitir is not None and time.monotonic() - ultimo >= cada:
            ultimo = time.monotonic()
            emitir(dict(res.d))
    if pendientes and al_terminar_lote is not None:
        al_terminar_lote(pendientes)
    res.d["cancelado"] = bool(cancelar is not None and cancelar.is_set())
    final = res.final()
    if emitir is not None:
        emitir(dict(final))
    return final


def analizar(origenes, filtros, cancelar=None, emitir=None, cada=0.25):
    """Cuenta lo que se importaría (por extensión y tamaño), sin tocar la base ni los archivos."""
    return _bucle(origenes, filtros, cancelar, emitir, cada)


def importar(base, trabajo_id, origenes, filtros, cancelar=None, emitir=None, lote=500, cada=0.25):
    """Importa a la base lo que pasa los filtros. Marca el trabajo como importado solo si no se canceló."""
    acumulado = {"nuevos": 0, "repetidos": 0}

    def guardar(filas):
        n, r = base.agregar_archivos(trabajo_id, filas)
        acumulado["nuevos"] += n
        acumulado["repetidos"] += r

    def emitir_con_cuentas(d):
        d["nuevos"], d["repetidos"] = acumulado["nuevos"], acumulado["repetidos"]
        if emitir is not None:
            emitir(d)

    resumen = _bucle(origenes, filtros, cancelar, emitir_con_cuentas, cada, al_aceptar=True, al_terminar_lote=guardar,
                     lote=lote)
    resumen["nuevos"], resumen["repetidos"] = acumulado["nuevos"], acumulado["repetidos"]
    if not resumen["cancelado"]:
        base.marcar_importado(trabajo_id)
    return resumen
