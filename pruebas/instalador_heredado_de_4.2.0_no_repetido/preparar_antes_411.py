import os, subprocess, sys, time
sys.argv = ["x", "/home/claude/build/salida/UnificadorPDF_4.1.1.exe", "/tmp/wp_antes_410", "0"]
PREF = "/tmp/wp_antes_411"
W = "/home/claude/build/pruebas_nsis/instalador/wine_aislado.sh"
ENV = dict(os.environ, DISPLAY=":77", PREFIJO_WINE=PREF)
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
try:
    subprocess.run([W, "/home/claude/build/salida/UnificadorPDF_4.1.1.exe"], env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
except subprocess.TimeoutExpired:
    print("timeout")
time.sleep(3); matar()
base = PREF + "/drive_c/users/root/AppData/Local/UnificadorPDF"
for d in sorted(os.listdir(base)):
    l = os.path.join(base, d, "listo.txt")
    print(d, "->", open(l).read() if os.path.isfile(l) else "")
