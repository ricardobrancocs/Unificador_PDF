"""La copia de seguridad antes de reemplazar, enganchada al motor (reemplazar_archivo y los trabajos reales).

Reglas que se prueban aquí (el almacén en sí está en test_almacen.py):
  * Si un archivo existente se va a reemplazar, antes se guarda una versión; si no existía, no se guarda nada.
  * «Censurar» y «Tapar» del editor NUNCA dejan copia de lo que había: sería guardar justo lo que se quiso ocultar.
  * Si la copia no se puede hacer, el trabajo del usuario sigue y se le avisa; nunca al revés.
  * Cada hilo con su propio contexto (el motor corre en un hilo aparte, Lotes en procesos).

Uso:  python -W error -m unittest discover -s pruebas_recuperacion -v   (desde la carpeta del código)
"""
import os
import shutil
import sys
import tempfile
import threading
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
if CODIGO not in sys.path:
    sys.path.insert(0, CODIGO)
import pymupdf  # noqa: E402
import motor_pdf as m  # noqa: E402
import recuperacion_pdf as r  # noqa: E402


class TrabajoFalso:
    """Lo mínimo de Trabajo para ver los avisos."""

    def __init__(self):
        self.avisos = []

    def log(self, texto, nivel="info"):
        self.avisos.append((nivel, texto))


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="enganche_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.carpeta = os.path.join(self.dir, "almacen")
        anterior = os.environ.get(r.VARIABLE_CARPETA)
        os.environ[r.VARIABLE_CARPETA] = self.carpeta

        def restaurar():
            if anterior is None:
                os.environ.pop(r.VARIABLE_CARPETA, None)
            else:
                os.environ[r.VARIABLE_CARPETA] = anterior
        self.addCleanup(restaurar)
        self.al = r.Almacen(self.carpeta)           # otra instancia sobre la misma carpeta: lee lo que dejó el motor

    def pdf(self, nombre, texto="Cliente: Juan Perez Lopez", sub="docs"):
        carpeta = os.path.join(self.dir, sub)
        os.makedirs(carpeta, exist_ok=True)
        ruta = os.path.join(carpeta, nombre)
        doc = pymupdf.open()
        p = doc.new_page(width=300, height=200)
        p.insert_text((30, 60), texto, fontsize=12)
        doc.save(ruta)
        doc.close()
        return ruta

    def bytes_de(self, ruta):
        with open(ruta, "rb") as f:
            return f.read()

    def escribir(self, nombre, contenido, sub="docs"):
        carpeta = os.path.join(self.dir, sub)
        os.makedirs(carpeta, exist_ok=True)
        ruta = os.path.join(carpeta, nombre)
        with open(ruta, "wb") as f:
            f.write(contenido)
        return ruta

    def trabajo(self):
        return m.Trabajo(lambda ev: None, threading.Event())


# =============================================================================================== reemplazar_archivo
class ReemplazarArchivo(Base):
    def test_guarda_lo_que_habia_antes_de_reemplazarlo(self):
        destino = self.escribir("informe.pdf", b"%PDF viejo")
        tmp = self.escribir("informe.pdf.tmp", b"%PDF nuevo")
        m.reemplazar_archivo(tmp, destino)
        self.assertEqual(self.bytes_de(destino), b"%PDF nuevo")
        versiones = self.al.versiones(destino)
        self.assertEqual(len(versiones), 1)
        self.assertEqual(self.bytes_de(self.al.ruta_de_version(versiones[0]["id"])), b"%PDF viejo")

    def test_si_el_destino_no_existia_no_guarda_nada(self):
        tmp = self.escribir("nuevo.pdf.tmp", b"%PDF nuevo")
        destino = os.path.join(self.dir, "docs", "nuevo.pdf")
        m.reemplazar_archivo(tmp, destino)
        self.assertEqual(self.bytes_de(destino), b"%PDF nuevo")
        self.assertEqual(self.al.versiones(), [])

    def test_reemplazar_por_algo_identico_no_duplica_la_copia(self):
        destino = self.escribir("informe.pdf", b"%PDF uno")
        m.reemplazar_archivo(self.escribir("a.tmp", b"%PDF dos"), destino)
        m.reemplazar_archivo(self.escribir("b.tmp", b"%PDF dos"), destino)      # guarda «dos» (lo último guardado era «uno»)
        m.reemplazar_archivo(self.escribir("c.tmp", b"%PDF dos"), destino)
        self.assertEqual(len(self.al.versiones(destino)), 2)                      # «uno» y «dos»; la tercera no repite «dos»

    def test_sin_copia_de_seguridad_no_guarda_nada(self):
        destino = self.escribir("informe.pdf", b"%PDF viejo")
        with m.sin_copia_de_seguridad():
            m.reemplazar_archivo(self.escribir("x.tmp", b"%PDF nuevo"), destino)
        self.assertEqual(self.bytes_de(destino), b"%PDF nuevo")
        self.assertEqual(self.al.versiones(), [])

    def test_sin_copia_anidado_y_al_salir_vuelve_a_copiar(self):
        destino = self.escribir("informe.pdf", b"%PDF uno")
        with m.sin_copia_de_seguridad():
            with m.sin_copia_de_seguridad():
                pass
            m.reemplazar_archivo(self.escribir("a.tmp", b"%PDF dos"), destino)      # sigue dentro del bloque externo
        self.assertEqual(self.al.versiones(), [])
        m.reemplazar_archivo(self.escribir("b.tmp", b"%PDF tres"), destino)          # ya fuera: sí copia «dos»
        self.assertEqual(len(self.al.versiones(destino)), 1)

    def test_sin_copia_vuelve_a_la_normalidad_aunque_haya_un_error(self):
        destino = self.escribir("informe.pdf", b"%PDF uno")
        with self.assertRaises(RuntimeError):
            with m.sin_copia_de_seguridad():
                raise RuntimeError("falló algo")
        m.reemplazar_archivo(self.escribir("a.tmp", b"%PDF dos"), destino)
        self.assertEqual(len(self.al.versiones(destino)), 1)

    def test_el_contexto_de_un_hilo_no_afecta_a_otro(self):
        a = self.escribir("a.pdf", b"%PDF a viejo")
        b = self.escribir("b.pdf", b"%PDF b viejo")
        dentro, puede_seguir, errores = threading.Event(), threading.Event(), []

        def hilo_sin_copia():
            try:
                with m.sin_copia_de_seguridad():
                    dentro.set()
                    puede_seguir.wait(10)
                    m.reemplazar_archivo(self.escribir("a.tmp", b"%PDF a nuevo"), a)
            except Exception as e:                          # pragma: no cover
                errores.append(e)
        h = threading.Thread(target=hilo_sin_copia)
        h.start()
        self.assertTrue(dentro.wait(10))
        m.reemplazar_archivo(self.escribir("b.tmp", b"%PDF b nuevo"), b)     # este hilo NO está en «sin copia»
        puede_seguir.set()
        h.join()
        self.assertEqual(errores, [])
        self.assertEqual(len(self.al.versiones(b)), 1)
        self.assertEqual(self.al.versiones(a), [])

    def test_el_motivo_se_anota_con_cada_copia(self):
        destino = self.escribir("informe.pdf", b"%PDF uno")
        with m.motivo_de_copia("Unir"):
            m.reemplazar_archivo(self.escribir("a.tmp", b"%PDF dos"), destino)
        self.assertEqual(self.al.versiones(destino)[0]["motivo"], "Unir")

    def test_sin_motivo_pone_uno_generico(self):
        destino = self.escribir("informe.pdf", b"%PDF uno")
        m.reemplazar_archivo(self.escribir("a.tmp", b"%PDF dos"), destino)
        self.assertEqual(self.al.versiones(destino)[0]["motivo"], "Reemplazado")

    def test_con_las_copias_apagadas_reemplaza_igual_y_no_molesta_con_avisos(self):
        self.al.guardar_ajustes({"copias": False})
        trabajo = TrabajoFalso()
        destino = self.escribir("informe.pdf", b"%PDF uno")
        with m.motivo_de_copia("Unir", trabajo):
            m.reemplazar_archivo(self.escribir("a.tmp", b"%PDF dos"), destino)
        self.assertEqual(self.bytes_de(destino), b"%PDF dos")
        self.assertEqual(self.al.versiones(), [])
        self.assertEqual(trabajo.avisos, [])            # apagarlo fue una decisión suya: no hace falta recordárselo cada vez

    def test_si_el_almacen_no_se_puede_usar_el_trabajo_sigue_y_se_avisa(self):
        bloqueo = self.escribir("es_un_archivo", b"x")
        os.environ[r.VARIABLE_CARPETA] = os.path.join(bloqueo, "almacen")        # imposible crear una carpeta ahí
        trabajo = TrabajoFalso()
        destino = self.escribir("informe.pdf", b"%PDF uno")
        with m.motivo_de_copia("Unir", trabajo):
            m.reemplazar_archivo(self.escribir("a.tmp", b"%PDF dos"), destino)
        self.assertEqual(self.bytes_de(destino), b"%PDF dos")                     # lo importante se hizo
        self.assertEqual(len(trabajo.avisos), 1)
        nivel, texto = trabajo.avisos[0]
        self.assertEqual(nivel, "aviso")
        self.assertIn("copia de seguridad", texto)
        self.assertIn("informe.pdf", texto)

    def test_un_archivo_demasiado_grande_se_reemplaza_y_se_avisa_que_no_tiene_copia(self):
        self.al.guardar_ajustes({"max_mb_archivo": 1})
        trabajo = TrabajoFalso()
        destino = self.escribir("grande.pdf", b"x" * (1024 * 1024 + 5))
        with m.motivo_de_copia("Unir", trabajo):
            m.reemplazar_archivo(self.escribir("a.tmp", b"%PDF pequeno"), destino)
        self.assertEqual(self.bytes_de(destino), b"%PDF pequeno")
        self.assertEqual(self.al.versiones(), [])
        self.assertEqual(len(trabajo.avisos), 1)
        self.assertIn("grande", trabajo.avisos[0][1])

    def test_el_aviso_no_sale_cuando_la_copia_se_omite_por_ser_igual(self):
        destino = self.escribir("informe.pdf", b"%PDF uno")
        self.al.guardar_version(destino, "antes")
        trabajo = TrabajoFalso()
        with m.motivo_de_copia("Unir", trabajo):
            m.reemplazar_archivo(self.escribir("a.tmp", b"%PDF dos"), destino)
        self.assertEqual(trabajo.avisos, [])

    def test_si_reemplazar_falla_por_estar_abierto_no_queda_una_copia_de_mas_al_reintentar(self):
        destino = self.escribir("informe.pdf", b"%PDF uno")
        original = os.replace
        llamadas = []

        def falla_siempre(a, b):
            llamadas.append((a, b))
            raise PermissionError("abierto")
        os.replace = falla_siempre
        tiempo = m.time.sleep
        m.time.sleep = lambda s: None                    # sin esperar los reintentos
        try:
            tmp = self.escribir("a.tmp", b"%PDF dos")
            with self.assertRaises(PermissionError):
                m.reemplazar_archivo(tmp, destino)
            with self.assertRaises(PermissionError):
                m.reemplazar_archivo(self.escribir("b.tmp", b"%PDF dos"), destino)
        finally:
            os.replace = original
            m.time.sleep = tiempo
        self.assertEqual(self.bytes_de(destino), b"%PDF uno")
        self.assertEqual(len(self.al.versiones(destino)), 1)                    # la misma copia, no dos


# =============================================================================================== trabajos reales
class TrabajosReales(Base):
    def correr(self, opciones):
        trabajo = self.trabajo()
        m.ejecutar_trabajo(opciones, trabajo)
        self.assertEqual(trabajo.errores, [])
        return trabajo

    def test_rotar_guardando_encima_de_un_resultado_anterior_deja_la_copia_con_su_motivo(self):
        ruta = self.pdf("entrada.pdf")
        carpeta = os.path.join(self.dir, "salida")
        os.makedirs(carpeta)
        base = {"accion": "rotar", "rutas": [ruta], "destino": carpeta, "cuales": "todas", "reemplazar": True}
        self.correr({**base, "angulo": 90})
        self.assertEqual(self.al.versiones(), [])                               # la primera vez no había nada que reemplazar
        salida = os.path.join(carpeta, "entrada_rotado.pdf")
        antes = self.bytes_de(salida)
        self.correr({**base, "angulo": 180})
        versiones = self.al.versiones(salida)
        self.assertEqual(len(versiones), 1)
        self.assertEqual(versiones[0]["motivo"], "Rotar")
        self.assertEqual(self.bytes_de(self.al.ruta_de_version(versiones[0]["id"])), antes)
        self.assertNotEqual(self.bytes_de(salida), antes)

    def test_comprimir_reemplazando_deja_copia_y_dice_que_herramienta_fue(self):
        carpeta = os.path.join(self.dir, "salida")
        os.makedirs(carpeta)
        ruta = self.pdf("doc.pdf", "primera version")
        base = {"accion": "herramienta", "herramienta": "comprimir", "rutas": [ruta], "destino": carpeta, "reemplazar": True}
        self.correr(base)
        salida = os.path.join(carpeta, "doc_comprimido.pdf")
        antes = self.bytes_de(salida)
        ruta = self.pdf("doc.pdf", "segunda version distinta")
        self.correr({**base, "rutas": [ruta]})
        versiones = self.al.versiones(salida)
        self.assertEqual(len(versiones), 1)
        self.assertIn("Comprimir", versiones[0]["motivo"])
        self.assertEqual(self.bytes_de(self.al.ruta_de_version(versiones[0]["id"])), antes)

    def test_editar_sobre_el_mismo_archivo_guarda_la_version_anterior(self):
        ruta = self.pdf("contrato.pdf", "Texto original")
        original = self.bytes_de(ruta)
        e = {"tipo": "texto", "pagina": 0, "rect": (30, 100, 200, 130), "texto": "agregado", "color": (0, 0, 0)}
        self.correr({"accion": "editar", "ruta": ruta, "ediciones": [e], "destino": ruta})
        self.assertNotEqual(self.bytes_de(ruta), original)
        versiones = self.al.versiones(ruta)
        self.assertEqual(len(versiones), 1)
        self.assertEqual(versiones[0]["motivo"], "Editar")
        self.assertEqual(self.bytes_de(self.al.ruta_de_version(versiones[0]["id"])), original)
        # y se puede volver atrás
        self.al.restaurar(versiones[0]["id"])
        self.assertEqual(self.bytes_de(ruta), original)

    def test_vista_previa_no_llena_el_almacen_de_archivos_de_trabajo(self):
        """«Reparar» guarda con reemplazar_archivo también en la vista previa: ese archivo es de trabajo, no del usuario."""
        previa = os.path.join(self.dir, "previa.pdf")
        for texto in ("primera", "segunda distinta"):
            ruta = self.pdf("doc.pdf", texto)
            m.vista_previa_herramienta({"herramienta": "reparar", "rutas": [ruta], "destino": self.dir, "reemplazar": False},
                                       previa)
        self.assertTrue(os.path.isfile(previa))
        self.assertEqual(self.al.versiones(), [])

    def test_si_la_copia_falla_con_cualquier_error_el_reemplazo_se_hace_y_se_avisa(self):
        original = r.almacen

        def rota(*a, **k):
            raise RuntimeError("fallo inesperado del almacén")
        r.almacen = rota
        try:
            trabajo = TrabajoFalso()
            destino = self.escribir("informe.pdf", b"%PDF uno")
            with m.motivo_de_copia("Unir", trabajo):
                m.reemplazar_archivo(self.escribir("a.tmp", b"%PDF dos"), destino)
        finally:
            r.almacen = original
        self.assertEqual(self.bytes_de(destino), b"%PDF dos")
        self.assertEqual(len(trabajo.avisos), 1)
        self.assertIn("copia de seguridad", trabajo.avisos[0][1])


# =============================================================================================== lo que nunca se copia
class LoQueSeTapaNoSeGuarda(Base):
    """Censurar y Tapar existen para que cierto texto desaparezca: no se puede dejar una copia con ese texto."""

    def test_censurar_reemplazando_un_resultado_anterior_no_deja_copia(self):
        carpeta = os.path.join(self.dir, "salida")
        os.makedirs(carpeta)
        ruta = self.pdf("doc.pdf", "Cliente: Juan Perez Lopez")
        base = {"accion": "herramienta", "herramienta": "censurar", "rutas": [ruta], "terminos": "Perez", "patrones": [],
                "metadatos": False, "destino": carpeta, "reemplazar": True}
        for _ in range(2):
            trabajo = self.trabajo()
            m.ejecutar_trabajo(base, trabajo)
            self.assertEqual(trabajo.errores, [])
            ruta = self.pdf("doc.pdf", "Cliente: Juan Perez Lopez y su telefono")      # entrada distinta → salida distinta
            base["rutas"] = [ruta]
        self.assertTrue(os.path.isfile(os.path.join(carpeta, "doc_censurado.pdf")))
        self.assertEqual(self.al.versiones(), [])
        self.assertEqual(self.al.uso_bytes(), 0)

    def test_censurar_directo_con_ejecutar_herramienta_tampoco_deja_copia(self):
        carpeta = os.path.join(self.dir, "salida")
        os.makedirs(carpeta)
        opciones = {"herramienta": "censurar", "rutas": [self.pdf("doc.pdf")], "terminos": "Perez", "patrones": [],
                    "metadatos": False, "destino": carpeta, "reemplazar": True}
        m.ejecutar_herramienta(opciones, self.trabajo())
        opciones["rutas"] = [self.pdf("doc.pdf", "Cliente: Ana Perez Soto")]
        m.ejecutar_herramienta(opciones, self.trabajo())
        self.assertEqual(self.al.versiones(), [])

    def test_otra_herramienta_en_la_misma_situacion_si_deja_copia(self):
        """El control del caso anterior: lo único que cambia es la herramienta."""
        carpeta = os.path.join(self.dir, "salida")
        os.makedirs(carpeta)
        opciones = {"herramienta": "comprimir", "rutas": [self.pdf("doc.pdf")], "destino": carpeta, "reemplazar": True}
        m.ejecutar_herramienta(opciones, self.trabajo())
        opciones["rutas"] = [self.pdf("doc.pdf", "Cliente: Ana Perez Soto")]
        m.ejecutar_herramienta(opciones, self.trabajo())
        self.assertEqual(len(self.al.versiones()), 1)

    def zona(self, ruta):
        return tuple(pymupdf.open(ruta)[0].search_for("Perez")[0])

    def test_tapar_del_editor_sobre_el_mismo_archivo_no_deja_copia_con_el_texto(self):
        ruta = self.pdf("contrato.pdf")
        e = {"tipo": "tapar", "pagina": 0, "rect": self.zona(ruta), "color": (0, 0, 0)}
        m.aplicar_ediciones(ruta, [e], ruta)
        self.assertNotIn("Perez", pymupdf.open(ruta)[0].get_text())
        self.assertEqual(self.al.versiones(), [])
        self.assertEqual(self.al.uso_bytes(), 0)

    def test_tapar_mezclado_con_otras_ediciones_tampoco_deja_copia(self):
        ruta = self.pdf("contrato.pdf")
        ediciones = [{"tipo": "texto", "pagina": 0, "rect": (30, 100, 200, 130), "texto": "nota", "color": (0, 0, 0)},
                     {"tipo": "tapar", "pagina": 0, "rect": self.zona(ruta), "color": (0, 0, 0)}]
        m.aplicar_ediciones(ruta, ediciones, ruta)
        self.assertEqual(self.al.versiones(), [])

    def test_por_el_trabajo_completo_de_editar_tambien(self):
        ruta = self.pdf("contrato.pdf")
        e = {"tipo": "tapar", "pagina": 0, "rect": self.zona(ruta), "color": (1, 1, 1), "relleno": (1, 1, 1)}
        m.ejecutar_trabajo({"accion": "editar", "ruta": ruta, "ediciones": [e], "destino": ruta}, self.trabajo())
        self.assertEqual(self.al.versiones(), [])

    def test_editar_sin_tapar_si_deja_copia(self):
        ruta = self.pdf("contrato.pdf")
        e = {"tipo": "texto", "pagina": 0, "rect": (30, 100, 200, 130), "texto": "nota", "color": (0, 0, 0)}
        m.aplicar_ediciones(ruta, [e], ruta)
        self.assertEqual(len(self.al.versiones(ruta)), 1)

    def test_cambiar_texto_si_deja_copia_porque_es_corregir_y_no_ocultar(self):
        ruta = self.pdf("contrato.pdf")
        e = {"tipo": "cambiar", "pagina": 0, "rect": self.zona(ruta), "texto": "Nombre", "color": (0, 0, 0)}
        m.aplicar_ediciones(ruta, [e], ruta)
        self.assertEqual(len(self.al.versiones(ruta)), 1)

    def test_al_terminar_una_exclusion_las_demas_operaciones_vuelven_a_copiar(self):
        carpeta = os.path.join(self.dir, "salida")
        os.makedirs(carpeta)
        ruta = self.pdf("contrato.pdf")
        m.aplicar_ediciones(ruta, [{"tipo": "tapar", "pagina": 0, "rect": self.zona(ruta), "color": (0, 0, 0)}], ruta)
        otra = self.pdf("otro.pdf")
        m.aplicar_ediciones(otra, [{"tipo": "texto", "pagina": 0, "rect": (30, 100, 200, 130), "texto": "x",
                                    "color": (0, 0, 0)}], otra)
        self.assertEqual(len(self.al.versiones(otra)), 1)
        self.assertEqual(self.al.versiones(ruta), [])


if __name__ == "__main__":
    unittest.main()
