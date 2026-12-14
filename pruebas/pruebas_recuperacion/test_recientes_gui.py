"""La pestaña «Recientes» y la recuperación del editor, con la aplicación REAL en una pantalla virtual.

Cada escenario arranca el programa de verdad (conductor_recientes.py), toca los botones y cuenta lo que pasó.
Primero las pruebas, después el código.

Uso:  python -W error -m unittest discover -s pruebas_recuperacion -v   (desde la carpeta del código; necesita DISPLAY)
"""
import json
import os
import subprocess
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
CONDUCTOR = os.path.join(AQUI, "conductor_recientes.py")


def _pantalla():
    if not os.environ.get("DISPLAY"):
        return False
    try:
        import tkinter as tk
        tk.Tk().destroy()
        return True
    except Exception:
        return False


def correr(escenario, tope=240, extra=None):
    """Corre el conductor con la salida en UTF-8 en ambos lados (en Windows el hijo escribiría en cp1252)."""
    r = subprocess.run([sys.executable, CONDUCTOR, escenario], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                                                  UNIFICADOR_CODIGO=CODIGO, **(extra or {})), timeout=tope)
    lineas = [x for x in r.stdout.splitlines() if x.startswith("RESULTADO_JSON ")]
    res = json.loads(lineas[-1][len("RESULTADO_JSON "):]) if lineas else {}
    res["_salida"] = (r.stdout + r.stderr)[-2500:]
    return res


class Escenario(unittest.TestCase):
    ESCENARIO = None
    EXTRA = None                      # variables de entorno propias del escenario (p. ej. ESCALA y GEO)
    res = {}

    @classmethod
    def setUpClass(cls):
        cls.res = correr(cls.ESCENARIO, extra=cls.EXTRA)

    def dato(self, clave):
        self.assertIn("escenario", self.res, "el conductor no terminó:\n" + self.res.get("_salida", ""))
        self.assertNotIn(clave, self.res.get("errores", {}), self.res.get("errores", {}).get(clave))
        return self.res.get(clave)


# ====================================================================================== al abrir el programa
@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class ArranqueRecuperaSi(Escenario):
    ESCENARIO = "arranque_si"

    def test_pregunta_una_vez_diciendo_de_que_documento_y_cuantos_cambios(self):
        preguntas = self.dato("preguntas")
        self.assertEqual(len(preguntas), 1)
        self.assertEqual(preguntas[0]["f"], "askyesnocancel")
        self.assertIn("trabajo.pdf", preguntas[0]["mensaje"])
        self.assertIn("2 cambio", preguntas[0]["mensaje"])

    def test_el_mensaje_explica_que_hace_cada_boton(self):
        texto = self.dato("preguntas")[0]["mensaje"].lower()
        for palabra in ("recuperar", "descartar", "después"):
            self.assertIn(palabra, texto)

    def test_al_decir_que_si_abre_el_editor_con_los_cambios_puestos(self):
        self.assertEqual(self.dato("editor_ruta"), "trabajo.pdf")
        self.assertEqual(self.dato("ediciones_recuperadas"), 2)
        self.assertEqual(self.dato("pestana_actual"), 3)

    def test_la_copia_de_los_cambios_sigue_hasta_que_se_guarde_o_se_cierre(self):
        self.assertEqual(self.dato("trabajos_al_arrancar_despues_de_abrir"), ["trabajo.pdf"])


@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class ArranqueDescarta(Escenario):
    ESCENARIO = "arranque_no"

    def test_al_decir_que_no_se_descartan_y_no_se_abre_nada(self):
        self.assertEqual(len(self.dato("preguntas")), 1)
        self.assertEqual(self.dato("trabajos_al_arrancar"), [])
        self.assertIsNone(self.dato("editor_ruta"))


@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class ArranqueDecidirDespues(Escenario):
    ESCENARIO = "arranque_despues"

    def test_cancelar_no_borra_nada_y_no_abre_nada(self):
        self.assertEqual(self.dato("trabajos_al_arrancar"), ["trabajo.pdf"])
        self.assertIsNone(self.dato("editor_ruta"))
        self.assertEqual(self.dato("pestana_actual"), 0)

    def test_queda_a_la_vista_en_la_pestana_recientes(self):
        self.assertIs(self.dato("banner_visible"), True)
        self.assertEqual(self.dato("filas_trabajo"), ["trabajo.pdf"])


@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class ArranqueHaceElMantenimientoDeLaCarpeta(Escenario):
    """4.2.1 (confidencialidad): al abrir el programa se borran los temporales viejos de un cierre brusco (tenían rutas y
    ediciones dentro para siempre) y se cierran los permisos; lo que sí sirve no se toca."""
    ESCENARIO = "arranque_mantenimiento"

    def test_el_temporal_viejo_desaparece(self):
        self.assertIs(self.dato("huerfano_sigue"), False)

    def test_el_mantenimiento_corre_en_segundo_plano_y_no_retrasa_la_ventana(self):
        """Con 10.000 documentos el mantenimiento tarda segundos: no puede correr en el hilo de la ventana.
        mutante: «arranque: mantenimiento en el hilo principal bloquea»."""
        self.assertEqual(self.dato("mantenimiento_en_hilo_principal"), [False])

    def test_el_temporal_de_ahora_no_se_toca_puede_estar_en_uso(self):
        self.assertIs(self.dato("reciente_tmp_sigue"), True)

    @unittest.skipUnless(os.name == "posix", "los permisos 0700/0600 son de Linux/macOS")
    def test_los_permisos_abiertos_se_cierran(self):
        self.assertEqual(self.dato("modo_carpeta"), 0o700)
        self.assertEqual(self.dato("modo_recientes"), 0o600)

    def test_copias_y_trabajo_sin_guardar_siguen_ahi(self):
        self.assertEqual(self.dato("copias_intactas"), 1)
        self.assertEqual(self.dato("trabajos_intactos"), ["trabajo.pdf"])


@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class ArranqueConArchivoDeLaVersionAnterior(Escenario):
    ESCENARIO = "arranque_legado"

    def test_el_trabajo_guardado_por_la_version_anterior_tambien_se_ofrece(self):
        self.assertEqual(len(self.dato("preguntas")), 1)
        self.assertEqual(self.dato("editor_ruta"), "trabajo.pdf")
        self.assertEqual(self.dato("ediciones_recuperadas"), 1)

    def test_el_archivo_de_la_ranura_unica_ya_no_se_usa(self):
        self.assertIs(self.dato("archivo_legado_sigue"), False)


@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class ArranqueConUnPdfQueCambio(Escenario):
    ESCENARIO = "arranque_cambio"

    def test_avisa_que_el_archivo_cambio_desde_que_se_guardo_el_trabajo(self):
        preguntas = self.dato("preguntas")
        self.assertEqual(len(preguntas), 1)
        self.assertIn("cambió", preguntas[0]["mensaje"])


@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class ArranqueSinCambiosEnElPdf(Escenario):
    ESCENARIO = "arranque_despues"

    def test_si_el_archivo_no_cambio_no_se_asusta_a_nadie(self):
        self.assertNotIn("cambió", self.dato("preguntas")[0]["mensaje"])


@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class ArranqueConPdfQueYaNoExiste(Escenario):
    ESCENARIO = "arranque_sin_pdf"

    def test_no_pregunta_por_algo_que_no_se_puede_recuperar_y_lo_limpia(self):
        self.assertEqual(self.dato("preguntas"), [])
        self.assertEqual(self.dato("trabajos_al_arrancar"), [])


@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class ArranqueConDosDocumentos(Escenario):
    ESCENARIO = "arranque_dos"

    def test_pregunta_por_el_mas_reciente_y_dice_que_hay_otro(self):
        preguntas = self.dato("preguntas")
        self.assertEqual(len(preguntas), 1)
        self.assertIn("trabajo.pdf", preguntas[0]["mensaje"])
        self.assertIn("1 más", preguntas[0]["mensaje"])

    def test_los_dos_quedan_en_la_pestana_el_mas_reciente_primero(self):
        self.assertEqual(self.dato("filas_trabajo"), ["trabajo.pdf", "viejo.pdf"])


# ====================================================================================== la pestaña
@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class LaPestana(Escenario):
    ESCENARIO = "pestana"

    def test_se_llama_recientes_y_es_la_septima(self):
        self.assertEqual(self.dato("texto_de_la_pestana"), "7 · Recientes")

    def test_lista_lo_reciente_y_tambien_lo_que_solo_tiene_copias_lo_mas_nuevo_primero(self):
        docs = self.dato("docs")
        self.assertEqual([d.split(" (")[0] for d in docs], ["solo_reciente_b.pdf", "informe_a.pdf", "solo_copias_c.pdf"])

    def test_las_columnas_son_claras(self):
        self.assertEqual(self.dato("docs_columnas"), ["Documento", "Última acción", "Cuándo", "Copias", "Carpeta"])

    def test_cuenta_las_copias_de_cada_documento(self):
        self.assertEqual(self.dato("copias_de_a"), "3")

    def test_sin_elegir_nada_los_botones_que_necesitan_algo_estan_apagados(self):
        estados = self.dato("botones_sin_seleccion")
        for clave in ("abrir", "carpeta", "quitar", "restaurar", "copia", "borrar_copia"):
            self.assertEqual(estados[clave], "disabled", clave)
        for clave in ("vaciar", "borrar_todo"):
            self.assertEqual(estados[clave], "normal", clave)

    def test_al_elegir_un_documento_se_activa_lo_de_documento_pero_no_lo_de_version(self):
        estados = self.dato("botones_con_documento")
        for clave in ("abrir", "carpeta", "quitar"):
            self.assertEqual(estados[clave], "normal", clave)
        for clave in ("restaurar", "copia", "borrar_copia"):
            self.assertEqual(estados[clave], "disabled", clave)

    def test_al_elegir_un_documento_muestra_sus_versiones_con_lo_que_se_hizo(self):
        self.assertEqual(self.dato("versiones_de_a"), ["Editar", "Herramienta: Comprimir", "Rotar"])

    def test_dice_cuantas_copias_hay_guardadas(self):
        self.assertTrue(self.dato("uso_texto").startswith("Copias guardadas: 4"), self.dato("uso_texto"))

    def test_muestra_el_trabajo_sin_guardar_a_la_vista(self):
        self.assertIs(self.dato("banner_visible"), True)
        self.assertEqual(self.dato("filas_trabajo"), ["sin_guardar_w.pdf"])

    # ---- restaurar
    def test_restaurar_pregunta_antes_y_si_se_dice_que_no_no_toca_nada(self):
        self.assertIs(self.dato("restaurar_dijo_no_se_toco"), True)

    def test_restaurar_devuelve_la_version_elegida_y_nombra_el_archivo_en_la_pregunta(self):
        self.assertIs(self.dato("restaurar_dejo_la_version"), True)
        self.assertIn("informe_a.pdf", self.dato("restaurar_pregunta"))

    def test_restaurar_guarda_antes_lo_que_habia_para_poder_deshacer(self):
        self.assertEqual(self.dato("versiones_tras_restaurar"), 4)
        self.assertEqual(self.dato("versiones_listadas_tras_restaurar"), 4)
        self.assertTrue(self.dato("motivo_del_respaldo").startswith("Antes de restaurar"))

    def test_no_restaura_un_archivo_que_esta_abierto_en_el_editor_y_avisa(self):
        self.assertIs(self.dato("restaurar_con_editor_abierto_no_toca"), True)
        llamadas = self.dato("restaurar_con_editor_abierto_avisa")
        self.assertIn("showinfo", llamadas)
        self.assertNotIn("askyesno", llamadas)

    def test_guardar_una_copia_en_otro_sitio_no_toca_el_archivo_actual(self):
        self.assertIs(self.dato("copia_en_otro_sitio_existe"), True)
        self.assertIs(self.dato("el_actual_no_cambio_al_copiar"), True)

    def test_borrar_una_copia(self):
        self.assertIs(self.dato("borrar_una_copia"), True)

    # ---- documentos
    def test_abrir_en_el_editor_desde_la_lista(self):
        self.assertEqual(self.dato("abrir_en_el_editor"), ["solo_reciente_b.pdf", 3])

    def test_el_boton_principal_de_la_ventana_abre_lo_elegido(self):
        self.assertEqual(self.dato("texto_del_boton_principal"), "✎  Abrir en el editor")
        self.assertEqual(self.dato("boton_principal_abre"), "solo_reciente_b.pdf")

    def test_mostrar_carpeta_abre_la_carpeta_del_documento(self):
        self.assertEqual(self.dato("mostrar_carpeta"), ["solo_reciente_b.pdf"])

    def test_quitar_de_la_lista_no_borra_las_copias(self):
        self.assertIs(self.dato("tras_quitar"), False)
        self.assertIs(self.dato("tras_quitar_las_copias_siguen"), True)

    def test_vaciar_la_lista_pregunta_y_no_borra_copias(self):
        self.assertIs(self.dato("vaciar_dijo_no"), True)
        self.assertIs(self.dato("vaciar_lista"), True)
        self.assertIs(self.dato("vaciar_lista_no_borra_copias"), True)

    # ---- trabajo sin guardar
    def test_recuperar_abre_el_editor_con_los_cambios_y_cambia_de_pestana(self):
        self.assertEqual(self.dato("recuperar_trabajo"), ["sin_guardar_w.pdf", 2, 3])

    def test_al_cerrar_el_documento_recuperado_ya_no_queda_pendiente(self):
        self.assertIs(self.dato("cerrar_quita_la_ranura"), True)
        self.assertIs(self.dato("banner_se_oculta"), True)

    def test_descartar_pregunta_antes_y_si_se_dice_que_no_lo_conserva(self):
        self.assertIs(self.dato("descartar_dijo_no"), True)

    def test_descartar_quita_el_trabajo_sin_guardar(self):
        self.assertIs(self.dato("descartar_trabajo"), True)

    # ---- ajustes
    def test_los_ajustes_se_guardan(self):
        self.assertIs(self.dato("ajuste_copias_guardado"), False)
        self.assertEqual(self.dato("ajustes_numeros_guardados"), [2, 7, 500])

    def test_bajar_las_copias_por_archivo_borra_de_una_vez_las_que_sobran(self):
        self.assertEqual(self.dato("bajar_el_limite_se_aplica_ya"), 2)

    def test_un_valor_que_no_es_numero_no_se_guarda_y_el_campo_vuelve_al_valor_valido(self):
        self.assertEqual(self.dato("ajuste_absurdo_no_se_guarda"), 7)
        self.assertEqual(self.dato("ajuste_absurdo_vuelve_al_valor"), "7")

    def test_con_recordar_apagado_no_se_anota(self):
        self.assertIs(self.dato("recordar_apagado_no_anota"), True)

    def test_borrar_todas_las_copias_pregunta_primero(self):
        self.assertIs(self.dato("borrar_todo_dijo_no"), True)
        self.assertIs(self.dato("borrar_todo"), True)
        self.assertTrue(self.dato("uso_tras_borrar").startswith("Copias guardadas: 0"))

    def test_no_se_corta_ningun_texto(self):
        self.assertEqual(self.dato("textos_cortados"), [])


# ====================================================================================== el editor
@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class ElEditorGuardaSuTrabajo(Escenario):
    ESCENARIO = "editor"

    def test_abrir_un_documento_en_el_editor_lo_anota_en_recientes(self):
        self.assertEqual(self.dato("abrir_anota_en_recientes"), [["doc.pdf", "Editar"]])

    def test_cada_cambio_guarda_la_ranura_de_ese_documento(self):
        self.assertEqual(self.dato("al_editar_guarda_ranura"), [["doc.pdf", 1]])

    def test_si_se_deshace_todo_ya_no_hay_nada_que_recuperar(self):
        self.assertIs(self.dato("al_deshacer_todo_se_quita"), True)

    def test_al_cerrar_el_documento_se_quita(self):
        self.assertIs(self.dato("al_cerrar_se_quita"), True)

    def test_al_guardar_se_quita_aunque_se_guarde_con_otro_nombre(self):
        self.assertIs(self.dato("al_guardar_se_quita"), True)

    def test_abrir_otro_documento_aceptando_perder_los_cambios_descarta_lo_pendiente_del_anterior(self):
        self.assertIs(self.dato("abrir_otro_descarta_lo_del_anterior"), True)

    def test_reabrir_el_mismo_documento_aceptando_perder_los_cambios_conserva_lo_pendiente(self):
        self.assertEqual(self.dato("reabrir_el_mismo_conserva_lo_pendiente"), [["doc.pdf", 1]])

    def test_salir_aceptando_perder_los_cambios_deja_la_ranura_como_segunda_oportunidad(self):
        self.assertEqual(self.dato("salir_con_cambios_deja_la_ranura"), ["doc.pdf"])

    def test_salir_con_el_editor_sin_cambios_no_borra_lo_que_se_dejo_pendiente_ni_del_mismo_documento(self):
        self.assertEqual(self.dato("salir_sin_cambios_no_toca_lo_pendiente_de_otro"), ["doc.pdf", "pendiente.pdf"])


# ====================================================================================== con la ventana más pequeña
@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class ConLaVentanaMasPequena(Escenario):
    """El programa no deja achicar la ventana por debajo de 900×600: ahí la pestaña tiene que seguir siendo usable
    (lo vio una captura de pantalla: con «Trabajo sin guardar» a la vista las listas se quedaban en cero filas)."""
    ESCENARIO = "minimo"

    def _usable(self, clave):
        m = self.dato(clave)
        self.assertTrue(m, clave)
        self.assertGreaterEqual(m["docs_alto"], 80, f"la lista de documentos casi no se ve ({m})")
        self.assertGreaterEqual(m["versiones_alto"], 80, f"la lista de versiones casi no se ve ({m})")
        self.assertEqual(m["recortados"], [], f"hay botones o campos que no caben ({m})")

    def test_con_trabajo_sin_guardar_a_la_vista_las_listas_siguen_usables(self):
        self.assertIs(self.dato("con_banner")["banner"], True, "la prueba necesita el aviso de trabajo sin guardar a la vista")
        self._usable("con_banner")

    def test_con_un_documento_elegido_tampoco_se_recorta_nada(self):
        self._usable("con_banner_y_documento_elegido")

    def test_sin_trabajo_pendiente_las_listas_siguen_usables(self):
        self.assertIs(self.dato("sin_banner")["banner"], False)
        self._usable("sin_banner")

    def test_los_ajustes_empiezan_plegados_y_el_espacio_usado_sigue_a_la_vista(self):
        self.assertIs(self.dato("ajustes_a_la_vista_por_defecto"), False)
        self.assertIs(self.dato("uso_siempre_visible"), True)

    def test_el_boton_de_ajustes_los_abre_y_los_cierra(self):
        self.assertIs(self.dato("ajustes_tras_abrirlos"), True)
        self.assertEqual(self.dato("campos_de_ajustes_visibles"), [True, True, True])
        self.assertIs(self.dato("ajustes_tras_cerrarlos"), False)


# ====================================================================================== lo que se anota al terminar
@unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")
class AlTerminarUnTrabajo(Escenario):
    ESCENARIO = "terminar"

    def test_anota_lo_que_se_creo_con_el_nombre_de_la_operacion(self):
        self.assertEqual(self.dato("recientes_tras_rotar"),
                         [["salida_0.pdf", "Rotar"], ["salida_1.pdf", "Rotar"], ["salida_2.pdf", "Rotar"]])

    def test_un_trabajo_con_muchas_salidas_no_inunda_la_lista(self):
        self.assertEqual(self.dato("tras_dividir_en_15_solo_anota_algunas"), 10)

    def test_un_trabajo_cancelado_o_con_error_no_anota(self):
        self.assertIs(self.dato("cancelado_o_con_error_no_anota"), True)

    def test_lo_que_no_existe_no_se_anota(self):
        self.assertIs(self.dato("un_archivo_que_no_existe_no_se_anota"), True)

    def test_el_resultado_de_censurar_si_aparece_porque_solo_la_copia_del_original_se_evita(self):
        self.assertEqual(self.dato("censurar_si_aparece_en_recientes"), [["salida_0.pdf", "Herramienta: Censurar"]])


if __name__ == "__main__":
    unittest.main()
