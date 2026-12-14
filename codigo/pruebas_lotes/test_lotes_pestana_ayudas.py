"""Pruebas de las funciones PURAS de la pestaña «Lotes»: convertir lo que escribe el usuario en filtros y opciones
válidas, y los textos que se muestran. No necesitan pantalla."""
import datetime
import os
import subprocess
import sys
import unittest

from _comun import CODIGO
import lotes_catalogo as C
import lotes_importar as I
import lotes_pestana as P


def epoch(a, m, d, h=0, mi=0, s=0, us=0):
    return datetime.datetime(a, m, d, h, mi, s, us).timestamp()


class PruebasFiltros(unittest.TestCase):
    def test_los_tipos_se_convierten_en_extensiones(self):
        f = P.filtros_desde_formulario(["pdf"])
        self.assertEqual(f["extensiones"], [".pdf"])
        f = P.filtros_desde_formulario(["word", "excel"])
        self.assertIn(".docx", f["extensiones"])
        self.assertIn(".xlsx", f["extensiones"])
        self.assertNotIn(".pdf", f["extensiones"])
        self.assertIsNone(P.filtros_desde_formulario(["todos"])["extensiones"])

    def test_sin_ningun_tipo_se_explica_que_hay_que_marcar_uno(self):
        with self.assertRaises(C.ErrorServicio) as e:
            P.filtros_desde_formulario([])
        self.assertIn("tipo", str(e.exception).lower())

    def test_tamanos_en_mb_pasan_a_bytes_y_aceptan_coma_decimal(self):
        f = P.filtros_desde_formulario(["pdf"], tam_min="1,5", tam_max=" 20 ")
        self.assertEqual(f["tam_min"], int(1.5 * 1024 * 1024))
        self.assertEqual(f["tam_max"], 20 * 1024 * 1024)
        f = P.filtros_desde_formulario(["pdf"])
        self.assertIsNone(f["tam_min"])
        self.assertIsNone(f["tam_max"])

    def test_tamanos_incorrectos_dan_un_mensaje_claro(self):
        for malo in ("abc", "-1", "1,2,3"):
            with self.subTest(malo):
                with self.assertRaises(C.ErrorServicio) as e:
                    P.filtros_desde_formulario(["pdf"], tam_min=malo)
                self.assertIn("tamaño", str(e.exception).lower())
        with self.assertRaises(C.ErrorServicio) as e:
            P.filtros_desde_formulario(["pdf"], tam_min="10", tam_max="5")
        self.assertIn("mayor", str(e.exception).lower())

    def test_fechas_en_los_dos_formatos_y_el_hasta_cubre_todo_el_dia(self):
        f = P.filtros_desde_formulario(["pdf"], modif_desde="2025-03-04", modif_hasta="2025-03-06")
        self.assertEqual(f["modif_desde"], epoch(2025, 3, 4))
        self.assertEqual(f["modif_hasta"], epoch(2025, 3, 6, 23, 59, 59, 999999))
        g = P.filtros_desde_formulario(["pdf"], modif_desde="04/03/2025", modif_hasta="06/03/2025")
        self.assertEqual((g["modif_desde"], g["modif_hasta"]), (f["modif_desde"], f["modif_hasta"]))
        h = P.filtros_desde_formulario(["pdf"])
        self.assertIsNone(h["modif_desde"])
        self.assertIsNone(h["modif_hasta"])

    def test_fechas_incorrectas_o_al_reves_dan_un_mensaje_claro(self):
        for mala in ("2025-13-40", "ayer", "31/02/2025", "2025-3"):
            with self.subTest(mala):
                with self.assertRaises(C.ErrorServicio) as e:
                    P.filtros_desde_formulario(["pdf"], modif_desde=mala)
                self.assertIn("fecha", str(e.exception).lower())
        with self.assertRaises(C.ErrorServicio) as e:
            P.filtros_desde_formulario(["pdf"], modif_desde="2025-05-01", modif_hasta="2025-04-01")
        self.assertIn("fecha", str(e.exception).lower())

    def test_los_nombres_sin_comodines_significan_contiene(self):
        f = P.filtros_desde_formulario(["pdf"], incluir="factura, boleta;  *.scan.*\n", excluir=" borrador ")
        self.assertEqual(f["incluir"], ["*factura*", "*boleta*", "*.scan.*"])
        self.assertEqual(f["excluir"], ["*borrador*"])
        g = P.filtros_desde_formulario(["pdf"])
        self.assertEqual((g["incluir"], g["excluir"]), ([], []))

    def test_subcarpetas_y_compatibilidad_con_el_importador(self):
        f = P.filtros_desde_formulario(["pdf"], subcarpetas=False)
        self.assertIs(f["subcarpetas"], False)
        # el importador debe aceptar exactamente estas claves (si no, lanza ValueError)
        I.normalizar_filtros(P.filtros_desde_formulario(["pdf", "word"], tam_min="1", modif_desde="2025-01-01",
                                                        incluir="a", excluir="b"))


class PruebasOpciones(unittest.TestCase):
    def test_la_politica_por_defecto_es_numerar_y_se_puede_omitir(self):
        o, s = P.opciones_desde_formulario("reparar", {})
        self.assertEqual(o["politica"], "numerar")
        o, s = P.opciones_desde_formulario("reparar", {"politica": "omitir"})
        self.assertEqual(o["politica"], "omitir")
        self.assertEqual(s, {})

    def test_proteger_separa_las_contrasenas_de_las_opciones(self):
        o, s = P.opciones_desde_formulario("proteger", {"clave": "uno", "clave2": "uno", "clave_duenio": "dueño",
                                                        "permitir_imprimir": True, "permitir_copiar": False})
        self.assertEqual(s, {"clave": "uno", "clave_duenio": "dueño"})
        self.assertEqual((o["permitir_imprimir"], o["permitir_copiar"]), (True, False))
        for k in ("clave", "clave2", "clave_duenio"):
            self.assertNotIn(k, o, "las contraseñas no deben ir con las opciones que se guardan en el disco")
        o, s = P.opciones_desde_formulario("proteger", {"clave": "uno", "clave2": "uno"})
        self.assertEqual(s, {"clave": "uno"})

    def test_proteger_exige_que_las_dos_contrasenas_coincidan(self):
        with self.assertRaises(C.ErrorServicio) as e:
            P.opciones_desde_formulario("proteger", {"clave": "uno", "clave2": "otra"})
        self.assertIn("coinciden", str(e.exception))

    def test_desbloquear_solo_lleva_la_clave_como_secreto(self):
        o, s = P.opciones_desde_formulario("desbloquear", {"clave": "abc"})
        self.assertEqual(s, {"clave": "abc"})
        self.assertNotIn("clave", o)

    def test_cada_operacion_convierte_sus_opciones(self):
        o, _ = P.opciones_desde_formulario("comprimir", {"nivel": "extrema"})
        self.assertEqual(o["nivel"], "extrema")
        o, _ = P.opciones_desde_formulario("ocr", {"idioma": "spa", "precision": "rapida", "todas": True,
                                                   "enderezar": False})
        self.assertEqual((o["idioma"], o["precision"], o["todas"], o["enderezar"]), ("spa", "rapida", True, False))
        o, _ = P.opciones_desde_formulario("dividir", {"modo": "cada_n", "valor": " 5 "})
        self.assertEqual((o["modo"], o["valor"]), ("cada_n", "5"))
        o, _ = P.opciones_desde_formulario("unir", {"prefijo": " Unido ", "max_archivos": "250", "marcadores": False,
                                                    "tolerar_errores": True})
        self.assertEqual((o["prefijo"], o["max_archivos"], o["marcadores"], o["tolerar_errores"]),
                         ("Unido", 250, False, True))
        o, _ = P.opciones_desde_formulario("organizar", {"plantilla_carpeta": "{anio}/{mes}",
                                                         "plantilla_nombre": "{nombre}"})
        self.assertEqual((o["plantilla_carpeta"], o["plantilla_nombre"]), ("{anio}/{mes}", "{nombre}"))

    def test_un_numero_de_archivos_por_bloque_incorrecto_da_un_mensaje_claro(self):
        with self.assertRaises(C.ErrorServicio) as e:
            P.opciones_desde_formulario("unir", {"prefijo": "U", "max_archivos": "muchos"})
        self.assertIn("archivos", str(e.exception).lower())

    def test_los_valores_iniciales_de_cada_operacion_son_validos(self):
        """Lo que el formulario muestra al abrirse debe poder usarse tal cual (con contraseña donde haga falta)."""
        for op in C.OPERACIONES_UI:
            with self.subTest(op["clave"]):
                v = dict(P.valores_iniciales(op["clave"]))
                v.update(clave="x", clave2="x")
                opciones, secretos = P.opciones_desde_formulario(op["clave"], v)
                C.validar_opciones(op["clave"], opciones, secretos)

    def test_hay_valores_iniciales_para_todas_las_operaciones_del_catalogo(self):
        self.assertEqual({o["clave"] for o in C.OPERACIONES_UI}, set(P.OPERACIONES_FORMULARIO))


class PruebasTextos(unittest.TestCase):
    def fila(self, estado, ok=0, error=0, omitido=0, cancelado=0, total=10, fraccion=0.0, pausando=False):
        return {"estado": estado, "fraccion": fraccion, "pausando": pausando,
                "contadores": {"ok": ok, "error": error, "omitido": omitido, "cancelado": cancelado,
                               "pendiente": total - ok - error - omitido - cancelado, "total": total}}

    def test_estados_en_espanol(self):
        esperado = {"preparando": "Preparando", "listo": "En cola", "en_curso": "En curso", "pausado": "En pausa",
                    "cancelando": "Cancelando…", "cancelado": "Cancelado", "terminado": "Terminado"}
        for estado, texto in esperado.items():
            self.assertEqual(P.texto_estado(self.fila(estado)), texto)
        self.assertEqual(P.texto_estado(self.fila("en_curso", pausando=True)), "Pausando…")
        self.assertEqual(P.texto_estado(self.fila("terminado", ok=8, error=2)), "Terminado con errores")

    def test_progreso_nunca_marca_100_hasta_terminar(self):
        self.assertEqual(P.texto_progreso(self.fila("en_curso", fraccion=0.376)), "37 %")
        self.assertEqual(P.texto_progreso(self.fila("en_curso", fraccion=0.9999)), "99 %")
        self.assertEqual(P.texto_progreso(self.fila("terminado", ok=10, fraccion=1.0)), "100 %")
        self.assertEqual(P.texto_progreso(self.fila("listo")), "0 %")
        self.assertEqual(P.texto_progreso(self.fila("en_curso", fraccion=1.0)), "99 %",
                         "todo hecho pero aún no marcado como terminado")
        self.assertEqual(P.texto_progreso(self.fila("en_curso", fraccion=-0.2)), "0 %")

    def test_hechos_cuenta_todo_lo_resuelto(self):
        self.assertEqual(P.texto_hechos(self.fila("en_curso", ok=3, error=1, omitido=2, total=10)), "6 de 10")
        self.assertEqual(P.texto_hechos(self.fila("listo", total=1234)), "0 de 1.234")

    def test_formato_de_bytes_en_espanol(self):
        self.assertEqual(P.formatear_bytes(0), "0 B")
        self.assertEqual(P.formatear_bytes(1023), "1023 B")
        self.assertEqual(P.formatear_bytes(1536), "1,5 KB")
        self.assertEqual(P.formatear_bytes(5 * 1024 ** 2), "5,0 MB")
        self.assertEqual(P.formatear_bytes(int(3.2 * 1024 ** 3)), "3,2 GB")

    def test_resumen_de_lo_que_se_importaria(self):
        r = {"aceptados": 1234, "bytes": int(3.2 * 1024 ** 3), "carpetas": 56, "descartados": {}, "n_sin_acceso": 0}
        self.assertEqual(P.texto_importacion(r), "1.234 archivos (3,2 GB) en 56 carpetas.")
        r = {"aceptados": 1, "bytes": 2048, "carpetas": 1, "descartados": {"extension": 12, "tamano_min": 3},
             "n_sin_acceso": 2}
        t = P.texto_importacion(r)
        self.assertTrue(t.startswith("1 archivo (2,0 KB) en 1 carpeta."), t)
        self.assertIn("12 por su tipo", t)
        self.assertIn("3 por ser más pequeños", t)
        self.assertIn("2", t.split("No se pudo leer")[1])

    def test_las_razones_de_descarte_son_las_mismas_que_usa_el_servicio(self):
        self.assertEqual(C.texto_descartes({"extension": 2, "fecha": 1}),
                         "2 por su tipo, 1 por su fecha")
        self.assertEqual(C.texto_descartes({}), "")


class PruebasIndependencia(unittest.TestCase):
    def test_importar_la_pestana_no_carga_sqlite_ni_la_base_de_trabajos(self):
        codigo = ("import sys; sys.path.insert(0, %r); import lotes_pestana; "
                  "malos = [m for m in ('sqlite3', 'lotes_db', 'lotes_cola', 'lotes_servicio') if m in sys.modules]; "
                  "print('CARGADOS:', malos)" % CODIGO)
        r = subprocess.run([sys.executable, "-I", "-c", codigo], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("CARGADOS: []", r.stdout)


if __name__ == "__main__":
    unittest.main()
