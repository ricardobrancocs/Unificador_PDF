"""Condiciones de recuperación a la vista (4.2.1, prioridad 5): el límite por documento es configurable y el programa
dice, en lenguaje claro, cuándo se guardan copias y cuándo no.

  * condiciones(): lista de {id, nivel (ok|aviso|info), texto} que se muestra en «7 · Recientes» → Ajustes.
  * recientes(): cada documento trae su tamaño y si cabe en el límite («respaldable»); None si el archivo ya no existe.

Uso:  python -W error -m unittest discover -s pruebas_recuperacion -v   (desde la carpeta del código)
"""
import os
import shutil
import sys
import tempfile
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
if CODIGO not in sys.path:
    sys.path.insert(0, CODIGO)
import recuperacion_pdf as r  # noqa: E402

MB = 1024 * 1024


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="cond_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.a = r.Almacen(os.path.join(self.dir, "almacen"))

    def archivo(self, nombre, tam):
        ruta = os.path.join(self.dir, nombre)
        with open(ruta, "wb") as f:
            f.write(b"%PDF-1.7\n" + b"x" * max(0, tam - 9))
        return ruta

    def por_id(self):
        return {c["id"]: c for c in self.a.condiciones()}

    def texto(self):
        return "\n".join(c["texto"] for c in self.a.condiciones())


class Forma(Base):
    def test_cada_condicion_tiene_id_nivel_y_texto(self):
        for c in self.a.condiciones():
            self.assertEqual(set(c), {"id", "nivel", "texto"})
            self.assertIn(c["nivel"], ("ok", "aviso", "info"))
            self.assertTrue(c["texto"].strip())

    def test_los_ids_no_se_repiten_y_estan_todos_los_temas(self):
        ids = [c["id"] for c in self.a.condiciones()]
        self.assertEqual(len(ids), len(set(ids)))
        for esperado in ("copias", "limite", "versiones", "si_falla", "censura", "lotes", "trabajo", "recientes", "local"):
            self.assertIn(esperado, ids)

    def test_con_los_ajustes_de_fabrica_no_hay_avisos(self):
        self.assertEqual([c["id"] for c in self.a.condiciones() if c["nivel"] == "aviso"], [])


class Limite(Base):
    def test_dice_el_limite_actual_en_mb(self):
        self.assertIn("300 MB", self.por_id()["limite"]["texto"])
        self.a.guardar_ajustes({"max_mb_archivo": 50})
        self.assertIn("50 MB", self.por_id()["limite"]["texto"])
        self.assertNotIn("300 MB", self.por_id()["limite"]["texto"])

    def test_explica_que_pasa_con_un_documento_mas_grande(self):
        t = self.por_id()["limite"]["texto"].lower()
        self.assertIn("más grande", t)
        self.assertIn("sin copia", t)

    def test_un_limite_por_documento_mayor_que_el_espacio_total_es_un_aviso(self):
        self.a.guardar_ajustes({"max_mb_archivo": 500, "max_mb_total": 100})
        c = self.por_id()["limite"]
        self.assertEqual(c["nivel"], "aviso")
        self.assertIn("100 MB", c["texto"])

    def test_si_el_limite_cabe_en_el_total_no_es_aviso(self):
        self.a.guardar_ajustes({"max_mb_archivo": 100, "max_mb_total": 100})
        self.assertNotEqual(self.por_id()["limite"]["nivel"], "aviso")

    def test_el_limite_que_se_muestra_es_el_que_se_aplica(self):
        """No basta con mostrarlo: con ese límite una copia de más tamaño no se guarda y una de menos sí."""
        self.a.guardar_ajustes({"max_mb_archivo": 1})
        grande, chico = self.archivo("grande.pdf", 2 * MB), self.archivo("chico.pdf", MB // 2)
        self.assertIsNone(self.a.guardar_version(grande, "t"))
        self.assertIsNotNone(self.a.guardar_version(chico, "t"))


class Copias(Base):
    def test_con_las_copias_apagadas_avisa(self):
        self.a.guardar_ajustes({"copias": False})
        c = self.por_id()["copias"]
        self.assertEqual(c["nivel"], "aviso")
        self.assertIn("desactivadas", c["texto"].lower())

    def test_con_las_copias_activas_es_ok(self):
        self.assertEqual(self.por_id()["copias"]["nivel"], "ok")

    def test_versiones_dias_y_espacio_salen_en_el_texto(self):
        self.a.guardar_ajustes({"max_versiones": 7, "dias": 12, "max_mb_total": 900})
        t = self.por_id()["versiones"]["texto"]
        for dato in ("7", "12", "900 MB"):
            self.assertIn(dato, t)


class SiFalla(Base):
    def test_cada_politica_se_describe_distinta(self):
        textos = set()
        for valor in r.VALORES_SI_FALLA:
            self.a.guardar_ajustes({"si_falla_copia": valor})
            textos.add(self.por_id()["si_falla"]["texto"])
        self.assertEqual(len(textos), 3)

    def test_detener_y_preguntar_no_son_aviso_pero_continuar_se_ve_como_info(self):
        self.a.guardar_ajustes({"si_falla_copia": "continuar"})
        self.assertEqual(self.por_id()["si_falla"]["nivel"], "info")
        self.a.guardar_ajustes({"si_falla_copia": "detener"})
        self.assertEqual(self.por_id()["si_falla"]["nivel"], "ok")

    def test_continuar_dice_que_avisa(self):
        self.a.guardar_ajustes({"si_falla_copia": "continuar"})
        self.assertIn("avis", self.por_id()["si_falla"]["texto"].lower())


class Garantias(Base):
    def test_censurar_y_tapar_nunca_guardan_copia(self):
        t = self.por_id()["censura"]["texto"]
        self.assertIn("Censurar", t)
        self.assertIn("Tapar", t)
        self.assertIn("nunca", t.lower())

    def test_lotes_no_toca_los_originales_ni_guarda_copias(self):
        t = self.por_id()["lotes"]["texto"].lower()
        self.assertIn("lotes", t)
        self.assertIn("original", t)

    def test_todo_es_local(self):
        t = self.por_id()["local"]["texto"].lower()
        self.assertIn("esta computadora", t)
        self.assertIn("nunca", t)
        self.assertIn("red", t)

    def test_el_tope_de_recientes_sale_en_el_texto(self):
        self.a.guardar_ajustes({"max_recientes": 250})
        self.assertIn("250", self.por_id()["recientes"]["texto"])

    def test_si_no_se_recuerdan_recientes_lo_dice(self):
        self.a.guardar_ajustes({"recordar": False})
        self.assertIn("no se recuerdan", self.por_id()["recientes"]["texto"].lower())

    def test_el_trabajo_sin_guardar_se_describe(self):
        t = self.por_id()["trabajo"]["texto"].lower()
        self.assertIn("luz", t)


class RecientesConTamano(Base):
    def test_trae_tamano_y_respaldable(self):
        ruta = self.archivo("a.pdf", 3000)
        self.a.anotar_reciente(ruta, "Rotar")
        d = self.a.recientes()[0]
        self.assertEqual(d["tamano"], os.path.getsize(ruta))
        self.assertIs(d["respaldable"], True)

    def test_un_documento_mas_grande_que_el_limite_no_es_respaldable(self):
        self.a.guardar_ajustes({"max_mb_archivo": 1})
        ruta = self.archivo("grande.pdf", 2 * MB)
        self.a.anotar_reciente(ruta, "Unir")
        d = self.a.recientes()[0]
        self.assertIs(d["respaldable"], False)
        self.assertEqual(d["tamano"], 2 * MB)

    def test_justo_en_el_limite_si_es_respaldable(self):
        self.a.guardar_ajustes({"max_mb_archivo": 1})
        ruta = self.archivo("justo.pdf", MB)
        self.a.anotar_reciente(ruta, "Unir")
        self.assertIs(self.a.recientes()[0]["respaldable"], True)

    def test_si_el_archivo_ya_no_existe_ambos_son_none(self):
        ruta = self.archivo("fugaz.pdf", 1000)
        self.a.anotar_reciente(ruta, "Unir")
        os.remove(ruta)
        d = self.a.recientes()[0]
        self.assertIsNone(d["tamano"])
        self.assertIsNone(d["respaldable"])
        self.assertFalse(d["existe"])

    def test_al_cambiar_el_limite_cambia_el_resultado_sin_reanotar(self):
        ruta = self.archivo("medio.pdf", 2 * MB)
        self.a.anotar_reciente(ruta, "Unir")
        self.assertIs(self.a.recientes()[0]["respaldable"], True)
        self.a.guardar_ajustes({"max_mb_archivo": 1})
        self.assertIs(self.a.recientes()[0]["respaldable"], False)

    def test_los_campos_anteriores_siguen_estando(self):
        ruta = self.archivo("a.pdf", 100)
        self.a.anotar_reciente(ruta, "Rotar")
        d = self.a.recientes()[0]
        for campo in ("ruta", "nombre", "carpeta", "accion", "fecha", "existe"):
            self.assertIn(campo, d)


if __name__ == "__main__":
    unittest.main()
