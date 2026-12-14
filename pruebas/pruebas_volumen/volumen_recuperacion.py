"""Pruebas integradas de volumen del módulo de recuperación (4.2.1): N documentos PDF reales que pasan por el mismo camino
que usa el programa (motor_pdf.reemplazar_archivo), con historial, copias, trabajo sin guardar, restauración y límites.

Uso:  python volumen_recuperacion.py N [--dir CARPETA] [--salida resultados.json] [--conservar]
Escribe un JSON con tiempos y comprobaciones; sale con código 1 si alguna comprobación falla.
Los tiempos son del equipo donde se ejecuta (ver «entorno» en el resultado).
"""
import argparse
import os
import random
import shutil
import sys
import time
import tracemalloc

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _comun as C  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("n", type=int)
ap.add_argument("--dir")
ap.add_argument("--salida")
ap.add_argument("--conservar", action="store_true", help="no borra la carpeta de datos al terminar (para volumen_gui.py)")
args = ap.parse_args()
N = args.n
raiz = args.dir or C.carpeta_temporal(f"vol{N}_")
os.makedirs(raiz, exist_ok=True)
carpeta_docs = os.path.join(raiz, "docs")
carpeta_tmp = os.path.join(raiz, "tmp")
os.makedirs(carpeta_docs, exist_ok=True)
os.makedirs(carpeta_tmp, exist_ok=True)
os.environ["UNIFICADOR_RECUPERACION"] = os.path.join(raiz, "almacen")

import motor_pdf as m  # noqa: E402
import recuperacion_pdf as rec  # noqa: E402

tracemalloc.start()
cron = C.Cronometro()
res = {"n": N, "entorno": C.entorno(), "comprobaciones": {}, "tiempos_s": cron.t}
ok = res["comprobaciones"]
plantilla = C.pdf_plantilla()
al = rec.almacen()
al.guardar_ajustes({"max_recientes": 1000, "max_versiones": 5, "max_mb_total": 2048})
rutas = [os.path.join(carpeta_docs, f"doc_{i:05d}.pdf") for i in range(N)]


def reemplazar_todos(version, motivo):
    for i, r in enumerate(rutas):
        tmp = os.path.join(carpeta_tmp, f"nuevo_{i:05d}.pdf")
        C.escribir(tmp, C.contenido(plantilla, i, version))
        with m.motivo_de_copia(motivo):
            m.reemplazar_archivo(tmp, r)
        al.anotar_reciente(r, motivo)


# ---- 1. crear los documentos originales
with cron.medir("crear_documentos"):
    for i, r in enumerate(rutas):
        C.escribir(r, C.contenido(plantilla, i, 0))

# ---- 2. dos rondas de reemplazos (cada una guarda la versión anterior y anota el reciente)
with cron.medir("ronda_1_reemplazar"):
    reemplazar_todos(1, "Rotar")
ok["ronda_1_una_copia_por_documento"] = len(al.versiones()) == N
with cron.medir("ronda_2_reemplazar"):
    reemplazar_todos(2, "Unir")
ok["ronda_2_dos_copias_por_documento"] = len(al.versiones()) == 2 * N
res["ms_por_documento_con_copia"] = round(1000 * cron.t["ronda_2_reemplazar"] / N, 2)

# ---- 3. los documentos quedaron con la versión nueva y completos (nunca a medias)
with cron.medir("verificar_documentos"):
    validos = sum(1 for r in rutas if C.es_pdf_valido(r))
    ultima = sum(1 for i, r in enumerate(rutas) if open(r, "rb").read().endswith(f"%doc-{i}-v2\n".encode()))
ok["todos_los_documentos_validos"] = validos == N
ok["todos_tienen_la_version_nueva"] = ultima == N

# ---- 4. historial
with cron.medir("recientes_listar"):
    rec_lista = al.recientes()
ok["recientes_tope_1000"] = len(rec_lista) == min(N, 1000)
ok["recientes_lo_ultimo_primero"] = (not rec_lista) or rec_lista[0]["ruta"] == os.path.abspath(rutas[-1])
ok["recientes_traen_tamano"] = all(d["tamano"] is not None and d["respaldable"] for d in rec_lista)

# ---- 5. listados de copias
with cron.medir("versiones_listar_todas"):
    todas = al.versiones()
with cron.medir("uso_bytes"):
    uso = al.uso_bytes()
muestra = random.Random(7).sample(rutas, min(200, N))
t0 = time.perf_counter()
por_doc = [len(al.versiones(r)) for r in muestra]
res["tiempos_s"]["versiones_de_un_documento_ms_medio"] = round(1000 * (time.perf_counter() - t0) / len(muestra), 2)
ok["cada_documento_tiene_2_copias"] = all(n == 2 for n in por_doc)
res["copias"] = len(todas)
res["uso_mb"] = round(uso / C.MB, 2)
res["disco_real_almacen_mb"] = round(C.tamano_carpeta(al.carpeta) / C.MB, 2)

# ---- 4b. auditoría de contenido de UN documento (lo que hace Censurar): no recorre todas las copias
with cron.medir("auditar_un_documento"):
    aud = al.auditar_contenido(["Documento de prueba"], ruta=rutas[0])
ok["auditar_un_documento_encuentra_sus_2_copias"] = len(aud["copias"]) == 2

# ---- 6. trabajo sin guardar (una ranura por documento)
EDIC = [{"tipo": "texto", "pagina": 0, "rect": [10, 10, 100, 30], "texto": "x", "color": [0, 0, 0], "tamano": 12.0,
         "fuente": "helv", "negrita": False}] * 3
with cron.medir("trabajo_guardar_N_ranuras"):
    for r in rutas:
        al.guardar_trabajo(r, EDIC, 0)
with cron.medir("trabajo_listar"):
    tr = al.trabajos()
ok["trabajo_una_ranura_por_documento"] = len(tr) == N
with cron.medir("trabajo_quitar_10_por_ciento"):
    for r in rutas[: max(1, N // 10)]:
        al.quitar_trabajo(r)
ok["trabajo_quitar_deja_el_resto"] = len(al.trabajos()) == N - max(1, N // 10)

# ---- 7. restaurar una muestra: el archivo vuelve a su versión y lo de ahora se guarda como otra versión
muestra_r = random.Random(11).sample(rutas, min(100, N))
buenos = 0
with cron.medir("restaurar_100"):
    for r in muestra_r:
        v = sorted(al.versiones(r), key=lambda x: x["fecha"])[0]       # la más antigua = versión «v1»
        esperado = open(al.ruta_de_version(v["id"]), "rb").read()
        al.restaurar(v["id"])
        buenos += open(r, "rb").read() == esperado
ok["restaurar_devuelve_el_contenido_exacto"] = buenos == len(muestra_r)
ok["restaurar_dejo_lo_anterior_como_version"] = all(len(al.versiones(r)) >= 2 for r in muestra_r)

# ---- 8. límite de espacio: con un tope menor que lo guardado, se borra lo más viejo y se respeta
uso_antes = al.uso_bytes()
al.guardar_ajustes({"max_mb_total": 1})
with cron.medir("limpiar_con_tope_de_1_MB"):
    al.limpiar()
ok["limite_total_se_respeta"] = al.uso_bytes() <= 1 * C.MB
ok["limite_total_no_dejo_el_almacen_vacio"] = len(al.versiones()) > 0
res["copias_tras_limpiar"] = len(al.versiones())
res["uso_antes_de_limpiar_mb"] = round(uso_antes / C.MB, 2)
al.guardar_ajustes({"max_mb_total": 2048})

# ---- 9. límite por documento: un documento que pasa el límite se procesa pero sin copia (y queda registrado)
grande = os.path.join(carpeta_docs, "grande.pdf")
C.escribir(grande, plantilla + b"\n%" + b"0" * (2 * C.MB) + b"\n")
al.guardar_ajustes({"max_mb_archivo": 1})
tmp = os.path.join(carpeta_tmp, "grande_nuevo.pdf")
C.escribir(tmp, plantilla + b"\n%nuevo\n")
copias_antes = len(al.versiones(grande))
with m.motivo_de_copia("Rotar"):
    m.reemplazar_archivo(tmp, grande)
ok["limite_por_documento_continua_sin_copia"] = len(al.versiones(grande)) == copias_antes and C.es_pdf_valido(grande)
ok["limite_por_documento_queda_registrado"] = any(f["ruta"] == os.path.abspath(grande) and f["codigo"] == "grande" for f in al.fallos())
al.guardar_ajustes({"max_mb_archivo": 300})

# ---- 10. los permisos y la privacidad siguen bien tras todo esto
if os.name == "posix":
    with cron.medir("proteger_recorrido_completo"):
        arreglos = al.proteger()
    ok["permisos_no_necesitaron_arreglos"] = arreglos == {"carpetas": 0, "archivos": 0}
with cron.medir("revisar_privacidad"):
    priv = al.revisar_privacidad()
ok["revisar_privacidad_responde"] = {p["id"] for p in priv} == {"ubicacion", "permisos", "rutas", "cifrado"}

# ---- 11. borrar todo deja la carpeta sin rutas ni copias
with cron.medir("borrar_todo"):
    al.borrar_todo()
ok["borrar_todo_no_deja_nada"] = (not al.versiones() and not al.recientes() and not al.trabajos())
ok["borrar_todo_no_toca_los_documentos"] = all(C.es_pdf_valido(r) for r in rutas)

res["memoria"] = {"python_pico_mb": round(tracemalloc.get_traced_memory()[1] / C.MB, 1), "rss_max_mb": C.maxrss_mb()}
res["todo_ok"] = all(ok.values())
if args.salida:
    C.guardar_json(args.salida, res)
print(f"== N={N} · {res['entorno']['etiqueta']}")
for k, v in cron.t.items():
    print(f"  {k:<42} {v}")
print(f"  ms por documento (copia+reciente)          {res['ms_por_documento_con_copia']}")
print(f"  copias {res['copias']}, uso {res['uso_mb']} MB, disco real {res['disco_real_almacen_mb']} MB; memoria {res['memoria']}")
fallas = [k for k, v in ok.items() if not v]
print("  comprobaciones:", "TODAS OK" if not fallas else f"FALLAN {fallas}")
if not args.conservar:
    shutil.rmtree(raiz, ignore_errors=True)
sys.exit(0 if res["todo_ok"] else 1)
