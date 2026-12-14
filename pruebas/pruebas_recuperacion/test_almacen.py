"""Recientes, copias de seguridad antes de reemplazar y trabajo sin guardar (módulo recuperacion_pdf, sin interfaz).

Primero las pruebas, después el código. Cada prueba dice qué cambio de código la haría fallar.
Se usa un reloj que se puede adelantar (para «30 días» sin esperar 30 días) y carpetas temporales: no toca los datos reales.

Uso:  python -W error -m unittest discover -s pruebas_recuperacion -v   (desde la carpeta del código)
"""
import hashlib
import json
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
import recuperacion_pdf as r  # noqa: E402

DIA = 86400.0


class Reloj:
    def __init__(self, t=1_700_000_000.0):
        self.t = t

    def __call__(self):
        return self.t

    def avanzar(self, segundos):
        self.t += segundos


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="recup_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.reloj = Reloj()
        self.carpeta = os.path.join(self.dir, "almacen")
        self.a = r.Almacen(self.carpeta, ahora=self.reloj)

    def archivo(self, nombre="informe.pdf", contenido=b"%PDF-1.7 contenido uno", sub="docs"):
        carpeta = os.path.join(self.dir, sub)
        os.makedirs(carpeta, exist_ok=True)
        ruta = os.path.join(carpeta, nombre)
        with open(ruta, "wb") as f:
            f.write(contenido)
        return ruta

    def leer(self, ruta):
        with open(ruta, "rb") as f:
            return f.read()


# ============================================================================ RECIENTES
class Recientes(Base):
    def test_anotar_dice_si_guardo(self):
        self.assertTrue(self.a.anotar_reciente(self.archivo("a.pdf"), "Unir"))
        self.assertFalse(self.a.anotar_reciente("relativa.pdf", "Unir"))
        self.a.guardar_ajustes({"recordar": False})
        self.assertFalse(self.a.anotar_reciente(self.archivo("b.pdf"), "Unir"))

    def test_lo_mas_reciente_va_primero(self):
        a, b = self.archivo("a.pdf"), self.archivo("b.pdf")
        self.a.anotar_reciente(a, "Rotar")
        self.reloj.avanzar(60)
        self.a.anotar_reciente(b, "Unir")
        self.assertEqual([x["ruta"] for x in self.a.recientes()], [b, a])

    def test_la_misma_ruta_no_se_repite_sube_y_cambia_la_accion(self):
        a, b = self.archivo("a.pdf"), self.archivo("b.pdf")
        self.a.anotar_reciente(a, "Rotar")
        self.reloj.avanzar(60)
        self.a.anotar_reciente(b, "Unir")
        self.reloj.avanzar(60)
        self.a.anotar_reciente(a, "Editar")
        lista = self.a.recientes()
        self.assertEqual([x["ruta"] for x in lista], [a, b])
        self.assertEqual(lista[0]["accion"], "Editar")
        self.assertEqual(len(lista), 2)

    def test_cada_entrada_trae_nombre_carpeta_fecha_y_si_existe(self):
        a = self.archivo("informe final.pdf")
        self.a.anotar_reciente(a, "Rotar")
        e = self.a.recientes()[0]
        self.assertEqual(e["nombre"], "informe final.pdf")
        self.assertEqual(e["carpeta"], os.path.dirname(a))
        self.assertEqual(e["fecha"], self.reloj.t)
        self.assertTrue(e["existe"])

    def test_marca_los_archivos_que_ya_no_existen(self):
        a = self.archivo("a.pdf")
        self.a.anotar_reciente(a, "Rotar")
        os.remove(a)
        self.assertFalse(self.a.recientes()[0]["existe"])

    def test_respeta_el_maximo_configurado(self):
        self.a.guardar_ajustes({"max_recientes": 3})
        for i in range(6):
            self.reloj.avanzar(1)
            self.a.anotar_reciente(self.archivo(f"d{i}.pdf"), "Unir")
        nombres = [x["nombre"] for x in self.a.recientes()]
        self.assertEqual(nombres, ["d5.pdf", "d4.pdf", "d3.pdf"])
        with open(os.path.join(self.carpeta, "recientes.json"), encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)), 3)             # el archivo tampoco crece sin límite

    def test_si_se_apaga_recordar_no_anota_nada(self):
        self.a.guardar_ajustes({"recordar": False})
        self.a.anotar_reciente(self.archivo("a.pdf"), "Unir")
        self.assertEqual(self.a.recientes(), [])

    def test_quitar_una_y_vaciar_todo(self):
        a, b = self.archivo("a.pdf"), self.archivo("b.pdf")
        self.a.anotar_reciente(a, "Unir")
        self.a.anotar_reciente(b, "Unir")
        self.a.quitar_reciente(a)
        self.assertEqual([x["ruta"] for x in self.a.recientes()], [b])
        self.a.vaciar_recientes()
        self.assertEqual(self.a.recientes(), [])

    def test_persiste_entre_ejecuciones(self):
        a = self.archivo("a.pdf")
        self.a.anotar_reciente(a, "Unir")
        otra = r.Almacen(self.carpeta, ahora=self.reloj)
        self.assertEqual([x["ruta"] for x in otra.recientes()], [a])

    def test_un_archivo_de_recientes_danado_no_rompe_nada(self):
        os.makedirs(self.carpeta, exist_ok=True)
        with open(os.path.join(self.carpeta, "recientes.json"), "w", encoding="utf-8") as f:
            f.write("{ esto no es json")
        self.assertEqual(self.a.recientes(), [])
        a = self.archivo("a.pdf")
        self.a.anotar_reciente(a, "Unir")            # y se puede seguir usando
        self.assertEqual([x["ruta"] for x in self.a.recientes()], [a])

    def test_nombres_con_tildes_enes_espacios_y_porcentaje(self):
        a = self.archivo("año 100% Pérez (final).pdf")
        self.a.anotar_reciente(a, "Unir")
        self.assertEqual(self.a.recientes()[0]["ruta"], a)

    def test_en_windows_la_misma_ruta_con_otras_mayusculas_cuenta_como_una(self):
        a = self.archivo("a.pdf")
        self.a.anotar_reciente(a, "Unir")
        self.a.anotar_reciente(a.upper() if os.name == "nt" else a, "Rotar")
        self.assertEqual(len(self.a.recientes()), 1)

    def test_las_rutas_relativas_o_vacias_se_ignoran(self):
        self.a.anotar_reciente("", "Unir")
        self.a.anotar_reciente("relativa/a.pdf", "Unir")
        self.assertEqual(self.a.recientes(), [])


# ============================================================================ VERSIONES (copias antes de reemplazar)
class Versiones(Base):
    def test_copia_exactamente_lo_que_habia_y_no_toca_el_original(self):
        ruta = self.archivo(contenido=b"%PDF original" * 100)
        meta = self.a.guardar_version(ruta, "Rotar")
        self.assertIsNotNone(meta)
        self.assertEqual(self.leer(ruta), b"%PDF original" * 100)
        copia = self.a.ruta_de_version(meta["id"])
        self.assertEqual(self.leer(copia), b"%PDF original" * 100)
        self.assertEqual(meta["sha256"], hashlib.sha256(b"%PDF original" * 100).hexdigest())
        self.assertEqual(meta["tamano"], len(b"%PDF original" * 100))
        self.assertEqual(meta["ruta"], ruta)
        self.assertEqual(meta["nombre"], "informe.pdf")
        self.assertEqual(meta["motivo"], "Rotar")
        self.assertEqual(meta["fecha"], self.reloj.t)

    def test_ultimo_codigo_dice_que_paso_para_que_el_motor_sepa_si_avisar(self):
        ruta = self.archivo()
        self.assertEqual(self.a.ultimo_codigo, "")
        self.a.guardar_version(ruta, "x")
        self.assertEqual(self.a.ultimo_codigo, "ok")
        self.a.guardar_version(ruta, "x")
        self.assertEqual(self.a.ultimo_codigo, "igual")
        self.a.guardar_version(os.path.join(self.dir, "nada.pdf"), "x")
        self.assertEqual(self.a.ultimo_codigo, "no_existe")
        self.a.guardar_ajustes({"copias": False})
        self.a.guardar_version(ruta, "x")
        self.assertEqual(self.a.ultimo_codigo, "apagado")
        self.a.guardar_ajustes({"copias": True, "max_mb_archivo": 1})
        self.a.guardar_version(self.archivo("g.pdf", b"x" * (1024 * 1024 + 1)), "x")
        self.assertEqual(self.a.ultimo_codigo, "grande")

    def test_si_el_archivo_no_existe_no_hace_nada(self):
        self.assertIsNone(self.a.guardar_version(os.path.join(self.dir, "nada.pdf"), "x"))
        self.assertEqual(self.a.versiones(), [])

    def test_una_carpeta_no_es_un_archivo_que_copiar(self):
        self.assertIsNone(self.a.guardar_version(self.dir, "x"))

    def test_si_es_identico_a_la_ultima_version_no_la_duplica(self):
        ruta = self.archivo()
        self.assertIsNotNone(self.a.guardar_version(ruta, "uno"))
        self.reloj.avanzar(5)
        self.assertIsNone(self.a.guardar_version(ruta, "dos"))
        self.assertEqual(len(self.a.versiones(ruta)), 1)
        self.assertIn("igual", self.a.ultima_omision)

    def test_si_cambio_el_contenido_si_guarda_otra(self):
        ruta = self.archivo()
        self.a.guardar_version(ruta, "uno")
        self.reloj.avanzar(5)
        with open(ruta, "wb") as f:
            f.write(b"%PDF otra cosa")
        self.assertIsNotNone(self.a.guardar_version(ruta, "dos"))
        self.assertEqual(len(self.a.versiones(ruta)), 2)

    def test_no_copia_archivos_mas_grandes_que_el_limite_y_dice_por_que(self):
        self.a.guardar_ajustes({"max_mb_archivo": 1})
        ruta = self.archivo(contenido=b"x" * (1024 * 1024 + 1))
        self.assertIsNone(self.a.guardar_version(ruta, "x"))
        self.assertIn("grande", self.a.ultima_omision)
        self.assertEqual(self.a.versiones(), [])

    def test_con_las_copias_apagadas_no_guarda(self):
        self.a.guardar_ajustes({"copias": False})
        self.assertIsNone(self.a.guardar_version(self.archivo(), "x"))
        self.assertEqual(self.a.versiones(), [])

    def test_conserva_solo_las_ultimas_n_versiones_de_cada_archivo(self):
        self.a.guardar_ajustes({"max_versiones": 3})
        ruta = self.archivo()
        for i in range(6):
            with open(ruta, "wb") as f:
                f.write(b"version %d" % i)
            self.reloj.avanzar(10)
            self.a.guardar_version(ruta, f"v{i}")
        motivos = [v["motivo"] for v in self.a.versiones(ruta)]
        self.assertEqual(motivos, ["v5", "v4", "v3"])

    def test_el_limite_por_archivo_no_toca_las_versiones_de_otro_archivo(self):
        self.a.guardar_ajustes({"max_versiones": 1})
        a, b = self.archivo("a.pdf", b"aaa"), self.archivo("b.pdf", b"bbb")
        self.a.guardar_version(a, "a")
        self.a.guardar_version(b, "b")
        self.assertEqual(len(self.a.versiones()), 2)

    def test_las_versiones_viejas_se_borran_al_limpiar(self):
        self.a.guardar_ajustes({"dias": 30})
        ruta = self.archivo()
        self.a.guardar_version(ruta, "vieja")
        self.reloj.avanzar(31 * DIA)
        with open(ruta, "wb") as f:
            f.write(b"%PDF nueva")
        self.a.guardar_version(ruta, "nueva")          # al guardar se aplica la política
        self.assertEqual([v["motivo"] for v in self.a.versiones(ruta)], ["nueva"])

    def test_limpiar_borra_las_viejas_aunque_no_se_guarde_nada_nuevo(self):
        self.a.guardar_ajustes({"dias": 10})
        self.a.guardar_version(self.archivo(), "vieja")
        self.reloj.avanzar(11 * DIA)
        self.a.limpiar()
        self.assertEqual(self.a.versiones(), [])

    def test_el_espacio_total_se_respeta_borrando_primero_lo_mas_antiguo(self):
        self.a.guardar_ajustes({"max_mb_total": 1, "max_versiones": 50})
        ids = []
        for i in range(4):
            ruta = self.archivo(f"d{i}.pdf", bytes([65 + i]) * (400 * 1024))
            self.reloj.avanzar(10)
            ids.append(self.a.guardar_version(ruta, f"d{i}")["id"])
        quedan = [v["motivo"] for v in self.a.versiones()]
        self.assertLessEqual(self.a.uso_bytes(), 1024 * 1024)
        self.assertEqual(quedan, ["d3", "d2"])           # 2 x 400 KB caben en 1 MB; 3 no

    def test_nunca_borra_la_version_que_acaba_de_crear_aunque_sola_pase_del_limite(self):
        self.a.guardar_ajustes({"max_mb_total": 1})
        ruta = self.archivo("grande.pdf", b"z" * (1024 * 1024 + 10))        # ella sola ya pasa de 1 MB
        self.assertIsNotNone(self.a.guardar_version(ruta, "g"))
        self.assertEqual(len(self.a.versiones()), 1)

    def test_versiones_de_un_archivo_filtra_por_su_ruta(self):
        a, b = self.archivo("a.pdf", b"aaa"), self.archivo("b.pdf", b"bbb")
        self.a.guardar_version(a, "a")
        self.a.guardar_version(b, "b")
        self.assertEqual([v["nombre"] for v in self.a.versiones(a)], ["a.pdf"])
        self.assertEqual(len(self.a.versiones()), 2)

    def test_un_meta_danado_se_ignora_y_no_rompe_el_listado(self):
        ruta = self.archivo()
        meta = self.a.guardar_version(ruta, "ok")
        otra = os.path.join(self.carpeta, "versiones", "basura")
        os.makedirs(otra)
        with open(os.path.join(otra, "meta.json"), "w") as f:
            f.write("no json")
        self.assertEqual([v["id"] for v in self.a.versiones()], [meta["id"]])

    def test_limpiar_borra_los_restos_de_una_copia_a_medias_pero_solo_si_son_viejos(self):
        self.a.guardar_version(self.archivo(), "ok")           # crea la carpeta «versiones»
        base = os.path.join(self.carpeta, "versiones")
        viejo, reciente = os.path.join(base, ".tmp-viejo"), os.path.join(base, ".tmp-reciente")
        for d in (viejo, reciente):
            os.makedirs(d)
            with open(os.path.join(d, "archivo"), "wb") as f:
                f.write(b"a medias")
        hace_dos_horas = os.path.getmtime(viejo) - 7200
        os.utime(viejo, (hace_dos_horas, hace_dos_horas))
        self.a.limpiar()
        self.assertFalse(os.path.exists(viejo))
        self.assertTrue(os.path.exists(reciente))               # podría ser una copia que otro proceso está haciendo ahora
        self.assertEqual(len(self.a.versiones()), 1)

    def test_los_restos_de_copias_a_medias_no_aparecen_como_versiones_ni_cuentan_en_el_uso(self):
        self.a.guardar_version(self.archivo("a.pdf", b"a" * 100), "ok")
        resto = os.path.join(self.carpeta, "versiones", ".tmp-x")
        os.makedirs(resto)
        with open(os.path.join(resto, "archivo"), "wb") as f:
            f.write(b"z" * 5000)
        self.assertEqual(len(self.a.versiones()), 1)
        self.assertEqual(self.a.uso_bytes(), 100)

    def test_uso_y_vaciar(self):
        self.a.guardar_version(self.archivo("a.pdf", b"a" * 1000), "a")
        self.a.guardar_version(self.archivo("b.pdf", b"b" * 500), "b")
        self.assertEqual(self.a.uso_bytes(), 1500)
        self.a.vaciar_versiones()
        self.assertEqual(self.a.uso_bytes(), 0)
        self.assertEqual(self.a.versiones(), [])
        self.assertEqual(os.listdir(os.path.join(self.carpeta, "versiones")), [])

    def test_borrar_una_version(self):
        a = self.archivo("a.pdf", b"aaa")
        m1 = self.a.guardar_version(a, "a")
        self.a.borrar_version(m1["id"])
        self.assertEqual(self.a.versiones(), [])

    def test_hilos_a_la_vez_no_se_pisan(self):
        self.a.guardar_ajustes({"max_versiones": 100, "max_mb_total": 100})
        rutas = [self.archivo(f"h{i}.pdf", (b"%d-" % i) * 5000) for i in range(16)]
        errores = []

        def trabajo(ruta):
            try:
                self.a.guardar_version(ruta, "hilo")
            except Exception as e:           # pragma: no cover
                errores.append(e)
        hilos = [threading.Thread(target=trabajo, args=(x,)) for x in rutas]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(errores, [])
        vs = self.a.versiones()
        self.assertEqual(len(vs), 16)
        for v in vs:
            self.assertEqual(hashlib.sha256(self.leer(self.a.ruta_de_version(v["id"]))).hexdigest(), v["sha256"])

    def test_guardar_una_version_no_lee_todas_las_demas(self):
        """Lotes puede reemplazar miles de archivos: cada copia debe costar casi lo mismo, no crecer con lo ya guardado."""
        self.a.guardar_ajustes({"max_versiones": 5, "max_mb_total": 4096})
        for i in range(80):
            self.reloj.avanzar(1)
            self.a.guardar_version(self.archivo(f"p{i}.pdf", b"%d" % i), "x")
        nuevo = self.archivo("nuevo.pdf", b"nuevo")
        lecturas = []
        original = r._leer_json
        r._leer_json = lambda ruta: (lecturas.append(ruta), original(ruta))[1]
        try:
            self.reloj.avanzar(1)
            self.a.guardar_version(nuevo, "x")
        finally:
            r._leer_json = original
        self.assertLess(len(lecturas), 15, f"leyó {len(lecturas)} archivos JSON para guardar una sola copia")

    def test_dos_procesos_distintos_comparten_la_carpeta_sin_pisarse(self):
        """Lotes trabaja con varios procesos: cada copia es su propia carpeta, sin un archivo común que pisar."""
        otro = r.Almacen(self.carpeta, ahora=self.reloj)
        a, b = self.archivo("a.pdf", b"aaa"), self.archivo("b.pdf", b"bbb")
        self.a.guardar_version(a, "uno")
        otro.guardar_version(b, "dos")
        self.assertEqual(len(self.a.versiones()), 2)
        self.assertEqual(len(otro.versiones()), 2)


# ============================================================================ RESTAURAR
class Restaurar(Base):
    def preparar(self):
        ruta = self.archivo(contenido=b"%PDF version buena")
        meta = self.a.guardar_version(ruta, "Rotar")
        self.reloj.avanzar(60)
        with open(ruta, "wb") as f:
            f.write(b"%PDF version con el error")
        return ruta, meta

    def test_restaurar_devuelve_el_contenido_anterior(self):
        ruta, meta = self.preparar()
        destino = self.a.restaurar(meta["id"])
        self.assertEqual(destino, ruta)
        self.assertEqual(self.leer(ruta), b"%PDF version buena")

    def test_antes_de_restaurar_guarda_el_actual_para_poder_deshacer(self):
        ruta, meta = self.preparar()
        self.reloj.avanzar(60)
        self.a.restaurar(meta["id"])
        versiones = self.a.versiones(ruta)
        self.assertEqual(len(versiones), 2)
        actual = [v for v in versiones if v["id"] != meta["id"]][0]
        self.assertEqual(self.leer(self.a.ruta_de_version(actual["id"])), b"%PDF version con el error")
        self.assertIn("restaurar", actual["motivo"].lower())
        # y se puede volver atrás
        self.a.restaurar(actual["id"])
        self.assertEqual(self.leer(ruta), b"%PDF version con el error")

    def test_si_la_copia_se_dano_en_disco_no_toca_el_archivo_actual(self):
        ruta, meta = self.preparar()
        with open(self.a.ruta_de_version(meta["id"]), "ab") as f:
            f.write(b"basura")
        with self.assertRaises(r.CopiaDanada):
            self.a.restaurar(meta["id"])
        self.assertEqual(self.leer(ruta), b"%PDF version con el error")
        self.assertEqual(len(self.a.versiones(ruta)), 1)      # y ni siquiera se guardó una copia de más

    def test_si_la_copia_cambia_justo_mientras_se_copia_tampoco_se_usa(self):
        """Segunda defensa: la huella se vuelve a comprobar sobre lo que realmente se escribió junto al destino."""
        ruta, meta = self.preparar()
        with open(self.a.ruta_de_version(meta["id"]), "ab") as f:
            f.write(b"basura")
        original = r._huella
        r._huella = lambda _ruta: meta["sha256"]               # la primera revisión «no se entera»
        try:
            with self.assertRaises(r.CopiaDanada):
                self.a.restaurar(meta["id"])
        finally:
            r._huella = original
        self.assertEqual(self.leer(ruta), b"%PDF version con el error")
        self.assertEqual(sorted(os.listdir(os.path.dirname(ruta))), ["informe.pdf"])

    def test_no_deja_temporales_junto_al_archivo(self):
        ruta, meta = self.preparar()
        self.a.restaurar(meta["id"])
        self.assertEqual(sorted(os.listdir(os.path.dirname(ruta))), ["informe.pdf"])

    def test_si_la_carpeta_original_ya_no_existe_lo_dice_y_se_puede_copiar_a_otro_sitio(self):
        ruta, meta = self.preparar()
        shutil.rmtree(os.path.dirname(ruta))
        with self.assertRaises(FileNotFoundError):
            self.a.restaurar(meta["id"])
        otro = os.path.join(self.dir, "nueva_carpeta", "rescatado.pdf")
        os.makedirs(os.path.dirname(otro))
        self.assertEqual(self.a.copiar_version_a(meta["id"], otro), otro)
        self.assertEqual(self.leer(otro), b"%PDF version buena")

    def test_copiar_a_otro_sitio_no_toca_el_actual_ni_agrega_versiones(self):
        ruta, meta = self.preparar()
        otro = os.path.join(self.dir, "copia.pdf")
        self.a.copiar_version_a(meta["id"], otro)
        self.assertEqual(self.leer(ruta), b"%PDF version con el error")
        self.assertEqual(len(self.a.versiones(ruta)), 1)

    def test_restaurar_conserva_el_actual_aunque_las_copias_automaticas_esten_apagadas(self):
        ruta, meta = self.preparar()
        self.a.guardar_ajustes({"copias": False})
        self.reloj.avanzar(60)
        self.a.restaurar(meta["id"])
        self.assertEqual(self.leer(ruta), b"%PDF version buena")
        otras = [v for v in self.a.versiones(ruta) if v["id"] != meta["id"]]
        self.assertEqual(len(otras), 1)
        self.assertEqual(self.leer(self.a.ruta_de_version(otras[0]["id"])), b"%PDF version con el error")

    def test_si_no_se_puede_conservar_el_actual_no_restaura_salvo_que_se_fuerce(self):
        ruta, meta = self.preparar()
        self.a.guardar_ajustes({"max_mb_archivo": 1})
        with open(ruta, "wb") as f:
            f.write(b"y" * (1024 * 1024 + 1))                   # el actual es demasiado grande para copiarlo
        with self.assertRaises(r.NoSePuedeConservarElActual):
            self.a.restaurar(meta["id"])
        self.assertEqual(len(self.leer(ruta)), 1024 * 1024 + 1)  # no se tocó
        self.a.restaurar(meta["id"], forzar=True)
        self.assertEqual(self.leer(ruta), b"%PDF version buena")

    def test_restaurar_algo_que_ya_es_igual_al_actual_no_falla_ni_duplica(self):
        ruta = self.archivo(contenido=b"%PDF igual")
        meta = self.a.guardar_version(ruta, "x")
        self.reloj.avanzar(5)
        self.a.restaurar(meta["id"])                             # el actual ya está guardado en esa versión
        self.assertEqual(self.leer(ruta), b"%PDF igual")
        self.assertEqual(len(self.a.versiones(ruta)), 1)

    def test_copiar_a_otro_sitio_no_pisa_un_archivo_existente_sin_permiso(self):
        ruta, meta = self.preparar()
        otro = self.archivo("ya_existe.pdf", b"%PDF no me toques", sub="otro")
        with self.assertRaises(FileExistsError):
            self.a.copiar_version_a(meta["id"], otro)
        self.assertEqual(self.leer(otro), b"%PDF no me toques")
        self.a.copiar_version_a(meta["id"], otro, sobrescribir=True)      # la ventana de «Guardar como» ya preguntó
        self.assertEqual(self.leer(otro), b"%PDF version buena")

    def test_copiar_una_copia_danada_no_crea_nada(self):
        ruta, meta = self.preparar()
        with open(self.a.ruta_de_version(meta["id"]), "ab") as f:
            f.write(b"basura")
        otro = os.path.join(self.dir, "salida.pdf")
        with self.assertRaises(r.CopiaDanada):
            self.a.copiar_version_a(meta["id"], otro)
        self.assertFalse(os.path.exists(otro))
        self.assertEqual(sorted(os.listdir(self.dir)), ["almacen", "docs"])      # ni un temporal suelto

    def test_los_id_con_rutas_o_puntos_no_salen_de_la_carpeta_de_versiones(self):
        ruta, meta = self.preparar()
        for malo in ("..", "../almacen", "a/b", "", "."):
            with self.assertRaises(KeyError):
                self.a.restaurar(malo)
            with self.assertRaises(KeyError):
                self.a.ruta_de_version(malo)
            self.a.borrar_version(malo)                  # no borra nada fuera ni falla
        self.assertEqual(self.leer(ruta), b"%PDF version con el error")
        self.assertEqual(len(self.a.versiones(ruta)), 1)

    def test_restaurar_con_limite_de_una_sola_version_no_borra_la_copia_antes_de_usarla(self):
        ruta, meta = self.preparar()
        self.a.guardar_ajustes({"max_versiones": 1})
        self.reloj.avanzar(60)
        self.a.restaurar(meta["id"])                 # al guardar lo actual la política podría borrar justo esta copia
        self.assertEqual(self.leer(ruta), b"%PDF version buena")
        quedan = self.a.versiones(ruta)
        self.assertEqual(len(quedan), 1)
        self.assertEqual(self.leer(self.a.ruta_de_version(quedan[0]["id"])), b"%PDF version con el error")

    def test_un_id_que_no_existe_da_un_error_claro(self):
        with self.assertRaises(KeyError):
            self.a.restaurar("no-existe")

    def test_restaurar_si_el_archivo_original_ya_no_existe_lo_vuelve_a_crear(self):
        ruta, meta = self.preparar()
        os.remove(ruta)
        self.a.restaurar(meta["id"])
        self.assertEqual(self.leer(ruta), b"%PDF version buena")


# ============================================================================ TRABAJO SIN GUARDAR
class TrabajoSinGuardar(Base):
    def test_guardar_y_leer_de_vuelta(self):
        ruta = self.archivo("a.pdf")
        ed = [{"tipo": "texto", "pagina": 0, "texto": "hola ñandú", "pos": [10, 20]}]
        self.a.guardar_trabajo(ruta, ed, pagina=3)
        t = self.a.trabajos()
        self.assertEqual(len(t), 1)
        self.assertEqual(t[0]["ruta"], ruta)
        self.assertEqual(t[0]["pagina"], 3)
        self.assertEqual(t[0]["ediciones"], ed)
        self.assertEqual(t[0]["fecha"], self.reloj.t)
        self.assertTrue(t[0]["existe"])

    def test_cada_documento_tiene_su_propia_ranura_y_no_se_pisan(self):
        a, b = self.archivo("a.pdf"), self.archivo("b.pdf")
        self.a.guardar_trabajo(a, [{"tipo": "texto", "pagina": 0}], 0)
        self.reloj.avanzar(30)
        self.a.guardar_trabajo(b, [{"tipo": "rect", "pagina": 1}], 1)
        self.assertEqual([x["ruta"] for x in self.a.trabajos()], [b, a])     # el más reciente primero

    def test_guardar_otra_vez_el_mismo_documento_reemplaza_su_ranura(self):
        a = self.archivo("a.pdf")
        self.a.guardar_trabajo(a, [{"tipo": "texto", "pagina": 0}], 0)
        self.a.guardar_trabajo(a, [{"tipo": "texto", "pagina": 0}, {"tipo": "rect", "pagina": 0}], 2)
        t = self.a.trabajos()
        self.assertEqual(len(t), 1)
        self.assertEqual(len(t[0]["ediciones"]), 2)
        self.assertEqual(t[0]["pagina"], 2)

    def test_sin_ediciones_se_quita_la_ranura(self):
        a = self.archivo("a.pdf")
        self.a.guardar_trabajo(a, [{"tipo": "texto", "pagina": 0}], 0)
        self.a.guardar_trabajo(a, [], 0)
        self.assertEqual(self.a.trabajos(), [])

    def test_quitar_trabajo(self):
        a = self.archivo("a.pdf")
        self.a.guardar_trabajo(a, [{"tipo": "texto", "pagina": 0}], 0)
        self.a.quitar_trabajo(a)
        self.assertEqual(self.a.trabajos(), [])
        self.a.quitar_trabajo(a)                      # quitar lo que no está no falla

    def test_avisa_si_el_pdf_cambio_desde_entonces(self):
        a = self.archivo("a.pdf", b"%PDF uno")
        self.a.guardar_trabajo(a, [{"tipo": "texto", "pagina": 0}], 0)
        self.assertFalse(self.a.trabajos()[0]["cambio_el_pdf"])
        with open(a, "wb") as f:
            f.write(b"%PDF dos, distinto y mas largo")
        self.assertTrue(self.a.trabajos()[0]["cambio_el_pdf"])

    def test_si_el_pdf_ya_no_existe_lo_marca(self):
        a = self.archivo("a.pdf")
        self.a.guardar_trabajo(a, [{"tipo": "texto", "pagina": 0}], 0)
        os.remove(a)
        self.assertFalse(self.a.trabajos()[0]["existe"])

    def test_una_ranura_danada_se_ignora(self):
        a = self.archivo("a.pdf")
        self.a.guardar_trabajo(a, [{"tipo": "texto", "pagina": 0}], 0)
        carpeta = os.path.join(self.carpeta, "trabajo")
        with open(os.path.join(carpeta, "basura.json"), "w") as f:
            f.write("no json")
        self.assertEqual([t["ruta"] for t in self.a.trabajos()], [a])

    def test_persiste_entre_ejecuciones(self):
        a = self.archivo("a.pdf")
        self.a.guardar_trabajo(a, [{"tipo": "texto", "pagina": 0}], 0)
        otra = r.Almacen(self.carpeta, ahora=self.reloj)
        self.assertEqual(len(otra.trabajos()), 1)

    def test_no_deja_archivos_temporales_tras_guardar(self):
        a = self.archivo("a.pdf")
        for i in range(5):
            self.a.guardar_trabajo(a, [{"tipo": "texto", "pagina": i}], i)
        nombres = os.listdir(os.path.join(self.carpeta, "trabajo"))
        self.assertEqual(len(nombres), 1)
        self.assertTrue(nombres[0].endswith(".json"))

    def test_importa_la_ranura_unica_de_la_version_anterior(self):
        a = self.archivo("a.pdf")
        viejo = os.path.join(self.dir, "recuperacion_editor.json")
        with open(viejo, "w", encoding="utf-8") as f:
            json.dump({"ruta": a, "pagina": 2, "ediciones": [{"tipo": "texto", "pagina": 2}]}, f)
        self.assertTrue(self.a.importar_recuperacion_antigua(viejo))
        self.assertFalse(os.path.exists(viejo))
        t = self.a.trabajos()
        self.assertEqual((t[0]["ruta"], t[0]["pagina"]), (a, 2))

    def test_un_archivo_viejo_danado_se_descarta_sin_error(self):
        viejo = os.path.join(self.dir, "recuperacion_editor.json")
        with open(viejo, "w") as f:
            f.write("no json")
        self.assertFalse(self.a.importar_recuperacion_antigua(viejo))
        self.assertFalse(os.path.exists(viejo))

    def test_si_no_hay_archivo_viejo_no_pasa_nada(self):
        self.assertFalse(self.a.importar_recuperacion_antigua(os.path.join(self.dir, "no_esta.json")))


# ============================================================================ AJUSTES
class Ajustes(Base):
    def test_valores_iniciales(self):
        s = self.a.ajustes()
        self.assertEqual((s["copias"], s["recordar"]), (True, True))
        self.assertEqual((s["max_versiones"], s["dias"], s["max_mb_total"], s["max_mb_archivo"], s["max_recientes"]),
                         (5, 30, 2048, 300, 100))

    def test_se_guardan_y_se_leen_en_otra_ejecucion(self):
        self.a.guardar_ajustes({"dias": 7, "copias": False})
        s = r.Almacen(self.carpeta, ahora=self.reloj).ajustes()
        self.assertEqual((s["dias"], s["copias"], s["max_versiones"]), (7, False, 5))

    def test_valores_absurdos_se_corrigen(self):
        self.a.guardar_ajustes({"dias": -4, "max_versiones": 0, "max_mb_total": "mucho", "copias": "no"})
        s = self.a.ajustes()
        self.assertGreaterEqual(s["dias"], 1)
        self.assertGreaterEqual(s["max_versiones"], 1)
        self.assertEqual(s["max_mb_total"], 2048)
        self.assertIs(s["copias"], True)                 # un valor que no es sí/no no apaga nada por accidente
        self.a.guardar_ajustes({"dias": True, "max_versiones": False})
        s = self.a.ajustes()
        self.assertEqual((s["dias"], s["max_versiones"]), (30, 5))      # «sí/no» no es un número de días

    def test_ajustes_danados_vuelven_a_los_iniciales(self):
        os.makedirs(self.carpeta, exist_ok=True)
        with open(os.path.join(self.carpeta, "ajustes.json"), "w") as f:
            f.write("{{{")
        self.assertEqual(self.a.ajustes()["max_versiones"], 5)


# ============================================================================ SI LA CARPETA NO SE PUEDE USAR
class AlmacenInutilizable(Base):
    """Lo pasivo (anotar, copiar antes de reemplazar, guardar el trabajo) nunca debe romper lo que el usuario está haciendo."""

    def setUp(self):
        super().setUp()
        bloqueo = os.path.join(self.dir, "es_un_archivo")
        with open(bloqueo, "w") as f:
            f.write("x")
        self.a = r.Almacen(os.path.join(bloqueo, "almacen"), ahora=self.reloj)      # no se puede crear una carpeta dentro de un archivo

    def test_anotar_reciente_no_lanza_y_no_dice_que_funciono(self):
        self.assertFalse(self.a.anotar_reciente(self.archivo("a.pdf"), "Unir"))
        self.assertEqual(self.a.recientes(), [])

    def test_guardar_version_devuelve_none_y_explica(self):
        self.assertIsNone(self.a.guardar_version(self.archivo(), "x"))
        self.assertIn("No se pudo", self.a.ultima_omision)
        self.assertEqual(self.a.ultimo_codigo, "error")
        self.assertEqual(self.a.versiones(), [])

    def test_guardar_trabajo_no_lanza(self):
        self.assertFalse(self.a.guardar_trabajo(self.archivo(), [{"tipo": "texto", "pagina": 0}], 0))
        self.assertEqual(self.a.trabajos(), [])

    def test_limpiar_no_lanza(self):
        self.a.limpiar()

    def test_ajustes_se_leen_y_guardar_ajustes_avisa_con_oserror(self):
        self.assertEqual(self.a.ajustes()["max_versiones"], 5)
        with self.assertRaises(OSError):
            self.a.guardar_ajustes({"dias": 3})               # esto sí lo pidió el usuario: que se entere


# ============================================================================ FECHAS PARA LA PANTALLA
class FechaLegible(unittest.TestCase):
    """Con horas armadas a mano (mktemp) para que no dependan de la zona horaria de quien corre la prueba."""

    @staticmethod
    def t(anio, mes, dia, hora=0, minuto=0):
        import time as _t
        return _t.mktime((anio, mes, dia, hora, minuto, 0, 0, 0, -1))

    def test_hoy(self):
        ahora = self.t(2026, 12, 10, 18, 0)
        self.assertEqual(r.fecha_legible(self.t(2026, 12, 10, 14, 5), ahora), "hoy 14:05")

    def test_ayer_aunque_pasen_menos_de_24_horas_y_cruce_la_medianoche(self):
        ahora = self.t(2026, 12, 10, 1, 0)
        self.assertEqual(r.fecha_legible(self.t(2026, 12, 9, 23, 30), ahora), "ayer 23:30")

    def test_antes_de_ayer_dice_dia_y_mes(self):
        ahora = self.t(2026, 12, 10, 12, 0)
        self.assertEqual(r.fecha_legible(self.t(2026, 12, 8, 17, 30), ahora), "08/12 17:30")

    def test_de_otro_anio_dice_el_anio(self):
        ahora = self.t(2026, 1, 5, 12, 0)
        self.assertEqual(r.fecha_legible(self.t(2025, 12, 30, 10, 0), ahora), "30/12/2025 10:00")

    def test_ayer_al_cruzar_de_anio(self):
        ahora = self.t(2026, 1, 1, 9, 0)
        self.assertEqual(r.fecha_legible(self.t(2025, 12, 31, 22, 15), ahora), "ayer 22:15")


# ============================================================================ DÓNDE VIVE
class DondeVive(unittest.TestCase):
    def test_la_variable_de_entorno_manda(self):
        with tempfile.TemporaryDirectory() as d:
            ant = os.environ.get("UNIFICADOR_RECUPERACION")
            os.environ["UNIFICADOR_RECUPERACION"] = d
            try:
                self.assertEqual(os.path.normcase(r.carpeta_por_defecto()), os.path.normcase(d))
            finally:
                if ant is None:
                    del os.environ["UNIFICADOR_RECUPERACION"]
                else:
                    os.environ["UNIFICADOR_RECUPERACION"] = ant

    def test_por_defecto_va_en_los_datos_locales_no_en_la_configuracion_que_viaja(self):
        env = {"LOCALAPPDATA": r"C:\Users\x\AppData\Local", "APPDATA": r"C:\Users\x\AppData\Roaming"}
        self.assertEqual(r.carpeta_por_defecto(env=env, sistema="win32", home="/h"),
                         os.path.join(r"C:\Users\x\AppData\Local", "UnificadorPDF", "recuperacion"))
        self.assertEqual(r.carpeta_por_defecto(env={"XDG_DATA_HOME": "/datos"}, sistema="posix", home="/h"),
                         os.path.join("/datos", "UnificadorPDF", "recuperacion"))
        self.assertEqual(r.carpeta_por_defecto(env={}, sistema="posix", home="/h"),
                         os.path.join("/h", ".local", "share", "UnificadorPDF", "recuperacion"))


if __name__ == "__main__":
    unittest.main()
