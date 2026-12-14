"""Límites de espacio REALES (4.2.1): la carpeta de recuperación vive en un disco que se llena de verdad (tmpfs de pocos MB;
hace falta ser root para montarlo) y N documentos pasan por el mismo camino que usa el programa.

Para cada política («continuar», «preguntar» sin nadie que responda = «detener», «detener») se comprueba que:
  * el programa no se cae y cada documento acaba bien o intacto, nunca a medias (siempre un PDF que abre);
  * con «detener», lo que no se pudo respaldar queda EXACTAMENTE como estaba (mismo sha256) y se informa;
  * con «continuar», todo se reemplaza y cada falta de copia queda registrada (el registro tiene tope: no crece sin límite);
  * no quedan restos a medias dentro de la carpeta llena y todas las copias que se listan se pueden restaurar;
  * al liberar espacio, la siguiente operación vuelve a guardar copias.
También: guardar_trabajo (editor) con el disco lleno no lanza excepciones y deja aviso.

Uso:  python espacio.py [N] [--mb 3] [--salida resultados.json]
Sin permisos para montar, escribe SALTADO y sale con 0 (el motivo queda en el resultado).
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _comun as C  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("n", nargs="?", type=int, default=300)
ap.add_argument("--mb", type=int, default=3)
ap.add_argument("--salida")
args = ap.parse_args()
N = args.n
raiz = C.carpeta_temporal("espacio_")
montaje = os.path.join(raiz, "disco_pequeno")
os.makedirs(montaje)
res = {"entorno": C.entorno(), "metodo": f"tmpfs de {args.mb} MB montado como disco de la carpeta de recuperación", "escenarios": {}}


def salir(codigo):
    subprocess.run(["umount", montaje], capture_output=True)
    shutil.rmtree(raiz, ignore_errors=True)
    sys.exit(codigo)


p = subprocess.run(["mount", "-t", "tmpfs", "-o", f"size={args.mb}m", "tmpfs", montaje], capture_output=True, text=True)
if p.returncode != 0:
    res["todo_ok"] = None
    res["saltado"] = f"no se pudo montar un tmpfs ({(p.stderr or p.stdout).strip()[:120]})"
    if args.salida:
        C.guardar_json(args.salida, res)
    print("SALTADO:", res["saltado"])
    salir(0)

os.environ["UNIFICADOR_RECUPERACION"] = os.path.join(montaje, "almacen")
import motor_pdf as m  # noqa: E402
import recuperacion_pdf as rec  # noqa: E402

plantilla = C.pdf_plantilla()
relleno = b"\n%" + b"r" * 40_000 + b"\n"                    # ~40 KB por documento: en pocas copias se llena el disco
carpeta_docs = os.path.join(raiz, "docs")
carpeta_tmp = os.path.join(raiz, "tmp")
os.makedirs(carpeta_docs)
os.makedirs(carpeta_tmp)
rutas = [os.path.join(carpeta_docs, f"doc_{i:04d}.pdf") for i in range(N)]


def sha(ruta):
    return hashlib.sha256(open(ruta, "rb").read()).hexdigest()


def vaciar_disco():
    rec._instancias.clear()
    for n in os.listdir(montaje):
        ruta = os.path.join(montaje, n)
        shutil.rmtree(ruta, ignore_errors=True) if os.path.isdir(ruta) else os.remove(ruta)


def libre_kb():
    s = os.statvfs(montaje)
    return s.f_bavail * s.f_frsize // 1024


def restos(al):
    r = []
    for d, carpetas, archivos in os.walk(al.carpeta):
        for nombre in carpetas + archivos:
            if nombre.endswith(".tmp") or nombre.startswith(".tmp-") or nombre.startswith(".restaurando-"):
                r.append(nombre)
    return r


def escenario(politica):
    vaciar_disco()
    al = rec.almacen()
    al.guardar_ajustes({"si_falla_copia": politica, "max_mb_total": 2048, "max_versiones": 50})
    originales = {}
    for i, r in enumerate(rutas):
        C.escribir(r, C.contenido(plantilla + relleno, i, 0))
        originales[r] = sha(r)
    ok_reemplazos = detenidos = otros = 0
    for i, r in enumerate(rutas):
        tmp = os.path.join(carpeta_tmp, f"n_{i}.pdf")
        C.escribir(tmp, C.contenido(plantilla + relleno, i, 1))
        try:
            with m.motivo_de_copia("Rotar"):
                m.reemplazar_archivo(tmp, r)
            ok_reemplazos += 1
        except m.CopiaPreviaNoGuardada:
            detenidos += 1
        except Exception as e:                              # nada más debería escaparse
            otros += 1
            res.setdefault("excepciones_inesperadas", []).append(f"{type(e).__name__}: {e}")
    nuevos = sum(1 for i, r in enumerate(rutas) if open(r, "rb").read().endswith(f"%doc-{i}-v1\n".encode()))
    intactos = sum(1 for r in rutas if sha(r) == originales[r])
    validos = sum(1 for r in rutas if C.es_pdf_valido(r))
    copias = al.versiones()
    danadas = sum(1 for v in copias if rec._huella(al.ruta_de_version(v["id"])) != v["sha256"])
    fallos = al.fallos()
    e = {"documentos": N, "reemplazados": ok_reemplazos, "detenidos_por_falta_de_copia": detenidos, "excepciones_otras": otros,
         "con_version_nueva": nuevos, "intactos_con_el_original": intactos, "pdf_validos": validos,
         "copias_guardadas": len(copias), "copias_danadas": danadas, "restos_en_la_carpeta": len(restos(al)),
         "fallos_registrados": len(al.fallos()), "fallos_total_contado": al.fallos_total(), "libre_kb_al_final": libre_kb()}
    # lo que cada política promete
    c = {"ningun_documento_a_medias": validos == N and nuevos + intactos == N and (nuevos + intactos == N),
         "no_hubo_excepciones_inesperadas": otros == 0, "ninguna_copia_danada": danadas == 0, "sin_restos_a_medias": e["restos_en_la_carpeta"] == 0,
         "el_disco_se_lleno_de_verdad": len(copias) < N, "hay_aviso_de_lo_que_no_se_copio": len(fallos) > 0}
    if politica == "continuar":
        c["todo_se_reemplazo"] = ok_reemplazos == N and detenidos == 0
        c["registro_con_tope"] = len(fallos) <= rec.MAX_FALLOS_RECORDADOS
        c["cada_falta_de_copia_contada"] = al.fallos_total() >= N - len(copias) - 1
    else:
        c["lo_sin_copia_no_se_toco"] = detenidos > 0 and intactos == detenidos and ok_reemplazos + detenidos == N
        c["lo_respaldado_si_se_reemplazo"] = ok_reemplazos == len(copias) and nuevos == ok_reemplazos
    # liberar espacio: la siguiente operación vuelve a guardar copia
    for v in al.versiones()[:10]:
        al.borrar_version(v["id"])
    sobra = [r for r in rutas if sha(r) != originales[r] or True][-1]
    tmp = os.path.join(carpeta_tmp, "tras_liberar.pdf")
    C.escribir(tmp, C.contenido(plantilla + relleno, 999999, "liberado"))
    antes = len(al.versiones(sobra))
    try:
        with m.motivo_de_copia("Unir"):
            m.reemplazar_archivo(tmp, sobra)
        c["tras_liberar_espacio_vuelve_a_copiar"] = len(al.versiones(sobra)) == antes + 1
    except m.CopiaPreviaNoGuardada:
        c["tras_liberar_espacio_vuelve_a_copiar"] = False
    # editor: guardar trabajo sin guardar con el disco lleno no lanza excepciones
    EDIC = [{"tipo": "texto", "pagina": 0, "rect": [10, 10, 100, 30], "texto": "x", "color": [0, 0, 0], "tamano": 12.0, "fuente": "helv", "negrita": False}]
    try:
        for r in rutas[:50]:
            al.guardar_trabajo(r, EDIC * 200, 0)
        c["guardar_trabajo_sin_espacio_no_lanza"] = True
    except Exception as ex:
        c["guardar_trabajo_sin_espacio_no_lanza"] = False
        e["error_guardar_trabajo"] = f"{type(ex).__name__}: {ex}"
    return {"datos": e, "comprobaciones": c, "ok": all(c.values())}


try:
    for politica in ("continuar", "preguntar", "detener"):
        res["escenarios"][politica] = escenario(politica)
except BaseException:
    subprocess.run(["umount", montaje], capture_output=True)         # nunca dejar el disco de prueba montado
    shutil.rmtree(raiz, ignore_errors=True)
    raise

res["todo_ok"] = all(s["ok"] for s in res["escenarios"].values()) and "excepciones_inesperadas" not in res
if args.salida:
    C.guardar_json(args.salida, res)
print(f"== disco de {args.mb} MB lleno de verdad, {N} documentos de ~40 KB · {res['entorno']['etiqueta']}")
for pol, s in res["escenarios"].items():
    d = s["datos"]
    print(f"  [{pol}] reemplazados {d['reemplazados']} · detenidos {d['detenidos_por_falta_de_copia']} · copias {d['copias_guardadas']} "
          f"· intactos {d['intactos_con_el_original']} · fallos registrados {d['fallos_registrados']} (contados {d['fallos_total_contado']})"
          f" · restos {d['restos_en_la_carpeta']} · libre {d['libre_kb_al_final']} KB")
    for k, v in s["comprobaciones"].items():
        if not v:
            print(f"      FALLA: {k}")
print("  TODAS OK" if res["todo_ok"] else "  HAY FALLOS")
salir(0 if res["todo_ok"] else 1)
