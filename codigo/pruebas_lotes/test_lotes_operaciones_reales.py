"""
Cada operación que ofrece la pestaña «Lotes», de punta a punta con el servicio, el supervisor y los procesos
trabajadores REALES (nada de operaciones de mentira) y con las opciones que arma el propio formulario de la interfaz.

Por qué existen: las pruebas de las capas por separado no ven un fallo en la unión entre ellas. Una medición de
100 documentos descubrió que «organizar» fallaba con TODOS los archivos porque el supervisor no le enviaba al
trabajador la fecha de modificación (`mtime_ns`) que la operación necesita; ninguna prueba anterior ejecutaba
«organizar» por el camino completo. Estas pruebas cierran ese hueco para todas las operaciones.
"""
import os
import time
import unittest

from _comun import ConCarpeta, crear_pdf, crear_png, paginas_de, sha
import lotes_db as L
import lotes_pestana as P
import lotes_servicio as V

CFG = dict(trabajadores=2, presupuesto_mb=4000, limite_proceso_mb=1500, margen_libre_mb=0, tiempo_max_s=120)


class OperacionesReales(ConCarpeta):
    def setUp(self):
        super().setUp()
        self.origen = self.ruta("origen")
        self.salida = self.ruta("salida")
        s = V.Servicio(self.ruta("datos"), config=CFG)
        self.addCleanup(s.apagar)
        s.iniciar()
        self.s = s

    def correr(self, operacion, valores=None, filtros=None, esperado_ok=None):
        opciones, secretos = P.opciones_desde_formulario(operacion, valores or {})
        r = self.s.crear_trabajo(f"prueba {operacion}", operacion, opciones, self.salida, [self.origen],
                                 filtros=filtros, secretos=secretos or None)
        estado = self.s.motor.esperar(r["trabajo_id"], 120, (L.T_TERMINADO, L.T_PAUSADO, L.T_CANCELADO))
        self.assertIsNotNone(estado, "el trabajo no terminó a tiempo")
        c = self.s.base.contadores(r["trabajo_id"])
        self.assertEqual(c[L.K_ERROR], 0, self.s.errores(r["trabajo_id"], 3))
        self.assertEqual(c[L.K_OK], esperado_ok if esperado_ok is not None else r["importados"])
        return r["trabajo_id"]

    def salidas(self):
        out = []
        for raiz, _, nombres in os.walk(self.salida):
            out.extend(os.path.join(raiz, n) for n in nombres)
        return sorted(out)

    def pdfs(self, n, paginas=2, clave=None):
        rutas = [crear_pdf(os.path.join(self.origen, f"doc_{i}.pdf"), paginas, f"documento {i}", clave)
                 for i in range(n)]
        return rutas

    # ------------------------------------------------------------------ organizar (el hueco que se descubrió)
    def test_organizar_por_anio_y_mes_con_la_fecha_de_cada_archivo(self):
        rutas = self.pdfs(3, 1)
        t = time.mktime((2024, 3, 15, 12, 0, 0, 0, 0, -1))
        for r in rutas:
            os.utime(r, (t, t))
        antes = {r: sha(r) for r in rutas}
        self.correr("organizar", {"plantilla_carpeta": "{anio}/{mes}", "plantilla_nombre": "{nombre}"})
        esperadas = sorted(os.path.join(self.salida, "2024", "03", f"doc_{i}.pdf") for i in range(3))
        self.assertEqual(self.salidas(), esperadas)
        for i, r in enumerate(rutas):
            self.assertEqual(sha(os.path.join(self.salida, "2024", "03", f"doc_{i}.pdf")), antes[r])
        self.assertEqual({r: sha(r) for r in rutas}, antes)

    def test_organizar_con_la_plantilla_por_defecto_copia_con_el_mismo_nombre(self):
        rutas = self.pdfs(2, 1)
        self.correr("organizar")
        self.assertEqual(self.salidas(), sorted(os.path.join(self.salida, os.path.basename(r)) for r in rutas))

    # ------------------------------------------------------------------ el resto de operaciones
    def test_comprimir(self):
        self.pdfs(3, 2)
        self.correr("comprimir", {"nivel": "baja"})
        self.assertEqual([paginas_de(f) for f in self.salidas()], [2, 2, 2])

    def test_proteger_y_luego_desbloquear(self):
        self.pdfs(2, 2)
        self.correr("proteger", {"clave": "Secreto-1", "clave2": "Secreto-1"})
        protegidos = self.salidas()
        self.assertEqual(len(protegidos), 2)
        for f in protegidos:
            self.assertIsNone(paginas_de(f))                     # sin la clave no se abre
            self.assertEqual(paginas_de(f, "Secreto-1"), 2)
        # segunda vuelta: los protegidos pasan a ser el origen de «desbloquear»
        self.origen, self.salida = self.salida, self.ruta("salida2")
        self.correr("desbloquear", {"clave": "Secreto-1"})
        self.assertEqual([paginas_de(f) for f in self.salidas()], [2, 2])

    def test_dividir_cada_pagina(self):
        self.pdfs(2, 3)
        self.correr("dividir", {"modo": "cada_n", "valor": "1"})
        self.assertEqual(len(self.salidas()), 6)
        self.assertEqual({paginas_de(f) for f in self.salidas()}, {1})

    def test_reparar(self):
        self.pdfs(2, 2)
        self.correr("reparar")
        self.assertEqual([paginas_de(f) for f in self.salidas()], [2, 2])

    def test_convertir_imagenes_a_pdf(self):
        for i in range(3):
            crear_png(os.path.join(self.origen, f"img_{i}.png"))
        self.correr("convertir", filtros={"extensiones": [".png"]})
        self.assertEqual([paginas_de(f) for f in self.salidas()], [1, 1, 1])

    def test_unir_en_bloques(self):
        self.pdfs(5, 2)
        self.correr("unir", {"prefijo": "Unido", "max_archivos": "2"}, esperado_ok=3)
        # 5 archivos de 2 páginas en bloques de 2: dos PDF de 4 páginas y uno de 2
        self.assertEqual(sorted(paginas_de(f) for f in self.salidas()), [2, 4, 4])

    def test_ocr_hace_buscable_un_escaneo(self):
        import pymupdf
        import herramientas_pdf as hx
        try:
            hx.carpeta_tessdata("alta")
        except Exception as e:            # noqa: BLE001
            self.skipTest(f"este equipo no tiene los datos de reconocimiento de texto: {e}")
        d = pymupdf.open()
        pg = d.new_page()
        pg.insert_text((72, 200), "FACTURA", fontsize=60)
        pix = pg.get_pixmap(dpi=150)
        d.close()
        e = pymupdf.open()
        p = e.new_page()
        p.insert_image(p.rect, pixmap=pix)
        os.makedirs(self.origen, exist_ok=True)
        e.save(os.path.join(self.origen, "escaneo.pdf"))
        e.close()
        self.correr("ocr", {"idioma": "eng", "precision": "rapida"})
        (salida,) = self.salidas()
        r = pymupdf.open(salida)
        try:
            self.assertIn("FACTURA", r[0].get_text().upper())
        finally:
            r.close()


if __name__ == "__main__":
    unittest.main()
