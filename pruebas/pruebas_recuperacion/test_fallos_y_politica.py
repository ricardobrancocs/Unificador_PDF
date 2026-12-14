"""Avisos visibles cuando falla una copia de seguridad y política configurable (4.2.1, prioridades 1 y 2).

Reglas que se prueban:
  * Una copia que no se pudo hacer (archivo demasiado grande o error de disco) queda anotada en un registro de la
    sesión que la interfaz muestra; antes solo quedaba una línea en el registro técnico.
  * Copias desactivadas por el usuario, «ya existe una igual» o «no había archivo» NO son fallos.
  * El trabajo sin guardar que no se pudo guardar también es un fallo visible (una sola entrada aunque se repita).
  * Ajuste si_falla_copia: continuar (por defecto) | preguntar | detener. Con «detener» el original queda intacto y el
    temporal se borra; con «preguntar» se consulta UNA vez por operación; sin quien responda se comporta como «detener».

Uso:  python -W error -m unittest discover -s pruebas_recuperacion -v   (desde la carpeta del código)
"""
import os
import shutil
import sys
import tempfile
import unittest
import uuid

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
if CODIGO not in sys.path:
    sys.path.insert(0, CODIGO)
import motor_pdf as m  # noqa: E402
import recuperacion_pdf as r  # noqa: E402

MB = 1024 * 1024


class TrabajoFalso:
    def __init__(self, decidir=None):
        self.avisos = []
        self.decisiones = []
        if decidir is not None:
            self.decidir_sin_copia = lambda nombre, texto: (self.decisiones.append((nombre, texto)), decidir)[1]

    def log(self, texto, nivel="info"):
        self.avisos.append((nivel, texto))


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="fallos_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.carpeta = os.path.join(self.dir, "almacen")
        anterior = os.environ.get(r.VARIABLE_CARPETA)
        os.environ[r.VARIABLE_CARPETA] = self.carpeta
        r._instancias.clear()

        def restaurar():
            r._instancias.clear()
            if anterior is None:
                os.environ.pop(r.VARIABLE_CARPETA, None)
            else:
                os.environ[r.VARIABLE_CARPETA] = anterior
        self.addCleanup(restaurar)
        self.al = r.almacen()

    def archivo(self, nombre, contenido=b"%PDF-1.7 version vieja", sub="docs"):
        carpeta = os.path.join(self.dir, sub)
        os.makedirs(carpeta, exist_ok=True)
        ruta = os.path.join(carpeta, nombre)
        with open(ruta, "wb") as f:
            f.write(contenido)
        return ruta

    def temporal(self, contenido=b"%PDF-1.7 version nueva"):
        # nombre único aunque dos hilos lo pidan a la vez (antes salía de contar los archivos de la carpeta: dos hilos
        # recibían el mismo nombre y la prueba por hilos fallaba ~5 % de las veces sin que el programa tuviera ningún error)
        ruta = os.path.join(self.dir, f"tmp_{uuid.uuid4().hex[:10]}.pdf")
        with open(ruta, "wb") as f:
            f.write(contenido)
        return ruta

    def leer(self, ruta):
        with open(ruta, "rb") as f:
            return f.read()

    def hacer_que_falle_por_tamano(self):
        self.al.guardar_ajustes({"max_mb_archivo": 1})
        return b"X" * (2 * MB)

    def bloquear(self, nombre):
        """Pone un ARCHIVO normal donde el almacén necesita una carpeta: crear allí da error (también como root)."""
        os.makedirs(self.carpeta, exist_ok=True)
        destino = os.path.join(self.carpeta, nombre)
        shutil.rmtree(destino, ignore_errors=True)
        with open(destino, "wb") as f:
            f.write(b"x")

    def hacer_que_falle_el_disco(self):
        self.bloquear("versiones")


class AjusteSiFallaLaCopia(Base):
    def test_por_defecto_es_continuar(self):
        self.assertEqual(self.al.ajustes()["si_falla_copia"], "continuar")

    def test_se_puede_cambiar_y_se_conserva(self):
        for valor in ("detener", "preguntar", "continuar"):
            self.al.guardar_ajustes({"si_falla_copia": valor})
            self.assertEqual(r.Almacen(self.carpeta).ajustes()["si_falla_copia"], valor)

    def test_un_valor_absurdo_vuelve_a_continuar(self):
        for basura in ("borrar todo", "", None, 7, True, ["detener"]):
            self.al.guardar_ajustes({"si_falla_copia": basura})
            self.assertEqual(self.al.ajustes()["si_falla_copia"], "continuar", basura)

    def test_un_ajuste_nuevo_no_rompe_los_otros(self):
        self.al.guardar_ajustes({"si_falla_copia": "detener", "max_versiones": 9})
        a = self.al.ajustes()
        self.assertEqual((a["si_falla_copia"], a["max_versiones"], a["copias"]), ("detener", 9, True))


class RegistroDeFallos(Base):
    def test_archivo_demasiado_grande_queda_registrado(self):
        ruta = self.archivo("grande.pdf", self.hacer_que_falle_por_tamano())
        self.assertIsNone(self.al.guardar_version(ruta, "Prueba"))
        fallos = self.al.fallos()
        self.assertEqual(len(fallos), 1)
        f = fallos[0]
        self.assertEqual((f["tipo"], f["codigo"], f["nombre"]), ("copia", "grande", "grande.pdf"))
        self.assertIn("límite", f["texto"])
        self.assertFalse(f["visto"])
        self.assertEqual(f["veces"], 1)

    def test_error_de_disco_queda_registrado(self):
        ruta = self.archivo("x.pdf")
        self.hacer_que_falle_el_disco()
        self.assertIsNone(self.al.guardar_version(ruta, "Prueba"))
        self.assertEqual([f["codigo"] for f in self.al.fallos()], ["error"])

    def test_copias_apagadas_por_el_usuario_no_es_un_fallo(self):
        ruta = self.archivo("x.pdf")
        self.al.guardar_ajustes({"copias": False})
        self.al.guardar_version(ruta, "Prueba")
        self.assertEqual(self.al.fallos(), [])

    def test_ya_existe_una_igual_no_es_un_fallo(self):
        ruta = self.archivo("x.pdf")
        self.assertIsNotNone(self.al.guardar_version(ruta, "Uno"))
        self.assertIsNone(self.al.guardar_version(ruta, "Dos"))
        self.assertEqual(self.al.ultimo_codigo, "igual")
        self.assertEqual(self.al.fallos(), [])

    def test_sin_archivo_no_es_un_fallo(self):
        self.al.guardar_version(os.path.join(self.dir, "no_existe.pdf"), "Prueba")
        self.assertEqual(self.al.fallos(), [])

    def test_el_mismo_archivo_repetido_es_una_sola_entrada_con_contador(self):
        ruta = self.archivo("grande.pdf", self.hacer_que_falle_por_tamano())
        for _ in range(4):
            self.al.guardar_version(ruta, "Prueba")
        fallos = self.al.fallos()
        self.assertEqual(len(fallos), 1)
        self.assertEqual(fallos[0]["veces"], 4)

    def test_marcar_vistos_y_volver_a_fallar_reaparece(self):
        ruta = self.archivo("grande.pdf", self.hacer_que_falle_por_tamano())
        self.al.guardar_version(ruta, "Prueba")
        self.assertEqual(len(self.al.fallos_sin_ver()), 1)
        self.al.marcar_fallos_vistos()
        self.assertEqual(self.al.fallos_sin_ver(), [])
        self.assertEqual(len(self.al.fallos()), 1)                 # el historial de la sesión sigue
        self.al.guardar_version(ruta, "Prueba")
        self.assertEqual(len(self.al.fallos_sin_ver()), 1)

    def test_olvidar_los_fallos_vacia_el_registro(self):
        ruta = self.archivo("grande.pdf", self.hacer_que_falle_por_tamano())
        self.al.guardar_version(ruta, "Prueba")
        self.al.olvidar_fallos()
        self.assertEqual(self.al.fallos(), [])

    def test_el_registro_vive_solo_en_memoria_no_escribe_rutas_en_disco(self):
        ruta = self.archivo("secreto_confidencial.pdf", self.hacer_que_falle_por_tamano())
        self.al.guardar_version(ruta, "Prueba")
        self.assertEqual(len(self.al.fallos()), 1)
        for raiz, _, archivos in os.walk(self.carpeta):
            for a in archivos:
                with open(os.path.join(raiz, a), "rb") as f:
                    self.assertNotIn(b"secreto_confidencial", f.read(), os.path.join(raiz, a))
        self.assertEqual(r.Almacen(self.carpeta).fallos(), [])      # otra sesión parte limpia

    def test_el_registro_tiene_tope_para_no_crecer_sin_limite(self):
        self.al.guardar_ajustes({"max_mb_archivo": 1})
        grande = b"X" * (2 * MB)
        for i in range(r.MAX_FALLOS_RECORDADOS + 25):
            self.al.registrar_fallo("copia", os.path.join(self.dir, f"d{i}.pdf"), "grande", "texto")
        self.assertEqual(len(self.al.fallos()), r.MAX_FALLOS_RECORDADOS)
        self.assertEqual(self.al.fallos_total(), r.MAX_FALLOS_RECORDADOS + 25)
        self.assertEqual(grande[:1], b"X")

    def test_trabajo_sin_guardar_que_no_se_pudo_guardar_es_un_fallo_visible_una_sola_vez(self):
        ruta = self.archivo("editando.pdf")
        self.bloquear("trabajo")
        for _ in range(3):
            self.assertFalse(self.al.guardar_trabajo(ruta, [{"tipo": "texto"}], 0))
        fallos = [f for f in self.al.fallos() if f["tipo"] == "trabajo"]
        self.assertEqual(len(fallos), 1)
        self.assertEqual(fallos[0]["veces"], 3)
        self.assertIn("editando.pdf", fallos[0]["nombre"])


class PoliticaEnElMotor(Base):
    def reemplazar(self, destino, trabajo=None, contenido_nuevo=b"%PDF-1.7 version nueva"):
        tmp = self.temporal(contenido_nuevo)
        with m.motivo_de_copia("Prueba", trabajo):
            m.reemplazar_archivo(tmp, destino)
        return tmp

    def test_continuar_reemplaza_y_deja_aviso_visible(self):
        destino = self.archivo("a.pdf", self.hacer_que_falle_por_tamano())
        trabajo = TrabajoFalso()
        tmp = self.reemplazar(destino, trabajo)
        self.assertEqual(self.leer(destino), b"%PDF-1.7 version nueva")
        self.assertFalse(os.path.exists(tmp))
        self.assertEqual([f["codigo"] for f in self.al.fallos()], ["grande"])
        self.assertTrue(any("no se guardó copia" in t for _, t in trabajo.avisos))

    def test_el_aviso_dice_si_se_continuo_o_se_detuvo(self):
        grande = self.hacer_que_falle_por_tamano()
        a = self.archivo("sigue.pdf", grande)
        self.reemplazar(a)
        self.assertEqual(self.al.fallos()[0]["accion"], "continuo")
        self.al.guardar_ajustes({"si_falla_copia": "detener"})
        b = self.archivo("para.pdf", grande)
        with self.assertRaises(m.CopiaPreviaNoGuardada):
            self.reemplazar(b)
        por_nombre = {f["nombre"]: f["accion"] for f in self.al.fallos()}
        self.assertEqual(por_nombre, {"sigue.pdf": "continuo", "para.pdf": "detenido"})

    def test_un_fallo_recien_registrado_aun_no_tiene_accion_resuelta(self):
        ruta = self.archivo("x.pdf", self.hacer_que_falle_por_tamano())
        self.al.guardar_version(ruta, "Prueba")
        self.assertEqual(self.al.fallos()[0]["accion"], "pendiente")

    def test_continuar_tambien_deja_aviso_cuando_no_hay_trabajo(self):
        destino = self.archivo("a.pdf", self.hacer_que_falle_por_tamano())
        tmp = self.temporal()
        m.reemplazar_archivo(tmp, destino)
        self.assertEqual(len(self.al.fallos()), 1)

    def test_detener_no_toca_el_original_y_borra_el_temporal(self):
        original = self.hacer_que_falle_por_tamano()
        destino = self.archivo("a.pdf", original)
        self.al.guardar_ajustes({"si_falla_copia": "detener"})
        tmp = self.temporal()
        with self.assertRaises(m.CopiaPreviaNoGuardada) as c:
            with m.motivo_de_copia("Prueba", TrabajoFalso()):
                m.reemplazar_archivo(tmp, destino)
        self.assertEqual(self.leer(destino), original)
        self.assertFalse(os.path.exists(tmp))
        msg = str(c.exception)
        self.assertIn("a.pdf", msg)
        self.assertIn("límite", msg)                         # dice por qué
        self.assertIn("Ajustes", msg)                        # y cómo salir del paso
        self.assertEqual(len(self.al.fallos()), 1)

    def test_detener_con_error_de_disco_tambien_protege(self):
        original = b"%PDF-1.7 version vieja"
        destino = self.archivo("a.pdf", original)
        self.al.guardar_ajustes({"si_falla_copia": "detener"})
        self.hacer_que_falle_el_disco()
        tmp = self.temporal()
        with self.assertRaises(m.CopiaPreviaNoGuardada):
            m.reemplazar_archivo(tmp, destino)
        self.assertEqual(self.leer(destino), original)
        self.assertFalse(os.path.exists(tmp))
        self.assertEqual([f["codigo"] for f in self.al.fallos()], ["error"])

    def test_detener_no_afecta_a_archivos_nuevos(self):
        self.al.guardar_ajustes({"si_falla_copia": "detener", "max_mb_archivo": 1})
        destino = os.path.join(self.dir, "docs", "nuevo.pdf")
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        self.reemplazar(destino)
        self.assertEqual(self.leer(destino), b"%PDF-1.7 version nueva")
        self.assertEqual(self.al.fallos(), [])

    def test_detener_no_afecta_si_la_copia_se_hizo_bien(self):
        destino = self.archivo("a.pdf")
        self.al.guardar_ajustes({"si_falla_copia": "detener"})
        self.reemplazar(destino)
        self.assertEqual(self.leer(destino), b"%PDF-1.7 version nueva")
        self.assertEqual(len(self.al.versiones(destino)), 1)

    def test_detener_no_afecta_si_el_usuario_apago_las_copias(self):
        destino = self.archivo("a.pdf")
        self.al.guardar_ajustes({"si_falla_copia": "detener", "copias": False})
        self.reemplazar(destino)
        self.assertEqual(self.leer(destino), b"%PDF-1.7 version nueva")

    def test_detener_no_afecta_a_censurar_que_no_hace_copias(self):
        destino = self.archivo("a.pdf", self.hacer_que_falle_por_tamano())
        self.al.guardar_ajustes({"si_falla_copia": "detener"})
        tmp = self.temporal()
        with m.sin_copia_de_seguridad():
            m.reemplazar_archivo(tmp, destino)
        self.assertEqual(self.leer(destino), b"%PDF-1.7 version nueva")
        self.assertEqual(self.al.fallos(), [])

    def test_preguntar_consulta_una_sola_vez_por_operacion_y_se_acuerda(self):
        self.al.guardar_ajustes({"si_falla_copia": "preguntar"})
        grande = self.hacer_que_falle_por_tamano()
        destinos = [self.archivo(f"a{i}.pdf", grande) for i in range(3)]
        trabajo = TrabajoFalso(decidir="continuar")
        with m.motivo_de_copia("Prueba", trabajo):
            for d in destinos:
                m.reemplazar_archivo(self.temporal(), d)
        self.assertEqual(len(trabajo.decisiones), 1)
        self.assertEqual(trabajo.decisiones[0][0], "a0.pdf")
        for d in destinos:
            self.assertEqual(self.leer(d), b"%PDF-1.7 version nueva")

    def test_preguntar_y_responder_detener_para_ahi_sin_volver_a_preguntar(self):
        self.al.guardar_ajustes({"si_falla_copia": "preguntar"})
        grande = self.hacer_que_falle_por_tamano()
        destinos = [self.archivo(f"a{i}.pdf", grande) for i in range(3)]
        trabajo = TrabajoFalso(decidir="detener")
        with m.motivo_de_copia("Prueba", trabajo):
            for d in destinos:
                with self.assertRaises(m.CopiaPreviaNoGuardada):
                    m.reemplazar_archivo(self.temporal(), d)
        self.assertEqual(len(trabajo.decisiones), 1)
        for d in destinos:
            self.assertEqual(self.leer(d), grande)

    def test_preguntar_sin_nadie_que_responda_se_comporta_como_detener(self):
        self.al.guardar_ajustes({"si_falla_copia": "preguntar"})
        grande = self.hacer_que_falle_por_tamano()
        destino = self.archivo("a.pdf", grande)
        with self.assertRaises(m.CopiaPreviaNoGuardada):
            with m.motivo_de_copia("Prueba", TrabajoFalso()):          # el trabajo no sabe preguntar
                m.reemplazar_archivo(self.temporal(), destino)
        self.assertEqual(self.leer(destino), grande)
        with self.assertRaises(m.CopiaPreviaNoGuardada):
            m.reemplazar_archivo(self.temporal(), destino)             # ni siquiera hay trabajo

    def test_la_respuesta_de_una_operacion_no_vale_para_la_siguiente(self):
        self.al.guardar_ajustes({"si_falla_copia": "preguntar"})
        grande = self.hacer_que_falle_por_tamano()
        destino = self.archivo("a.pdf", grande)
        t1 = TrabajoFalso(decidir="continuar")
        with m.motivo_de_copia("Uno", t1):
            m.reemplazar_archivo(self.temporal(), destino)
        t2 = TrabajoFalso(decidir="continuar")
        destino2 = self.archivo("b.pdf", grande)
        with m.motivo_de_copia("Dos", t2):
            m.reemplazar_archivo(self.temporal(), destino2)
        self.assertEqual((len(t1.decisiones), len(t2.decisiones)), (1, 1))

    def test_si_la_pregunta_falla_se_protege_el_original(self):
        self.al.guardar_ajustes({"si_falla_copia": "preguntar"})
        grande = self.hacer_que_falle_por_tamano()
        destino = self.archivo("a.pdf", grande)
        trabajo = TrabajoFalso()

        def explota(nombre, texto):
            raise RuntimeError("la ventana ya no existe")
        trabajo.decidir_sin_copia = explota
        with self.assertRaises(m.CopiaPreviaNoGuardada):
            with m.motivo_de_copia("Prueba", trabajo):
                m.reemplazar_archivo(self.temporal(), destino)
        self.assertEqual(self.leer(destino), grande)

    def test_cada_hilo_tiene_su_propia_respuesta(self):
        import threading
        self.al.guardar_ajustes({"si_falla_copia": "preguntar"})
        grande = self.hacer_que_falle_por_tamano()
        resultados = {}

        def hilo(nombre, respuesta):
            destino = self.archivo(f"h_{nombre}.pdf", grande)
            t = TrabajoFalso(decidir=respuesta)
            try:
                with m.motivo_de_copia(nombre, t):
                    m.reemplazar_archivo(self.temporal(), destino)
                resultados[nombre] = "continuo"
            except m.CopiaPreviaNoGuardada:
                resultados[nombre] = "detuvo"
        hilos = [threading.Thread(target=hilo, args=("a", "continuar")), threading.Thread(target=hilo, args=("b", "detener"))]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(resultados, {"a": "continuo", "b": "detuvo"})


class ErroresInesperadosDeLaCopia(Base):
    """Un fallo que nadie previó dentro de la copia tampoco pasa desapercibido ni deja el original a medias."""

    def rota(self):
        def guardar_version(self_, ruta, motivo):
            raise RuntimeError("fallo imprevisto")
        original = r.Almacen.guardar_version
        r.Almacen.guardar_version = guardar_version
        self.addCleanup(setattr, r.Almacen, "guardar_version", original)

    def test_un_error_imprevisto_se_registra_con_su_tipo_y_la_operacion_continua(self):
        """mutantes: «política: error raro sin registrar» y «…se traga el aviso»"""
        destino = self.archivo("a.pdf")
        self.rota()
        m.reemplazar_archivo(self.temporal(b"%PDF nuevo"), destino)
        self.assertEqual(self.leer(destino), b"%PDF nuevo")
        f = self.al.fallos()
        self.assertEqual(len(f), 1)
        self.assertEqual((f[0]["tipo"], f[0]["codigo"], f[0]["nombre"]), ("copia", "error", "a.pdf"))
        self.assertIn("RuntimeError", f[0]["texto"])

    def test_con_detener_el_original_no_se_toca_y_el_mensaje_dice_por_que(self):
        self.al.guardar_ajustes({"si_falla_copia": "detener"})
        destino = self.archivo("a.pdf", b"%PDF original")
        self.rota()
        with self.assertRaises(m.CopiaPreviaNoGuardada) as cm:
            m.reemplazar_archivo(self.temporal(b"%PDF nuevo"), destino)
        self.assertEqual(self.leer(destino), b"%PDF original")
        self.assertIn("RuntimeError", str(cm.exception))

    def test_si_ni_siquiera_se_pueden_leer_los_ajustes_la_operacion_continua(self):
        """mutante: «política: error leyendo ajustes detiene» (la política de fábrica es continuar y avisar)"""
        destino = self.archivo("a.pdf", b"%PDF original")
        original = r.Almacen.ajustes

        def sin_ajustes(self_):
            raise OSError("no se puede leer")
        r.Almacen.ajustes = sin_ajustes
        self.addCleanup(setattr, r.Almacen, "ajustes", original)
        m.reemplazar_archivo(self.temporal(b"%PDF nuevo"), destino)
        self.assertEqual(self.leer(destino), b"%PDF nuevo")


if __name__ == "__main__":
    unittest.main()
