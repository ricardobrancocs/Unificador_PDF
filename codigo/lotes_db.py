"""
Base de estado del motor masivo (SQLite LOCAL).

Qué guarda: trabajos de procesamiento, la lista de archivos que se importaron (ruta, tamaño, fecha) y el estado de
cada tarea. NUNCA guarda el contenido de un documento (no hay columnas BLOB; hay una prueba que lo comprueba).

Reglas de diseño:
  · Cada instalación tiene su propia base, en el equipo (no se comparte ni se sincroniza). Se rechaza una carpeta de
    red: SQLite en modo WAL no es fiable sobre recursos compartidos.
  · UN solo escritor: el supervisor del motor. Los trabajadores (procesos) nunca abren la base. La interfaz lee con
    una conexión de solo lectura (`lector()`), que en modo WAL no bloquea al escritor.
  · Este módulo es el ÚNICO que importa sqlite3. Las herramientas individuales de UnificadorPDF no lo usan.
  · Una base dañada no se borra en silencio: se aparta con otro nombre y se crea una nueva (`apartada`).
"""
import contextlib
import json
import os
import pathlib
import sqlite3
import threading
import time

VERSION_ESQUEMA = 1

# estados de un trabajo
T_PREPARANDO = "preparando"       # se están importando archivos
T_LISTO = "listo"                 # importado, aún no iniciado
T_EN_CURSO = "en_curso"
T_PAUSADO = "pausado"
T_CANCELANDO = "cancelando"
T_CANCELADO = "cancelado"
T_TERMINADO = "terminado"
ESTADOS_ACTIVOS = (T_PREPARANDO, T_EN_CURSO, T_CANCELANDO)
ESTADOS_FINALES = (T_CANCELADO, T_TERMINADO)

# estados de una tarea
K_PENDIENTE = "pendiente"
K_EN_CURSO = "en_curso"
K_CONFIRMANDO = "confirmando"     # el resultado está completo y se está moviendo al destino (hay diario)
K_OK = "ok"
K_ERROR = "error"
K_OMITIDO = "omitido"
K_CANCELADO = "cancelado"
ESTADOS_TAREA = (K_PENDIENTE, K_EN_CURSO, K_CONFIRMANDO, K_OK, K_ERROR, K_OMITIDO, K_CANCELADO)

MAX_TEXTO = 500                   # los mensajes de error se guardan cortos

# Nombres de opciones que son contraseñas. NUNCA se guardan en la base: el supervisor las mantiene solo en memoria.
CLAVES_SECRETAS = ("clave", "clave_duenio", "password", "contrasena")


class ErrorBase(Exception):
    pass


def es_ruta_red(ruta):
    """True si la ruta está en un recurso de red (UNC o unidad de red asignada)."""
    ruta = os.path.abspath(ruta) if not ruta.startswith(("\\\\", "//")) else ruta
    if ruta.startswith("\\\\?\\") and not ruta.startswith("\\\\?\\UNC\\"):
        ruta = ruta[4:]
    elif ruta.startswith("\\\\?\\UNC\\"):
        return True
    if ruta.startswith(("\\\\", "//")):
        return True
    if os.name == "nt" and len(ruta) >= 2 and ruta[1] == ":":
        try:
            import ctypes
            return ctypes.windll.kernel32.GetDriveTypeW(ruta[:3]) == 4      # DRIVE_REMOTE
        except Exception:
            return False
    return False


_ESQUEMA = """
CREATE TABLE IF NOT EXISTS meta(clave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE IF NOT EXISTS trabajos(
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    operacion TEXT NOT NULL,
    opciones TEXT NOT NULL,
    carpeta_salida TEXT NOT NULL,
    estado TEXT NOT NULL,
    importado INTEGER NOT NULL DEFAULT 0,
    creado REAL NOT NULL,
    iniciado REAL,
    terminado REAL
);
CREATE TABLE IF NOT EXISTS archivos(
    id INTEGER PRIMARY KEY,
    trabajo_id INTEGER NOT NULL REFERENCES trabajos(id) ON DELETE CASCADE,
    ruta TEXT NOT NULL,
    ruta_norm TEXT NOT NULL,
    tam INTEGER,
    mtime_ns INTEGER,
    UNIQUE(trabajo_id, ruta_norm)
);
CREATE TABLE IF NOT EXISTS tareas(
    id INTEGER PRIMARY KEY,
    trabajo_id INTEGER NOT NULL REFERENCES trabajos(id) ON DELETE CASCADE,
    orden INTEGER NOT NULL,
    origen_archivo INTEGER,
    estado TEXT NOT NULL,
    intentos INTEGER NOT NULL DEFAULT 0,
    codigo TEXT,
    error TEXT,
    salidas TEXT,
    ms INTEGER,
    preparacion TEXT,
    inicio REAL,
    fin REAL
);
CREATE INDEX IF NOT EXISTS tareas_por_estado ON tareas(trabajo_id, estado, id);
CREATE TABLE IF NOT EXISTS tarea_archivos(
    tarea_id INTEGER NOT NULL REFERENCES tareas(id) ON DELETE CASCADE,
    archivo_id INTEGER NOT NULL REFERENCES archivos(id) ON DELETE CASCADE,
    pos INTEGER NOT NULL,
    PRIMARY KEY(tarea_id, pos)
);
CREATE INDEX IF NOT EXISTS tarea_archivos_por_archivo ON tarea_archivos(archivo_id);
CREATE TABLE IF NOT EXISTS eventos(
    id INTEGER PRIMARY KEY,
    trabajo_id INTEGER REFERENCES trabajos(id) ON DELETE CASCADE,
    t REAL NOT NULL,
    nivel TEXT NOT NULL,
    texto TEXT NOT NULL
);
"""


def _recortar(texto):
    if texto is None:
        return None
    texto = str(texto)
    return texto if len(texto) <= MAX_TEXTO else texto[:MAX_TEXTO - 1] + "…"


class BaseLotes:
    def __init__(self, ruta_db):
        ruta_db = str(ruta_db)
        if es_ruta_red(ruta_db):
            raise ErrorBase("La base de trabajos debe estar en una carpeta de ESTE equipo, no en un recurso de red.")
        self.ruta = os.path.abspath(ruta_db)
        os.makedirs(os.path.dirname(self.ruta), exist_ok=True)
        self.apartada = None
        self._lock = threading.RLock()
        self._con = None
        try:
            self._abrir()
        except (sqlite3.DatabaseError, ErrorBase):
            self._apartar_y_crear()

    # ------------------------------------------------------------------ apertura
    def _abrir(self):
        con = sqlite3.connect(self.ruta, check_same_thread=False, isolation_level=None, timeout=10)
        try:
            con.row_factory = sqlite3.Row
            modo = con.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(modo).lower() != "wal":
                raise ErrorBase("No se pudo activar el modo WAL en esa carpeta.")
            con.execute("PRAGMA synchronous=FULL")
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("PRAGMA secure_delete=ON")        # lo que se quita (rutas, nombres) se sobrescribe, no queda legible
            con.execute("PRAGMA busy_timeout=10000")
            ok = con.execute("PRAGMA quick_check").fetchone()[0]
            if ok != "ok":
                raise sqlite3.DatabaseError(f"la comprobación de la base falló: {ok}")
            con.executescript(_ESQUEMA)
            fila = con.execute("SELECT valor FROM meta WHERE clave='version_esquema'").fetchone()
            if fila is None:
                con.execute("INSERT INTO meta(clave, valor) VALUES('version_esquema', ?)", (str(VERSION_ESQUEMA),))
            elif int(fila[0]) > VERSION_ESQUEMA:
                raise ErrorBase("La base de trabajos es de una versión más nueva del programa.")
        except BaseException:
            con.close()
            raise
        self._con = con

    def _apartar_y_crear(self):
        """La base está dañada: se aparta (no se borra) y se empieza una nueva."""
        sello = time.strftime("%Y%m%d-%H%M%S")
        destino = f"{self.ruta}.corrupta-{sello}"
        n = 1
        while os.path.exists(destino):
            n += 1
            destino = f"{self.ruta}.corrupta-{sello}-{n}"
        for sufijo in ("", "-wal", "-shm"):
            origen = self.ruta + sufijo
            if os.path.exists(origen):
                try:
                    os.replace(origen, destino + sufijo)
                except OSError as e:
                    raise ErrorBase(f"No se pudo apartar la base dañada: {e}")
        self.apartada = destino
        self._abrir()

    def cerrar(self):
        with self._lock:
            if self._con is not None:
                try:
                    self._con.close()
                finally:
                    self._con = None

    def lector(self):
        """Conexión de SOLO LECTURA para la interfaz (no bloquea al escritor gracias al modo WAL)."""
        uri = pathlib.Path(self.ruta).as_uri() + "?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    @contextlib.contextmanager
    def _tx(self):
        """Transacción de escritura: todo o nada."""
        with self._lock:
            self._con.execute("BEGIN IMMEDIATE")
            try:
                yield self._con
            except BaseException:
                self._con.execute("ROLLBACK")
                raise
            else:
                self._con.execute("COMMIT")

    def _uno(self, sql, args=()):
        with self._lock:
            return self._con.execute(sql, args).fetchone()

    def _todos(self, sql, args=()):
        with self._lock:
            return self._con.execute(sql, args).fetchall()

    # ------------------------------------------------------------------ información
    def version_esquema(self):
        return int(self._uno("SELECT valor FROM meta WHERE clave='version_esquema'")[0])

    def modo_diario(self):
        return self._uno("PRAGMA journal_mode")[0]

    # ------------------------------------------------------------------ trabajos
    def crear_trabajo(self, nombre, operacion, opciones, carpeta_salida):
        if any(k in opciones for k in CLAVES_SECRETAS):
            raise ErrorBase("Las contraseñas no se guardan en la base de datos del programa: se mantienen solo en "
                            "memoria mientras dura el trabajo.")
        with self._tx() as con:
            cur = con.execute(
                "INSERT INTO trabajos(nombre, operacion, opciones, carpeta_salida, estado, creado) VALUES(?,?,?,?,?,?)",
                (_recortar(nombre), operacion, json.dumps(opciones, ensure_ascii=False, sort_keys=True),
                 os.path.abspath(carpeta_salida), T_PREPARANDO, time.time()))
            return cur.lastrowid

    @staticmethod
    def _trabajo(fila):
        if fila is None:
            return None
        d = dict(fila)
        d["opciones"] = json.loads(d["opciones"])
        return d

    def trabajo(self, trabajo_id):
        return self._trabajo(self._uno("SELECT * FROM trabajos WHERE id=?", (trabajo_id,)))

    def trabajos(self):
        return [self._trabajo(f) for f in self._todos("SELECT * FROM trabajos ORDER BY id DESC")]

    def cambiar_estado(self, trabajo_id, estado):
        ahora = time.time()
        with self._tx() as con:
            con.execute("UPDATE trabajos SET estado=? WHERE id=?", (estado, trabajo_id))
            if estado == T_EN_CURSO:
                con.execute("UPDATE trabajos SET iniciado=COALESCE(iniciado, ?), terminado=NULL WHERE id=?",
                            (ahora, trabajo_id))
            elif estado in ESTADOS_FINALES:
                con.execute("UPDATE trabajos SET terminado=? WHERE id=?", (ahora, trabajo_id))

    def marcar_importado(self, trabajo_id):
        with self._tx() as con:
            con.execute("UPDATE trabajos SET importado=1 WHERE id=?", (trabajo_id,))

    def borrar_trabajo(self, trabajo_id):
        """Quita un trabajo (con sus archivos, tareas y bitácora). Nunca uno que esté en marcha."""
        with self._tx() as con:
            fila = con.execute("SELECT estado FROM trabajos WHERE id=?", (trabajo_id,)).fetchone()
            if fila is None:
                return
            if fila[0] in (T_EN_CURSO, T_CANCELANDO):
                raise ErrorBase("El trabajo está en marcha: páusalo o cancélalo antes de quitarlo.")
            con.execute("DELETE FROM trabajos WHERE id=?", (trabajo_id,))

    def borrar_historial(self):
        """Borra los trabajos TERMINADOS o CANCELADOS (con sus archivos y tareas). Devuelve cuántos."""
        with self._tx() as con:
            return con.execute("DELETE FROM trabajos WHERE estado IN (?,?)", ESTADOS_FINALES).rowcount

    # ------------------------------------------------------------------ archivos
    def agregar_archivos(self, trabajo_id, filas):
        """filas: (ruta, tam, mtime_ns). Devuelve (nuevos, repetidos). Una ruta ya agregada al trabajo se ignora."""
        filas = [(trabajo_id, r, os.path.normcase(os.path.abspath(r)), t, m) for r, t, m in filas]
        with self._tx() as con:
            antes = con.total_changes
            con.executemany("INSERT OR IGNORE INTO archivos(trabajo_id, ruta, ruta_norm, tam, mtime_ns) "
                            "VALUES(?,?,?,?,?)", filas)
            nuevos = con.total_changes - antes
        return nuevos, len(filas) - nuevos

    def total_archivos(self, trabajo_id):
        return self._uno("SELECT COUNT(*) FROM archivos WHERE trabajo_id=?", (trabajo_id,))[0]

    # ------------------------------------------------------------------ tareas
    def _siguiente_orden(self, con, trabajo_id):
        return con.execute("SELECT COALESCE(MAX(orden), 0) FROM tareas WHERE trabajo_id=?", (trabajo_id,)).fetchone()[0]

    def crear_tareas(self, trabajo_id):
        """Una tarea por archivo que todavía no tenga una (numeradas 1, 2, 3… dentro del trabajo). Se puede llamar
        varias veces sin duplicar: solo crea las de los archivos agregados después."""
        with self._tx() as con:
            con.execute(
                "INSERT INTO tareas(trabajo_id, orden, origen_archivo, estado) "
                "SELECT a.trabajo_id, ? + ROW_NUMBER() OVER (ORDER BY a.id), a.id, ? FROM archivos a "
                "WHERE a.trabajo_id=? AND NOT EXISTS "
                "(SELECT 1 FROM tarea_archivos ta JOIN tareas t ON t.id=ta.tarea_id "
                " WHERE ta.archivo_id=a.id AND t.trabajo_id=a.trabajo_id) ORDER BY a.id",
                (self._siguiente_orden(con, trabajo_id), K_PENDIENTE, trabajo_id))
            con.execute(
                "INSERT INTO tarea_archivos(tarea_id, archivo_id, pos) "
                "SELECT t.id, t.origen_archivo, 0 FROM tareas t WHERE t.trabajo_id=? AND t.origen_archivo IS NOT NULL "
                "AND NOT EXISTS (SELECT 1 FROM tarea_archivos x WHERE x.tarea_id=t.id)", (trabajo_id,))

    def crear_tareas_agrupadas(self, trabajo_id, max_archivos, max_bytes=None):
        """Para operaciones que juntan varios archivos en uno (unir): una tarea por GRUPO de archivos consecutivos, con
        hasta «max_archivos» y, si se indica, hasta «max_bytes» (un archivo más grande que el tope va solo).
        Solo agrupa archivos que aún no tienen tarea. Devuelve cuántas tareas creó."""
        if max_archivos < 1:
            raise ValueError("un grupo necesita al menos 1 archivo")
        with self._tx() as con:
            libres = con.execute(
                "SELECT a.id, COALESCE(a.tam, 0) FROM archivos a WHERE a.trabajo_id=? AND NOT EXISTS "
                "(SELECT 1 FROM tarea_archivos ta JOIN tareas t ON t.id=ta.tarea_id "
                " WHERE ta.archivo_id=a.id AND t.trabajo_id=a.trabajo_id) ORDER BY a.id", (trabajo_id,)).fetchall()
            grupos, actual, peso = [], [], 0
            for archivo_id, tam in libres:
                if actual and (len(actual) >= max_archivos or (max_bytes is not None and peso + tam > max_bytes)):
                    grupos.append(actual)
                    actual, peso = [], 0
                actual.append(archivo_id)
                peso += tam
            if actual:
                grupos.append(actual)
            orden = self._siguiente_orden(con, trabajo_id)
            for g in grupos:
                orden += 1
                tarea_id = con.execute("INSERT INTO tareas(trabajo_id, orden, estado) VALUES(?,?,?)",
                                       (trabajo_id, orden, K_PENDIENTE)).lastrowid
                con.executemany("INSERT INTO tarea_archivos(tarea_id, archivo_id, pos) VALUES(?,?,?)",
                                [(tarea_id, a, pos) for pos, a in enumerate(g)])
            return len(grupos)

    def _con_archivos(self, filas_tarea):
        tareas = []
        for f in filas_tarea:
            d = dict(f)
            d["salidas"] = json.loads(d["salidas"]) if d.get("salidas") else []
            d["archivos"] = [dict(a) for a in self._con.execute(
                "SELECT a.id, a.ruta, a.tam, a.mtime_ns FROM tarea_archivos ta JOIN archivos a ON a.id=ta.archivo_id "
                "WHERE ta.tarea_id=? ORDER BY ta.pos", (d["id"],))]
            tareas.append(d)
        return tareas

    def reservar_tareas(self, trabajo_id, cuantas):
        """Toma hasta «cuantas» tareas pendientes (en orden) y las pasa a «en curso». Devuelve las tareas con sus archivos."""
        with self._tx() as con:
            ids = [f[0] for f in con.execute(
                "SELECT id FROM tareas WHERE trabajo_id=? AND estado=? ORDER BY id LIMIT ?",
                (trabajo_id, K_PENDIENTE, cuantas))]
            ahora = time.time()
            for i in ids:
                con.execute("UPDATE tareas SET estado=?, intentos=intentos+1, inicio=?, fin=NULL WHERE id=?",
                            (K_EN_CURSO, ahora, i))
            if not ids:
                return []
            marcas = ",".join("?" * len(ids))
            return self._con_archivos(con.execute(f"SELECT * FROM tareas WHERE id IN ({marcas}) ORDER BY id", ids))

    def reservar_ids(self, trabajo_id, ids):
        """Como `reservar_tareas`, pero de las tareas indicadas (solo las que siguen pendientes)."""
        with self._tx() as con:
            ahora = time.time()
            tomadas = []
            for i in sorted(ids):
                if con.execute("UPDATE tareas SET estado=?, intentos=intentos+1, inicio=?, fin=NULL "
                               "WHERE id=? AND trabajo_id=? AND estado=?",
                               (K_EN_CURSO, ahora, i, trabajo_id, K_PENDIENTE)).rowcount:
                    tomadas.append(i)
            if not tomadas:
                return []
            marcas = ",".join("?" * len(tomadas))
            return self._con_archivos(con.execute(f"SELECT * FROM tareas WHERE id IN ({marcas}) ORDER BY id", tomadas))

    def pendientes_resumen(self, trabajo_id, cuantas):
        """Mira las próximas tareas pendientes SIN reservarlas: [{id, bytes, extensiones, archivos}]. El supervisor
        decide con esto cuál cabe en la memoria disponible y qué recursos usa (p. ej. LibreOffice)."""
        with self._lock:
            ids = [f[0] for f in self._con.execute(
                "SELECT id FROM tareas WHERE trabajo_id=? AND estado=? ORDER BY id LIMIT ?",
                (trabajo_id, K_PENDIENTE, cuantas))]
            if not ids:
                return []
            marcas = ",".join("?" * len(ids))
            resumen = {i: {"id": i, "bytes": 0, "extensiones": set(), "archivos": 0} for i in ids}
            for tarea_id, ruta, tam in self._con.execute(
                    f"SELECT ta.tarea_id, a.ruta, COALESCE(a.tam, 0) FROM tarea_archivos ta "
                    f"JOIN archivos a ON a.id=ta.archivo_id WHERE ta.tarea_id IN ({marcas})", ids):
                r = resumen[tarea_id]
                r["bytes"] += tam
                r["archivos"] += 1
                r["extensiones"].add(os.path.splitext(ruta)[1].lower())
            return [resumen[i] for i in ids]

    def tarea(self, tarea_id):
        with self._lock:
            filas = self._con.execute("SELECT * FROM tareas WHERE id=?", (tarea_id,)).fetchall()
            return self._con_archivos(filas)[0] if filas else None

    def anotar_preparacion(self, tarea_id, carpeta):
        with self._tx() as con:
            con.execute("UPDATE tareas SET preparacion=? WHERE id=?", (carpeta, tarea_id))

    def anotar_confirmacion(self, tarea_id, salidas):
        """Diario de la confirmación: antes de mover los resultados se guarda adónde irá cada uno."""
        with self._tx() as con:
            con.execute("UPDATE tareas SET estado=?, salidas=? WHERE id=?",
                        (K_CONFIRMANDO, json.dumps(salidas, ensure_ascii=False), tarea_id))

    def terminar_tarea(self, tarea_id, estado, salidas=None, error=None, codigo=None, ms=None):
        if estado not in (K_OK, K_ERROR, K_OMITIDO, K_CANCELADO):
            raise ValueError(f"estado final no válido: {estado}")
        with self._tx() as con:
            con.execute(
                "UPDATE tareas SET estado=?, salidas=?, error=?, codigo=?, ms=?, preparacion=NULL, fin=? WHERE id=?",
                (estado, json.dumps(salidas, ensure_ascii=False) if salidas is not None else None,
                 _recortar(error), codigo, ms, time.time(), tarea_id))

    def devolver_a_pendiente(self, tarea_id, contar_intento=False):
        """Una tarea que no llegó a terminar vuelve a la cola. Si fue por una pausa o cancelación (no por culpa del
        documento) no cuenta como intento; si el proceso murió trabajando en ella (contar_intento=True) sí cuenta."""
        with self._tx() as con:
            if contar_intento:
                con.execute("UPDATE tareas SET estado=?, preparacion=NULL WHERE id=?", (K_PENDIENTE, tarea_id))
            else:
                con.execute("UPDATE tareas SET estado=?, preparacion=NULL, intentos=MAX(intentos-1, 0) WHERE id=?",
                            (K_PENDIENTE, tarea_id))

    def contadores(self, trabajo_id):
        c = {e: 0 for e in ESTADOS_TAREA}
        for f in self._todos("SELECT estado, COUNT(*) FROM tareas WHERE trabajo_id=? GROUP BY estado", (trabajo_id,)):
            c[f[0]] = f[1]
        c["total"] = sum(c[e] for e in ESTADOS_TAREA)
        return c

    def reintentar(self, trabajo_id, incluir_omitidos=False):
        """Los errores y las tareas canceladas vuelven a la cola. Devuelve cuántas."""
        estados = [K_ERROR, K_CANCELADO] + ([K_OMITIDO] if incluir_omitidos else [])
        marcas = ",".join("?" * len(estados))
        with self._tx() as con:
            return con.execute(
                f"UPDATE tareas SET estado=?, error=NULL, codigo=NULL, fin=NULL "
                f"WHERE trabajo_id=? AND estado IN ({marcas})", [K_PENDIENTE, trabajo_id] + estados).rowcount

    def cancelar_pendientes(self, trabajo_id):
        with self._tx() as con:
            return con.execute("UPDATE tareas SET estado=?, fin=? WHERE trabajo_id=? AND estado=?",
                               (K_CANCELADO, time.time(), trabajo_id, K_PENDIENTE)).rowcount

    def lista_tareas(self, trabajo_id, estado=None, desde=0, cuantas=200):
        """Ventana de tareas (para mostrar en pantalla sin cargar todo)."""
        with self._lock:
            if estado:
                filas = self._con.execute("SELECT * FROM tareas WHERE trabajo_id=? AND estado=? AND id>? "
                                          "ORDER BY id LIMIT ?", (trabajo_id, estado, desde, cuantas)).fetchall()
            else:
                filas = self._con.execute("SELECT * FROM tareas WHERE trabajo_id=? AND id>? ORDER BY id LIMIT ?",
                                          (trabajo_id, desde, cuantas)).fetchall()
            return self._con_archivos(filas)

    # ------------------------------------------------------------------ recuperación
    def recuperar(self):
        """Se llama al abrir el programa. Lo que quedó «en curso» por un cierre brusco vuelve a la cola, los trabajos
        activos quedan EN PAUSA (el usuario decide si reanudar) y se informa qué carpetas de preparación hay que limpiar
        y qué tareas estaban a mitad de confirmarse (las revisa la capa de salida)."""
        with self._tx() as con:
            preparaciones = [f[0] for f in con.execute(
                "SELECT DISTINCT preparacion FROM tareas WHERE estado=? AND preparacion IS NOT NULL", (K_EN_CURSO,))]
            devueltas = con.execute(
                "UPDATE tareas SET estado=?, preparacion=NULL WHERE estado=?", (K_PENDIENTE, K_EN_CURSO)).rowcount
            activos = [f[0] for f in con.execute(
                "SELECT id FROM trabajos WHERE estado IN (?,?,?) ORDER BY id", ESTADOS_ACTIVOS)]
            for t in activos:
                con.execute("UPDATE trabajos SET estado=? WHERE id=?", (T_PAUSADO, t))
            confirmando = self._con_archivos(con.execute("SELECT * FROM tareas WHERE estado=?", (K_CONFIRMANDO,)))
        return {"tareas_devueltas": devueltas, "trabajos_pausados": activos, "preparaciones": preparaciones,
                "confirmando": confirmando}

    # ------------------------------------------------------------------ eventos (bitácora corta por trabajo)
    def evento(self, trabajo_id, nivel, texto, maximo=500):
        with self._tx() as con:
            con.execute("INSERT INTO eventos(trabajo_id, t, nivel, texto) VALUES(?,?,?,?)",
                        (trabajo_id, time.time(), nivel, _recortar(texto)))
            con.execute("DELETE FROM eventos WHERE trabajo_id=? AND id NOT IN "
                        "(SELECT id FROM eventos WHERE trabajo_id=? ORDER BY id DESC LIMIT ?)",
                        (trabajo_id, trabajo_id, maximo))
