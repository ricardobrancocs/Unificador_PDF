"""
Escritura segura del motor masivo: «el resultado aparece completo o no aparece».

Cómo funciona (por cada tarea):
  1. `preparar`   : el trabajador escribe SOLO en una carpeta de preparación dentro de la carpeta de destino (mismo
                    disco, así el último paso es un renombrado atómico). Nada de lo que hay ahí cuenta como resultado.
  2. `verificar_salidas` : cada archivo existe, no está vacío y está dentro de la preparación.
  3. `planificar`: se decide el nombre FINAL de cada archivo. Política «numerar» (la normal): si ya existe uno con ese
                    nombre —por ejemplo el propio original— se usa «nombre (1)»; nunca se pisa nada. Política «omitir»: si
                    existe alguno, no se mueve nada.
  4. `confirmar` : cada archivo se mueve con `mover_sin_pisar`, que NUNCA sobrescribe (aunque otro programa cree ese
                    nombre justo en ese instante). Es repetible: tras un cierre brusco se puede volver a llamar con el
                    mismo plan (el diario lo guarda la base) y completa lo que faltaba sin duplicar nada.
  5. `limpiar_preparacion`: se borra la carpeta de preparación (solo si lleva el prefijo del motor).
Si algo falla antes del paso 4, la carpeta del usuario queda exactamente como estaba.
"""
import os
import shutil

PREFIJO = "~UnificadorPDF_pendiente"


class ResultadoPerdido(Exception):
    """El archivo ya no está ni en la preparación ni en el destino."""


def ruta_preparacion(carpeta_salida, trabajo_id, tarea_id):
    return os.path.join(carpeta_salida, PREFIJO, f"t{trabajo_id}_{tarea_id}")


def _borrar_arbol(ruta):
    def corregir(funcion, camino, info):
        try:
            os.chmod(camino, 0o700)
            funcion(camino)
        except OSError:
            pass
    shutil.rmtree(ruta, onerror=corregir)


def preparar(carpeta_salida, trabajo_id, tarea_id):
    """Crea (vacía) la carpeta de preparación de una tarea; si había restos de un intento anterior, los borra."""
    ruta = ruta_preparacion(carpeta_salida, trabajo_id, tarea_id)
    if os.path.isdir(ruta):
        _borrar_arbol(ruta)
    os.makedirs(ruta)
    return ruta


def limpiar_preparacion(ruta):
    """Borra una carpeta de preparación y, si quedó vacía, la carpeta que las agrupa. Se niega a borrar otra cosa."""
    padre = os.path.dirname(os.path.abspath(ruta))
    if not os.path.basename(padre).startswith(PREFIJO):
        raise ValueError(f"«{ruta}» no es una carpeta de preparación del programa; no se borra.")
    if os.path.isdir(ruta):
        _borrar_arbol(ruta)
    try:
        os.rmdir(padre)
    except OSError:
        pass


def verificar_salidas(preparacion, relativas):
    """Lista de problemas (vacía = todo bien)."""
    raiz = os.path.realpath(preparacion)
    problemas = []
    for rel in relativas:
        ruta = os.path.realpath(os.path.join(preparacion, rel))
        if not ruta.startswith(raiz + os.sep):
            problemas.append(f"«{rel}» queda fuera de la carpeta de preparación")
        elif not os.path.isfile(ruta):
            problemas.append(f"«{rel}» falta")
        elif os.path.getsize(ruta) == 0:
            problemas.append(f"«{rel}» está vacío")
    return problemas


def _con_numero(destino, n):
    base, ext = os.path.splitext(destino)
    return f"{base} ({n}){ext}"


def planificar(carpeta_salida, preparacion, relativas, politica="numerar"):
    """Devuelve (plan, motivo). plan = [{origen, destino, bytes, mtime_ns}] o None si la política «omitir» lo impide."""
    reservados, plan = set(), []
    for rel in relativas:
        origen = os.path.join(preparacion, rel)
        destino = os.path.join(carpeta_salida, rel)
        if politica == "omitir":
            if os.path.lexists(destino):
                return None, f"ya existe «{rel}» en la carpeta de destino"
        else:
            n, candidato = 0, destino
            while os.path.lexists(candidato) or os.path.normcase(candidato) in reservados:
                n += 1
                candidato = _con_numero(destino, n)
            destino = candidato
        reservados.add(os.path.normcase(destino))
        st = os.stat(origen)
        plan.append({"origen": origen, "destino": destino, "bytes": st.st_size, "mtime_ns": st.st_mtime_ns})
    return plan, None


def mover_sin_pisar(origen, destino):
    """Mueve un archivo y lanza FileExistsError (sin tocar nada) si el destino ya existe. Nunca sobrescribe."""
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    if os.name == "nt":
        os.rename(origen, destino)          # en Windows rename falla si el destino existe
        return
    try:
        os.link(origen, destino)            # en Linux/Mac, enlazar falla si el destino existe
    except FileExistsError:
        raise
    except OSError:                          # el sistema de archivos no admite enlaces: comprobar y renombrar
        if os.path.lexists(destino):
            raise FileExistsError(destino)
        os.rename(origen, destino)
        return
    os.unlink(origen)


def _es_el_mismo(e, destino):
    try:
        st = os.stat(destino)
    except OSError:
        return False
    return st.st_size == e["bytes"] and st.st_mtime_ns == e["mtime_ns"]


def confirmar(plan):
    """Mueve cada archivo preparado a su destino. Se puede repetir con el mismo plan. Devuelve el plan con los
    nombres finales (un nombre puede cambiar a «(n)» si apareció otro archivo en ese instante)."""
    final = []
    for e in plan:
        origen, destino = e["origen"], e["destino"]
        if not os.path.lexists(origen):
            if _es_el_mismo(e, destino):                       # ya se había movido (confirmación repetida)
                final.append(dict(e))
                continue
            raise ResultadoPerdido(f"«{os.path.basename(destino)}» no está ni en la preparación ni en el destino.")
        n = 0
        while True:
            try:
                mover_sin_pisar(origen, destino)
                break
            except FileExistsError:
                if os.path.lexists(origen) and _mismo_archivo(origen, destino):
                    os.unlink(origen)                           # cierre entre «enlazar» y «borrar»: ya estaba movido
                    break
                n += 1
                destino = _con_numero(e["destino"], n)
        final.append({**e, "destino": destino})
    return final


def revertir(plan):
    """Deshace una confirmación que no pudo completarse: quita del destino lo que ESTE plan movió (se reconoce por
    tamaño y fecha). Lo que no sea reconocible como propio no se toca."""
    for e in plan:
        if not os.path.lexists(e["origen"]) and _es_el_mismo(e, e["destino"]):
            try:
                os.remove(e["destino"])
            except OSError:
                pass


def _mismo_archivo(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def falta_espacio(carpeta, necesario):
    """None si hay espacio; si no, un mensaje claro. Se pide un 10 % más de lo estimado, más 1 MB de margen."""
    try:
        libre = shutil.disk_usage(carpeta).free
    except OSError:
        return None
    requerido = int(necesario * 1.10) + 1024 * 1024
    if libre < requerido:
        mb = lambda n: f"{n / 1048576:.0f} MB"
        return f"no hay espacio suficiente en el disco de destino (hacen falta unos {mb(requerido)} y quedan {mb(libre)})"
    return None
