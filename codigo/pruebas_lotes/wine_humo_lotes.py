"""
Prueba de humo del motor masivo con el Python de WINDOWS (pensada para ejecutarse con `pythonw.exe`, que es como
se abre la aplicación: sin consola). Como pythonw no tiene salida por pantalla, el resultado se escribe en un archivo.

    pythonw.exe wine_humo_lotes.py <archivo_de_resultado.json> <carpeta_de_trabajo>

Comprueba, con el motor de verdad y procesos trabajadores lanzados con el mismo intérprete (pythonw.exe):
  · que los trabajadores arrancan y hablan por tuberías aunque no haya consola;
  · que cada trabajador queda dentro del «Job Object» de Windows (si el sistema lo permite);
  · que se puede medir la memoria de un proceso con la API de Windows;
  · comprimir, proteger, dividir y organizar de punta a punta, y pausar / reanudar;
  · que los originales no cambian.
Se escribió y se ejecutó con Wine; en un Windows real hay que repetirla (ver la lista de pendientes).
"""
import hashlib
import json
import os
import sys
import time
import traceback

AQUI = os.path.dirname(os.path.abspath(__file__))
# Por defecto, el código que está junto a las pruebas; con UNIFICADOR_CODIGO se apunta a otra carpeta, p. ej. la «app» de una
# instalación hecha por el .exe (así se prueba lo que se entrega y no el árbol de desarrollo).
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
sys.path.insert(0, CODIGO)

resultado = {"python": sys.version.split()[0], "ejecutable": sys.executable, "os_name": os.name, "codigo_usado": CODIGO, "pasos": {}}


def paso(nombre, valor):
    resultado["pasos"][nombre] = valor


def sha(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def en_job(pid):
    """True/False si el proceso pertenece a algún Job Object (None si no se puede preguntar)."""
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        # PROCESS_QUERY_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION (con solo la segunda, Wine responde «acceso denegado»)
        h = k32.OpenProcess(0x1400, False, int(pid))
        if not h:
            return None
        try:
            r = wintypes.BOOL()
            if not k32.IsProcessInJob(h, None, ctypes.byref(r)):
                return None
            return bool(r.value)
        finally:
            k32.CloseHandle(h)
    except Exception:           # noqa: BLE001
        return None


def principal(salida_json, trabajo):
    import pymupdf
    import lotes_db as L
    import lotes_recursos as R
    import lotes_servicio as V
    import lotes_pestana as P
    resultado["modulo_lotes_db"] = L.__file__

    origen = os.path.join(trabajo, "origen")
    os.makedirs(origen, exist_ok=True)
    rutas = []
    for i in range(12):
        d = pymupdf.open()
        for p in range(3):
            pg = d.new_page()
            pg.insert_text((72, 100), f"Documento {i} pagina {p + 1}", fontsize=14)
        r = os.path.join(origen, f"doc_{i:02d}.pdf")
        d.save(r)
        d.close()
        rutas.append(r)
    antes = {r: sha(r) for r in rutas}

    s = V.Servicio(os.path.join(trabajo, "datos"), config={"trabajadores": 2, "presupuesto_mb": 2000,
                                                           "limite_proceso_mb": 1000, "margen_libre_mb": 0})
    s.iniciar()
    paso("job_object_creado", s.motor._job is not None)
    try:
        # 1. comprimir 12 PDF y mirar los trabajadores mientras trabajan
        opciones, _ = P.opciones_desde_formulario("comprimir", {})
        salida = os.path.join(trabajo, "salida_comprimir")
        r = s.crear_trabajo("humo comprimir", "comprimir", opciones, salida, [origen])
        tid = r["trabajo_id"]
        vistos = {}
        fin = time.monotonic() + 120
        while time.monotonic() < fin:
            for pid in s.motor.pids_trabajadores():
                vistos[pid] = {"en_job": en_job(pid), "memoria_mb": R.memoria_proceso_mb(pid)}
            t = s.base.trabajo(tid)
            if t["estado"] in (L.T_TERMINADO, L.T_PAUSADO, L.T_CANCELADO):
                break
            time.sleep(0.05)
        c = s.base.contadores(tid)
        paso("comprimir", {"estado": s.base.trabajo(tid)["estado"], "ok": c[L.K_OK], "error": c[L.K_ERROR],
                           "salidas": len(os.listdir(salida)) if os.path.isdir(salida) else 0,
                           "trabajadores_vistos": len(vistos), "trabajadores_en_job": [v["en_job"] for v in vistos.values()],
                           "memoria_medida_mb": [round(v["memoria_mb"], 1) if v["memoria_mb"] else None for v in vistos.values()],
                           "errores": s.errores(tid, 3)})
        # 2. proteger con contraseña
        opciones, secretos = P.opciones_desde_formulario("proteger", {"clave": "clave-de-humo", "clave2": "clave-de-humo"})
        salida2 = os.path.join(trabajo, "salida_proteger")
        r = s.crear_trabajo("humo proteger", "proteger", opciones, salida2, [origen], secretos=secretos)
        e = s.motor.esperar(r["trabajo_id"], 120)
        c = s.base.contadores(r["trabajo_id"])
        abren = []
        for f in os.listdir(salida2):
            d = pymupdf.open(os.path.join(salida2, f))
            abren.append(bool(d.needs_pass) and bool(d.authenticate("clave-de-humo")) and d.page_count == 3)
            d.close()
        paso("proteger", {"estado": e, "ok": c[L.K_OK], "error": c[L.K_ERROR], "abren_con_la_clave": abren.count(True), "total": len(abren)})
        # 3. dividir y organizar
        opciones, _ = P.opciones_desde_formulario("dividir", {"modo": "cada_n", "valor": "1"})
        salida3 = os.path.join(trabajo, "salida_dividir")
        r = s.crear_trabajo("humo dividir", "dividir", opciones, salida3, [origen])
        e = s.motor.esperar(r["trabajo_id"], 120)
        paso("dividir", {"estado": e, "salidas": len(os.listdir(salida3)), "esperadas": 36})
        opciones, _ = P.opciones_desde_formulario("organizar", {"plantilla_carpeta": "{anio}/{mes}"})
        salida4 = os.path.join(trabajo, "salida_organizar")
        r = s.crear_trabajo("humo organizar", "organizar", opciones, salida4, [origen])
        e = s.motor.esperar(r["trabajo_id"], 120)
        c = s.base.contadores(r["trabajo_id"])
        copias = [os.path.join(rz, n) for rz, _, ns in os.walk(salida4) for n in ns]
        paso("organizar", {"estado": e, "ok": c[L.K_OK], "error": c[L.K_ERROR], "copias": len(copias),
                           "identicas": sum(1 for x in copias if sha(x) in antes.values())})
        # 4. pausar y reanudar a mitad de un trabajo de 40 documentos
        origen2 = os.path.join(trabajo, "origen2")
        os.makedirs(origen2)
        for i in range(40):
            d = pymupdf.open()
            for p in range(6):
                d.new_page().insert_text((72, 100), f"Pausa {i} {p}", fontsize=14)
            d.save(os.path.join(origen2, f"p_{i:02d}.pdf"))
            d.close()
        salida5 = os.path.join(trabajo, "salida_pausa")
        opciones, _ = P.opciones_desde_formulario("reparar", {})
        r = s.crear_trabajo("humo pausa", "reparar", opciones, salida5, [origen2])
        tid = r["trabajo_id"]
        time.sleep(0.4)
        s.pausar(tid)
        e1 = s.motor.esperar(tid, 60, (L.T_PAUSADO, L.T_TERMINADO))
        hechas_al_pausar = s.base.contadores(tid)[L.K_OK]
        time.sleep(1.0)
        hechas_despues = s.base.contadores(tid)[L.K_OK]
        s.reanudar(tid)
        e2 = s.motor.esperar(tid, 120)
        c = s.base.contadores(tid)
        paso("pausa_y_reanudacion", {"estado_tras_pausar": e1, "hechas_al_pausar": hechas_al_pausar,
                                     "hechas_1s_despues": hechas_despues, "estado_final": e2, "ok": c[L.K_OK], "total": c["total"]})
        paso("originales_intactos", {r: sha(r) for r in rutas} == antes)
        paso("preparacion_olvidada", [n for d in (salida, salida2, salida3, salida4, salida5) if os.path.isdir(d)
                                      for n in os.listdir(d) if n.startswith("~UnificadorPDF")])
    finally:
        s.apagar()


if __name__ == "__main__":
    salida_json, trabajo = sys.argv[1], sys.argv[2]
    try:
        principal(salida_json, trabajo)
        resultado["excepcion"] = None
    except BaseException:           # noqa: BLE001
        resultado["excepcion"] = traceback.format_exc()
    with open(salida_json, "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=1)
