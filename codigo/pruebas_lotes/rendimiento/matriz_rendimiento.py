"""
Ejecuta la matriz de mediciones del motor masivo (100, 1.000 y 10.000 documentos) y escribe una tabla con lo MEDIDO.

    python matriz_rendimiento.py --trabajo <carpeta con espacio> --resultados <carpeta de informes>
                                 [--tamanos 100,1000,10000] [--repeticiones 3] [--vaciar-cache]

Los números de la tabla salen de los informes JSON que escribe `benchmark_lotes.py`; no se teclea ninguno a mano.
Si una medición falla o no pasa la comprobación de integridad, la tabla lo dice con todas sus letras.

Qué se mide:
  · 100 y 1.000 documentos, perfil «mixto» y perfil «ligero»; las operaciones organizar y comprimir se repiten
    `--repeticiones` veces para ver la dispersión; el resto, una vez.
  · 10.000 documentos, perfiles «mixto» (≈2,7 GB) y «ligero» (≈1 GB), cada operación una vez. Hace falta espacio libre
    para los datos y para los resultados de la operación que se esté midiendo (dividir produce más que la entrada).
  · «comprimir» con 1 trabajador frente a 2, para ver si el paralelismo ayuda de verdad.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
OPERACIONES = [
    ("organizar", {}),
    ("comprimir", {}),
    ("dividir", {"modo": "cada_n", "valor": "1"}),
    ("proteger", {"clave": "prueba-benchmark", "clave2": "prueba-benchmark"}),
    ("unir", None),                 # el tamaño del bloque depende de la cantidad (ver bloque_unir)
    ("reparar", {}),
]


def bloque_unir(n):
    return {"prefijo": "Unido", "max_archivos": str({100: 25, 1000: 100, 10000: 500}.get(n, 100))}


def correr(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]


def medir(a, datos, nombre, operacion, valores, trabajadores=2, frio=False):
    informe = os.path.join(a.resultados, f"{nombre}.json")
    cmd = [PY, "-W", "error", os.path.join(AQUI, "benchmark_lotes.py"), "--datos", datos, "--operacion", operacion,
           "--trabajadores", str(trabajadores), "--informe", informe, "--tmp", a.trabajo, "--etiqueta", nombre,
           "--max-s", str(a.max_s)]
    if valores:
        cmd += ["--valores", json.dumps(valores)]
    if frio:
        cmd.append("--vaciar-cache")
    t = time.time()
    rc, ultima = correr(cmd)
    print(f"[{time.strftime('%H:%M:%S')}] {nombre}: rc={rc} ({time.time() - t:.0f} s)", flush=True)
    return rc


def generar(a, perfil, n):
    carpeta = os.path.join(a.trabajo, f"{perfil}{n}")
    if os.path.isdir(carpeta) and os.listdir(carpeta):
        return carpeta
    rc, ultima = correr([PY, os.path.join(AQUI, "generar_lote.py"), carpeta, str(n), "--perfil", perfil])
    if rc:
        raise SystemExit(f"No se pudo generar {carpeta}: {ultima}")
    return carpeta


def tabla(resultados):
    filas = []
    for f in sorted(os.listdir(resultados)):
        if not f.endswith(".json"):
            continue
        d = json.load(open(os.path.join(resultados, f), encoding="utf-8"))
        p, i, m, c = d["procesamiento"], d["integridad"], d["memoria"]["por_fase"], d.get("consulta_de_estado_como_la_interfaz")
        proc = m.get("procesando", {})
        filas.append((d["datos"]["archivos"], d["datos"]["carpeta"], d["operacion"], d["configuracion"]["trabajadores"], d, p, i, proc, c))
    filas.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
    out = ["| Documentos | Perfil | Operación | Trab. | MB entrada | Importar (s) | Procesar (s) | Tareas/s | MB/s | CPU % | "
           "Pico proceso principal (MB) | Pico árbol de procesos (MB) | Consulta de estado media / p95 / máx. (ms) | Base (MB) | Resultado |",
           "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for n, carpeta, op, t, d, p, i, proc, c in filas:
        ok = "íntegro" if i["correcta"] else "FALLA: " + "; ".join(i["fallos"][:2] or [str(p["contadores"])])
        out.append(f"| {n:,} | {carpeta} | {op} | {t} | {d['datos']['mb']} | {d['importacion']['segundos']} | {p['segundos']} | "
                   f"{p['tareas_ok_por_s']} | {p['mb_originales_por_s']} | {p['cpu_ocupada_pct']} | "
                   f"{proc.get('supervisor_mb', 'n/d')} | {proc.get('arbol_total_mb', 'n/d')} | "
                   f"{(str(c['media_ms']) + ' / ' + str(c['p95_ms']) + ' / ' + str(c['maxima_ms'])) if c else 'n/d'} | "
                   f"{d.get('base_de_trabajos_mb')} | {ok} |".replace(",", "."))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--trabajo", required=True)
    ap.add_argument("--resultados", required=True)
    ap.add_argument("--tamanos", default="100,1000,10000")
    ap.add_argument("--perfiles", default="mixto,ligero")
    ap.add_argument("--repeticiones", type=int, default=3)
    ap.add_argument("--vaciar-cache", action="store_true")
    ap.add_argument("--max-s", type=float, default=3000)
    a = ap.parse_args(argv)
    os.makedirs(a.resultados, exist_ok=True)
    os.makedirs(a.trabajo, exist_ok=True)
    tamanos = [int(x) for x in a.tamanos.split(",")]
    fallos = 0
    for n in tamanos:
        for perfil in a.perfiles.split(","):
            datos = generar(a, perfil, n)
            for op, valores in OPERACIONES:
                if perfil == "ligero" and n < 10000 and op not in ("organizar", "comprimir"):
                    continue                                   # el perfil ligero de 100/1.000 solo sirve para la curva
                valores = bloque_unir(n) if op == "unir" else valores
                reps = a.repeticiones if (op in ("organizar", "comprimir") and n < 10000) else 1
                for r in range(1, reps + 1):
                    nombre = f"{op}_{perfil}{n}_t2" + (f"_r{r}" if reps > 1 else "")
                    fallos += bool(medir(a, datos, nombre, op, valores, 2, frio=a.vaciar_cache and n >= 10000))
            if perfil == "mixto" and n == 1000:
                fallos += bool(medir(a, datos, f"comprimir_{perfil}{n}_t1", "comprimir", {}, 1))
    md = os.path.join(a.resultados, "TABLA.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write(tabla(a.resultados) + "\n")
    print(f"Tabla escrita en {md}; mediciones con fallo: {fallos}")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
