"""
Recursos del motor masivo: cuánta memoria usa cada trabajador, cuánta queda libre en el equipo, cuántos trabajadores
conviene usar y cuándo es seguro darle otra tarea a uno.

Sin dependencias externas (no usa psutil): en Windows llama directamente a la API del sistema con ctypes y en Linux
lee /proc. En Linux el límite de memoria por trabajador es «suave» (el supervisor mide y detiene al que se pase; no hay
tope duro del sistema como el Job Object de Windows).

Las estimaciones de memoria por operación son HEURÍSTICAS para decidir cuántas tareas caben a la vez; la memoria
real de cada trabajador se mide mientras trabaja y, si pasa su límite, el supervisor lo detiene (ver lotes_cola).
"""
import os

MB = 1024 * 1024
MARGEN_LIBRE_MB = 512            # memoria que se deja libre para Windows y los demás programas
FRACCION_PRESUPUESTO = 0.60      # parte de la memoria libre que el motor puede usar entre todos los trabajadores
MAX_TRABAJADORES = 4

# (memoria base de un trabajador con la operación, MB extra por cada MB del documento)
_BASE_OPERACION = {
    "comprimir": (90, 3.0), "proteger": (90, 3.0), "desbloquear": (90, 3.0), "reparar": (110, 3.0),
    "ocr": (450, 2.0), "dividir": (100, 2.0), "convertir": (160, 2.0), "unir": (200, 1.0),
    "renombrar": (30, 0.0), "organizar": (30, 0.0),
}
_BASE_DESCONOCIDA = (120, 3.0)

# Documentos que se convierten con LibreOffice (una sola conversión a la vez: comparten perfil y no son reentrantes).
# Copia de motor_pdf.EXT_OFFICE para que el supervisor no cargue MuPDF; una prueba comprueba que coinciden.
EXT_OFICINA = frozenset({
    ".doc", ".docx", ".docm", ".dot", ".dotx", ".odt", ".ott", ".rtf", ".wpd",
    ".xls", ".xlsx", ".xlsm", ".xlsb", ".ods", ".ots", ".csv",
    ".ppt", ".pptx", ".pptm", ".pps", ".ppsx", ".odp", ".otp",
    ".odg", ".otg", ".vsd", ".vsdx", ".pub"})


def nucleos():
    return os.cpu_count() or 1


# ---------------------------------------------------------------------------- memoria
def memoria_libre_mb():
    """Memoria física disponible en el equipo, en MB."""
    if os.name == "nt":
        try:
            import ctypes

            class Estado(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32),
                            ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                            ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                            ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                            ("ullAvailExtendedVirtual", ctypes.c_uint64)]
            e = Estado()
            e.dwLength = ctypes.sizeof(Estado)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e)):
                return int(e.ullAvailPhys // MB)
        except Exception:
            pass
        return 1024
    try:
        with open("/proc/meminfo", "r") as f:
            for linea in f:
                if linea.startswith("MemAvailable:"):
                    return int(linea.split()[1]) // 1024
    except OSError:
        pass
    return 1024


def memoria_proceso_mb(pid):
    """Memoria física (conjunto de trabajo) de un proceso en MB, o None si no existe o no se puede leer."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class Contadores(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
            k32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
            k32.OpenProcess.restype = wintypes.HANDLE
            h = k32.OpenProcess(0x0400 | 0x0010, False, int(pid))      # QUERY_INFORMATION | VM_READ
            if not h:
                return None
            try:
                k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
                codigo = wintypes.DWORD()
                if not k32.GetExitCodeProcess(h, ctypes.byref(codigo)) or codigo.value != 259:   # 259 = STILL_ACTIVE
                    return None             # ya terminó (el sistema conserva el proceso mientras alguien tenga su handle)
                c = Contadores()
                c.cb = ctypes.sizeof(Contadores)
                psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Contadores), wintypes.DWORD]
                if psapi.GetProcessMemoryInfo(h, ctypes.byref(c), c.cb):
                    return c.WorkingSetSize / MB
                return None
            finally:
                k32.CloseHandle(h)
        except Exception:
            return None
    try:
        with open(f"/proc/{int(pid)}/statm", "r") as f:
            paginas = int(f.read().split()[1])
        return paginas * os.sysconf("SC_PAGE_SIZE") / MB
    except (OSError, ValueError, IndexError):
        return None


# ---------------------------------------------------------------------------- configuración y reparto
def configuracion_por_defecto(nucleos=None, libre_mb=None, trabajadores=None, presupuesto_mb=None):
    """Valores iniciales (el usuario puede cambiarlos). Nunca más trabajadores que núcleos."""
    n = nucleos if nucleos is not None else globals()["nucleos"]()
    libre = libre_mb if libre_mb is not None else memoria_libre_mb()
    por_defecto = max(1, min(MAX_TRABAJADORES, n // 2))
    t = por_defecto if trabajadores is None else max(1, min(int(trabajadores), n))
    presupuesto = int(libre * FRACCION_PRESUPUESTO) if presupuesto_mb is None else int(presupuesto_mb)
    return {
        "trabajadores": t,
        "presupuesto_mb": presupuesto,                                  # memoria total de todos los trabajadores
        "limite_proceso_mb": min(presupuesto, max(512, presupuesto // t)),   # tope por trabajador
        "margen_libre_mb": MARGEN_LIBRE_MB,
        "tiempo_max_s": 900,                                            # tiempo máximo por tarea
        "max_intentos": 2,
        "reciclar_cada": 200,                                           # tareas por trabajador antes de reiniciarlo
        "gracia_cancelar_s": 8,
    }


def estimar_memoria_mb(operacion, bytes_documentos):
    base, por_mb = _BASE_OPERACION.get(operacion, _BASE_DESCONOCIDA)
    return int(base + por_mb * (bytes_documentos / MB))


class Admision:
    """Decide si cabe otra tarea. La PRIMERA siempre pasa (si no, un documento grande nunca se procesaría); las
    demás solo si la memoria reservada cabe en el presupuesto y el equipo conserva su margen libre."""

    def __init__(self, presupuesto_mb, margen_libre_mb=MARGEN_LIBRE_MB, libre=memoria_libre_mb):
        self.presupuesto_mb = presupuesto_mb
        self.margen_libre_mb = margen_libre_mb
        self._libre = libre
        self._reservas = {}

    def puede(self, estimado_mb):
        if not self._reservas:
            return True
        return (self.en_uso() + estimado_mb <= self.presupuesto_mb
                and self._libre() - estimado_mb >= self.margen_libre_mb)

    def reservar(self, clave, mb):
        self._reservas[clave] = mb

    def liberar(self, clave):
        self._reservas.pop(clave, None)

    def en_uso(self):
        return sum(self._reservas.values())


# ---------------------------------------------------------------------------- Job Objects (solo Windows)
def crear_job(limite_mb=None, matar_al_cerrar=True):
    """Crea un «Job Object»: tope duro de memoria por proceso y, al cerrarse el programa, el sistema cierra a los
    trabajadores (no quedan procesos huérfanos). Devuelve el identificador o None si no se pudo."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class Contadores(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("a", "b", "c", "d", "e", "f")]

        class Basica(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class Extendida(ctypes.Structure):
            _fields_ = [("Basica", Basica), ("Io", Contadores), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]
        k32 = ctypes.windll.kernel32
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        job = k32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = Extendida()
        if matar_al_cerrar:
            info.Basica.LimitFlags |= 0x2000                    # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if limite_mb:
            info.Basica.LimitFlags |= 0x0100                    # JOB_OBJECT_LIMIT_PROCESS_MEMORY
            info.ProcessMemoryLimit = int(limite_mb) * MB
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            k32.CloseHandle(job)
            return None
        return int(job)
    except Exception:
        return None


def asignar_job(job, proceso):
    """Mete un proceso (subprocess.Popen) en el Job Object. True si se pudo."""
    if os.name != "nt" or not job:
        return False
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        return bool(k32.AssignProcessToJobObject(job, int(proceso._handle)))
    except Exception:
        return False


def cerrar_job(job):
    if os.name == "nt" and job:
        try:
            import ctypes
            from ctypes import wintypes
            ctypes.windll.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            ctypes.windll.kernel32.CloseHandle(job)
        except Exception:
            pass
