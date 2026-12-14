"""Pruebas de la escritura segura: preparación aparte, confirmación atómica, nunca pisar nada."""
import os
import unittest
from unittest import mock

from _comun import ConCarpeta, leer
import lotes_salida as S


def escribir(ruta, datos=b"datos"):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "wb") as f:
        f.write(datos)
    return ruta


class PruebasSalida(ConCarpeta):
    def setUp(self):
        super().setUp()
        self.salida = self.ruta("salida")
        os.makedirs(self.salida)

    def preparado(self, tarea=1, archivos=("a.pdf",), datos=b"nuevo"):
        prep = S.preparar(self.salida, 1, tarea)
        for a in archivos:
            escribir(os.path.join(prep, a), datos)
        return prep

    # ---------------------------------------------------------------- preparación
    def test_preparar_crea_una_carpeta_vacia_dentro_de_la_salida(self):
        prep = S.preparar(self.salida, 7, 42)
        self.assertTrue(os.path.isdir(prep))
        self.assertEqual(os.listdir(prep), [])
        self.assertTrue(os.path.basename(os.path.dirname(prep)).startswith(S.PREFIJO))
        self.assertEqual(os.path.dirname(os.path.dirname(prep)), self.salida)

    def test_preparar_otra_vez_borra_los_restos_del_intento_anterior(self):
        prep = self.preparado()
        self.assertEqual(os.listdir(S.preparar(self.salida, 1, 1)), [])
        self.assertEqual(prep, S.ruta_preparacion(self.salida, 1, 1))

    def test_limpiar_borra_la_preparacion_y_el_padre_si_queda_vacio(self):
        prep = self.preparado()
        padre = os.path.dirname(prep)
        S.limpiar_preparacion(prep)
        self.assertFalse(os.path.exists(prep))
        self.assertFalse(os.path.exists(padre))

    def test_limpiar_no_borra_el_padre_si_hay_otras_tareas(self):
        p1, p2 = self.preparado(1), self.preparado(2)
        S.limpiar_preparacion(p1)
        self.assertTrue(os.path.isdir(p2))

    def test_limpiar_se_niega_a_borrar_carpetas_ajenas(self):
        ajena = escribir(self.ruta("documentos", "importante.pdf"))
        with self.assertRaises(ValueError):
            S.limpiar_preparacion(os.path.dirname(ajena))
        self.assertTrue(os.path.isfile(ajena))

    # ---------------------------------------------------------------- verificación
    def test_verificar_acepta_salidas_completas(self):
        prep = self.preparado(archivos=("a.pdf", "sub/b.pdf"))
        self.assertEqual(S.verificar_salidas(prep, ["a.pdf", "sub/b.pdf"]), [])

    def test_verificar_detecta_vacias_faltantes_y_fuera_de_la_preparacion(self):
        prep = self.preparado(archivos=("a.pdf",))
        escribir(os.path.join(prep, "vacio.pdf"), b"")
        problemas = S.verificar_salidas(prep, ["vacio.pdf", "falta.pdf", "../../fuera.pdf", "a.pdf"])
        self.assertEqual(len(problemas), 3)
        self.assertTrue(any("vacío" in p for p in problemas))
        self.assertTrue(any("falta" in p for p in problemas))
        self.assertTrue(any("fuera" in p for p in problemas))

    # ---------------------------------------------------------------- planificar y confirmar
    def test_confirmar_mueve_todo_al_destino_y_deja_la_preparacion_vacia(self):
        prep = self.preparado(archivos=("a.pdf", "sub/b.pdf"))
        plan, motivo = S.planificar(self.salida, prep, ["a.pdf", "sub/b.pdf"], "numerar")
        self.assertIsNone(motivo)
        final = S.confirmar(plan)
        self.assertEqual(sorted(os.path.relpath(e["destino"], self.salida) for e in final),
                         ["a.pdf", os.path.join("sub", "b.pdf")])
        self.assertTrue(all(os.path.isfile(e["destino"]) for e in final))
        self.assertFalse(os.path.exists(os.path.join(prep, "a.pdf")))

    def test_numerar_no_pisa_un_archivo_existente_ni_un_original(self):
        original = escribir(os.path.join(self.salida, "a.pdf"), b"ORIGINAL")
        prep = self.preparado(archivos=("a.pdf",), datos=b"resultado")
        plan, _ = S.planificar(self.salida, prep, ["a.pdf"], "numerar")
        final = S.confirmar(plan)
        self.assertEqual(os.path.basename(final[0]["destino"]), "a (1).pdf")
        self.assertEqual(leer(original), b"ORIGINAL")
        self.assertEqual(leer(final[0]["destino"]), b"resultado")

    def test_si_alguien_crea_el_destino_justo_antes_de_mover_no_se_pisa(self):
        prep = self.preparado(archivos=("a.pdf",), datos=b"resultado")
        plan, _ = S.planificar(self.salida, prep, ["a.pdf"], "numerar")
        escribir(os.path.join(self.salida, "a.pdf"), b"OTRO PROGRAMA")      # aparece después de planificar
        final = S.confirmar(plan)
        self.assertEqual(leer(os.path.join(self.salida, "a.pdf")), b"OTRO PROGRAMA")
        self.assertEqual(os.path.basename(final[0]["destino"]), "a (1).pdf")

    def test_omitir_no_mueve_nada_si_ya_existe_alguna_salida(self):
        escribir(os.path.join(self.salida, "b.pdf"), b"viejo")
        prep = self.preparado(archivos=("a.pdf", "b.pdf"))
        plan, motivo = S.planificar(self.salida, prep, ["a.pdf", "b.pdf"], "omitir")
        self.assertIsNone(plan)
        self.assertIn("ya existe", motivo)
        self.assertFalse(os.path.exists(os.path.join(self.salida, "a.pdf")))

    def test_mover_sin_pisar_nunca_sobrescribe(self):
        a = escribir(self.ruta("x", "a"), b"nuevo")
        b = escribir(self.ruta("x", "b"), b"existente")
        with self.assertRaises(FileExistsError):
            S.mover_sin_pisar(a, b)
        self.assertEqual(leer(b), b"existente")
        self.assertTrue(os.path.exists(a))

    def test_nombres_dentro_de_un_mismo_plan_no_chocan(self):
        prep = self.preparado(archivos=("a.pdf",))
        otra = escribir(os.path.join(prep, "A.PDF"), b"x") if os.name == "nt" else None
        plan, _ = S.planificar(self.salida, prep, ["a.pdf"] + (["A.PDF"] if otra else []), "numerar")
        destinos = [os.path.normcase(e["destino"]) for e in plan]
        self.assertEqual(len(destinos), len(set(destinos)))


    def test_revertir_quita_solo_lo_que_el_motor_movio(self):
        prep = self.preparado(archivos=("a.pdf", "b.pdf"), datos=b"resultado")
        plan, _ = S.planificar(self.salida, prep, ["a.pdf", "b.pdf"], "numerar")
        S.mover_sin_pisar(plan[0]["origen"], plan[0]["destino"])             # solo llegó a mover el primero
        escribir(plan[1]["destino"], b"UN ARCHIVO DEL USUARIO")              # y el segundo nombre lo ocupó otro
        S.revertir(plan)
        self.assertFalse(os.path.exists(plan[0]["destino"]))                 # lo nuestro se quita
        self.assertEqual(leer(plan[1]["destino"]), b"UN ARCHIVO DEL USUARIO")  # lo ajeno NO se toca

    # ---------------------------------------------------------------- recuperación de una confirmación a medias
    def test_reanudar_una_confirmacion_interrumpida_completa_lo_que_falta(self):
        prep = self.preparado(archivos=("a.pdf", "b.pdf"))
        plan, _ = S.planificar(self.salida, prep, ["a.pdf", "b.pdf"], "numerar")
        S.mover_sin_pisar(plan[0]["origen"], plan[0]["destino"])             # el cierre llegó tras mover el primero
        final = S.confirmar(plan)                                            # al reanudar
        self.assertEqual(sorted(os.listdir(self.salida)), sorted(["a.pdf", "b.pdf", S.PREFIJO]))
        self.assertEqual([os.path.basename(e["destino"]) for e in final], ["a.pdf", "b.pdf"])
        self.assertEqual(len(S.confirmar(plan)), 2)                          # repetirla no rompe nada ni duplica
        self.assertNotIn("a (1).pdf", os.listdir(self.salida))

    def test_reanudar_detecta_un_resultado_perdido(self):
        prep = self.preparado(archivos=("a.pdf",))
        plan, _ = S.planificar(self.salida, prep, ["a.pdf"], "numerar")
        os.remove(plan[0]["origen"])                                         # ni en preparación ni en el destino
        with self.assertRaises(S.ResultadoPerdido):
            S.confirmar(plan)

    def test_espacio_libre_insuficiente_se_detecta_antes_de_empezar(self):
        class Uso:
            free = 10 * 1024 * 1024
        with mock.patch.object(S.shutil, "disk_usage", lambda r: Uso):
            self.assertIsNotNone(S.falta_espacio(self.salida, 50 * 1024 * 1024))
            self.assertIsNone(S.falta_espacio(self.salida, 1024))


if __name__ == "__main__":
    unittest.main()
