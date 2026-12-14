"""
Prueba del «Job Object» de Windows con el Python de Windows (se ejecuta con python.exe; el resultado va a un JSON):

    python.exe wine_humo_job.py <resultado.json>

Qué comprueba, con procesos de verdad:
  1. que `crear_job` devuelve un objeto de trabajo;
  2. que un proceso hijo se puede asignar a él (`asignar_job`) y que Windows lo reconoce como miembro;
  3. que al cerrar el objeto de trabajo el hijo MUERE (así los trabajadores no quedan huérfanos si el programa se cierra a la fuerza).
Se escribió y se ejecutó con Wine; en un Windows real hay que repetirla (ver la lista de pendientes).
"""
import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lotes_recursos as R  # noqa: E402

res = {"os_name": os.name, "python": sys.version.split()[0]}
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.OpenProcess.restype = wintypes.HANDLE
k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
k32.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
k32.IsProcessInJob.restype = wintypes.BOOL
k32.CloseHandle.argtypes = [wintypes.HANDLE]


def miembro(job, pid):
    h = k32.OpenProcess(0x1400, False, pid)             # PROCESS_QUERY_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return {"error": f"OpenProcess falló (código {ctypes.get_last_error()})"}
    try:
        r = wintypes.BOOL()
        ok = k32.IsProcessInJob(h, job, ctypes.byref(r))
        return bool(r.value) if ok else {"error": f"IsProcessInJob falló (código {ctypes.get_last_error()})"}
    finally:
        k32.CloseHandle(h)


try:
    job = R.crear_job(1000, matar_al_cerrar=True)
    res["job_creado"] = job is not None
    dormir = [sys.executable, "-c", "import time; time.sleep(120)"]
    hijo = subprocess.Popen(dormir, creationflags=0x08000000)
    control = subprocess.Popen(dormir, creationflags=0x08000000)     # control: NO se asigna al job
    try:
        res["asignar_job_devolvio"] = R.asignar_job(job, hijo)
        res["hijo_es_miembro_del_job"] = miembro(job, hijo.pid)
        res["control_es_miembro_del_job"] = miembro(job, control.pid)
        res["hijo_vivo_antes_de_cerrar"] = hijo.poll() is None
        t = time.monotonic()
        R.cerrar_job(job)
        muerto = False
        while time.monotonic() - t < 10:
            if hijo.poll() is not None:
                muerto = True
                break
            time.sleep(0.05)
        res["hijo_muere_al_cerrar_el_job"] = muerto
        res["segundos_hasta_morir"] = round(time.monotonic() - t, 2) if muerto else None
        time.sleep(1.0)
        res["control_sigue_vivo_tras_cerrar_el_job"] = control.poll() is None
    finally:
        for pr in (hijo, control):
            if pr.poll() is None:
                pr.kill()
    res["excepcion"] = None
except BaseException:       # noqa: BLE001
    import traceback
    res["excepcion"] = traceback.format_exc()
with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump(res, f, ensure_ascii=False, indent=1)
