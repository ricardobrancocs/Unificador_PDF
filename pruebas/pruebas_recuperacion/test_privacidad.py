"""Confidencialidad de la carpeta de recuperación (4.2.1, prioridad 3). Sin cifrado propio.

Qué se revisó y qué se prueba:
  * Permisos (Linux/macOS): carpetas 0700 y archivos 0600 sin importar el umask; si estaban abiertos se corrigen.
    En Windows se confía en la ACL de %LOCALAPPDATA% (no se puede comprobar aquí: queda pendiente en Windows real).
  * Temporales huérfanos: un cierre brusco entre mkstemp y os.replace dejaba .xxxx.tmp con rutas/ediciones para siempre;
    restaurar crea .restaurando-*.tmp junto al documento. Ahora se limpian (y los de fuera del almacén tienen diario).
  * Restaurar y «Guardar copia…» ya no dejan el documento con permisos 0600 (defecto previo): conservan los del original.
  * Dónde está la carpeta (red, nube sincronizada, elegida a mano) y qué se guarda: revisar_privacidad().
  * «Borrar todo»: no queda ninguna ruta ni copia (solo los ajustes).

Uso:  python -W error -m unittest discover -s pruebas_recuperacion -v   (desde la carpeta del código)
"""
import json
import os
import shutil
import stat
import sys
import tempfile
import time
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
if CODIGO not in sys.path:
    sys.path.insert(0, CODIGO)
import recuperacion_pdf as r  # noqa: E402

POSIX = os.name == "posix"
SOLO_POSIX = unittest.skipUnless(POSIX, "los permisos 0700/0600 son de Linux/macOS (en Windows manda la ACL de la carpeta del usuario)")


def modo(ruta):
    return stat.S_IMODE(os.stat(ruta).st_mode)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="priv_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.carpeta = os.path.join(self.dir, "almacen")
        self.a = r.Almacen(self.carpeta)

    def archivo(self, nombre="informe.pdf", contenido=b"%PDF-1.7 contenido", permisos=None):
        carpeta = os.path.join(self.dir, "docs")
        os.makedirs(carpeta, exist_ok=True)
        ruta = os.path.join(carpeta, nombre)
        with open(ruta, "wb") as f:
            f.write(contenido)
        if permisos is not None:
            os.chmod(ruta, permisos)
        return ruta

    def llenar(self):
        """Un poco de todo: ajustes, recientes, una copia y trabajo sin guardar."""
        ruta = self.archivo("secreto_confidencial.pdf")
        self.a.guardar_ajustes({"max_versiones": 7})
        self.a.anotar_reciente(ruta, "Rotar")
        self.a.guardar_version(ruta, "Rotar")
        self.a.guardar_trabajo(ruta, [{"tipo": "texto", "texto": "dato privado"}], 0)
        return ruta

    def todo(self):
        for raiz, carpetas, archivos in os.walk(self.carpeta):
            for n in carpetas + archivos:
                yield os.path.join(raiz, n)


@SOLO_POSIX
class PermisosRestrictivos(Base):
    def setUp(self):
        super().setUp()
        self.umask = os.umask(0o022)                  # el valor habitual: sin esto los archivos saldrían 0644
        self.addCleanup(os.umask, self.umask)

    def test_todo_lo_que_se_crea_queda_privado_aunque_el_umask_sea_abierto(self):
        os.umask(0o000)
        self.llenar()
        malos = [(p, oct(modo(p))) for p in self.todo()
                 if modo(p) & 0o077]
        self.assertEqual(malos, [])
        self.assertEqual(modo(self.carpeta), 0o700)

    def test_las_carpetas_son_0700_y_los_archivos_0600(self):
        self.llenar()
        for p in self.todo():
            esperado = 0o700 if os.path.isdir(p) else 0o600
            self.assertEqual(modo(p), esperado, p)

    def test_las_copias_y_su_meta_son_privadas(self):
        ruta = self.archivo()
        meta = self.a.guardar_version(ruta, "Rotar")
        carpeta_version = os.path.join(self.carpeta, "versiones", meta["id"])
        self.assertEqual(modo(os.path.join(carpeta_version, "archivo")), 0o600)
        self.assertEqual(modo(os.path.join(carpeta_version, "meta.json")), 0o600)
        self.assertEqual(modo(carpeta_version), 0o700)

    def test_proteger_corrige_lo_que_otra_version_dejo_abierto(self):
        self.llenar()
        for p in self.todo():
            os.chmod(p, 0o755 if os.path.isdir(p) else 0o644)
        os.chmod(self.carpeta, 0o755)
        arreglado = self.a.proteger()
        self.assertGreater(arreglado["carpetas"], 0)
        self.assertGreater(arreglado["archivos"], 0)
        for p in [self.carpeta] + list(self.todo()):
            self.assertEqual(modo(p), 0o700 if os.path.isdir(p) else 0o600, p)

    def test_proteger_no_toca_nada_si_ya_estaba_bien(self):
        self.llenar()
        self.a.proteger()
        self.assertEqual(self.a.proteger(), {"carpetas": 0, "archivos": 0})

    def test_proteger_no_sigue_enlaces_simbolicos(self):
        self.llenar()
        fuera = os.path.join(self.dir, "fuera.txt")
        with open(fuera, "w") as f:
            f.write("no tocar")
        os.chmod(fuera, 0o644)
        os.symlink(fuera, os.path.join(self.carpeta, "enlace"))
        self.a.proteger()
        self.assertEqual(modo(fuera), 0o644)

    def test_una_carpeta_que_no_existe_no_es_un_error(self):
        self.assertEqual(r.Almacen(os.path.join(self.dir, "nada")).proteger(), {"carpetas": 0, "archivos": 0})

    def test_restaurar_conserva_los_permisos_del_documento(self):
        ruta = self.archivo(permisos=0o644)
        meta = self.a.guardar_version(ruta, "Rotar")
        with open(ruta, "wb") as f:
            f.write(b"%PDF-1.7 cambiado")
        self.a.restaurar(meta["id"])
        self.assertEqual(modo(ruta), 0o644)

    def test_guardar_copia_en_otro_sitio_sale_con_los_permisos_normales_no_0600(self):
        ruta = self.archivo()
        meta = self.a.guardar_version(ruta, "Rotar")
        destino = os.path.join(self.dir, "docs", "copia_aparte.pdf")
        self.a.copiar_version_a(meta["id"], destino)
        self.assertEqual(modo(destino), 0o644)                        # 0666 & ~umask 022

    def test_los_ajustes_no_contienen_rutas(self):
        self.llenar()
        with open(os.path.join(self.carpeta, "ajustes.json"), encoding="utf-8") as f:
            self.assertNotIn(self.dir, f.read())


class TemporalesHuerfanos(Base):
    def dejar(self, *partes, contenido=b"restos con C:/Users/ana/privado.pdf"):
        ruta = os.path.join(self.carpeta, *partes)
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        with open(ruta, "wb") as f:
            f.write(contenido)
        return ruta

    def envejecer(self, ruta, segundos=7200):
        t = time.time() - segundos
        os.utime(ruta, (t, t))

    def test_un_tmp_viejo_de_una_escritura_a_medias_se_borra_en_cada_carpeta(self):
        viejos = [self.dejar(".recientes.abc123.tmp"), self.dejar("trabajo", ".xyz789.tmp"), self.dejar("versiones", ".qrs456.tmp")]
        for v in viejos:
            self.envejecer(v)
        self.assertEqual(self.a.limpiar_temporales()["borrados"], 3)
        for v in viejos:
            self.assertFalse(os.path.exists(v), v)

    def test_un_tmp_reciente_no_se_toca_otra_ventana_puede_estar_escribiendo(self):
        reciente = self.dejar("trabajo", ".en_curso.tmp")
        self.assertEqual(self.a.limpiar_temporales()["borrados"], 0)
        self.assertTrue(os.path.exists(reciente))

    def test_no_borra_archivos_de_verdad_aunque_sean_viejos(self):
        verdadero = [self.dejar("recientes.json", contenido=b"[]"), self.dejar("ajustes.json", contenido=b"{}"),
                     self.dejar("trabajo", "0123456789abcdef.json", contenido=b"{}")]
        for v in verdadero:
            self.envejecer(v)
        self.a.limpiar_temporales()
        for v in verdadero:
            self.assertTrue(os.path.exists(v), v)

    def test_una_carpeta_tmp_de_copia_a_medias_tambien(self):
        resto = self.dejar("versiones", ".tmp-0123", "archivo")
        self.envejecer(os.path.dirname(resto))
        self.a.limpiar_temporales()
        self.assertFalse(os.path.exists(os.path.dirname(resto)))

    def test_limpiar_tambien_los_borra(self):
        viejo = self.dejar("trabajo", ".huerfano.tmp")
        self.envejecer(viejo)
        self.a.limpiar()
        self.assertFalse(os.path.exists(viejo))

    def test_restaurar_apunta_su_temporal_en_un_diario_y_lo_quita_al_terminar(self):
        ruta = self.archivo()
        meta = self.a.guardar_version(ruta, "Rotar")
        visto = {}
        original = r._copiar_con_huella

        def espiar(origen, destino, **kw):
            if os.path.basename(destino).startswith(".restaurando-"):
                visto["entrada"] = self.a.temporales_pendientes()
                visto["existe"] = os.path.exists(destino)
            return original(origen, destino, **kw)
        r._copiar_con_huella = espiar
        self.addCleanup(setattr, r, "_copiar_con_huella", original)
        self.a.restaurar(meta["id"])
        self.assertEqual(len(visto["entrada"]), 1)
        self.assertTrue(visto["entrada"][0].startswith(os.path.join(self.dir, "docs")))
        self.assertTrue(visto["existe"])
        self.assertEqual(self.a.temporales_pendientes(), [])
        self.assertFalse(os.path.exists(os.path.join(self.carpeta, "temporales_externos.json")))   # sin entradas no queda ni el archivo

    def test_un_cierre_brusco_a_mitad_de_restaurar_se_limpia_en_el_siguiente_arranque(self):
        ruta = self.archivo()
        self.a.guardar_version(ruta, "Rotar")
        huerfano = os.path.join(self.dir, "docs", ".restaurando-abcd.tmp")
        with open(huerfano, "wb") as f:
            f.write(b"%PDF-1.7 copia completa del documento")
        self.a._apuntar_temporal(huerfano)                       # lo que habría dejado el proceso antes de morir
        self.envejecer(huerfano, 3600)
        otra_sesion = r.Almacen(self.carpeta)
        self.assertEqual(otra_sesion.mantenimiento()["temporales_borrados"], 1)
        self.assertFalse(os.path.exists(huerfano))
        self.assertEqual(otra_sesion.temporales_pendientes(), [])

    def test_un_temporal_de_restaurar_demasiado_reciente_se_respeta(self):
        huerfano = os.path.join(self.dir, "docs", ".restaurando-vivo.tmp")
        os.makedirs(os.path.dirname(huerfano), exist_ok=True)
        with open(huerfano, "wb") as f:
            f.write(b"x")
        self.a._apuntar_temporal(huerfano)
        self.a.mantenimiento()
        self.assertTrue(os.path.exists(huerfano))
        self.assertEqual(self.a.temporales_pendientes(), [huerfano])

    def test_el_diario_ignora_lo_que_no_se_parece_a_un_temporal_de_restaurar(self):
        """Un diario manipulado o dañado nunca debe llevar a borrar un documento cualquiera."""
        documento = self.archivo("importante.pdf")
        self.envejecer(documento, 99999)
        os.makedirs(self.carpeta, exist_ok=True)
        with open(os.path.join(self.carpeta, "temporales_externos.json"), "w", encoding="utf-8") as f:
            json.dump([documento, "relativa/x.tmp", 5, None], f)
        self.a.mantenimiento()
        self.assertTrue(os.path.exists(documento))

    def test_un_diario_roto_no_rompe_el_mantenimiento(self):
        os.makedirs(self.carpeta, exist_ok=True)
        with open(os.path.join(self.carpeta, "temporales_externos.json"), "w") as f:
            f.write("{no es json")
        self.assertEqual(self.a.mantenimiento()["temporales_borrados"], 0)

    def test_si_restaurar_falla_el_temporal_y_el_diario_quedan_limpios(self):
        ruta = self.archivo()
        meta = self.a.guardar_version(ruta, "Rotar")
        original = r._copiar_con_huella

        def falla(origen, destino, **kw):
            if os.path.basename(destino).startswith(".restaurando-"):
                raise OSError("disco lleno")
            return original(origen, destino, **kw)
        r._copiar_con_huella = falla
        self.addCleanup(setattr, r, "_copiar_con_huella", original)
        with self.assertRaises(OSError):
            self.a.restaurar(meta["id"], forzar=True)
        self.assertEqual(self.a.temporales_pendientes(), [])
        self.assertEqual([n for n in os.listdir(os.path.join(self.dir, "docs")) if n.endswith(".tmp")], [])


class RevisionDePrivacidad(Base):
    def hallazgos(self, almacen=None):
        return {h["id"]: h for h in (almacen or self.a).revisar_privacidad()}

    def test_siempre_dice_que_no_cifra_y_que_hacer(self):
        h = self.hallazgos()["cifrado"]
        self.assertEqual(h["nivel"], "info")
        for palabra in ("cifra", "BitLocker", "LUKS"):
            self.assertIn(palabra, h["texto"])

    def test_dice_cuantas_rutas_completas_hay_guardadas(self):
        self.llenar_dos()
        h = self.hallazgos()["rutas"]
        self.assertEqual(h["nivel"], "info")
        self.assertIn("2", h["texto"])
        self.assertIn("ruta", h["texto"].lower())

    def llenar_dos(self):
        for n in ("a.pdf", "b.pdf"):
            ruta = self.archivo(n)
            self.a.anotar_reciente(ruta, "Rotar")
            self.a.guardar_version(ruta, "Rotar")

    def test_sin_nada_guardado_no_inventa_rutas(self):
        self.assertIn("ninguna", self.hallazgos()["rutas"]["texto"].lower())

    @SOLO_POSIX
    def test_avisa_si_los_permisos_estan_abiertos_y_deja_de_avisar_al_corregirlos(self):
        self.llenar_dos()
        os.chmod(self.carpeta, 0o755)
        self.assertEqual(self.hallazgos()["permisos"]["nivel"], "aviso")
        self.a.proteger()
        self.assertEqual(self.hallazgos()["permisos"]["nivel"], "ok")

    def test_avisa_si_la_carpeta_esta_en_una_unidad_de_red(self):
        red = r.Almacen("//servidor/compartido/recuperacion")
        self.assertEqual(self.hallazgos(red)["ubicacion"]["nivel"], "aviso")
        self.assertIn("red", self.hallazgos(red)["ubicacion"]["texto"].lower())
        red2 = r.Almacen("\\\\servidor\\compartido\\recuperacion")
        self.assertEqual(self.hallazgos(red2)["ubicacion"]["nivel"], "aviso")

    def test_avisa_si_la_carpeta_esta_en_un_servicio_de_nube_sincronizada(self):
        for nombre in ("OneDrive", "Dropbox", "Google Drive", "iCloudDrive", "Nextcloud", "MEGAsync", "pCloud"):
            nube = r.Almacen(os.path.join(self.dir, nombre, "Documentos", "recuperacion"))
            h = self.hallazgos(nube)["ubicacion"]
            self.assertEqual(h["nivel"], "aviso", nombre)
            self.assertIn("nube", h["texto"].lower())

    def test_una_carpeta_normal_no_da_aviso_de_ubicacion(self):
        h = self.hallazgos()["ubicacion"]
        self.assertEqual(h["nivel"], "ok")

    def test_avisa_si_la_carpeta_la_eligio_la_variable_de_entorno(self):
        anterior = os.environ.get(r.VARIABLE_CARPETA)
        os.environ[r.VARIABLE_CARPETA] = self.carpeta
        self.addCleanup(lambda: os.environ.pop(r.VARIABLE_CARPETA, None) if anterior is None
                        else os.environ.__setitem__(r.VARIABLE_CARPETA, anterior))
        h = self.hallazgos()["ubicacion"]
        self.assertIn(r.VARIABLE_CARPETA, h["texto"])

    def test_cada_hallazgo_tiene_nivel_y_texto_legibles(self):
        for h in self.a.revisar_privacidad():
            self.assertIn(h["nivel"], ("ok", "aviso", "info"))
            self.assertTrue(h["texto"].strip())
            self.assertTrue(h["id"])


class BorrarTodo(Base):
    def test_no_queda_ninguna_ruta_ni_copia_solo_los_ajustes(self):
        ruta = self.archivo("secreto_confidencial.pdf")
        self.a.guardar_ajustes({"max_versiones": 7})
        self.a.anotar_reciente(ruta, "Rotar")
        self.a.guardar_version(ruta, "Rotar")
        self.a.guardar_trabajo(ruta, [{"tipo": "texto", "texto": "dato privado"}], 0)
        self.a._apuntar_temporal(os.path.join(self.dir, "docs", ".restaurando-x.tmp"))
        cuenta = self.a.borrar_todo()
        self.assertEqual((cuenta["copias"], cuenta["recientes"], cuenta["trabajos"]), (1, 1, 1))
        archivos = [os.path.relpath(p, self.carpeta) for p in self.todo() if os.path.isfile(p)]
        self.assertEqual(archivos, ["ajustes.json"])
        for p in self.todo():
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    contenido = f.read()
                self.assertNotIn(b"secreto_confidencial", contenido)
                self.assertNotIn(b"dato privado", contenido)
        self.assertEqual(self.a.ajustes()["max_versiones"], 7)           # los ajustes son del usuario: se respetan
        self.assertEqual((self.a.versiones(), self.a.recientes(), self.a.trabajos()), ([], [], []))

    def test_tambien_olvida_los_avisos_de_la_sesion(self):
        ruta = self.archivo("x.pdf", b"X" * (2 * 1024 * 1024))
        self.a.guardar_ajustes({"max_mb_archivo": 1})
        self.a.guardar_version(ruta, "Prueba")
        self.assertEqual(len(self.a.fallos()), 1)
        self.a.borrar_todo()
        self.assertEqual(self.a.fallos(), [])

    def test_no_toca_los_documentos_del_usuario(self):
        ruta = self.archivo("mio.pdf")
        self.a.guardar_version(ruta, "Rotar")
        self.a.borrar_todo()
        self.assertTrue(os.path.exists(ruta))

    def test_con_la_carpeta_inexistente_no_falla(self):
        self.assertEqual(r.Almacen(os.path.join(self.dir, "nada")).borrar_todo()["copias"], 0)

    def todo(self):
        for raiz, carpetas, archivos in os.walk(self.carpeta):
            for n in carpetas + archivos:
                yield os.path.join(raiz, n)


if __name__ == "__main__":
    unittest.main()
