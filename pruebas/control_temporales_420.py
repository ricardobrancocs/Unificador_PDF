# Control de la prueba nueva de temporales: el programa 4.2.0 REAL (que no tenía este mantenimiento) NO debe borrar los restos viejos.
import os, sys, time, subprocess
sys.argv = ["x", "/home/claude/build/salida/UnificadorPDF_4.2.0.exe", "/tmp/wp_antes_420", "0"]
PREF = "/tmp/wp_antes_420"
W = "/home/claude/build/pruebas_nsis/instalador/wine_aislado.sh"
ENV = dict(os.environ, DISPLAY=":77", PREFIJO_WINE=PREF)
BASE = PREF + "/drive_c/users/root/AppData/Local/UnificadorPDF"
def procs():
    r = {}
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid(): continue
        try:
            env = open("/proc/%s/environ" % pid, "rb").read().split(b"\0"); n = open("/proc/%s/comm" % pid).read().strip()
        except OSError: continue
        if b"WINEPREFIX=" + PREF.encode() in env: r[int(pid)] = n
    return r
def matar():
    for _ in range(3):
        for pid, n in procs().items():
            if not n.startswith("wineserver"):
                try: os.kill(pid, 9)
                except OSError: pass
        time.sleep(1)
    for pid, n in procs().items():
        if n.startswith("wineserver"):
            try: os.kill(pid, 2)
            except OSError: pass
    for _ in range(60):
        if not procs(): return
        time.sleep(0.5)
VIEJOS = [BASE + "/recuperacion/.zzzz1111.tmp", BASE + "/recuperacion/trabajo/.yyyy2222.tmp", BASE + "/recuperacion/versiones/.tmp-viejo1"]
os.makedirs(BASE + "/recuperacion/trabajo", exist_ok=True); os.makedirs(VIEJOS[2], exist_ok=True)
open(VIEJOS[2] + "/archivo", "w").write("copia a medias")
for p in VIEJOS[:2]: open(p, "w").write("{\"incompleto\"")
t = time.time() - 7200
for p in VIEJOS: os.utime(p, (t, t))
try:
    subprocess.run([W, sys.argv[1]], env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
except subprocess.TimeoutExpired:
    pass
time.sleep(40)
quedan = [p for p in VIEJOS if os.path.exists(p)]
matar()
print("CONTROL con el programa 4.2.0 real: restos viejos que SIGUEN ahí tras 40 s abierto: %d de 3" % len(quedan))
print("=> la comprobación nueva del e2e (los 3 desaparecen) " + ("FALLARÍA con la 4.2.0: la prueba puede detectar la ausencia del mantenimiento" if quedan else "NO distingue (revisar)"))
