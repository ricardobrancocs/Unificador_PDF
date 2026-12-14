# -*- coding: utf-8 -*-
# Segunda parte: LEEME, informe, verificacion_exe, SHA256SUMS, zip. Se ejecuta DESPUÉS de armar_entrega_421.py y de tener las cifras de Wine.
import os, re, glob, hashlib, zipfile, shutil, subprocess, time
E = "/home/claude/entrega"; O = E + "/UnificadorPDF_v4.2.0"; D = E + "/UnificadorPDF_v4.2.1"
SHA_EXE = "aef9955f8f0ce92464060e8ef2e7ae09efbdc099d3305d7dde2de5e233b63d21"; SHA_DEB = "f5716966f3973ae02cf64d12f40ab8874201e2bc793f445e3b23442e17d4ff61"
ID = "e8cd5088c273"; ID_ANT = "1204895f0280"; SHA_ANT = "58b5cc7a9e0f220ba5d2f120a2fd524ce6b391c100cd839a608ee57b5c00b0dc"
# ---------------- LEEME
t = open(O + "/LEEME.txt", encoding="utf-8").read()
crlf = "\r\n" in t
t = t.replace("\r\n", "\n")
# protege lo histórico de la 4.2.0
t = t.replace("NUEVO en la 4.2.0:", "@@N420@@").replace("NOVEDADES 4.2.0  (", "@@V420@@")
t = t.replace(ID_ANT, ID).replace(SHA_ANT, SHA_EXE).replace("115 442 998", "115 464 818")
t = t.replace("INFORME_v4.2.0.md", "INFORME_v4.2.1.md").replace("UnificadorPDF_4.2.0.exe", "UnificadorPDF_4.2.1.exe").replace("programa-4.2.0-", "programa-4.2.1-")
t = t.replace("UNIFICADOR PDF  v4.2.0", "UNIFICADOR PDF  v4.2.1").replace("La huella del .exe de la v4.2.0 es", "La huella del .exe de la v4.2.1 es")
t = t.replace("no lo confundas con el de la v4.1.1", "no lo confundas con el de la v4.2.0 («58b5cc7a…»), el de la v4.1.1")
t = t.replace("No lo confundas con el de la v4.1.1", "No lo confundas con el de la v4.2.0 («58b5cc7a…»), el de la v4.1.1")
t = t.replace("SI YA TENÍAS LA 3.3, LA 3.3.1, LA 4.0.0, LA 4.1.0 O LA 4.1.1:", "SI YA TENÍAS LA 3.3, LA 3.3.1, LA 4.0.0, LA 4.1.0, LA 4.1.1 O LA 4.2.0:")
nuevo_top = ("NUEVO en la 4.2.1: «7 · Recientes» y las copias de seguridad quedan más seguras y más claras. Si falla una copia, ahora SE VE (cuadro al terminar y aviso en la pestaña); tú eliges qué hacer si no se pudo guardar\n"
             "la versión anterior (continuar, preguntar o detener); la carpeta de copias es solo tuya en Linux y se limpia de restos de cierres bruscos; el límite de 300 MB por documento se cambia en Ajustes;\n"
             "y la pestaña se adapta a pantallas pequeñas y a la escala de Windows al 125 % y 150 %.\n")
t = t.replace("@@N420@@", nuevo_top + "De la 4.2.0:", 1)
novedades = '''NOVEDADES 4.2.1  (recuperación reforzada: avisos visibles, privacidad de las copias, límite configurable y pantallas con escala)
-----------------------------------------------------------------------------------------------------------------------
- Si falla una copia de seguridad, ahora SE VE: un cuadro al terminar la operación con los archivos que quedaron sin copia y el motivo, y un aviso en «7 · Recientes» hasta que lo cierres.
- Nuevo ajuste «Si no se puede guardar la copia de la versión anterior»: Continuar y avisarme (por defecto, como antes pero con aviso) · Preguntarme (una sola pregunta por operación;
  si nadie contesta en 15 minutos se detiene) · Detener la operación (el archivo original no se toca).
- Privacidad de las copias, sin cifrado propio: en Linux la carpeta es solo tuya (permisos 0700/0600); los restos que deja un cierre brusco se borran al abrir el programa (los de dentro de la carpeta de copias, si tienen más de 1 hora; los de junto al documento, más de 10 minutos).
  En Windows el programa NO cambia permisos: confía en los de tu carpeta de usuario (sin comprobar aún en un Windows real). El panel «Privacidad»
  (en Ajustes) dice dónde están las copias, avisa si la carpeta parece de red o de la nube (lo deduce por el nombre), quién las puede leer y cuántas rutas se recuerdan; y «Borrar todos los datos de recuperación…» las elimina.
  El programa NO cifra: si necesitas protegerlas ante un robo o una pérdida del equipo, usa el cifrado del disco (BitLocker en Windows, LUKS en Linux). No se puede garantizar un borrado seguro en SSD.
- «Censurar» y «Tapar» siguen sin guardar copia de lo que ocultan; ahora, si ya había copias anteriores de ese archivo (hechas por otras operaciones), te avisan de que pueden tener lo que ocultaste
  y te ofrecen borrarlas (solo esas, y solo si tú lo confirmas). Esas copias se ven marcadas en la lista.
- El límite de 300 MB por documento se cambia en Ajustes («Límite por documento») y el panel «Condiciones de recuperación» explica con claridad qué se respalda y qué no según tus ajustes.
- «7 · Recientes» y la ventana se adaptan a pantallas pequeñas y a la escala de Windows al 125 % y 150 %: el contenido se desplaza si no cabe, los tamaños se escalan y la barra de pestañas se compacta sola.
- Más rápido con muchos documentos (restaurar, refrescar y cambiar ajustes con miles de documentos).
- Cambia el código: 5 de 20 módulos (motor_pdf, plataforma, recuperacion_pdf, pestana_recientes, unificador_pdf). Lotes y sus bases SQLite locales no cambian. No hay actualizaciones centralizadas
  ni sincronización entre computadoras (cada equipo conserva sus propios datos).
- Nada de esto se ha probado en un Windows real ni en un escritorio Linux real: ver INFORME_v4.2.1.md (permisos de %LOCALAPPDATA%, dibujo real al 125 % y 150 %, ventana con 10 000 documentos…).
  Tus ajustes, modelos y copias se conservan al actualizar (comprobado en Wine desde la 4.2.0).


'''
t = t.replace("@@V420@@", novedades + "NOVEDADES 4.2.0  (", 1)
# sección «7 · Recientes» y privacidad
viejo = "    - «⚙ Ajustes» despliega las opciones (copias, cuántas, cuántos días, espacio) y «Borrar todas las copias…» (pide confirmación; no se puede deshacer).\n"
assert t.count(viejo) == 1
t = t.replace(viejo, "    - «⚙ Ajustes» despliega las opciones: copias sí/no, cuántas, cuántos días, espacio, «Límite por documento (MB)» y qué hacer si no se puede guardar la copia (continuar, preguntar o detener); los paneles\n"
                     "      «Condiciones de recuperación» y «Privacidad»; y «Borrar todas las copias…» y «Borrar todos los datos de recuperación…» (piden confirmación; no se pueden deshacer).\n"
                     "    - Arriba aparece «⚠ En esta sesión» si alguna copia no se pudo guardar; se cierra con su botón.\n")
viejo = "  «Censurar» y «Tapar» nunca guardan copia de lo que ocultan. Se vacía con «Borrar todas las copias…» y el desinstalador la borra si eliges borrar tus datos.\n"
assert t.count(viejo) == 1
t = t.replace(viejo, "  «Censurar» y «Tapar» nunca guardan copia de lo que ocultan (y avisan de las copias anteriores que ya existían). No se cifra: usa BitLocker o LUKS si lo necesitas. Se vacía con «Borrar todas las copias…» o\n"
                     "  «Borrar todos los datos de recuperación…», y el desinstalador la borra si eliges borrar tus datos.\n")
assert "@@" not in t
open(D + "/LEEME.txt", "w", encoding="utf-8", newline=("\r\n" if crlf else "\n")).write(t)
# ---------------- COMO_VERIFICAR.md
v = open(O + "/verificacion_exe/COMO_VERIFICAR.md", encoding="utf-8").read()
v = v.replace(SHA_ANT, SHA_EXE).replace("115 442 998", "115 464 818").replace(ID_ANT, ID).replace(ID_ANT[:8], ID[:8]).replace("4.2.0", "4.2.1")
open(D + "/verificacion_exe/COMO_VERIFICAR.md", "w", encoding="utf-8").write(v)
subprocess.run(["python3", "/tmp/gen_verif_exe_421.py"], check=True)
# ---------------- informe (plantilla con marcadores)
inf = open("/tmp/informe_421_base.md", encoding="utf-8").read()
repl = {"@@EXE_TAM@@": "115 464 818", "@@ID@@": ID, "@@EXE_SHA@@": SHA_EXE, "@@DEB_TAM@@": "186 401 868", "@@DEB_SHA@@": SHA_DEB,
        "@@PAQUETES@@": open("/tmp/informe_421_paquetes.md", encoding="utf-8").read()}
for k, val in repl.items(): inf = inf.replace(k, val)
assert "@@" not in inf, re.findall(r"@@\w+@@", inf)
open(D + "/INFORME_v4.2.1.md", "w", encoding="utf-8").write(inf)
print("LEEME, verificacion_exe e informe listos")
