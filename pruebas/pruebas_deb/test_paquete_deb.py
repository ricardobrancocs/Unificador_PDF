"""
Inspección del paquete .deb ya construido (no lo instala: eso lo hace la prueba de instalación aparte).
Se indica con la variable DEB (ruta al .deb). Comprueba lo que NO debe fallar nunca en un paquete: que traiga el mismo código
que el árbol de fuentes, permisos correctos, ninguna ruta de la máquina de compilación, dependencias declaradas, y que
quede constancia de qué componentes de terceros lleva (con su versión y SHA-256).
"""
import configparser
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
FUENTES = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
DEB = os.environ.get("DEB", "")
RAIZ = "usr/lib/unificador-pdf"
IGNORAR = ("pruebas_", "__pycache__", ".bat", "AUDITORIA", "ARQUITECTURA", "CHANGELOG", "LEEME", "requirements")


def _es_elf(ruta):
    with open(ruta, "rb") as f:
        return f.read(4) == b"\x7fELF"


def _paquete_de(soname, resuelta):
    """Paquete Debian/Ubuntu que aporta esa biblioteca. Si el cargador la resolvió desde un lugar que no es de la
    distribución (p. ej. un /usr/local/lib que tapa a la del sistema), se usa la copia de la distribución del mismo nombre:
    es la que habrá en el equipo de quien instale el paquete."""
    candidatas = [resuelta] + [os.path.join(d, soname) for d in ("/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu")]
    for c in candidatas:
        real = os.path.realpath(c)
        if not os.path.exists(real):
            continue
        r = subprocess.run(["dpkg", "-S", real], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.split(":")[0].strip()
    return None


def _con_sus_dependencias(paquetes):
    """Los paquetes dados y todo lo que arrastran por «Depends» (se toma la primera alternativa instalada)."""
    visto, pendiente = set(), list(paquetes)
    while pendiente:
        p = pendiente.pop()
        if p in visto:
            continue
        visto.add(p)
        r = subprocess.run(["dpkg-query", "-W", "-f=${Pre-Depends},${Depends}", p], capture_output=True, text=True)
        if r.returncode != 0:
            continue
        for grupo in r.stdout.split(","):
            nombres = [re.sub(r"\s*\(.*?\)", "", a).strip().split(":")[0] for a in grupo.split("|") if a.strip()]
            for n in nombres:
                if subprocess.run(["dpkg-query", "-s", n], capture_output=True).returncode == 0:
                    pendiente.append(n)
                    break
    return visto


def _leer(ruta):
    with open(ruta, encoding="utf-8") as f:
        return f.read()


def sha(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


@unittest.skipUnless(DEB and os.path.isfile(DEB), "define DEB=/ruta/al/paquete.deb")
class PaqueteDeb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="deb_inspeccion_")
        cls.x = os.path.join(cls.dir, "x")
        subprocess.run(["dpkg-deb", "-x", DEB, cls.x], check=True)
        cls.control = subprocess.run(["dpkg-deb", "-f", DEB], check=True, capture_output=True, text=True).stdout
        cls.campos = dict(re.findall(r"^([A-Za-z-]+): (.*)$", cls.control, re.M))
        cls.contenido = subprocess.run(["dpkg-deb", "-c", DEB], check=True, capture_output=True, text=True).stdout.splitlines()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, True)

    def ruta(self, *p):
        return os.path.join(self.x, *p)

    # ---------------------------------------------------------------- control
    def test_datos_basicos_del_paquete(self):
        c = self.campos
        self.assertEqual(c["Package"], "unificador-pdf")
        self.assertEqual(c["Architecture"], "amd64")
        version = re.search(r'APP_VERSION = "([^"]+)"', _leer(os.path.join(FUENTES, "unificador_pdf.py"))).group(1)
        self.assertEqual(c["Version"], version, "la versión del paquete debe ser la del programa")
        self.assertTrue(c["Description"].strip())
        self.assertIn("Installed-Size", c)

    def test_dependencias_declaradas(self):
        dep = self.campos.get("Depends", "")
        # Las bibliotecas que cargan los binarios se comprueban aparte, por medición (test_las_dependencias_cubren_…).
        # Aquí, lo que el programa usa como PROGRAMA externo y que ldd no ve, y el Tk de la distribución.
        for paquete in ("ghostscript", "xdg-utils", "libtcl8.6", "libtk8.6"):
            self.assertRegex(dep, rf"\b{re.escape(paquete)}\b", f"falta declarar {paquete}")
        self.assertRegex(self.campos.get("Recommends", ""), r"libreoffice-writer")

    def test_las_dependencias_cubren_todas_las_bibliotecas_del_sistema_que_se_cargan(self):
        """Mide con ldd cada binario del paquete (con su propio Tk delante, como al ejecutarse) y exige que el paquete
        de cada biblioteca del sistema que cargue esté en «Depends». Es la lista real, no la que uno cree."""
        if not (shutil.which("ldd") and shutil.which("dpkg")):
            self.skipTest("hace falta ldd y dpkg (un sistema Debian/Ubuntu)")
        raiz = self.ruta(RAIZ)
        entorno = dict(os.environ, LD_LIBRARY_PATH=os.path.join(raiz, "python", "lib"))
        usadas, sin_resolver = {}, []
        for dp, _d, archivos in os.walk(raiz):
            for n in archivos:
                ruta = os.path.join(dp, n)
                if os.path.islink(ruta) or not _es_elf(ruta):
                    continue
                salida = subprocess.run(["ldd", ruta], capture_output=True, text=True, env=entorno).stdout
                for linea in salida.splitlines():
                    if "not found" in linea:
                        sin_resolver.append(f"{linea.split()[0]} <- {os.path.relpath(ruta, raiz)}")
                    m = re.match(r"\s*(\S+) => (/\S+)", linea)
                    if m and not m.group(2).startswith(self.dir):
                        usadas.setdefault(m.group(1), (m.group(2), os.path.relpath(ruta, raiz)))
        self.assertEqual(sin_resolver, [], "bibliotecas que no están ni dentro del paquete ni en el sistema")
        declarados = {re.sub(r"\s*\(.*?\)", "", alt).strip().split(":")[0]
                      for grupo in self.campos.get("Depends", "").split(",") for alt in grupo.split("|")}
        cubiertos = _con_sus_dependencias(declarados)
        faltan = {}
        for soname, (resuelta, ejemplo) in sorted(usadas.items()):
            paquete = _paquete_de(soname, resuelta)
            self.assertIsNotNone(paquete, f"{soname} ({resuelta}) no pertenece a ningún paquete (¿{ejemplo}?)")
            if paquete not in cubiertos:
                faltan[paquete] = f"{soname} <- {ejemplo}"
        self.assertEqual(faltan, {}, "paquetes que el programa carga y «Depends» no declara")

    def test_no_trae_su_propio_tk_usa_el_de_la_distribucion(self):
        # El Tk que viene con el Python portátil NO tiene Xft ni fontconfig: solo ve fuentes X de servidor (37 familias,
        # todo cae en «fixed 9»), no dibuja símbolos (⚙ ▶ ⇅ salen como «\u2699») y, además, con tkdnd mezcla dos Xlib
        # y el programa aborta al arrancar. El Tk de la distribución no tiene ninguno de los tres problemas.
        lib = self.ruta(RAIZ, "python", "lib")
        propios = [n for n in sorted(os.listdir(lib))
                   if re.match(r"(libt(k|cl)\d|tcl\d|tk\d|itcl|thread\d)", n)]
        self.assertEqual(propios, [])
        self.assertRegex(self.campos.get("Depends", ""), r"libtk8\.6")

    def test_arrastrar_y_soltar_lleva_solo_el_binario_de_esta_plataforma(self):
        base = self.ruta(RAIZ, "python", "lib", "python3.12", "site-packages", "tkinterdnd2", "tkdnd")
        self.assertEqual(sorted(os.listdir(base)), ["linux-x64"])      # nada de win-*, osx-*, arm64 ni la variante de Tcl 9
        self.assertTrue(os.path.isfile(os.path.join(base, "linux-x64", "libtkdnd2.10.3.so")))

    def test_no_declara_python_del_sistema(self):
        # lleva su propio Python: no debe exigir ni depender del que traiga la distribución
        self.assertNotRegex(self.campos.get("Depends", ""), r"python3")

    # ---------------------------------------------------------------- el código es el de las fuentes
    def test_cada_modulo_del_programa_es_identico_al_de_las_fuentes(self):
        faltan, distintos = [], []
        for nombre in sorted(os.listdir(FUENTES)):
            if not nombre.endswith(".py"):
                continue
            instalado = self.ruta(RAIZ, "app", nombre)
            if not os.path.isfile(instalado):
                faltan.append(nombre)
            elif sha(instalado) != sha(os.path.join(FUENTES, nombre)):
                distintos.append(nombre)
        self.assertEqual((faltan, distintos), ([], []))
        self.assertTrue(os.path.isfile(self.ruta(RAIZ, "app", "plataforma.py")))

    def test_no_se_cuela_ninguna_prueba_ni_documento_interno(self):
        sobra = [n for n in os.listdir(self.ruta(RAIZ, "app")) if n.startswith(("pruebas_", "test_")) or n.endswith(".bat")]
        self.assertEqual(sobra, [])

    def test_trae_los_datos_de_reconocimiento_de_texto_identicos(self):
        origen = os.path.join(FUENTES, "tessdata")
        n = 0
        for raiz, _d, archivos in os.walk(origen):
            for a in archivos:
                rel = os.path.relpath(os.path.join(raiz, a), origen)
                dest = self.ruta(RAIZ, "app", "tessdata", rel)
                self.assertTrue(os.path.isfile(dest), rel)
                self.assertEqual(sha(dest), sha(os.path.join(raiz, a)), rel)
                n += 1
        self.assertGreater(n, 0)

    # ---------------------------------------------------------------- permisos y limpieza
    def test_todo_pertenece_a_root_y_nada_es_escribible_por_otros(self):
        malos = []
        for linea in self.contenido:
            m = re.match(r"^(\S{10})\s+(\S+)/(\S+)\s", linea)
            self.assertIsNotNone(m, linea)
            modo, dueno, grupo = m.groups()
            if modo[0] == "l":
                continue                 # un enlace simbólico siempre aparece como rwxrwxrwx; lo que cuenta es su destino
            if (dueno, grupo) != ("root", "root") or modo[5] == "w" or modo[8] == "w" or modo[3] in "sS" or modo[6] in "sS":
                malos.append(linea[:120])
        self.assertEqual(malos, [])

    def test_no_hay_enlaces_simbolicos_rotos(self):
        rotos = []
        for raiz, dirs, archivos in os.walk(self.x):
            for n in dirs + archivos:
                ruta = os.path.join(raiz, n)
                if os.path.islink(ruta):
                    destino = os.readlink(ruta)
                    real = destino if os.path.isabs(destino) else os.path.join(raiz, destino)
                    if os.path.isabs(destino):
                        real = os.path.join(self.x, destino.lstrip("/"))      # un destino absoluto es relativo al sistema instalado
                    if not os.path.exists(real):
                        rotos.append(f"{os.path.relpath(ruta, self.x)} -> {destino}")
        self.assertEqual(rotos, [])

    def test_lanzador_y_python_son_ejecutables(self):
        for rel in ("usr/bin/unificador-pdf", f"{RAIZ}/python/bin/python3"):
            self.assertTrue(os.access(self.ruta(rel), os.X_OK), rel)
        r = subprocess.run(["sh", "-n", self.ruta("usr/bin/unificador-pdf")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_ninguna_ruta_de_la_maquina_de_compilacion_queda_dentro(self):
        # un script con #!/ruta/de/compilación, un .pth o un .pyc con la ruta de origen dejarían el programa roto o con
        # trazas de error que revelan la máquina donde se compiló. -a: también dentro de binarios y bytecode.
        r = subprocess.run(["grep", "-rl", "-a", "-e", "/home/claude", "-e", "py_extraido", self.x], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "", "archivos con rutas de la máquina de compilación:\n" + r.stdout[:800])

    def test_ningun_script_apunta_a_un_interprete_que_no_existe_al_instalar(self):
        malos = []
        for raiz, _d, archivos in os.walk(self.ruta(RAIZ)):
            for a in archivos:
                ruta = os.path.join(raiz, a)
                if os.path.islink(ruta):
                    continue
                with open(ruta, "rb") as f:
                    cabeza = f.read(200)
                if cabeza.startswith(b"#!"):
                    interprete = cabeza[2:].split(b"\n")[0].split()[0].decode("utf-8", "replace")
                    if not interprete.startswith(("/usr/bin/", "/bin/", "/usr/lib/unificador-pdf/")):
                        malos.append(f"{os.path.relpath(ruta, self.x)} -> {interprete}")
        self.assertEqual(malos, [])

    def test_el_bytecode_ya_esta_compilado_porque_el_sistema_no_deja_escribir(self):
        for nombre in os.listdir(FUENTES):
            if nombre.endswith(".py"):
                base = nombre[:-3]
                hay = [f for f in os.listdir(self.ruta(RAIZ, "app", "__pycache__")) if f.startswith(base + ".")]
                self.assertTrue(hay, f"sin .pyc para {nombre}: arrancaría más lento")

    # ---------------------------------------------------------------- integración con el escritorio
    def test_entrada_de_menu_valida(self):
        ruta = self.ruta("usr/share/applications/unificador-pdf.desktop")
        cp = configparser.ConfigParser(interpolation=None, strict=True)
        cp.optionxform = str
        cp.read(ruta, encoding="utf-8")
        d = cp["Desktop Entry"]
        self.assertEqual(d["Type"], "Application")
        self.assertEqual(d["Name"], "Unificador PDF")
        self.assertTrue(d["Exec"].startswith("unificador-pdf") and "%F" in d["Exec"])
        self.assertEqual(d["Icon"], "unificador-pdf")
        self.assertIn("application/pdf", d["MimeType"])
        self.assertTrue(d["Categories"].endswith(";"))
        self.assertTrue(d.get("Comment[es]") or d.get("Comment"))
        if shutil.which("desktop-file-validate"):
            r = subprocess.run(["desktop-file-validate", ruta], capture_output=True, text=True)
            # desktop-file-validate devuelve 0 incluso con «hints» (p. ej. dos categorías principales, que haría aparecer
            # el programa dos veces en el menú): el resultado limpio es salida vacía.
            self.assertEqual((r.returncode, r.stdout.strip(), r.stderr.strip()), (0, "", ""))

    def test_iconos_en_varios_tamanos(self):
        base = self.ruta("usr/share/icons/hicolor")
        tamanos = [d for d in os.listdir(base) if os.path.isfile(os.path.join(base, d, "apps", "unificador-pdf.png"))]
        self.assertGreaterEqual(len(tamanos), 3, tamanos)

    # ---------------------------------------------------------------- constancia de componentes
    def test_documentacion_y_licencias(self):
        doc = self.ruta("usr/share/doc/unificador-pdf")
        for n in ("copyright", "COMPONENTES.txt", "LEEME.txt"):
            self.assertTrue(os.path.isfile(os.path.join(doc, n)), n)
        comp = _leer(os.path.join(doc, "COMPONENTES.txt"))
        for esperado in ("CPython 3.12", "libtk8.6", "pymupdf==", "numpy==", "SHA-256"):
            self.assertIn(esperado, comp)
        self.assertRegex(comp, r"[0-9a-f]{64}")
        lic = _leer(os.path.join(doc, "copyright"))
        self.assertIn("PyMuPDF", lic)
        self.assertRegex(lic, r"AGPL")

    def test_el_python_del_paquete_es_el_esperado(self):
        py = self.ruta(RAIZ, "python/bin/python3")
        r = subprocess.run([py, "-I", "-c", "import sys,tkinter;print(sys.version_info[:2], tkinter.TkVersion)"],
                           capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(r.stdout.strip(), "(3, 12) 8.6", r.stderr)

    def test_las_dependencias_de_python_son_las_fijadas_en_requirements(self):
        py = self.ruta(RAIZ, "python/bin/python3")
        r = subprocess.run([py, "-I", "-c", "import importlib.metadata as m;print('\\n'.join(sorted(d.metadata['Name'].lower().replace('_','-')+'=='+d.version for d in m.distributions())))"],
                           capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
        instalados = set(r.stdout.split())
        pines = set()
        with open(os.path.join(FUENTES, "requirements.txt"), encoding="utf-8") as f:
            for linea in f:
                linea = linea.split("#")[0].strip()
                if "==" in linea:
                    n, v = linea.split("==")
                    pines.add(n.lower().replace("_", "-") + "==" + v)
        self.assertEqual(sorted(pines - instalados), [], "versiones fijadas que no están instaladas")


if __name__ == "__main__":
    unittest.main()
