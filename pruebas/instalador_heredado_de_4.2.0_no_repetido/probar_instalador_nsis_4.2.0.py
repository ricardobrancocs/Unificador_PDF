#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pruebas del INSTALADOR/DESINSTALADOR 4.2.0 (batería de la 4.0.0 con la versión cambiada y la prueba de la carpeta «recuperacion»: recientes, copias de seguridad y trabajo sin guardar) en Wine (prefijo aislado /tmp/wp_inst) con paquetes de MENTIRA (mini_A / mini_B:
misma versión 4.2.0, distinta compilación) — la lógica es la del UnificadorPDF.nsi real; solo cambia el contenido del paquete.

  python3 probar_instalador_nsis_4.2.0.py nuevo       -> instaladores 4.2.0 (mini_*.exe); todo debe salir ✓
  python3 probar_instalador_nsis_4.2.0.py control411  -> los MISMOS escenarios con el script de la 4.1.1 ENTREGADA (control411_*.exe, versión 4.1.1):
                                                  solo deben salir ✗ las comprobaciones de la carpeta «recuperacion» (ROJO: ese desinstalador la dejaba)

LÍMITE DE WINE (ver NOTA_WINE): no puede quitar enlaces de carpeta, así que «el enlace desaparece» queda PENDIENTE de Windows real."""
import os, shutil, subprocess, sys, time

QUE = sys.argv[1] if len(sys.argv) > 1 else "nuevo"
RAIZ = "/home/claude/build"
SAL = RAIZ + "/salida_pruebas"
W = RAIZ + "/pruebas_nsis/instalador/wine_aislado.sh"
PREF = "/tmp/wp_inst"
USR = PREF + "/drive_c/users/root"
LOCAL, ROAM, TEMP = USR + "/AppData/Local", USR + "/AppData/Roaming", USR + "/Temp"
BASE = LOCAL + "/UnificadorPDF"
LOGDIR = LOCAL + "/UP_prueba_inst"
LOG = LOGDIR + "/abierto.log"
MENU = ROAM + "/Microsoft/Windows/Start Menu/Programs/Unificador PDF.lnk"
CLAVE = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\UnificadorPDF"
ID = {"A": "aaaaaaaaaaaa", "B": "bbbbbbbbbbbb"}
SAL = RAIZ + "/salida_pruebas_420"
VER = "4.1.1" if QUE == "control411" else "4.2.0"
EXE_DIR = os.environ.get("UP_EXE_DIR", SAL)       # los mutantes del instalador usan otra carpeta
EXE = {x: EXE_DIR + ("/mini_%s.exe" if QUE == "nuevo" else "/control411_%s.exe") % x for x in "AB"}
import glob
def _primero(*patrones):
    """Primer archivo que exista entre los patrones (el prefijo grande cambia según la instalación que haya en él)."""
    for pat in patrones:
        r = sorted(glob.glob(pat))
        if r:
            return r[-1]
    sys.exit("FALTA un archivo necesario para las pruebas (buscado: %s)" % " | ".join(patrones))
_L = "/drive_c/users/root/AppData/Local/UnificadorPDF/"
# desinstalar.exe de la 3.3 REAL (para el control) y un python.exe de Windows (para el ayudante que pulsa los botones de los diálogos)
DESINST_33 = _primero(RAIZ + "/wineprefix" + _L + "programa-3.3/desinstalar.exe", "/tmp/wp_antes_331" + _L + "programa-3.3/desinstalar.exe")
PYTHON_WIN = _primero(RAIZ + "/wineprefix" + _L + "programa-3*/runtime/python.exe", "/tmp/wp_antes_331" + _L + "programa-3.3/runtime/python.exe")
PULSAR = "/home/claude/pruebas/pulsar_win.py"
ENV = dict(os.environ, DISPLAY=":77")
fallos = []
NOTA_WINE = ("[Wine] Wine 9 no puede quitar un enlace de carpeta: aquí se comprueba que NO se toca nada al otro lado; que el "
             "enlace desaparezca queda PENDIENTE de comprobar en Windows real (PRUEBA_JUNCTION_WINDOWS.ps1).")


def ok(c, msg):
    print(("  ✓ " if c else "  ✗ FALLA: ") + msg, flush=True)
    if not c:
        fallos.append(msg)


def win(unix):
    assert unix.startswith(PREF + "/drive_c/")
    return "C:\\" + unix[len(PREF + "/drive_c/"):].replace("/", "\\")


def pulsar(log, seg, *botones):
    """Ejecuta el ayudante que pulsa los botones de los cuadros de diálogo; borra antes su registro para no leer uno viejo."""
    if os.path.exists(log):
        os.remove(log)
    subprocess.run([W, PYTHON_WIN, PULSAR, log, str(seg)] + list(botones), env=ENV, capture_output=True, timeout=120)


def leer_log(ruta):
    try:
        return open(ruta, encoding="utf-8").read().strip().replace("\n", " | ")
    except OSError:
        return "(SIN REGISTRO: el ayudante de diálogos no se ejecutó)"


def matar_wine():
    subprocess.run(["/usr/lib/wine/wineserver", "-k"], env=dict(ENV, WINEPREFIX=PREF), capture_output=True, timeout=60)


def wine(*args, timeout=None):
    """El instalador antiguo (control) muestra cuadros de diálogo sin respuesta predeterminada: si se queda esperando, se cierra Wine."""
    timeout = timeout or 300
    try:
        return subprocess.run([W] + list(args), env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        print(f"     (se quedó esperando un cuadro de diálogo o no terminó en {timeout} s: se cierra Wine)", flush=True)
        matar_wine()
        return -1


def reg():
    r = subprocess.run([W, "reg", "query", CLAVE], env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    d = {}
    for l in r.stdout.splitlines():
        p = l.split(None, 2)
        if len(p) == 3 and p[1].startswith("REG_"):
            d[p[0]] = p[2].strip()
    return d


def limpiar():
    for d in (BASE, ROAM + "/UnificadorPDF", LOGDIR, TEMP + "/UnificadorPDF_previas", TEMP + "/UnificadorPDF_conversiones",
              LOCAL + "/UP_victimas", TEMP + "/otro"):
        if os.path.islink(d):
            os.remove(d)
        else:
            shutil.rmtree(d, ignore_errors=True)
    if os.path.lexists(MENU):
        os.remove(MENU)
    subprocess.run([W, "reg", "delete", CLAVE, "/f"], env=ENV, capture_output=True, timeout=60)
    os.makedirs(BASE, exist_ok=True)


def escribir(ruta, txt="x"):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    open(ruta, "w", encoding="utf-8").write(txt)


def victima(nombre="docs", con_listo=False):
    d = LOCAL + "/UP_victimas/" + nombre
    arch = []
    for rel in ("tesis.docx", "fotos/a.jpg", "fotos/2024/b.jpg"):
        escribir(d + "/" + rel, "IMPORTANTE " + rel)
        arch.append(d + "/" + rel)
    if con_listo:
        escribir(d + "/listo.txt", "IMPORTANTE listo")
        arch.append(d + "/listo.txt")
    return d, arch


def intacta(arch):
    return all(os.path.isfile(a) and open(a, encoding="utf-8").read().startswith("IMPORTANTE") for a in arch)


def esperar(cond, seg=60):
    fin = time.time() + seg
    while time.time() < fin:
        if cond():
            return True
        time.sleep(0.5)
    return cond()


def lineas_log():
    return open(LOG, encoding="utf-8", errors="replace").read().splitlines() if os.path.exists(LOG) else []


def carpeta(letra):
    """Carpeta de la compilación: «programa-<versión>-<id>»."""
    return BASE + "/programa-" + VER + "-" + ID[letra]


def instalar(letra, *args, silencioso=True):
    n = len(lineas_log())
    rc = wine(EXE[letra], *(["/S"] if silencioso else []), *args)
    esperar(lambda: len(lineas_log()) > n, 15)       # el programa se lanza sin esperar (Exec): se espera a que anote
    return rc


def programa_3_3(base=None, con_enlace_a=None):
    """Una instalación 3.3 antigua: programa-3.3 con listo.txt, runtime, app y desinstalar.exe."""
    p = (base or BASE) + "/programa-3.3"
    escribir(p + "/listo.txt", "3.3")
    escribir(p + "/runtime/pythonw.exe", "mz")
    escribir(p + "/runtime/lib/x.dll", "x" * 100)
    escribir(p + "/app/unificador_pdf.py", "# código ANTIGUO 3.3\n")
    escribir(p + "/desinstalar.exe", "mz")
    if con_enlace_a:
        os.symlink(con_enlace_a, p + "/app/enlace_a_documentos")
    return p


def ajustes():
    """Datos del usuario que el desinstalador puede borrar si se le pide: ajustes, modelos y (4.2.0) el historial de lotes
    (lotes.db guarda rutas y nombres de documentos: no debe quedar nada si el usuario pidió borrarlo todo)."""
    escribir(ROAM + "/UnificadorPDF/ajustes.json", '{"idioma": "es"}')
    escribir(BASE + "/modelos/opus-mt-es-en/model.bin", "MODELO" * 50)
    escribir(BASE + "/lotes/lotes.db", "SQLite format 3 rutas de documentos")
    escribir(BASE + "/lotes/lotes.db-wal", "wal")
    escribir(BASE + "/lotes/lotes.db-shm", "shm")
    # 4.2.0: recientes, copias de seguridad (copias EXACTAS de los PDF del usuario) y trabajo del editor sin guardar
    escribir(BASE + "/recuperacion/recientes.json", '{"recientes": [{"ruta": "C:\\\\Users\\\\yo\\\\Documentos\\\\contrato.pdf"}]}')
    escribir(BASE + "/recuperacion/ajustes.json", '{"max_versiones": 5}')
    escribir(BASE + "/recuperacion/versiones/0123456789abcdef-0000000000001-000001-abcdef/archivo", "%PDF-1.7 copia de contrato.pdf")
    escribir(BASE + "/recuperacion/versiones/0123456789abcdef-0000000000001-000001-abcdef/meta.json", '{"motivo": "Unir"}')
    escribir(BASE + "/recuperacion/trabajo/0123456789abcdef0123456789abcdef.json", '{"ediciones": []}')
    return [ROAM + "/UnificadorPDF/ajustes.json", BASE + "/modelos/opus-mt-es-en/model.bin",
            BASE + "/lotes/lotes.db", BASE + "/lotes/lotes.db-wal", BASE + "/lotes/lotes.db-shm",
            BASE + "/recuperacion/recientes.json", BASE + "/recuperacion/ajustes.json",
            BASE + "/recuperacion/versiones/0123456789abcdef-0000000000001-000001-abcdef/archivo",
            BASE + "/recuperacion/versiones/0123456789abcdef-0000000000001-000001-abcdef/meta.json",
            BASE + "/recuperacion/trabajo/0123456789abcdef0123456789abcdef.json"]


def restos_trabajo():
    return [e for e in (os.listdir(BASE) if os.path.isdir(BASE) else []) if e.endswith(".preparando") or e.endswith(".borrar")]


# ======================================================================================================================
print(f"=== Pruebas del instalador — {'4.2.0 (mini_*.exe)' if QUE == 'nuevo' else 'CONTROL con el script 4.1.1 entregado (control411_*.exe)'}")
for x in EXE.values():
    if not os.path.exists(x):
        print("  ✗ FALTA", x)
        sys.exit(2)
if not os.path.isdir(PREF + "/drive_c"):
    print("  ✗ FALTA el prefijo", PREF)
    sys.exit(2)
SOLO_NUEVO = True          # el control 4.1.1 también es un instalador «de ID de compilación»: se ejecutan los mismos escenarios

if SOLO_NUEVO:
    print("\nI1) instalación nueva (silenciosa): carpeta de la compilación, listo.txt exacto, registro y acceso")
    limpiar()
    rc = instalar("A")
    c = carpeta("A")
    ok(os.path.isfile(c + "/listo.txt") and open(c + "/listo.txt").read() == VER + " " + ID["A"], "listo.txt = «<versión> aaaaaaaaaaaa»")
    ok(all(os.path.exists(c + x) for x in ("/runtime/pythonw.exe", "/runtime/lib/biblioteca.txt", "/app/unificador_pdf.py",
                                           "/app/compilacion.json", "/app/sub/dato.txt", "/app/icono.ico", "/desinstalar.exe")),
       "paquete completo + desinstalar.exe en la carpeta de la compilación")
    ok(open(c + "/app/unificador_pdf.py").read().startswith("# código de la compilación A"), "es el código de la compilación A")
    ok(restos_trabajo() == [], f"sin carpetas «.preparando»/«.borrar» sobrantes ({restos_trabajo()})")
    ls = lineas_log()
    ok(len(ls) == 1 and "programa-" + VER + "-aaaaaaaaaaaa\\runtime" in ls[0].replace("/", "\\"), f"el programa se abrió desde esa carpeta ({ls[-1:] })")
    r = reg()
    ok(r.get("DisplayVersion") == VER and ID["A"] in r.get("Comments", "") and r.get("InstallLocation", "").endswith("programa-" + VER + "-" + ID["A"]),
       f"registro: DisplayVersion={r.get('DisplayVersion')} Comments={r.get('Comments')} InstallLocation=…{r.get('InstallLocation', '')[-30:]}")
    ok(os.path.isfile(MENU), "acceso del menú Inicio creado")

    print("\nI1b) lo mismo SIN /S (con ventana y barra de progreso): termina y abre el programa")
    limpiar()
    instalar("A", silencioso=False)
    ok(os.path.isfile(carpeta("A") + "/listo.txt") and len(lineas_log()) == 1, "instalada y abierta (sin cuadros de diálogo inesperados)")

    print("\nI2) volver a abrir la MISMA compilación: no reinstala, abre directo y pasa el archivo recibido")
    escribir(carpeta("A") + "/app/sub/dato.txt", "CENTINELA: no debe cambiar")
    n = len(lineas_log())
    instalar("A", "C:\\prueba.pdf", silencioso=False)
    ok(open(carpeta("A") + "/app/sub/dato.txt").read().startswith("CENTINELA"), "no se volvió a extraer nada (centinela intacto)")
    ls = lineas_log()
    ok(len(ls) == n + 1 and "prueba.pdf" in ls[-1], f"se abrió una vez más y recibió el archivo ({ls[-1][:90]})")

# ---------------------------------------------------------------------------------------------------- H-25
print("\nI4) H-25: MISMA versión, OTRA compilación -> se instala el código nuevo y se retira el viejo")
limpiar()
instalar("A")
instalar("B")
ls = lineas_log()
if SOLO_NUEVO:
    ok(len(ls) == 2 and "bbbbbbbbbbbb" in ls[-1].replace("/", "\\"), f"el programa se abrió desde la carpeta de la compilación NUEVA (B) ({ls[-1][:100] if ls else 'sin registro'})")
codigos = [open(BASE + "/" + d + "/app/unificador_pdf.py").read().strip() for d in os.listdir(BASE) if os.path.isfile(BASE + "/" + d + "/app/unificador_pdf.py")]
ok(codigos == ["# código de la compilación B"], f"el código instalado es SOLO el de B (hay: {codigos})")
if SOLO_NUEVO:
    ok(not os.path.exists(carpeta("A")) and os.path.isdir(carpeta("B")), "la carpeta de A se retiró; queda la de B")
    ok(restos_trabajo() == [], f"sin sobrantes ({restos_trabajo()})")

if SOLO_NUEVO:
    print("\nI3) actualizar desde una 3.3 REAL (programa-3.3 + ajustes + modelos): se instala la nueva, se retira la 3.3 y NO se tocan ajustes ni modelos")
    limpiar()
    programa_3_3()
    aj = ajustes()
    instalar("A")
    ok(os.path.isdir(carpeta("A")) and not os.path.exists(BASE + "/programa-3.3"), "programa-3.3 retirada; instalada la versión nueva")
    ok(all(os.path.isfile(a) for a in aj), "ajustes y modelo de traducción intactos")
    ok(restos_trabajo() == [], f"sin sobrantes ({restos_trabajo()})")

    print("\nI5) carpeta dañada o manipulada: se repara (se vuelve a instalar la compilación)")
    for que, accion in (("falta app\\compilacion.json", lambda c: os.remove(c + "/app/compilacion.json")),
                        ("falta runtime\\pythonw.exe", lambda c: os.remove(c + "/runtime/pythonw.exe")),
                        ("listo.txt dice otra compilación", lambda c: open(c + "/listo.txt", "w").write(VER + " ffffffffffff")),
                        ("falta listo.txt", lambda c: os.remove(c + "/listo.txt")),
                        ("listo.txt dice otra versión", lambda c: open(c + "/listo.txt", "w").write("3.3 " + ID["A"]))):
        limpiar()
        instalar("A")
        accion(carpeta("A"))
        instalar("A")
        c = carpeta("A")
        ok(open(c + "/listo.txt").read() == VER + " " + ID["A"] and os.path.isfile(c + "/app/compilacion.json") and os.path.isfile(c + "/runtime/pythonw.exe")
           and len(lineas_log()) == 2, f"«{que}» -> reparada y abierta")

    print("\nI6) restos de una instalación interrumpida («….preparando» a medias): se limpian y se instala")
    limpiar()
    escribir(carpeta("A") + ".preparando/app/a_medias.py", "x")
    escribir(carpeta("A") + ".preparando/runtime/lib/x.dll", "x")
    instalar("A")
    ok(os.path.isfile(carpeta("A") + "/listo.txt") and restos_trabajo() == [], f"instalada y sin sobrantes ({restos_trabajo()})")
    ok(not os.path.exists(carpeta("A") + "/app/a_medias.py") and not os.path.exists(carpeta("A") + "/runtime/lib/x.dll"),
       "nada de lo que había a medias quedó mezclado dentro de la instalación nueva")
    limpiar()
    escribir(BASE + "/programa-" + VER + "-cccccccccccc.preparando/app/a_medias.py", "x")       # de OTRA compilación
    escribir(BASE + "/programa-" + VER + "-dddddddddddd.borrar/app/viejo.py", "x")
    instalar("A")
    ok(restos_trabajo() == [], f"restos de otras compilaciones («.preparando» / «.borrar» con nuestra marca) también se limpian ({restos_trabajo()})")

# ---------------------------------------------------------------------------------------------------- H-28
print("\nI7) la carpeta de trabajo «….preparando» es un ENLACE hacia documentos: no se instala ni se toca nada")
limpiar()
v, arch = victima("I7", con_listo=True)
os.symlink(v, carpeta("A") + ".preparando")
instalar("A")
ok(intacta(arch), "los documentos del otro lado del enlace siguen COMPLETOS")
ok(not os.path.exists(carpeta("A") + "/listo.txt") and not os.path.exists(v + "/runtime"), "no se instaló nada ni dentro ni a través del enlace")

print("\nI8) la carpeta FINAL «programa-4.2.0-<id>» ya existe como ENLACE hacia documentos (con un listo.txt dentro): se rechaza")
limpiar()
v, arch = victima("I8", con_listo=True)
os.symlink(v, carpeta("A"))
instalar("A")
ok(intacta(arch), "los documentos del otro lado del enlace siguen COMPLETOS")

if SOLO_NUEVO:
    print("\nI8b) la carpeta FINAL es un enlace a una carpeta que PARECE una instalación completa de esta compilación: no se confía en ella")
    limpiar()
    v, arch = victima("I8b")
    escribir(v + "/listo.txt", VER + " " + ID["A"])
    # el pythonw.exe del destino es el «falso» que anota cuándo lo ejecutan (un archivo de texto no sería ejecutable y la prueba no vería un intento)
    os.makedirs(v + "/runtime", exist_ok=True)
    shutil.copy(RAIZ + "/pruebas_nsis/instalador/mini/pythonw_falso.exe", v + "/runtime/pythonw.exe")
    escribir(v + "/app/unificador_pdf.py", "# ajeno")
    escribir(v + "/app/compilacion.json", "{}")
    arch += [v + "/listo.txt"]
    os.symlink(v, carpeta("A"))
    instalar("A")
    ok(len(lineas_log()) == 0, "no se ejecutó nada a través del enlace (el pythonw.exe del destino, que anota si lo ejecutan, no se ejecutó: %s)" % lineas_log())
    ok(all(os.path.exists(a) for a in arch) and open(v + "/listo.txt").read() == VER + " " + ID["A"], "el contenido del otro lado del enlace sigue intacto")

print("\nI9) una carpeta antigua tiene dentro un ENLACE a documentos: al actualizar NO se borran los documentos")
limpiar()
v, arch = victima("I9")
programa_3_3(con_enlace_a=v)
ajustes()
instalar("A")
ok(intacta(arch), "los documentos del otro lado del enlace siguen COMPLETOS")
if SOLO_NUEVO:
    ok(not os.path.exists(BASE + "/programa-3.3/runtime"), "lo demás de la carpeta antigua sí se retiró (solo queda el enlace, que Wine no puede quitar)")
    print("     " + NOTA_WINE)

print("\nI10) carpetas «programa-*» que NO son nuestras (documentos de otra persona): no se tocan")
limpiar()
escribir(BASE + "/programa-notas/mis_notas.docx", "IMPORTANTE notas")
escribir(BASE + "/programa-tesis/capitulo1.docx", "IMPORTANTE capitulo")
escribir(BASE + "/programa-con-listo-ajeno-vacio/otra_cosa.txt", "IMPORTANTE otra")
v, arch = victima("I10", con_listo=True)           # el destino lleva un listo.txt: con la marca «nuestra» el enlace podría engañar
os.symlink(v, BASE + "/programa-enlace")
instalar("A")
ajenos = [BASE + "/programa-notas/mis_notas.docx", BASE + "/programa-tesis/capitulo1.docx", BASE + "/programa-con-listo-ajeno-vacio/otra_cosa.txt"]
ok(intacta(ajenos), "las carpetas «programa-notas», «programa-tesis» y «programa-con-…» siguen COMPLETAS")
ok(intacta(arch), "el enlace «programa-enlace» no se siguió: documentos COMPLETOS")
ok(os.path.islink(BASE + "/programa-enlace") and all(os.path.isdir(BASE + "/" + d) for d in ("programa-notas", "programa-tesis", "programa-con-listo-ajeno-vacio")),
   "ni siquiera se renombraron (ninguna pasó a «….borrar»)")

# ---------------------------------------------------------------------------------------------------- desinstalar
if SOLO_NUEVO:
    print("\nI11) desinstalar en silencio (/S): quita el programa; ajustes y modelos se CONSERVAN; documentos y carpetas ajenas intactas")
    limpiar()
    instalar("A")
    aj = ajustes()
    escribir(BASE + "/programa-notas/mis_notas.docx", "IMPORTANTE notas")
    escribir(TEMP + "/UnificadorPDF_previas/p.png", "x")
    escribir(TEMP + "/UnificadorPDF_conversiones/c.docx", "x")
    wine(win(carpeta("A")) + "\\desinstalar.exe", "/S")
    ok(esperar(lambda: not os.path.exists(carpeta("A")), 90), "la carpeta del programa desapareció")
    ok(esperar(lambda: not os.path.exists(MENU) and not reg(), 30), "acceso del menú Inicio y entrada de «Aplicaciones instaladas» quitados")
    ok(all(os.path.isfile(a) for a in aj), "ajustes y modelos CONSERVADOS (en silencio se elige «No borrar»)")
    ok(os.path.isfile(BASE + "/programa-notas/mis_notas.docx"), "«programa-notas» (ajena) intacta; la carpeta base no se borró porque no está vacía")
    ok(not os.path.exists(TEMP + "/UnificadorPDF_previas") and not os.path.exists(TEMP + "/UnificadorPDF_conversiones"), "copias temporales quitadas")

    print("\nI11b) desinstalar con ventanas: «Sí, quitar» + «Sí, borrar ajustes y modelos»")
    limpiar()
    instalar("A")
    aj = ajustes()
    p = subprocess.Popen([W, win(carpeta("A")) + "\\desinstalar.exe"], env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pulsar("/tmp/pulsar_I11b.log", 90, "SI", "SI")
    ok("RESPONDIDOS 2 de 2" in leer_log("/tmp/pulsar_I11b.log"), "el ayudante de diálogos respondió los 2 cuadros (si no, el desinstalador queda esperando)")
    ok(esperar(lambda: not os.path.exists(carpeta("A")), 90), "programa quitado")
    ok(esperar(lambda: not any(os.path.exists(a) for a in aj), 30), "ajustes y modelos borrados")
    ok(esperar(lambda: not os.path.exists(BASE), 30), "la carpeta base quedó vacía y se quitó")
    print("     [pulsar] " + leer_log("/tmp/pulsar_I11b.log")[:200])
    p.kill() if p.poll() is None else None

    print("\nI11c) desinstalar con ventanas: «Sí, quitar» + «No» a borrar ajustes -> se conservan")
    limpiar()
    instalar("A")
    aj = ajustes()
    p = subprocess.Popen([W, win(carpeta("A")) + "\\desinstalar.exe"], env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pulsar("/tmp/pulsar_I11c.log", 90, "SI", "NO")
    ok(esperar(lambda: not os.path.exists(carpeta("A")), 90) and all(os.path.isfile(a) for a in aj), "programa quitado y ajustes/modelos conservados")
    p.kill() if p.poll() is None else None

    print("\nI11d) desinstalar y contestar «No» a «¿Quitar?»: no se quita nada")
    limpiar()
    instalar("A")
    p = subprocess.Popen([W, win(carpeta("A")) + "\\desinstalar.exe"], env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pulsar("/tmp/pulsar_I11d.log", 60, "NO")
    time.sleep(3)
    ok(os.path.isfile(carpeta("A") + "/listo.txt") and bool(reg()), "todo sigue instalado")
    p.kill() if p.poll() is None else None

if SOLO_NUEVO:
    print("\nI11e) «modelos» y los ajustes son ENLACES (carpetas movidas a otra parte a propósito): al borrar ajustes NO se sigue el enlace")
    limpiar()
    instalar("A")
    v1, arch1 = victima("modelos_reales")
    v2, arch2 = victima("ajustes_reales")
    v3, arch3 = victima("lotes_reales")
    v4, arch4 = victima("recuperacion_real")
    os.symlink(v3, BASE + "/lotes")
    os.symlink(v4, BASE + "/recuperacion")
    os.symlink(v1, BASE + "/modelos")
    os.makedirs(ROAM, exist_ok=True)
    os.symlink(v2, ROAM + "/UnificadorPDF")
    p = subprocess.Popen([W, win(carpeta("A")) + "\\desinstalar.exe"], env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pulsar("/tmp/pulsar_I11e.log", 90, "SI", "SI", "OK")
    ok(esperar(lambda: not os.path.exists(carpeta("A")), 90), "el programa se quitó")
    time.sleep(3)
    ok(intacta(arch1), "los modelos enlazados (otro lado del enlace) siguen COMPLETOS")
    ok(intacta(arch2), "los ajustes enlazados (otro lado del enlace) siguen COMPLETOS")
    ok(intacta(arch3), "el historial de lotes enlazado (otro lado del enlace) sigue COMPLETO")
    ok(intacta(arch4), "la carpeta «recuperacion» enlazada (copias de seguridad; otro lado del enlace) sigue COMPLETA")
    print("     [pulsar] " + leer_log("/tmp/pulsar_I11e.log")[:260])
    p.kill() if p.poll() is None else None
    print("     " + NOTA_WINE)

print("\nI12) el desinstalador se ejecuta DESDE UNA CARPETA AJENA que contiene un listo.txt y documentos")
limpiar()
if QUE in ("nuevo", "control411"):
    instalar("A")
    origen = carpeta("A") + "/desinstalar.exe"
else:
    programa_3_3()
    origen = DESINST_33
ajena = TEMP + "/otro"
escribir(ajena + "/listo.txt", "IMPORTANTE listo")
escribir(ajena + "/tesis.docx", "IMPORTANTE tesis")
escribir(ajena + "/fotos/a.jpg", "IMPORTANTE foto")
shutil.copy(origen, ajena + "/desinstalar.exe")
if QUE in ("nuevo", "control411"):
    wine(win(ajena) + "\\desinstalar.exe", "/S")
    corrio = esperar(lambda: not os.path.exists(carpeta("A")), 90)      # el desinstalador SÍ se ejecutó: quitó el programa de verdad
    ok(corrio and not reg(), "el desinstalador se ejecutó (quitó el programa instalado y su entrada de Windows)")
else:
    # el desinstalador 3.3 pregunta sin respuesta predeterminada: se contesta «Sí» a quitar y «No» a borrar ajustes
    p = subprocess.Popen([W, win(ajena) + "\\desinstalar.exe"], env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pulsar("/tmp/pulsar_I12c.log", 60, "SI", "NO")
    time.sleep(6)
    p.kill() if p.poll() is None else None
ok(all(os.path.isfile(ajena + "/" + x) for x in ("listo.txt", "tesis.docx", "fotos/a.jpg")),
   "la carpeta ajena y sus documentos siguen COMPLETOS")

print(f"\nRESULTADO: {'OK' if not fallos else 'FALLÓ'} — {len(fallos)} fallo(s)")
sys.exit(1 if fallos else 0)
