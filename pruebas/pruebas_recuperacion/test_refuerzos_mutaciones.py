"""Pruebas añadidas DESPUÉS de las mutaciones de 4.2.1 (cada una cubre un cambio que antes pasaba desapercibido).

Se rompió el código a propósito (66 mutantes del almacén); 14 sobrevivían. Estas pruebas matan los que son de verdad un
riesgo. Se escribieron con el código ya hecho, así que cada una se comprobó en las dos direcciones: pasa con el código y
FALLA con el mutante que la motivó (el nombre del mutante va en cada docstring).

Además se descubrió que una prueba antigua (test_cada_hilo_tiene_su_propia_respuesta) fallaba ~5 % de las veces por un
defecto de la propia prueba (dos hilos recibían el mismo nombre de archivo temporal); eso «mataba» mutantes por error. Se arregló
la prueba (150 ejecuciones seguidas sin fallos) y se repitieron las mutaciones: aparecieron tres mutantes que sí sobrevivían y
ahora tienen su prueba.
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
SOLO_POSIX = unittest.skipUnless(POSIX, "los permisos 0700/0600 son de Linux/macOS")


def modo(ruta):
    return stat.S_IMODE(os.stat(ruta).st_mode)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="refuerzo_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.carpeta = os.path.join(self.dir, "almacen")
        self.a = r.Almacen(self.carpeta)

    def archivo(self, nombre="informe.pdf", contenido=b"%PDF-1.7 contenido", sub="docs"):
        carpeta = os.path.join(self.dir, sub)
        os.makedirs(carpeta, exist_ok=True)
        ruta = os.path.join(carpeta, nombre)
        with open(ruta, "wb") as f:
            f.write(contenido)
        return ruta

    def leer(self, ruta):
        with open(ruta, "rb") as f:
            return f.read()


class RegistroDeAvisos(Base):
    def test_lo_mas_nuevo_va_primero(self):
        """mutante: «fallos: orden al revés»"""
        self.a.registrar_fallo("copia", self.archivo("a.pdf"), "grande", "uno")
        self.a.registrar_fallo("copia", self.archivo("b.pdf"), "grande", "dos")
        self.assertEqual([f["nombre"] for f in self.a.fallos()], ["b.pdf", "a.pdf"])

    def test_olvidar_los_avisos_tambien_pone_el_contador_en_cero(self):
        """mutante: «fallos: olvidar no reinicia total»"""
        self.a.registrar_fallo("copia", self.archivo("a.pdf"), "grande", "uno")
        self.assertEqual(self.a.fallos_total(), 1)
        self.a.olvidar_fallos()
        self.assertEqual((self.a.fallos(), self.a.fallos_total()), ([], 0))


class VistoPorTipo(Base):
    def test_marcar_vistos_un_tipo_deja_sin_ver_los_demas(self):
        """mutante: «fallos: marcar visto ignora tipo» (el aviso de censura no debe apagar el de una copia que falló)"""
        self.a.registrar_fallo("censura", self.archivo("a.pdf"), "respaldos_previos", "uno", cantidad=2)
        self.a.registrar_fallo("copia", self.archivo("b.pdf"), "grande", "dos")
        self.a.marcar_fallos_vistos("censura")
        self.assertEqual([f["tipo"] for f in self.a.fallos_sin_ver()], ["copia"])
        self.a.marcar_fallos_vistos()
        self.assertEqual(self.a.fallos_sin_ver(), [])


@SOLO_POSIX
class PermisosAlEscribir(Base):
    def test_una_carpeta_abierta_se_cierra_en_cuanto_se_escribe_en_ella(self):
        """mutante: «privacidad: no corrige carpeta abierta» (sin esperar al mantenimiento del próximo arranque)"""
        ruta = self.archivo()
        self.a.guardar_version(ruta, "Rotar")
        os.chmod(self.carpeta, 0o755)
        os.chmod(os.path.join(self.carpeta, "versiones"), 0o755)
        self.a.anotar_reciente(ruta, "Unir")                       # escribe en la carpeta raíz
        self.a.guardar_version(self.archivo("otro.pdf"), "Rotar")  # escribe en «versiones»
        self.assertEqual(modo(self.carpeta), 0o700)
        self.assertEqual(modo(os.path.join(self.carpeta, "versiones")), 0o700)


@SOLO_POSIX
class CarpetaNuevaNaceCerrada(Base):
    def test_la_carpeta_nace_0700_sin_depender_de_corregirla_despues(self):
        """mutante: «privacidad: carpeta 0755» (sin una ventana en la que otra cuenta pueda entrar mientras se corrige)"""
        from unittest import mock
        antes = os.umask(0)                               # el caso más abierto: sin umask que ayude
        self.addCleanup(os.umask, antes)
        nueva = os.path.join(self.dir, "recien_creada", "interior")
        with mock.patch.object(r.os, "chmod", side_effect=OSError("no se puede cambiar")):
            r._asegurar_carpeta(nueva)
        self.assertEqual(modo(nueva), 0o700)


class DiarioDeTemporalesExternos(Base):
    """Un diario dañado o manipulado nunca puede llevar a borrar un documento."""

    def escribir_diario(self, rutas):
        os.makedirs(self.carpeta, exist_ok=True)
        with open(os.path.join(self.carpeta, "temporales_externos.json"), "w", encoding="utf-8") as f:
            json.dump(rutas, f)

    def vieja(self, ruta):
        hace_dos_dias = time.time() - 2 * 86400
        os.utime(ruta, (hace_dos_dias, hace_dos_dias))

    def test_un_documento_apuntado_en_el_diario_no_se_borra(self):
        """mutante: «privacidad: diario puede borrar cualquier archivo»"""
        doc = self.archivo("contrato.pdf", b"%PDF-1.7 importante")
        self.vieja(doc)
        self.escribir_diario([doc])
        self.assertEqual(self.a._limpiar_temporales_externos(edad_minima=0), 0)
        self.assertEqual(self.leer(doc), b"%PDF-1.7 importante")

    def test_un_nombre_con_el_prefijo_pero_otra_extension_tampoco(self):
        """mutante: «privacidad: diario puede borrar cualquier extensión»"""
        casi = self.archivo(f"{r._PREFIJO_RESTAURANDO}abc.pdf", b"%PDF-1.7 no era un temporal")
        self.vieja(casi)
        self.escribir_diario([casi])
        self.assertEqual(self.a._limpiar_temporales_externos(edad_minima=0), 0)
        self.assertTrue(os.path.exists(casi))

    def test_un_tmp_ajeno_sin_el_prefijo_del_programa_tampoco(self):
        """mutante: «privacidad: diario puede borrar cualquier archivo» (un «.tmp» de otro programa, junto al documento)"""
        ajeno = self.archivo("presupuesto.tmp", b"datos de otro programa")
        self.vieja(ajeno)
        self.escribir_diario([ajeno])
        self.assertEqual(self.a._limpiar_temporales_externos(edad_minima=0), 0)
        self.assertEqual(self.leer(ajeno), b"datos de otro programa")

    def test_un_temporal_de_verdad_si_se_borra(self):
        autentico = self.archivo(f"{r._PREFIJO_RESTAURANDO}abc123.tmp", b"restos")
        self.vieja(autentico)
        self.escribir_diario([autentico])
        self.assertEqual(self.a._limpiar_temporales_externos(edad_minima=0), 1)
        self.assertFalse(os.path.exists(autentico))


class MantenimientoAlAbrir(Base):
    def test_mantenimiento_quita_los_temporales_viejos_y_cuenta_lo_que_hizo(self):
        """mutante: «privacidad: mantenimiento sin temporales»"""
        ruta = self.archivo()
        self.a.guardar_version(ruta, "Rotar")
        viejo = os.path.join(self.carpeta, "trabajo", ".huerfano.tmp")
        os.makedirs(os.path.dirname(viejo), exist_ok=True)
        with open(viejo, "w", encoding="utf-8") as f:
            f.write('{"ruta": "/x", "ediciones": []}')
        hace_dos_horas = time.time() - 7200
        os.utime(viejo, (hace_dos_horas, hace_dos_horas))
        hecho = self.a.mantenimiento()
        self.assertFalse(os.path.exists(viejo))
        self.assertEqual(hecho["temporales_borrados"], 1)

    @SOLO_POSIX
    def test_mantenimiento_cierra_los_permisos_abiertos(self):
        """mutante: «privacidad: mantenimiento sin proteger»"""
        ruta = self.archivo()
        meta = self.a.guardar_version(ruta, "Rotar")
        archivo_copia = self.a.ruta_de_version(meta["id"])
        os.chmod(archivo_copia, 0o644)
        os.chmod(self.carpeta, 0o755)
        hecho = self.a.mantenimiento()
        self.assertEqual((modo(archivo_copia), modo(self.carpeta)), (0o600, 0o700))
        self.assertGreaterEqual(hecho["permisos_corregidos"], 2)


class TextoDeLaRevisionDePrivacidad(Base):
    def texto(self, id_):
        return next(h for h in self.a.revisar_privacidad() if h["id"] == id_)["texto"]

    def test_cuenta_los_documentos_que_solo_estan_en_el_trabajo_sin_guardar(self):
        """mutante: «privacidad: rutas sin trabajos»"""
        self.a.guardar_trabajo(self.archivo("solo_trabajo.pdf"), [{"tipo": "texto"}], 0)
        self.assertIn("1 documento", self.texto("rutas"))

    def test_cuenta_los_documentos_que_solo_estan_en_recientes(self):
        """mutante: «privacidad: rutas sin recientes»"""
        self.a.anotar_reciente(self.archivo("solo_reciente.pdf"), "Unir")
        self.assertIn("1 documento", self.texto("rutas"))

    def test_un_mismo_documento_en_varios_sitios_cuenta_una_vez(self):
        ruta = self.archivo("a.pdf")
        self.a.anotar_reciente(ruta, "Unir")
        self.a.guardar_version(ruta, "Rotar")
        self.a.guardar_trabajo(ruta, [{"tipo": "texto"}], 0)
        self.assertIn("1 documento", self.texto("rutas"))

    def test_dice_con_claridad_que_no_cifra_y_que_hacer(self):
        """mutante: «privacidad: no menciona que no cifra»"""
        t = self.texto("cifrado")
        self.assertIn("no cifra", t)
        self.assertIn("BitLocker", t)
        self.assertIn("LUKS", t)


class BorrarTodoYElDiario(Base):
    def test_borrar_todo_quita_tambien_el_diario_de_temporales(self):
        """mutante: «borrar todo: deja el diario»"""
        ruta = self.archivo()
        self.a.guardar_version(ruta, "Rotar")
        self.a._apuntar_temporal(os.path.join(self.dir, "docs", f"{r._PREFIJO_RESTAURANDO}zzz.tmp"))
        self.assertTrue(os.path.exists(os.path.join(self.carpeta, "temporales_externos.json")))
        self.a.borrar_todo()
        self.assertFalse(os.path.exists(os.path.join(self.carpeta, "temporales_externos.json")))


class BorrarTodoNoDejaElDiarioAunqueUnTemporalSigaVivo(Base):
    def test_borrar_todo_quita_el_diario_aunque_un_temporal_no_se_haya_podido_borrar(self):
        """mutante: «borrar todo: deja el diario» (un temporal con fecha futura se respeta al limpiar; el diario no debe quedar)"""
        temporal = self.archivo(f"{r._PREFIJO_RESTAURANDO}vivo.tmp", b"en uso")
        manana = time.time() + 86400
        os.utime(temporal, (manana, manana))
        self.a._apuntar_temporal(temporal)
        self.a.borrar_todo()
        self.assertFalse(os.path.exists(os.path.join(self.carpeta, "temporales_externos.json")))
        self.assertTrue(os.path.exists(temporal))                  # el temporal NO es del almacén: solo se deja de apuntarlo


class AuditoriaDeUnSoloDocumento(Base):
    def test_auditar_un_documento_no_mira_el_trabajo_de_otro(self):
        """mutante: «censura: auditoría ignora el archivo pedido»"""
        a, b = self.archivo("a.pdf"), self.archivo("b.pdf")
        self.a.guardar_trabajo(a, [{"tipo": "texto", "texto": "clave secreta"}], 0)
        self.a.guardar_trabajo(b, [{"tipo": "texto", "texto": "clave secreta"}], 0)
        self.assertEqual(sorted(os.path.basename(x) for x in self.a.auditar_contenido(["secreta"])["trabajos"]), ["a.pdf", "b.pdf"])
        self.assertEqual([os.path.basename(x) for x in self.a.auditar_contenido(["secreta"], ruta=a)["trabajos"]], ["a.pdf"])


class TextosDeLasCondiciones(Base):
    def condicion(self, id_):
        return next(c for c in self.a.condiciones() if c["id"] == id_)

    def test_cada_politica_se_explica_distinto(self):
        """mutante: «condiciones: detener no se explica»"""
        textos = {}
        for politica in ("continuar", "preguntar", "detener"):
            self.a.guardar_ajustes({"si_falla_copia": politica})
            textos[politica] = self.condicion("si_falla")["texto"]
        self.assertEqual(len(set(textos.values())), 3)
        self.assertIn("se detiene", textos["detener"])
        self.assertIn("no se toca", textos["detener"])
        self.assertIn("continúa", textos["continuar"])
        self.assertIn("pregunta", textos["preguntar"])


@SOLO_POSIX
class RestaurarConservaLosPermisos(Base):
    def test_el_documento_restaurado_conserva_los_permisos_que_tenia(self):
        """mutante: «restaurar: no conserva los permisos del original»"""
        ruta = self.archivo(contenido=b"%PDF version buena")
        meta = self.a.guardar_version(ruta, "Rotar")
        with open(ruta, "wb") as f:
            f.write(b"%PDF version con el error")
        os.chmod(ruta, 0o640)
        self.a.restaurar(meta["id"])
        self.assertEqual(self.leer(ruta), b"%PDF version buena")
        self.assertEqual(modo(ruta), 0o640)


if __name__ == "__main__":
    unittest.main()
