#!/usr/bin/env python3
"""Crea dos paquetes de MENTIRA (A y B, mismo número de versión, distinto código) y con ellos los instaladores de prueba:
   mini_A.exe / mini_B.exe        = el UnificadorPDF.nsi 4.2.0 REAL (solo cambian PAQUETE, SALIDA y BUILD_ID)
   control411_A.exe / control411_B.exe = el script de la 4.1.1 ENTREGADA (UnificadorPDF_4.1.1_control.nsi, copia exacta de la entrega) con
                                       los mismos paquetes: el CONTROL que demuestra que ese desinstalador NO borraba la carpeta «recuperacion».
El «pythonw.exe» del paquete es un programa mínimo que solo anota cómo lo lanzaron."""
import os, shutil, subprocess, sys

RAIZ = "/home/claude/build"
AQUI = RAIZ + "/pruebas_nsis/instalador"
MINI = AQUI + "/mini"
SALIDA = RAIZ + "/salida_pruebas_420"
ICONO = RAIZ + "/paquete/app/icono.ico"
IDS = {"A": "aaaaaaaaaaaa", "B": "bbbbbbbbbbbb"}

def paquete(letra):
    d = f"{MINI}/{letra}"
    shutil.rmtree(d, ignore_errors=True)
    for sub in ("runtime", "app/sub", "runtime/lib"):
        os.makedirs(f"{d}/{sub}")
    shutil.copy(MINI + "/pythonw_falso.exe", f"{d}/runtime/pythonw.exe")
    shutil.copy(MINI + "/pythonw_falso.exe", f"{d}/runtime/python.exe")
    open(f"{d}/runtime/lib/biblioteca.txt", "w").write("x" * 1000)
    open(f"{d}/app/unificador_pdf.py", "w").write(f"# código de la compilación {letra}\n")
    open(f"{d}/app/compilacion.json", "w").write('{"compilacion": "%s"}\n' % IDS[letra])
    open(f"{d}/app/sub/dato.txt", "w").write(f"dato {letra}\n")
    shutil.copy(ICONO, f"{d}/app/icono.ico")

def construir(args, etiqueta):
    r = subprocess.run(["makensis", "-V1"] + args, cwd=RAIZ, capture_output=True, text=True)
    if r.returncode != 0:
        print("FALLÓ", etiqueta, r.stdout[-800:], r.stderr[-800:]); sys.exit(1)
    print("ok", etiqueta)

if not os.path.exists(MINI + "/pythonw_falso.exe"):
    subprocess.run(["makensis", "-V1", "mini_pythonw.nsi"], cwd=AQUI, check=True)
for letra in "AB":
    paquete(letra)
    rel = f"pruebas_nsis/instalador/mini/{letra}"
    construir([f"-DBUILD_ID={IDS[letra]}", f"-DPAQUETE={rel}", f"-DSALIDA=salida_pruebas_420/mini_{letra}.exe",
               "-DMB_NECESARIOS=10", "UnificadorPDF.nsi"], f"mini_{letra}.exe (instalador 4.2.0)")

# control: el script de la 4.1.1 entregada (se copia a la carpeta de compilación para que encuentre borrado_seguro.nsh)
ORIGINAL_411 = "/home/claude/entrega/UnificadorPDF_v4.1.1/compilacion/UnificadorPDF.nsi"
COPIA_411 = RAIZ + "/UnificadorPDF_4.1.1_control.nsi"
shutil.copy(ORIGINAL_411, COPIA_411)
for letra in "AB":
    rel = f"pruebas_nsis/instalador/mini/{letra}"
    construir([f"-DBUILD_ID={IDS[letra]}", f"-DPAQUETE={rel}", f"-DSALIDA=salida_pruebas_420/control411_{letra}.exe",
               "-DMB_NECESARIOS=10", "UnificadorPDF_4.1.1_control.nsi"], f"control411_{letra}.exe (script 4.1.1 entregado)")
