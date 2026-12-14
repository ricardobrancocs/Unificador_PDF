"""Cola de Lotes (SQLite) con N documentos y cierres inesperados (4.2.1).

El motor REAL de Lotes (lotes_cola.Motor + trabajadores en procesos aparte + base SQLite en modo WAL) procesa N archivos con la
operación rápida de prueba «escribir» (la que usan las pruebas de volumen de Lotes; no abre PDF: lo que se mide es la cola, las
bases de datos y la salida, no el procesamiento de documentos, que ya prueban las pruebas de operaciones reales de Lotes).
El proceso principal se mata con SIGKILL varias veces en pleno trabajo; otro proceso «reabre el programa» y reanuda.

Se comprueba: no quedan trabajadores huérfanos, ninguna tarea se pierde ni se duplica, la salida tiene exactamente N archivos
(sin «(1)» ni a medias), los originales no cambian, no queda la carpeta de preparación y la base queda íntegra (PRAGMA integrity_check).

Uso:  python volumen_lotes.py N [--cortes 2] [--salida resultados.json]
"""
import argparse
import hashlib
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _comun as C  # noqa: E402
import lotes_db as L  # noqa: E402

PRUEBAS_LOTES = os.path.join(C.CODIGO, "pruebas_lotes")

GUION = r'''
import json, os, sys, time
sys.path.insert(0, {codigo!r})
import lotes_db as L, lotes_cola as C, lotes_importar as I
accion, ruta_db, origen, salida = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
base = L.BaseLotes(ruta_db)
cfg = dict(trabajadores=2, presupuesto_mb=4000, limite_proceso_mb=1500, margen_libre_mb=0, tiempo_max_s=300,
           max_intentos=3, reciclar_cada=500, gracia_cancelar_s=5)
m = C.Motor(base, cfg, al_evento=lambda e: None, extra_modulo="ops_prueba", extra_ruta={aqui!r})
if accion == "empezar":
    t0 = time.time()
    tid = base.crear_trabajo("Volumen", "escribir", {{"espera": 0}}, salida)
    I.importar(base, tid, [origen], I.normalizar_filtros({{}}))
    t_import = time.time() - t0
    t0 = time.time()
    m.iniciar()
    m.encolar(tid)
    print(json.dumps({{"trabajo": tid, "importar_s": round(t_import, 2), "pids": []}}), flush=True)
    while True:
        time.sleep(0.2)
        c = base.contadores(tid)
        print(json.dumps({{"ok": c["ok"], "en_curso": c["en_curso"], "pids": m.pids_trabajadores(), "yo": os.getpid()}}), flush=True)
elif accion == "reanudar":                      # «reabre el programa» y sigue trabajando (se le vuelve a matar más adelante)
    tid = int(sys.argv[5])
    info = m.recuperar()
    m.iniciar()
    m.reanudar(tid)
    print(json.dumps({{"trabajo": tid, "info": {{k: (v if not isinstance(v, list) else len(v)) for k, v in info.items()}}, "pids": []}}), flush=True)
    while True:
        time.sleep(0.2)
        c = base.contadores(tid)
        print(json.dumps({{"ok": c["ok"], "en_curso": c["en_curso"], "pids": m.pids_trabajadores(), "yo": os.getpid()}}), flush=True)
else:
    tid = int(sys.argv[5])
    t0 = time.time()
    info = m.recuperar()
    m.iniciar()
    m.reanudar(tid)
    estado = m.esperar(tid, timeout=1800)
    print(json.dumps({{"info": {{k: (v if not isinstance(v, list) else len(v)) for k, v in info.items()}}, "estado": estado,
                      "contadores": base.contadores(tid), "reanudar_hasta_terminar_s": round(time.time() - t0, 2)}}), flush=True)
    m.detener()
'''


def proceso_vivo(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        with open(f"/proc/{pid}/stat", encoding="ascii") as f:
            return f.read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return True


def sha_conjunto(carpeta):
    h = hashlib.sha256()
    for raiz, _, archivos in sorted(os.walk(carpeta)):
        for a in sorted(archivos):
            h.update(a.encode())
            h.update(open(os.path.join(raiz, a), "rb").read())
    return h.hexdigest()


ap = argparse.ArgumentParser()
ap.add_argument("n", type=int)
ap.add_argument("--cortes", type=int, default=2)
ap.add_argument("--salida")
args = ap.parse_args()
N = args.n
raiz = C.carpeta_temporal(f"lotes{N}_")
origen, salida, db = (os.path.join(raiz, x) for x in ("origen", "salida", "lotes.db"))
os.makedirs(origen)
os.makedirs(salida)
plantilla = C.pdf_plantilla()
t0 = time.perf_counter()
for i in range(N):
    d = os.path.join(origen, f"c{i // 100:03d}")
    os.makedirs(d, exist_ok=True)
    C.escribir(os.path.join(d, f"doc_{i:05d}.dat"), C.contenido(plantilla, i, 0))
res = {"n": N, "entorno": C.entorno(), "crear_origen_s": round(time.perf_counter() - t0, 2), "cortes": [], "comprobaciones": {}}
sha_origen = sha_conjunto(origen)
guion = os.path.join(raiz, "guion.py")
open(guion, "w", encoding="utf-8").write(GUION.format(codigo=C.CODIGO, aqui=PRUEBAS_LOTES))


def lanzar(*a):
    return subprocess.Popen([sys.executable, "-I", guion, *map(str, a)], stdout=subprocess.PIPE, text=True, encoding="utf-8")


tid = None
t_inicio = time.perf_counter()
huerfanos_total = 0
for k in range(args.cortes):
    objetivo = int(N * (k + 1) / (args.cortes + 1))
    if k == 0:
        p = lanzar("empezar", db, origen, salida)
        info = json.loads(p.stdout.readline())
        tid = info["trabajo"]
        res["importar_s"] = info["importar_s"]
    else:
        p = lanzar("reanudar", db, origen, salida, tid)                 # «reabrir el programa» tras el corte anterior
        info = json.loads(p.stdout.readline())
        res.setdefault("recuperaciones", []).append(info["info"])
    # mira el avance hasta llegar al objetivo
    pids = []
    ok = 0
    t_lim = time.time() + 1800
    while ok < objetivo and time.time() < t_lim:
        linea = p.stdout.readline()
        if not linea:
            break
        try:
            d = json.loads(linea)
        except ValueError:
            continue
        ok, pids = d.get("ok", ok), d.get("pids", pids) or pids
    p.send_signal(signal.SIGKILL)
    p.wait()
    p.stdout.close()
    time.sleep(0.5)
    fin = time.time() + 20
    while any(proceso_vivo(x) for x in pids) and time.time() < fin:
        time.sleep(0.1)
    huerfanos = [x for x in pids if proceso_vivo(x)]
    huerfanos_total += len(huerfanos)
    con = sqlite3.connect(db)
    c = dict(con.execute("SELECT estado, COUNT(*) FROM tareas WHERE trabajo_id=? GROUP BY estado", (tid,)).fetchall())
    con.close()
    res["cortes"].append({"corte": k + 1, "terminadas_al_cortar": c.get("ok", 0), "en_curso_al_cortar": c.get("en_curso", 0),
                          "trabajadores_huerfanos": len(huerfanos)})

# paso final: reabrir el programa, recuperar y terminar todo
t0 = time.perf_counter()
q = lanzar("recuperar", db, origen, salida, tid)
final = json.loads(q.stdout.readline())
q.wait(timeout=60)
q.stdout.close()
res["recuperar_y_terminar_s"] = round(time.perf_counter() - t0, 2)
res["total_con_cortes_s"] = round(time.perf_counter() - t_inicio, 2)
res["final"] = final
cont = final["contadores"]
salidas = sorted(f for f in os.listdir(salida) if not f.startswith("~"))
con = sqlite3.connect(db)
integridad = con.execute("PRAGMA integrity_check").fetchone()[0]
con.close()
ok = res["comprobaciones"]
ok["el_trabajo_termino"] = final["estado"] == L.T_TERMINADO
ok["las_N_tareas_estan_ok"] = cont["ok"] == N and cont["error"] == 0
ok["la_salida_tiene_exactamente_N_archivos"] = len(salidas) == N and len(set(salidas)) == N
ok["sin_duplicados_(1)"] = not [s for s in salidas if "(1)" in s]
ok["los_originales_no_cambiaron"] = sha_conjunto(origen) == sha_origen
ok["no_queda_carpeta_de_preparacion"] = not os.path.exists(os.path.join(salida, "~UnificadorPDF_pendiente"))
ok["la_base_esta_integra"] = integridad == "ok"
ok["no_quedaron_trabajadores_huerfanos"] = huerfanos_total == 0
res["base_mb"] = round(sum(os.path.getsize(f"{db}{s}") for s in ("", "-wal", "-shm") if os.path.exists(f"{db}{s}")) / C.MB, 2)
res["tareas_por_segundo_en_el_tramo_final"] = round(max(1, N - sum(c["terminadas_al_cortar"] for c in res["cortes"][-1:])) / max(0.1, res["recuperar_y_terminar_s"]), 1)
res["todo_ok"] = all(ok.values())
if args.salida:
    C.guardar_json(args.salida, res)
print(f"== Lotes {N} documentos, {args.cortes} cierres con SIGKILL · {res['entorno']['etiqueta']}")
print("  cortes:", res["cortes"])
print(f"  importar {res.get('importar_s')} s · recuperar y terminar {res['recuperar_y_terminar_s']} s · total {res['total_con_cortes_s']} s · base {res['base_mb']} MB")
print("  estado final:", final["estado"], final["contadores"])
fallas = [k for k, v in ok.items() if not v]
print("  comprobaciones:", "TODAS OK" if not fallas else f"FALLAN {fallas}")
import shutil  # noqa: E402
shutil.rmtree(raiz, ignore_errors=True)
sys.exit(0 if res["todo_ok"] else 1)
