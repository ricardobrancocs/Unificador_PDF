"""
Mide el motor masivo con un lote REAL de archivos y comprueba la integridad del resultado.

    python benchmark_lotes.py --datos <carpeta con PDF> --operacion comprimir [--trabajadores 2] [--memoria-mb 3000]
                              [--informe resultado.json] [--valores '{"nivel": "baja"}']

Qué hace (en este orden):
  1. Calcula la huella SHA-256 de todos los originales (fuera de la medición).
  2. Importa la carpeta (se mide aparte) y procesa el trabajo con el motor de verdad (procesos trabajadores incluidos).
  3. Mientras tanto muestrea, cada 0,25 s, la memoria del programa y de TODOS sus procesos hijos (y los nietos, como
     Ghostscript), el uso de CPU de la máquina y la memoria libre.
  4. Al terminar comprueba la integridad: originales intactos (misma huella), cada tarea con su resultado, cada PDF
     resultante se abre y tiene las páginas que corresponden, sin carpetas de preparación ni archivos temporales
     olvidados, y la base de trabajos sin tareas a medias.
  5. Escribe un informe JSON con lo MEDIDO (nada estimado ni extrapolado).

Límites para no consumir recursos sin control: comprueba el espacio en disco antes de empezar, el motor usa el
número de procesos y la memoria que se indican, y si el trabajo pasa de --max-s segundos se cancela y el informe
lo dice (no se presenta como terminado).

Limitaciones de la medición (también van en el informe): el muestreo es cada 0,25 s, así que un pico más corto puede
no verse; en Windows solo se muestrean el programa y sus trabajadores (no los nietos) y no hay uso de CPU.
"""
import argparse
import collections
import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
import threading
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.path.dirname(os.path.dirname(AQUI))
if CODIGO not in sys.path:
    sys.path.insert(0, CODIGO)

import lotes_db as L          # noqa: E402
import lotes_recursos as R    # noqa: E402
import lotes_servicio as V    # noqa: E402

MB = 1024 * 1024
LINUX = sys.platform.startswith("linux")


# ---------------------------------------------------------------------------- huellas
def sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def huellas(carpeta):
    """{ruta relativa: (tamaño, sha256)} de todos los archivos bajo `carpeta`."""
    salida = {}
    for raiz, _, nombres in os.walk(carpeta):
        for n in nombres:
            r = os.path.join(raiz, n)
            salida[os.path.relpath(r, carpeta)] = (os.path.getsize(r), sha256(r))
    return salida


# ---------------------------------------------------------------------------- muestreo de procesos (Linux)
def _leer(ruta):
    try:
        with open(ruta, "r") as f:
            return f.read()
    except OSError:
        return None


def _procesos_linux():
    """{pid: (ppid, rss_mb, pico_mb, nombre)} de todos los procesos legibles."""
    paginas = os.sysconf("SC_PAGE_SIZE")
    out = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        stat = _leer(f"/proc/{d}/stat")
        if not stat:
            continue
        try:
            cola = stat.rsplit(")", 1)[1].split()
            ppid = int(cola[1])
            rss = int(cola[21]) * paginas / MB
        except (IndexError, ValueError):
            continue
        pico = rss
        estado = _leer(f"/proc/{d}/status") or ""
        for linea in estado.splitlines():
            if linea.startswith("VmHWM:"):
                pico = max(rss, int(linea.split()[1]) / 1024)
                break
        out[int(d)] = (ppid, rss, pico, stat[stat.find("(") + 1:stat.rfind(")")])
    return out


def _descendientes(procesos, raiz):
    hijos = collections.defaultdict(list)
    for pid, (ppid, *_r) in procesos.items():
        hijos[ppid].append(pid)
    vistos, pila = [], list(hijos.get(raiz, ()))
    while pila:
        p = pila.pop()
        vistos.append(p)
        pila.extend(hijos.get(p, ()))
    return vistos


def _cpu_total():
    t = _leer("/proc/stat")
    if not t:
        return None
    campos = [int(x) for x in t.splitlines()[0].split()[1:]]
    inactivo = campos[3] + (campos[4] if len(campos) > 4 else 0)
    return sum(campos), inactivo


class Muestreador(threading.Thread):
    def __init__(self, servicio, intervalo=0.25):
        super().__init__(name="muestreo", daemon=True)
        self.servicio, self.intervalo, self.parar = servicio, intervalo, threading.Event()
        self.fase = "importando"
        self.fases = {}
        self.muestras = 0
        self.libre_min = None

    def _fase(self):
        return self.fases.setdefault(self.fase, {"supervisor_mb": 0.0, "hijo_mayor_mb": 0.0, "arbol_total_mb": 0.0,
                                                 "procesos_max": 0, "muestras": 0})

    def tomar(self):
        yo = os.getpid()
        f = self._fase()
        if LINUX:
            todos = _procesos_linux()
            mios = _descendientes(todos, yo)
            sup = max(todos[yo][1], todos[yo][2]) if yo in todos else 0.0
            hijos = [todos[p] for p in mios]
            mayor = max([max(h[1], h[2]) for h in hijos], default=0.0)
            total = (todos[yo][1] if yo in todos else 0.0) + sum(h[1] for h in hijos)
            n = len(hijos)
        else:
            sup = R.memoria_proceso_mb(yo) or 0.0
            pids = self.servicio.motor.pids_trabajadores()
            rss = [R.memoria_proceso_mb(p) or 0.0 for p in pids]
            mayor, total, n = max(rss, default=0.0), sup + sum(rss), len(pids)
        if f["muestras"] == 0:
            f["supervisor_inicio_mb"] = sup
        f["supervisor_mb"] = max(f["supervisor_mb"], sup)
        f["hijo_mayor_mb"] = max(f["hijo_mayor_mb"], mayor)
        f["arbol_total_mb"] = max(f["arbol_total_mb"], total)
        f["procesos_max"] = max(f["procesos_max"], n)
        f["muestras"] += 1
        self.muestras += 1
        libre = R.memoria_libre_mb()
        self.libre_min = libre if self.libre_min is None else min(self.libre_min, libre)

    def run(self):
        while not self.parar.is_set():
            try:
                self.tomar()
            except Exception:           # un fallo de lectura no debe tirar la medición
                pass
            self.parar.wait(self.intervalo)


class Consulta(threading.Thread):
    """Hace lo mismo que la pestaña «Lotes»: pide el resumen de los trabajos cada 0,6 s. Mide cuánto tarda cada vez."""

    def __init__(self, servicio, intervalo=0.6):
        super().__init__(name="consulta", daemon=True)
        self.servicio, self.intervalo, self.parar = servicio, intervalo, threading.Event()
        self.duraciones = []

    def run(self):
        while not self.parar.is_set():
            t = time.perf_counter()
            try:
                self.servicio.resumen_trabajos()
                self.duraciones.append(time.perf_counter() - t)
            except Exception:           # noqa: BLE001
                pass
            self.parar.wait(self.intervalo)

    def resumen(self):
        d = sorted(self.duraciones)
        if not d:
            return None
        return {"consultas": len(d), "intervalo_s": self.intervalo, "media_ms": round(1000 * sum(d) / len(d), 2),
                "p95_ms": round(1000 * d[int(0.95 * (len(d) - 1))], 2), "maxima_ms": round(1000 * d[-1], 2)}


# ---------------------------------------------------------------------------- comprobación de integridad
def _abrir_pdf(ruta, clave=None):
    import pymupdf
    d = pymupdf.open(ruta)
    try:
        if d.needs_pass and not (clave and d.authenticate(clave)):
            return None
        return d.page_count
    finally:
        d.close()


def verificar(servicio, tid, operacion, origen, salida, antes, clave, max_detalles=10):
    """Devuelve (resultado, fallos). `fallos` es una lista corta de textos; vacía si todo está bien."""
    fallos = []
    base = servicio.base

    def falla(texto):
        if len(fallos) < max_detalles:
            fallos.append(texto)

    # 1. originales intactos
    despues = huellas(origen)
    if despues != antes:
        cambiados = [r for r in antes if despues.get(r) != antes[r]]
        falla(f"originales modificados o borrados: {len(cambiados)} (p. ej. {cambiados[:2]})")
    nuevos = [r for r in despues if r not in antes]
    if nuevos:
        falla(f"aparecieron {len(nuevos)} archivos nuevos entre los originales")

    # 2. nada de preparación olvidada, ni temporales
    pendientes = [n for n in os.listdir(salida) if n.startswith("~UnificadorPDF")]
    if pendientes:
        falla(f"quedó carpeta de preparación en la salida: {pendientes}")

    # 3. base de datos coherente
    c = base.contadores(tid)
    for estado in (L.K_PENDIENTE, L.K_EN_CURSO, L.K_CONFIRMANDO):
        if c[estado]:
            falla(f"{c[estado]} tareas quedaron «{estado}»")
    con = base._con
    ic = con.execute("PRAGMA integrity_check").fetchone()[0]
    if ic != "ok":
        falla(f"integrity_check de SQLite: {ic}")

    # 4. cada tarea ok tiene sus salidas, abren y cuadran las páginas
    entradas_pdf = operacion in ("comprimir", "proteger", "desbloquear", "ocr", "dividir", "reparar", "unir")
    salidas_vistas = set()
    pag_entrada = pag_salida = n_salidas = 0
    ultimo = 0
    while True:
        lote = base.lista_tareas(tid, L.K_OK, ultimo, 500)
        if not lote:
            break
        ultimo = lote[-1]["id"]
        for t in lote:
            rutas_ent = [a["ruta"] for a in t["archivos"]]
            if not t["salidas"]:
                falla(f"tarea {t['id']} «ok» sin salidas")
                continue
            for s in t["salidas"]:
                ruta = s["ruta"] if isinstance(s, dict) else s
                if not os.path.isabs(ruta):
                    ruta = os.path.join(salida, ruta)
                n_salidas += 1
                if isinstance(s, dict) and os.path.isfile(ruta) and os.path.getsize(ruta) != s.get("bytes"):
                    falla(f"el tamaño de {ruta} no coincide con el anotado ({s.get('bytes')})")
                if ruta in salidas_vistas:
                    falla(f"salida repetida: {ruta}")
                salidas_vistas.add(ruta)
                if not os.path.isfile(ruta):
                    falla(f"falta la salida {ruta}")
                    continue
                if operacion == "organizar" or operacion == "renombrar":
                    if sha256(ruta) != sha256(rutas_ent[0]):
                        falla(f"la copia no es idéntica al original: {ruta}")
                elif entradas_pdf:
                    try:
                        paginas = _abrir_pdf(ruta, clave)
                    except Exception as e:                      # noqa: BLE001
                        falla(f"no abre {ruta}: {type(e).__name__}")
                        continue
                    if paginas is None:
                        falla(f"pide contraseña que no es la esperada: {ruta}")
                        continue
                    pag_salida += paginas
            if entradas_pdf:
                for r in rutas_ent:
                    pag_entrada += _abrir_pdf(r) or 0
    if entradas_pdf and pag_entrada != pag_salida:
        falla(f"páginas de entrada ({pag_entrada}) ≠ páginas de salida ({pag_salida})")
    # 5. nada suelto en la salida que no sea una salida declarada
    reales = set()
    for raiz, _, nombres in os.walk(salida):
        for n in nombres:
            reales.add(os.path.join(raiz, n))
    sobrantes = reales - salidas_vistas
    if sobrantes:
        falla(f"archivos en la salida que ninguna tarea declara: {len(sobrantes)} (p. ej. {sorted(sobrantes)[:2]})")
    return {"originales_intactos": despues == antes, "tareas_ok": c[L.K_OK], "salidas_declaradas": n_salidas,
            "archivos_en_salida": len(reales), "paginas_entrada": pag_entrada if entradas_pdf else None,
            "paginas_salida": pag_salida if entradas_pdf else None,
            "sqlite_integrity_check": ic}, fallos


def vaciar_cache_de_disco():
    """Linux con permisos de administrador: así los originales se leen del disco y no de la memoria (medición «en frío»)."""
    try:
        os.sync()
        with open("/proc/sys/vm/drop_caches", "w") as f:
            f.write("3")
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------- medición
def medir(a):
    import lotes_pestana as P
    valores = json.loads(a.valores) if a.valores else {}
    opciones, secretos = P.opciones_desde_formulario(a.operacion, valores)
    clave = secretos.get("clave")
    origen = os.path.abspath(a.datos)
    trabajo = tempfile.mkdtemp(prefix="bench_lotes_", dir=a.tmp)
    salida = os.path.join(trabajo, "salida")
    os.makedirs(salida)

    t = time.time()
    antes = huellas(origen)
    bytes_datos = sum(v[0] for v in antes.values())
    t_huellas = time.time() - t
    libre = shutil.disk_usage(trabajo).free / MB
    necesario = bytes_datos / MB * a.factor_salida + a.margen_disco_mb
    if libre < necesario:
        shutil.rmtree(trabajo, True)
        raise SystemExit(f"No hay disco suficiente: libres {libre:.0f} MB, hacen falta ≈{necesario:.0f} MB. No se midió nada.")

    frio = vaciar_cache_de_disco() if a.vaciar_cache else None
    cfg = {"tiempo_max_s": a.tiempo_tarea_s}
    s = V.Servicio(os.path.join(trabajo, "motor"), config=cfg)
    s.configurar(trabajadores=a.trabajadores, presupuesto_mb=a.memoria_mb)
    s.iniciar()
    muestreo = Muestreador(s)
    consulta = Consulta(s)
    inf = {"etiqueta": a.etiqueta, "operacion": a.operacion, "valores": {k: ("***" if "clave" in k else v)
                                                                         for k, v in valores.items()},
           "entorno": entorno(), "configuracion": {"trabajadores": a.trabajadores, "presupuesto_mb": a.memoria_mb,
                                                   "limite_proceso_mb": s.motor.cfg["limite_proceso_mb"]},
           "cache_de_disco_vaciada_antes": frio,
           "datos": {"carpeta": os.path.basename(origen), "archivos": len(antes), "bytes": bytes_datos,
                     "mb": round(bytes_datos / MB, 1), "segundos_huellas_previas": round(t_huellas, 1)}}
    cpu0 = _cpu_total() if LINUX else None
    try:
        muestreo.start()
        consulta.start()
        t0 = time.monotonic()
        r = s.crear_trabajo(a.etiqueta or a.operacion, a.operacion, opciones, salida, [origen],
                            filtros={"extensiones": [".pdf"]} if a.solo_pdf else None, secretos=secretos or None,
                            empezar=False)
        t_import = time.monotonic() - t0
        tid = r["trabajo_id"]
        muestreo.fase = "procesando"
        t1 = time.monotonic()
        s.motor.encolar(tid)
        estado = s.motor.esperar(tid, a.max_s, (L.T_TERMINADO, L.T_PAUSADO, L.T_CANCELADO))
        interrumpido = estado is None
        if interrumpido:
            s.cancelar(tid)
            s.motor.esperar(tid, 120, (L.T_TERMINADO, L.T_PAUSADO, L.T_CANCELADO))
        t_proc = time.monotonic() - t1
        cpu1 = _cpu_total() if LINUX else None
        muestreo.fase = "cerrando"
        c = s.base.contadores(tid)
        fila = s.resumen_trabajos()[0]
        muestreo.parar.set()
        consulta.parar.set()
        muestreo.join(5)
        consulta.join(5)
        pico_sup_final = None
        if LINUX:
            vm = _leer("/proc/self/status") or ""
            for linea in vm.splitlines():
                if linea.startswith("VmHWM:"):
                    pico_sup_final = round(int(linea.split()[1]) / 1024, 1)
        ok = c[L.K_OK]
        inf["importacion"] = {"importados": r["importados"], "repetidos": r["repetidos"], "segundos": round(t_import, 2),
                              "archivos_por_s": round(r["importados"] / t_import, 1) if t_import else None}
        inf["procesamiento"] = {"estado_final": fila["estado"], "interrumpido_por_tiempo": interrumpido,
                                "contadores": {k: v for k, v in c.items() if v}, "segundos": round(t_proc, 2),
                                "tareas_ok_por_s": round(ok / t_proc, 2) if t_proc else None,
                                "archivos_de_entrada_por_s": round(len(antes) / t_proc, 2) if t_proc else None,
                                "mb_originales_por_s": round(bytes_datos / MB / t_proc, 2) if t_proc else None,
                                "cpu_ocupada_pct": (round(100 * (1 - (cpu1[1] - cpu0[1]) / (cpu1[0] - cpu0[0])), 1)
                                                    if cpu0 and cpu1 and cpu1[0] > cpu0[0] else None)}
        inf["memoria"] = {"muestras": muestreo.muestras, "intervalo_s": muestreo.intervalo,
                          "por_fase": {k: {kk: (round(vv, 1) if isinstance(vv, float) else vv) for kk, vv in v.items()}
                                       for k, v in muestreo.fases.items()},
                          "pico_programa_VmHWM_mb": pico_sup_final, "memoria_libre_minima_mb": muestreo.libre_min,
                          "motor": {k: (round(v, 1) if isinstance(v, float) else v)
                                    for k, v in s.motor.estadisticas.items() if k != "pids_detenidos"}}
        inf["consulta_de_estado_como_la_interfaz"] = consulta.resumen()
        s.base._con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        inf["base_de_trabajos_mb"] = round(os.path.getsize(os.path.join(trabajo, "motor", "lotes.db")) / MB, 2)
        resultado, fallos = verificar(s, tid, a.operacion, origen, salida, antes, clave)
        bytes_salida = sum(os.path.getsize(os.path.join(rz, n)) for rz, _, ns in os.walk(salida) for n in ns)
        esperadas = -(-len(antes) // int(opciones.get("max_archivos", 1))) if a.operacion == "unir" else len(antes)
        inf["integridad"] = {**resultado, "tareas_esperadas": esperadas, "fallos": fallos,
                             "correcta": not fallos and not interrumpido and c[L.K_ERROR] == 0 and c[L.K_OK] == esperadas}
        inf["salida_mb"] = round(bytes_salida / MB, 1)
        if c[L.K_ERROR]:
            inf["errores"] = s.errores(tid, 5)
    finally:
        muestreo.parar.set()
        consulta.parar.set()
        s.apagar()
        if not a.conservar:
            shutil.rmtree(trabajo, True)
    inf["limitaciones_de_la_medicion"] = [
        f"Muestreo cada {muestreo.intervalo} s: un pico más corto puede no verse.",
        "Datos sintéticos generados por el propio proyecto; no son documentos reales.",
        "«supervisor» es el proceso que aloja el servicio (intérprete, PyMuPDF y los módulos cargados incluidos); en la "
        "aplicación real se suma la interfaz.",
        "Resultados válidos solo para esta máquina y estas condiciones; no se extrapolan a otras.",
    ]
    return inf


def entorno():
    total = None
    t = _leer("/proc/meminfo") if LINUX else None
    if t:
        total = int(t.splitlines()[0].split()[1]) // 1024
    try:
        import pymupdf
        pm = pymupdf.VersionBind
    except Exception:           # noqa: BLE001
        pm = None
    return {"sistema": platform.platform(), "python": platform.python_version(), "pymupdf": pm,
            "nucleos": os.cpu_count(), "memoria_total_mb": total, "ghostscript": os.environ.get("UNIFICADOR_GS")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--datos", required=True)
    ap.add_argument("--operacion", required=True)
    ap.add_argument("--trabajadores", type=int, default=2)
    ap.add_argument("--memoria-mb", type=int, default=3000)
    ap.add_argument("--valores", help="JSON con los campos del formulario de la operación (p. ej. la contraseña)")
    ap.add_argument("--informe")
    ap.add_argument("--etiqueta", default="")
    ap.add_argument("--tmp", default=None, help="dónde crear la salida y la base de trabajos (por defecto, el temporal)")
    ap.add_argument("--max-s", type=float, default=3600, help="tiempo máximo del trabajo completo")
    ap.add_argument("--tiempo-tarea-s", type=float, default=300)
    ap.add_argument("--factor-salida", type=float, default=1.6, help="espacio que se prevé para el resultado (× datos)")
    ap.add_argument("--margen-disco-mb", type=int, default=2000)
    ap.add_argument("--vaciar-cache", action="store_true", help="vacía la caché de disco antes de procesar (Linux, root)")
    ap.add_argument("--solo-pdf", action="store_true")
    ap.add_argument("--conservar", action="store_true")
    a = ap.parse_args(argv)
    inf = medir(a)
    texto = json.dumps(inf, ensure_ascii=False, indent=1)
    if a.informe:
        with open(a.informe, "w", encoding="utf-8") as f:
            f.write(texto)
    p, i, m = inf["procesamiento"], inf["integridad"], inf["memoria"]["por_fase"].get("procesando", {})
    m = {k: m.get(k, "n/d (duró menos que un muestreo)") for k in ("supervisor_mb", "hijo_mayor_mb", "arbol_total_mb")}
    print(f"{inf['operacion']:<10} {inf['datos']['archivos']:>6} archivos {inf['datos']['mb']:>8.1f} MB | "
          f"importar {inf['importacion']['segundos']:>6.1f} s | procesar {p['segundos']:>7.1f} s = "
          f"{p['tareas_ok_por_s']} tareas/s, {p['archivos_de_entrada_por_s']} archivos/s, {p['mb_originales_por_s']} MB/s | estado {p['estado_final']} "
          f"{p['contadores']} | pico programa {m['supervisor_mb']} MB, hijo mayor {m['hijo_mayor_mb']} MB, "
          f"árbol {m['arbol_total_mb']} MB | integridad {'OK' if i['correcta'] else 'FALLA ' + str(i['fallos'][:3])}")
    return 0 if i["correcta"] else 1


if __name__ == "__main__":
    sys.exit(main())
