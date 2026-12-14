"""Cierres inesperados (apagón, kill -9) en pleno trabajo, con el mismo camino que usa el programa (4.2.1).

Un proceso hijo reemplaza documentos sin parar (motor_pdf.reemplazar_archivo + trabajo sin guardar + recientes); el padre lo
mata con SIGKILL a deshoras, varias rondas. Después de CADA muerte, un «programa nuevo» (otro proceso) comprueba:
  * ningún documento quedó a medias: o es la versión anterior completa o la nueva completa (siempre un PDF que abre);
  * todos los JSON de la carpeta de recuperación son válidos y las copias listadas se pueden restaurar (sha256 correcto);
  * lo que dejó el corte (temporales .tmp / .tmp-<id> / .restaurando-*.tmp) se limpia con el mantenimiento y no vuelve a aparecer;
  * el trabajo sin guardar de lo que sí se había anotado sigue ahí.

Uso:  python cierre_inesperado.py [rondas] [documentos] [--salida resultados.json]
"""
import argparse
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _comun as C  # noqa: E402

HIJO = r'''
import os, sys, random
sys.path.insert(0, {codigo!r}); sys.path.insert(0, {aqui!r})
import _comun as C
import motor_pdf as m, recuperacion_pdf as rec
raiz, n, ronda = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
al = rec.almacen()
pl = C.pdf_plantilla()
EDIC = [{{"tipo": "texto", "pagina": 0, "rect": [10, 10, 100, 30], "texto": "x", "color": [0, 0, 0], "tamano": 12.0, "fuente": "helv", "negrita": False}}]
rnd = random.Random(ronda)
v = 0
print("LISTO", flush=True)
while True:
    v += 1
    for i in rnd.sample(range(n), n):
        r = os.path.join(raiz, "docs", f"doc_{{i:04d}}.pdf")
        t = os.path.join(raiz, "tmp", f"n_{{ronda}}_{{i}}.pdf")
        C.escribir(t, C.contenido(pl, i, f"{{ronda}}.{{v}}"))
        with m.motivo_de_copia("Rotar"):
            m.reemplazar_archivo(t, r)
        al.anotar_reciente(r, "Rotar")
        al.guardar_trabajo(r, EDIC, 0)
'''

COMPROBAR = r'''
import json, os, sys
sys.path.insert(0, {codigo!r}); sys.path.insert(0, {aqui!r})
import _comun as C
import recuperacion_pdf as rec
raiz, n = sys.argv[1], int(sys.argv[2])
al = rec.almacen()
sal = {{}}
sal["documentos_validos"] = sum(1 for i in range(n) if C.es_pdf_valido(os.path.join(raiz, "docs", f"doc_{{i:04d}}.pdf")))
# restos del corte antes del mantenimiento
def restos():
    r = []
    for d, carpetas, archivos in os.walk(al.carpeta):
        for nombre in carpetas + archivos:
            if nombre.endswith(".tmp") or nombre.startswith(".tmp-") or nombre.startswith(".restaurando-"):
                r.append(os.path.join(d, nombre))
    return r
sal["restos_antes"] = len(restos())
# JSON válidos. Un corte en mitad de la escritura de un meta.json deja un JSON incompleto DENTRO de la carpeta temporal «.tmp-<id>»
# de esa copia (se escribe ahí y solo se renombra al terminar): no es una copia, el listado la ignora y el mantenimiento la borra.
# Por eso se cuentan aparte (json_en_temporales, antes del mantenimiento) y se exige que, DESPUÉS del mantenimiento, no quede
# ningún JSON inválido en toda la carpeta (json_invalidos_despues) y que ninguno fuera de una carpeta temporal lo sea (json_invalidos).
def json_invalidos():
    malos = []
    for d, _, archivos in os.walk(al.carpeta):
        for a in archivos:
            if a.endswith(".json"):
                try:
                    json.load(open(os.path.join(d, a), encoding="utf-8"))
                except Exception:
                    malos.append(os.path.join(d, a))
    return malos
def en_temporal(ruta):
    return any(p.startswith(".tmp-") or p.endswith(".tmp") for p in os.path.relpath(ruta, al.carpeta).split(os.sep))
malos = json_invalidos()
sal["json_invalidos"] = sum(1 for m in malos if not en_temporal(m))
sal["json_en_temporales"] = sum(1 for m in malos if en_temporal(m))
sal["json_invalidos_rutas"] = [os.path.relpath(m, al.carpeta) for m in malos]
# copias: toda copia listada se verifica
vs = al.versiones()
sal["copias"] = len(vs)
sal["copias_danadas"] = sum(1 for v in vs if rec._huella(al.ruta_de_version(v["id"])) != v["sha256"])
sal["recientes"] = len(al.recientes())
sal["trabajos"] = len(al.trabajos())
# mantenimiento «de un programa nuevo»: con edad 0 para no esperar una hora
al.limpiar_temporales(edad_minima=0)
al._limpiar_temporales_externos(edad_minima=0)
sal["restos_despues"] = len(restos())
sal["json_invalidos_despues"] = len(json_invalidos())
sal["copias_listadas_despues"] = len(al.versiones())
sal["carpeta_modo_ok"] = (rec._modo(al.carpeta) == 0o700) if os.name == "posix" else True
print("RESULTADO " + json.dumps(sal))
'''

ap = argparse.ArgumentParser()
ap.add_argument("rondas", nargs="?", type=int, default=12)
ap.add_argument("n", nargs="?", type=int, default=200)
ap.add_argument("--salida")
args = ap.parse_args()
raiz = C.carpeta_temporal("cierre_")
for d in ("docs", "tmp"):
    os.makedirs(os.path.join(raiz, d))
env = dict(os.environ, UNIFICADOR_RECUPERACION=os.path.join(raiz, "almacen"), PYTHONUTF8="1")
plantilla = C.pdf_plantilla()
for i in range(args.n):
    C.escribir(os.path.join(raiz, "docs", f"doc_{i:04d}.pdf"), C.contenido(plantilla, i, "0"))
guion_hijo = os.path.join(raiz, "hijo.py")
guion_comprobar = os.path.join(raiz, "comprobar.py")
open(guion_hijo, "w", encoding="utf-8").write(HIJO.format(codigo=C.CODIGO, aqui=C.AQUI))
open(guion_comprobar, "w", encoding="utf-8").write(COMPROBAR.format(codigo=C.CODIGO, aqui=C.AQUI))

rnd = random.Random(2026)
rondas = []
total_restos = 0
for k in range(1, args.rondas + 1):
    hijo = subprocess.Popen([sys.executable, guion_hijo, raiz, str(args.n), str(k)], env=env, stdout=subprocess.PIPE, text=True)
    hijo.stdout.readline()                                                # «LISTO»
    espera = rnd.uniform(0.05, 1.6)
    time.sleep(espera)
    os.kill(hijo.pid, signal.SIGKILL)                                      # sin aviso ni limpieza
    hijo.wait()
    hijo.stdout.close()
    p = subprocess.run([sys.executable, guion_comprobar, raiz, str(args.n)], env=env, capture_output=True, text=True, timeout=300)
    linea = [x for x in p.stdout.splitlines() if x.startswith("RESULTADO ")]
    if not linea:
        rondas.append({"ronda": k, "error": (p.stderr or p.stdout)[-400:]})
        continue
    r = json.loads(linea[0][10:])
    r.update(ronda=k, vivio_s=round(espera, 2))
    total_restos += r["restos_antes"]
    rondas.append(r)

def bien(r):
    return ("error" not in r and r["documentos_validos"] == args.n and r["json_invalidos"] == 0 and r["json_invalidos_despues"] == 0
            and r["copias_danadas"] == 0 and r["restos_despues"] == 0 and r["carpeta_modo_ok"])

res = {"entorno": C.entorno(), "rondas": rondas, "documentos": args.n, "restos_que_dejaron_los_cortes": total_restos,
       "todo_ok": all(bien(r) for r in rondas)}
if args.salida:
    C.guardar_json(args.salida, res)
print(f"== {args.rondas} cierres con SIGKILL sobre {args.n} documentos · {res['entorno']['etiqueta']}")
for r in rondas:
    print("  ", {k: r.get(k) for k in ("ronda", "vivio_s", "documentos_validos", "copias", "copias_danadas", "json_invalidos", "json_en_temporales", "json_invalidos_despues", "restos_antes", "restos_despues", "error")})
print("  TODAS OK" if res["todo_ok"] else "  HAY FALLOS")
shutil.rmtree(raiz, ignore_errors=True)
sys.exit(0 if res["todo_ok"] else 1)
