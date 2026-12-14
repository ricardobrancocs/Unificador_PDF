# -*- coding: utf-8 -*-
import os, re, shutil, glob, json, hashlib
E = "/home/claude/entrega"; O = E + "/UnificadorPDF_v4.2.0"; D = E + "/UnificadorPDF_v4.2.1"
SRC = "/home/claude/UnificadorPDF_4"; B = "/home/claude/build"
assert not os.path.exists(D), "la carpeta de la entrega ya existe: no se reutiliza"
EXE = B + "/salida/UnificadorPDF_4.2.1.exe"
sha_exe = hashlib.sha256(open(EXE, "rb").read()).hexdigest(); tam_exe = os.path.getsize(EXE)
assert sha_exe == "aef9955f8f0ce92464060e8ef2e7ae09efbdc099d3305d7dde2de5e233b63d21" and tam_exe == 115464818
DEB = "/home/claude/deb/salida/unificador-pdf_4.2.1_amd64.deb"
sha_deb = hashlib.sha256(open(DEB, "rb").read()).hexdigest(); tam_deb = os.path.getsize(DEB)
assert sha_deb == "f5716966f3973ae02cf64d12f40ab8874201e2bc793f445e3b23442e17d4ff61" and tam_deb == 186401868
m = json.load(open(B + "/paquete/app/compilacion.json", encoding="utf-8"))
assert m["version"] == "4.2.1" and m["compilacion"] == "e8cd5088c273"
for s in ("codigo", "compilacion", "linux/plantillas", "pruebas/mutacion", "resultados/deb", "resultados/linux_deb_instalado", "resultados/dev_regresion",
          "resultados/windows_wine/bateria_instalada", "resultados/windows_wine/lotes", "resultados/mutacion", "resultados/volumen/primera_corrida_comprobador_viejo",
          "resultados/capturas_interfaz_linux", "verificacion_exe", "documentacion_anterior"):
    os.makedirs(D + "/" + s)
cp = shutil.copy2
ign = shutil.ignore_patterns("__pycache__")
def cp_si(a, b):
    if os.path.exists(a): cp(a, b)
    else: print("  (falta)", a)
for f in glob.glob(SRC + "/*.py") + glob.glob(SRC + "/icono*") + [SRC + "/Iniciar_Unificador_PDF.bat", SRC + "/requirements.txt"]:
    cp(f, D + "/codigo/")
shutil.copytree(SRC + "/pruebas_lotes", D + "/codigo/pruebas_lotes", ignore=ign)
for f in ("COMO_COMPILAR.txt", "UnificadorPDF.nsi", "borrado_seguro.nsh", "construir.sh", "crear_logo.py", "generar_compilacion.py", "prohibidos.txt", "recortar.sh", "verificar_exe.py"):
    cp(B + "/" + f, D + "/compilacion/")
for f in ("construir_deb.sh", "documentos_deb.py", "medir_dependencias.sh"):
    cp("/home/claude/deb/" + f, D + "/linux/")
cp("/home/claude/deb/salida/dependencias_medidas.txt", D + "/linux/")
for f in glob.glob("/home/claude/deb/plantillas/*"):
    if os.path.isfile(f): cp(f, D + "/linux/plantillas/")
cp("/home/claude/deb/construccion_10.log", D + "/linux/construccion_10.log")
cp(SRC + "/CHANGELOG.md", D + "/CHANGELOG.md"); cp(SRC + "/ARQUITECTURA_LOTES.md", D + "/ARQUITECTURA_LOTES.md"); cp(SRC + "/DISENO_4.2.1.md", D + "/DISENO_4.2.1.md")
for f in glob.glob(O + "/documentacion_anterior/*"): cp(f, D + "/documentacion_anterior/")
cp(O + "/INFORME_v4.2.0.md", D + "/documentacion_anterior/INFORME_v4.2.0.md"); cp(O + "/DISENO_4.2.0.md", D + "/documentacion_anterior/DISENO_4.2.0.md")
P = D + "/pruebas"
for d in ("pruebas_color_tapado", "pruebas_deb", "pruebas_linux", "pruebas_marca", "pruebas_recuperacion", "pruebas_volumen"):
    shutil.copytree(SRC + "/" + d, P + "/" + d, ignore=ign)
for f in ("/tmp/verif_dev_421.sh", "/tmp/verif_instalado_421.sh", "/tmp/instalar_grande_421.py", "/tmp/wine_lotes_421.sh", "/tmp/wine_todo_421.sh", "/tmp/preparar_antes_420.py",
          "/tmp/control_temporales_420.py", "/tmp/gen_verif_exe_421.py", "/tmp/armar_entrega_421.py", "/tmp/final421/correr.sh", "/tmp/capt_421/capturar_escala.py", O + "/pruebas/verificar_paquete_deb_instalado.sh"):
    cp_si(f, P + "/")
cp(B + "/pruebas_nsis/e2e/e2e_exe_4.2.1_sobre_4.2.0.py", P + "/")
cp("/tmp/LEEME_PRUEBAS_4.2.1.txt", P + "/LEEME_PRUEBAS_4.2.1.txt")
cp(B + "/pruebas_nsis/bateria_instalada.sh", P + "/bateria_instalada_wine.sh")
for f in ("mutar_421.py", "todo_421.sh"):
    cp("/tmp/mut/" + f, P + "/mutacion/")

# ---- material del instalador heredado de la 4.2.0 (sin cambios; NO se repitió en 4.2.1)
os.makedirs(P + "/instalador_heredado_de_4.2.0_no_repetido")
for f in ("crear_mini_4.2.0.py", "probar_instalador_nsis_4.2.0.py", "mutantes_instalador_4.2.0.py", "UnificadorPDF_4.1.1_control.nsi", "wine_aislado.sh", "medir_tabs.py", "preparar_antes_411.py"):
    cp_si(O + "/pruebas/" + f, P + "/instalador_heredado_de_4.2.0_no_repetido/")
shutil.copytree(O + "/pruebas/mutacion", P + "/mutacion_4.2.0_almacen_motor_ui", ignore=ign) if os.path.isdir(O + "/pruebas/mutacion") else None
R = D + "/resultados"
for f in glob.glob("/tmp/verif_dev421_*.log"):
    cp(f, R + "/dev_regresion/" + os.path.basename(f).replace("verif_dev421_", "verif_dev_"))
cp("/tmp/verif_dev_421_resultado.txt", R + "/dev_regresion/RESUMEN_regresion_codigo_fuente.txt")
for f in glob.glob("/tmp/verif421_*.log"):
    cp(f, R + "/linux_deb_instalado/" + os.path.basename(f).replace("verif421_", "verif_inst_"))
cp("/tmp/verif421_resultado.txt", R + "/linux_deb_instalado/RESUMEN_bateria_con_el_paquete_instalado.txt")
cp("/home/claude/deb/instalacion_4.2.1_final.log", R + "/linux_deb_instalado/instalacion_dpkg_4.2.1_sobre_4.2.0.log")
for f, n in (("/home/claude/deb/construccion_10.log", "construccion_10.log"), ("/home/claude/deb/salida/dependencias_medidas.txt", "dependencias_medidas.txt"),
             ("/home/claude/deb/test_paquete_deb_4.2.1.log", "inspeccion_paquete_20pruebas.log"), ("/home/claude/deb/test_arranque_deb_4.2.1.log", "arranque_sandbox_ubuntu2404.log"),
             ("/home/claude/deb/salida/unificador-pdf_4.2.1_amd64.deb.sha256", "unificador-pdf_4.2.1_amd64.deb.sha256")):
    cp_si(f, R + "/deb/" + n)
cp("/home/claude/ev421/comparacion_codigo_frente_a_4.2.0.txt", R + "/comparacion_codigo_frente_a_4.2.0.txt")
cp("/home/claude/ev421/comparacion_tres_copias_del_codigo.txt", R + "/comparacion_tres_copias_del_codigo.txt")
cp("/home/claude/ev421/comparacion_depends_deb.txt", R + "/deb/comparacion_depends_deb.txt")
W = R + "/windows_wine"
cp("/tmp/final_inst_421.txt", W + "/bateria_instalada/RESUMEN_bateria_instalada_421.txt")
for f in glob.glob("/tmp/fi_*.log"): cp(f, W + "/bateria_instalada/")
cp("/tmp/wine_lotes_421.txt", W + "/lotes/RESUMEN_lotes_marca_color_recuperacion_bajo_wine.txt")
for f in [g for g in glob.glob("/tmp/winst_421_*.log") if "_motivos_" not in g]: cp(f, W + "/lotes/" + os.path.basename(f).replace("winst_421_", "winst_"))
os.makedirs(W + "/lotes/motivos_de_omision_con_v")
for f in glob.glob("/tmp/winst_421_motivos_*.log"): cp(f, W + "/lotes/motivos_de_omision_con_v/" + os.path.basename(f).replace("winst_421_motivos_", "motivos_"))
cp("/tmp/construir_421.log", W + "/construccion_exe_421.log")
cp("/tmp/e2e_421.txt", W + "/e2e_421_sobre_420.log")
cp("/home/claude/ev421/reproducibilidad_421.log", W + "/reproducibilidad_421_construccion.log")
cp("/home/claude/ev421/verificar_exe_421.log", W + "/verificar_exe_421.log")
cp("/tmp/instalar_grande_421.txt", W + "/instalacion_en_prefijo_grande_421.log")
cp("/tmp/control_temporales_420.txt", W + "/control_temporales_con_el_programa_4.2.0.txt")
for g in ("unit", "motor", "plataforma", "ui"): cp("/tmp/mut_final_%s.log" % g, R + "/mutacion/mutacion_final_%s.log" % g)
cp("/tmp/mut_final_ui_sin_vigilante.log", R + "/mutacion/mutacion_final_ui_sin_vigilante_corregido.log")
V = R + "/volumen"
for f in glob.glob("/tmp/final421/*.json") + glob.glob("/tmp/final421/*.log") + ["/tmp/final421/resumen.txt"]:
    n = os.path.basename(f)
    cp(f, V + ("/primera_corrida_comprobador_viejo/" if n in ("cierre_1000.json", "cierre_1000.log") else "/") + n)
for f in ("/tmp/gui_10000.json", "/tmp/gui_10000_b.json"):
    cp_si(f, V + "/primera_corrida_comprobador_viejo/ANTES_de_las_correcciones_" + os.path.basename(f))
for f in glob.glob("/tmp/capt_421_final/*.png"): cp(f, R + "/capturas_interfaz_linux/")
print("estructura y copias listas")
