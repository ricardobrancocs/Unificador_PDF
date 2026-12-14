import json, os, sys
D = "/home/claude/entrega/UnificadorPDF_v4.2.1/verificacion_exe"
m = json.load(open("/home/claude/build/paquete/app/compilacion.json", encoding="utf-8"))
ID, VER = m["compilacion"], m["version"]
assert VER == "4.2.1" and ID == "e8cd5088c273"
EXE = "/home/claude/build/salida/UnificadorPDF_4.2.1.exe"
import hashlib
h = hashlib.sha256(open(EXE, "rb").read()).hexdigest(); n = os.path.getsize(EXE)
assert h == "aef9955f8f0ce92464060e8ef2e7ae09efbdc099d3305d7dde2de5e233b63d21"
arch = m["archivos"]
with open(D + "/INVENTARIO_EXE.csv", "w", encoding="utf-8-sig", newline="") as f:
    f.write("ruta_relativa_a_programa-%s-%s;sha256;bytes\n" % (VER, ID))
    for k in sorted(arch): f.write("%s;%s;%d\n" % (k, arch[k][0], arch[k][1]))
with open(D + "/INVENTARIO_EXE.sha256", "w", encoding="utf-8", newline="") as f:
    f.write("# %d archivos que lista app/compilacion.json de UnificadorPDF_%s.exe (sha256 %s…, compilación %s). Rutas relativas a «programa-%s-%s».\n" % (len(arch), VER, h[:8], ID, VER, ID))
    f.write("# NO incluye: app/compilacion.json (el propio manifiesto), listo.txt ni desinstalar.exe (los escribe el instalador).\n")
    f.write("# Uso en Linux/Mac sobre una EXTRACCIÓN del .exe con 7-Zip (distingue mayúsculas; el .exe trae «lib» y «Lib»):   sha256sum -c INVENTARIO_EXE.sha256\n")
    f.write("# Para una instalación de Windows (o de Wine), que NO distingue mayúsculas y fusiona esas dos carpetas, usa:  runtime\\python.exe -I app\\compilacion_pdf.py --completa\n")
    for k in sorted(arch): f.write("%s  %s\n" % (arch[k][0], k))
with open(D + "/MANIFIESTO_SHA256_EXE.txt", "w", encoding="utf-8", newline="") as f:
    f.write("# MANIFIESTO SHA-256 del ejecutable UnificadorPDF_%s.exe — versión %s, compilación %s\n" % (VER, VER, ID))
    f.write("# Generado el 2026-12-10 con hashlib DESPUÉS de comprobar el contenido del .exe con verificar_exe.py (no se copió ningún hash de otro archivo).\n")
    f.write("# Las pruebas y evidencias están en ../INFORME_v4.2.1.md y en ../resultados/.\n#\n")
    f.write("# Datos del .exe: %d bytes · compilado el 2026-12-10 con makensis v3.09-4 (NSIS 3.09), fechas de los archivos normalizadas (SOURCE_DATE_EPOCH).\n\n" % n)
    f.write("%s  UnificadorPDF_%s.exe\n" % (h, VER))
print(len(arch), "archivos;", h[:12], n)
