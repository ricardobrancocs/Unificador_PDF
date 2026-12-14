#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Prueba de punta a punta con el .exe FINAL REAL 4.2.1 (no un instalador «mini»): usuario que tenía la 4.2.0 instalada por el .exe 4.2.0 REAL y ejecuta
UnificadorPDF_4.2.1.exe. Wine 9.0, prefijo aislado /tmp/wp_e2e (copia del prefijo /tmp/wp_antes_420, donde el .exe 4.2.0 REAL instaló programa-4.2.0-1204895f0280).
Es el guion de la 4.2.0 con las versiones cambiadas; además (4.2.1) comprueba que la carpeta «recuperacion» (recientes, copias de seguridad y trabajo sin guardar) sobrevive intacta a la actualización y a desinstalar en silencio.

  python3 e2e_exe_4.2.1_sobre_4.2.0.py <.exe 4.2.1> <prefijo_con_4.2.0_ya_instalada> <sha256 esperado del .exe>

Escenarios:
  E1  actualizar: se instala programa-4.2.1-<id>, se retira programa-4.2.0-<id>, ajustes y modelos intactos (SHA-256), carpeta ajena intacta, registro y acceso al día,
      la instalación coincide con su compilación (comprobación rápida; la completa se ejecuta aparte)
  E2  volver a abrir el mismo .exe: no reinstala (no cambia nada) y abre el programa
  E3  desinstalar con el desinstalar.exe REAL instalado (/S, en silencio: conserva ajustes y modelos): quita el programa, el acceso y la entrada de Windows; no toca lo demás
Wine no bloquea carpetas en uso ni puede quitar enlaces de carpeta: lo que dependa de eso NO se prueba aquí (ver AUDITORIA.md §6)."""
import hashlib, json, os, shutil, subprocess, sys, time

EXE, PREF_ORIG, SHA_ESP = sys.argv[1], sys.argv[2], sys.argv[3]
PREF = "/tmp/wp_e2e"
W = "/home/claude/build/pruebas_nsis/instalador/wine_aislado.sh"
ENV = dict(os.environ, DISPLAY=os.environ.get("DISPLAY", ":77"), PREFIJO_WINE=PREF)
USR = PREF + "/drive_c/users/root"
BASE = USR + "/AppData/Local/UnificadorPDF"
ROAM = USR + "/AppData/Roaming/UnificadorPDF"
MENU = USR + "/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Unificador PDF.lnk"
CLAVE = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\UnificadorPDF"
ID = "e8cd5088c273"          # identificador de la compilación 4.2.1
ID_ANT = "1204895f0280"           # compilación 4.2.0 (la entregada)
VIEJA = BASE + "/programa-4.2.0-" + ID_ANT
NUEVA = BASE + "/programa-4.2.1-" + ID
fallos = 0


def ok(c, msg):
    global fallos
    print(("  ✓ " if c else "  ✗ FALLA: ") + msg, flush=True)
    fallos += (not c)


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def arbol(d):
    r = {}
    for raiz, _, fs in os.walk(d):
        for n in fs:
            p = os.path.join(raiz, n)
            r[os.path.relpath(p, d)] = sha(p)
    return r


def wine(*args, timeout=600):
    try:
        return subprocess.run([W] + list(args), env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        print("     (no terminó en %d s)" % timeout, flush=True)
        return -1


def _procesos_del_prefijo(pref=None):
    """PID -> nombre de cada proceso cuyo entorno tiene WINEPREFIX=<este prefijo>."""
    pref = pref or PREF
    r = {}
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            env = open("/proc/%s/environ" % pid, "rb").read().split(b"\0")
            nombre = open("/proc/%s/comm" % pid).read().strip()
        except OSError:
            continue
        if b"WINEPREFIX=" + pref.encode() in env:
            r[int(pid)] = nombre
    return r


def matar(pref=None):
    """Cierra Wine de ESTE prefijo en dos pasos, para no perder el registro:
    1) SIGKILL a los CLIENTES (pythonw.exe, etc.): si el programa abierto en E2 queda vivo bloquea archivos y E3 falla por culpa del arnés
       (así falló la 1.ª ejecución de esta prueba; «wineserver -k» no sirve aquí: aborta con «free(): invalid pointer» sin cerrar los clientes);
    2) SIGINT al wineserver (lo que hace «wineserver -k») y esperar a que termine: así guarda el registro en user.reg. Con SIGKILL se pierde
       lo que sólo estaba en memoria (así falló la 2.ª ejecución: «Aplicaciones instaladas» seguía con los valores de la 3.3)."""
    for _ in range(3):
        for pid, nombre in _procesos_del_prefijo(pref).items():
            if not nombre.startswith("wineserver"):
                try:
                    os.kill(pid, 9)
                except OSError:
                    pass
        time.sleep(1)
    for pid, nombre in _procesos_del_prefijo(pref).items():
        if nombre.startswith("wineserver"):
            try:
                os.kill(pid, 2)
            except OSError:
                pass
    for _ in range(60):
        if not _procesos_del_prefijo(pref):
            return
        time.sleep(0.5)
    resto = _procesos_del_prefijo(pref)
    print("     (AVISO: quedaron procesos de Wine tras cerrar: %s; se fuerza con SIGKILL, el registro podría no haberse guardado)" % resto, flush=True)
    for pid in resto:
        try:
            os.kill(pid, 9)
        except OSError:
            pass
    time.sleep(1)


def reg():
    r = subprocess.run([W, "reg", "query", CLAVE], env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    d = {}
    for l in r.stdout.splitlines():
        p = l.split(None, 2)
        if len(p) == 3 and p[1].startswith("REG_"):
            d[p[0]] = p[2].strip()
    return d


def procesos(texto):
    r = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True)
    return [l for l in r.stdout.splitlines() if texto in l]


print("=== Prueba de punta a punta con el .exe 4.2.1 REAL sobre una instalación 4.2.0 real (Wine 9.0)")
print("  .exe:", EXE)
h_exe = sha(EXE)
print("  SHA-256 del .exe:", h_exe, "(%d bytes)" % os.path.getsize(EXE))
ok(h_exe == SHA_ESP, "el .exe es el esperado (SHA-256 igual al del manifiesto)")

# ---------------------------------------------------------------- preparación
matar(PREF_ORIG)       # el 4.2.0 quedó abierto tras instalarse: se cierra y se guarda su registro ANTES de copiar el prefijo
matar()
shutil.rmtree(PREF, ignore_errors=True)
subprocess.run(["cp", "-a", PREF_ORIG, PREF], check=True)
ok(os.path.isfile(VIEJA + "/listo.txt") and open(VIEJA + "/listo.txt").read() == "4.2.0 " + ID_ANT, "punto de partida: programa-4.2.0-%s instalada por el .exe 4.2.0 real (listo.txt = «4.2.0 %s»)" % (ID_ANT, ID_ANT))
v400 = reg()
ok(v400.get("DisplayVersion") == "4.2.0", "punto de partida: «Aplicaciones instaladas» dice 4.2.0 (%s)" % v400.get("DisplayVersion"))
# lo que NO debe tocarse
os.makedirs(BASE + "/modelos/en_es", exist_ok=True)
with open(BASE + "/modelos/en_es/modelo_de_prueba.bin", "wb") as f:
    f.write(os.urandom(300000))
with open(BASE + "/modelos/en_es/metadata.json", "w") as f:
    f.write('{"modelo": "prueba"}')
os.makedirs(BASE + "/programa-notas", exist_ok=True)
with open(BASE + "/programa-notas/mis_notas.docx", "w") as f:
    f.write("NOTAS IMPORTANTES")
if not os.path.exists(ROAM + "/config.json"):
    with open(ROAM + "/config.json", "w") as f:
        f.write("{}")
for rel, txt in (("recientes.json", '{"recientes": []}'), ("versiones/0123456789abcdef-0000000000001-000001-abcdef/archivo", "%PDF-1.7 copia exacta de un documento"),
                 ("versiones/0123456789abcdef-0000000000001-000001-abcdef/meta.json", '{"motivo": "Unir"}'), ("trabajo/0123456789abcdef0123456789abcdef.json", '{"ediciones": []}')):
    os.makedirs(os.path.dirname(BASE + "/recuperacion/" + rel), exist_ok=True)
    with open(BASE + "/recuperacion/" + rel, "w") as f:
        f.write(txt)
CAMINOS = {"recuperacion_recientes": BASE + "/recuperacion/recientes.json",
           "recuperacion_copia": BASE + "/recuperacion/versiones/0123456789abcdef-0000000000001-000001-abcdef/archivo",
           "recuperacion_meta": BASE + "/recuperacion/versiones/0123456789abcdef-0000000000001-000001-abcdef/meta.json",
           "recuperacion_trabajo": BASE + "/recuperacion/trabajo/0123456789abcdef0123456789abcdef.json",
           "ajustes": ROAM + "/config.json", "modelo.bin": BASE + "/modelos/en_es/modelo_de_prueba.bin", "metadata": BASE + "/modelos/en_es/metadata.json",
           "ajeno": BASE + "/programa-notas/mis_notas.docx"}
antes = {k: sha(p) for k, p in CAMINOS.items()}
# 4.2.1: restos de un cierre brusco. El mantenimiento al abrir el programa debe borrar los VIEJOS (más de 1 h dentro de la carpeta) y dejar el reciente.
VIEJOS = [BASE + "/recuperacion/.zzzz1111.tmp", BASE + "/recuperacion/trabajo/.yyyy2222.tmp", BASE + "/recuperacion/versiones/.tmp-viejo1"]
RECIENTE = BASE + "/recuperacion/.recien3333.tmp"
os.makedirs(BASE + "/recuperacion/trabajo", exist_ok=True)
os.makedirs(VIEJOS[2], exist_ok=True)
with open(VIEJOS[2] + "/archivo", "w") as f:
    f.write("copia a medias")
for p in VIEJOS[:2] + [RECIENTE]:
    with open(p, "w") as f:
        f.write("{\"incompleto\"")
hace_2h = time.time() - 7200
for p in VIEJOS:
    os.utime(p, (hace_2h, hace_2h))
print("  SHA-256 antes:", {k: v[:12] for k, v in antes.items()})

# ---------------------------------------------------------------- E1
print("\nE1) ejecutar el .exe 4.2.1 sobre la 4.2.0 ya instalada (con el programa 4.2.0 CERRADO)")
t0 = time.time()
rc = wine(EXE)
print("     rc=%s, %.0f s (el instalador termina cuando abre el programa; hay que cerrar lo que abrió)" % (rc, time.time() - t0))
time.sleep(3)
abierto = procesos("programa-4.2.1-" + ID)
ok(bool(abierto), "el programa se abrió desde la carpeta de la compilación nueva (%d proceso)" % len(abierto))
ok(not procesos("programa-4.2.0-" + ID_ANT), "no se abrió nada desde la carpeta de la 4.2.0")
for _ in range(40):          # el mantenimiento corre en segundo plano al abrir: se le da hasta 40 s
    if not any(os.path.exists(p) for p in VIEJOS):
        break
    time.sleep(1)
matar()
ok(os.path.isdir(NUEVA), "existe programa-4.2.1-" + ID)
ok(os.path.isfile(NUEVA + "/listo.txt") and open(NUEVA + "/listo.txt").read() == "4.2.1 " + ID, "listo.txt = «4.2.1 %s»" % ID)
ok(os.path.isfile(NUEVA + "/app/compilacion.json") and os.path.isfile(NUEVA + "/desinstalar.exe"), "app\\compilacion.json y desinstalar.exe presentes")
ok(not os.path.exists(VIEJA), "programa-4.2.0-%s retirada (carpeta ya no existe)" % ID_ANT)
sobran = sorted(n for n in os.listdir(BASE) if n.startswith("programa-") and n not in ("programa-4.2.1-" + ID, "programa-notas"))
ok(sobran == [], "sin carpetas «programa-*» sobrantes (.borrar/.preparando/4.2.0) %s" % sobran)
for k, p in CAMINOS.items():
    ok(os.path.isfile(p) and sha(p) == antes[k], "intacto (SHA-256 igual): " + k)
r = reg()
ok(r.get("DisplayVersion") == "4.2.1" and ID in r.get("Comments", "") and r.get("InstallLocation", "").endswith("programa-4.2.1-" + ID),
   "Aplicaciones instaladas: versión 4.2.1, compilación %s, ubicación nueva (%s)" % (ID, r))
ok(os.path.exists(MENU), "acceso del menú Inicio al día")
ok(not any(os.path.exists(p) for p in VIEJOS), "4.2.1: el mantenimiento al abrir (Python de Windows) borró los 3 restos viejos de un cierre brusco")
ok(os.path.isfile(RECIENTE), "4.2.1: el resto reciente NO se tocó (podría estar escribiéndolo otra ventana)")
# comprobación con el python.exe INCLUIDO (la rápida es la que hace el programa al abrirse): se mide el tiempo total, con arranque de Python
CMD = r"C:\users\root\AppData\Local\UnificadorPDF\programa-4.2.1-%s" % ID
for modo, extra in (("rápida", ""), ("rápida (2.ª vez)", ""), ("completa", " --completa")):
    sal = "/tmp/e2e_comprobacion.txt"
    if os.path.exists(sal):
        os.remove(sal)
    t0 = time.time()
    wine("cmd", "/c", r'%s\runtime\python.exe -I -X utf8 %s\app\compilacion_pdf.py%s > Z:\tmp\e2e_comprobacion.txt 2>&1' % (CMD, CMD, extra))
    seg = time.time() - t0
    txt = open(sal, encoding="utf-8", errors="replace").read().strip() if os.path.exists(sal) else "(sin salida)"
    print("     comprobación %s: %s  [%.2f s en total, con el arranque de Python y de Wine]" % (modo, txt.replace("\n", " | ")[:260], seg), flush=True)
    ok("coincide con su compilación" in txt, "la instalación hecha por el .exe final: comprobación %s = coincide" % modo)
matar()

# ---------------------------------------------------------------- E2
print("\nE2) volver a ejecutar el MISMO .exe: no reinstala (el árbol no cambia) y abre el programa")
a1 = arbol(NUEVA)
wine(EXE, timeout=120)
time.sleep(3)
ok(bool(procesos("programa-4.2.1-" + ID)), "se abrió el programa")
matar()
a2 = arbol(NUEVA)
ok(a1 == a2, "el contenido de la instalación no cambió (%d archivos)" % len(a2))

# ---------------------------------------------------------------- E3
print("\nE3) desinstalar con el desinstalar.exe REAL, en silencio (/S): conserva ajustes y modelos")
wine(NUEVA.replace(USR, r"C:\users\root").replace("/", "\\") + r"\desinstalar.exe", "/S", timeout=300)
for _ in range(60):
    if not os.path.exists(NUEVA):
        break
    time.sleep(2)
matar()
ok(not os.path.exists(NUEVA), "la carpeta del programa desapareció")
ok(not os.path.exists(MENU), "acceso del menú Inicio quitado")
ok(not reg(), "entrada de «Aplicaciones instaladas» quitada")
for k, p in CAMINOS.items():
    ok(os.path.isfile(p) and sha(p) == antes[k], "intacto tras desinstalar (SHA-256 igual): " + k)
print("\nRESULTADO: %s — %d fallo(s)" % ("OK" if not fallos else "FALLÓ", fallos))
sys.exit(1 if fallos else 0)
