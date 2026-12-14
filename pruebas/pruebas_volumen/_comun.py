"""Piezas comunes de las pruebas de volumen (4.2.1). Todo es local: documentos PDF pequeños pero REALES (se abren con pymupdf),
una carpeta de recuperación temporal y el mismo camino que usa el programa (motor_pdf.reemplazar_archivo)."""
import json
import os
import platform
import random
import shutil
import sys
import tempfile
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
if CODIGO not in sys.path:
    sys.path.insert(0, CODIGO)

MB = 1024 * 1024


def entorno():
    """Con qué máquina se midió: así nadie confunde estos tiempos con los de una PC de oficina."""
    cpus = os.cpu_count()
    ram = None
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            ram = round(int(f.readline().split()[1]) / 1024 / 1024, 1)
    except OSError:
        pass
    return {"sistema": f"{platform.system()} {platform.release()}", "python": platform.python_version(), "cpus": cpus,
            "ram_gb": ram, "etiqueta": f"Linux {cpus} CPU / {ram} GB (entorno de pruebas, no una PC de oficina con Windows)"}


def carpeta_temporal(prefijo="vol_", base=None):
    return tempfile.mkdtemp(prefix=prefijo, dir=base)


def pdf_plantilla():
    """Bytes de un PDF válido de una página (~1,2 KB)."""
    import pymupdf
    d = pymupdf.open()
    p = d.new_page(width=300, height=200)
    p.insert_text((30, 60), "Documento de prueba de volumen", fontsize=12)
    datos = d.tobytes()
    d.close()
    return datos


def contenido(plantilla, i, version):
    """El PDF de la plantilla con un comentario final distinto: cada documento y cada versión tienen otro hash."""
    return plantilla + f"\n%doc-{i}-v{version}\n".encode("ascii")


def escribir(ruta, datos):
    with open(ruta, "wb") as f:
        f.write(datos)


def es_pdf_valido(ruta):
    import pymupdf
    try:
        with pymupdf.open(ruta) as d:
            return d.page_count == 1
    except Exception:
        return False


def tamano_carpeta(ruta):
    total = 0
    for raiz, _, archivos in os.walk(ruta):
        for a in archivos:
            try:
                total += os.path.getsize(os.path.join(raiz, a))
            except OSError:
                pass
    return total


def cuenta_archivos(ruta):
    return sum(len(a) + len(c) for _, c, a in os.walk(ruta))


class Cronometro:
    def __init__(self):
        self.t = {}

    def medir(self, nombre):
        cron = self

        class _C:
            def __enter__(self_):
                self_.t0 = time.perf_counter()
                return self_

            def __exit__(self_, *a):
                cron.t[nombre] = round(time.perf_counter() - self_.t0, 4)
        return _C()


def maxrss_mb():
    try:
        import resource
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except ImportError:
        return None


def guardar_json(ruta, datos):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2, default=str)
