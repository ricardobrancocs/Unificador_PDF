"""Pruebas del proceso trabajador y de las operaciones por lote, con un proceso REAL y documentos reales."""
import os
import time
import unittest

from _comun import (CODIGO, ConCarpeta, ProcesoTrabajador, crear_pdf, crear_png, paginas_de, sha)
import lotes_salida as S


class Base(ConCarpeta):
    def setUp(self):
        super().setUp()
        self.salida = self.ruta("salida")
        os.makedirs(self.salida)
        self.w = ProcesoTrabajador()
        self.addCleanup(self.w.cerrar)
        self._id = 0

    def archivo(self, ruta, tam=None, mtime=None):
        if not os.path.exists(ruta):                                  # un archivo que ya no está (prueba de error)
            return {"id": 1, "ruta": ruta, "tam": 0, "mtime_ns": 0}
        if mtime:
            os.utime(ruta, (mtime, mtime))
        st = os.stat(ruta)
        return {"id": 1, "ruta": ruta, "tam": st.st_size, "mtime_ns": st.st_mtime_ns}

    def msg(self, op, rutas, opciones=None, indice=1):
        self._id += 1
        prep = S.preparar(self.salida, 1, self._id)
        return {"id": self._id, "op": op, "archivos": [self.archivo(r) for r in rutas], "opciones": opciones or {},
                "preparacion": prep, "indice": indice}

    def correr(self, op, rutas, opciones=None, indice=1, **kw):
        m = self.msg(op, rutas, opciones, indice)
        prog, fin = self.w.correr(m, **kw)
        return m, prog, fin


class PruebasOperaciones(Base):
    def test_el_trabajador_anuncia_que_esta_listo_y_responde_a_salir(self):
        self.assertEqual(self.w.listo["ev"], "listo")
        self.w.enviar({"cmd": "salir"})
        self.assertEqual(self.w.proc.wait(timeout=15), 0)

    def test_se_cierra_solo_si_el_supervisor_desaparece(self):
        self.w.proc.stdin.close()                                    # como si el programa principal hubiera muerto
        self.assertEqual(self.w.proc.wait(timeout=15), 0)

    def test_comprimir_crea_un_pdf_valido_y_no_toca_el_original(self):
        orig = crear_pdf(self.ruta("in", "doc.pdf"), 4)
        antes = sha(orig)
        m, _, fin = self.correr("comprimir", [orig])
        self.assertEqual(fin["estado"], "ok", fin)
        self.assertEqual(len(fin["salidas"]), 1)
        self.assertEqual(paginas_de(os.path.join(m["preparacion"], fin["salidas"][0])), 4)
        self.assertEqual(sha(orig), antes)

    def test_proteger_y_desbloquear(self):
        orig = crear_pdf(self.ruta("in", "doc.pdf"), 2)
        m, _, fin = self.correr("proteger", [orig], {"clave": "Clave123"})
        self.assertEqual(fin["estado"], "ok", fin)
        prot = os.path.join(m["preparacion"], fin["salidas"][0])
        self.assertIsNone(paginas_de(prot))                          # sin clave no abre
        self.assertEqual(paginas_de(prot, "Clave123"), 2)
        m2, _, fin2 = self.correr("desbloquear", [prot], {"clave": "Clave123"})
        self.assertEqual(fin2["estado"], "ok", fin2)
        self.assertEqual(paginas_de(os.path.join(m2["preparacion"], fin2["salidas"][0])), 2)

    def test_desbloquear_con_clave_equivocada_es_un_error_claro(self):
        orig = crear_pdf(self.ruta("in", "doc.pdf"), 2, clave="buena")
        _, _, fin = self.correr("desbloquear", [orig], {"clave": "mala"})
        self.assertEqual(fin["estado"], "error")
        self.assertTrue(fin["mensaje"])

    def test_dividir_en_partes_de_n_paginas(self):
        orig = crear_pdf(self.ruta("in", "libro.pdf"), 5)
        m, _, fin = self.correr("dividir", [orig], {"modo": "cada_n", "valor": "2"})
        self.assertEqual(fin["estado"], "ok", fin)
        self.assertEqual(sorted(paginas_de(os.path.join(m["preparacion"], r)) for r in fin["salidas"]), [1, 2, 2])

    def test_unir_un_grupo_con_nombre_por_numero_de_grupo(self):
        a = crear_pdf(self.ruta("in", "a.pdf"), 2)
        b = crear_pdf(self.ruta("in", "b.pdf"), 3)
        c = crear_png(self.ruta("in", "c.png"))
        m, _, fin = self.correr("unir", [a, b, c], {"prefijo": "Facturas"}, indice=4)
        self.assertEqual(fin["estado"], "ok", fin)
        self.assertEqual(fin["salidas"], ["Facturas_0004.pdf"])
        self.assertEqual(paginas_de(os.path.join(m["preparacion"], "Facturas_0004.pdf")), 6)

    def test_unir_es_todo_o_nada_si_un_archivo_esta_danado(self):
        a = crear_pdf(self.ruta("in", "a.pdf"), 2)
        malo = self.ruta("in", "malo.pdf")
        with open(malo, "wb") as f:
            f.write(b"esto no es un pdf")
        m, _, fin = self.correr("unir", [a, malo])
        self.assertEqual(fin["estado"], "error")
        self.assertIn("malo.pdf", fin["mensaje"])
        self.assertEqual(fin.get("salidas", []), [])

    def test_convertir_imagen_a_pdf_y_omitir_lo_que_ya_es_pdf(self):
        img = crear_png(self.ruta("in", "foto.png"))
        m, _, fin = self.correr("convertir", [img])
        self.assertEqual(fin["estado"], "ok", fin)
        self.assertEqual(paginas_de(os.path.join(m["preparacion"], fin["salidas"][0])), 1)
        pdf = crear_pdf(self.ruta("in", "ya.pdf"), 1)
        _, _, fin2 = self.correr("convertir", [pdf])
        self.assertEqual((fin2["estado"], fin2["codigo"]), ("omitido", "ya_es_pdf"))

    def test_organizar_copia_con_carpeta_y_nombre_por_plantilla(self):
        orig = crear_pdf(self.ruta("in", "Proveedor Uno", "factura.pdf"), 1)
        os.utime(orig, (1_768_000_000, 1_768_000_000))               # enero de 2026
        antes = sha(orig)
        m, _, fin = self.correr("organizar", [orig],
                                {"plantilla_carpeta": "{anio}/{mes}/{carpeta}", "plantilla_nombre": "{n}_{nombre}"},
                                indice=7)
        self.assertEqual(fin["estado"], "ok", fin)
        rel = fin["salidas"][0].replace("\\", "/")
        self.assertEqual(rel, "2026/01/Proveedor Uno/0007_factura.pdf")
        copia = os.path.join(m["preparacion"], rel)
        self.assertEqual(sha(copia), antes)                          # copia exacta
        self.assertTrue(os.path.exists(orig))                        # el original sigue donde estaba

    def test_organizar_limpia_caracteres_no_permitidos_en_los_nombres(self):
        orig = crear_pdf(self.ruta("in", "x.pdf"), 1)
        m, _, fin = self.correr("organizar", [orig], {"plantilla_nombre": "{nombre}: copia?"})
        self.assertEqual(fin["estado"], "ok", fin)
        self.assertEqual(fin["salidas"], ["x_ copia_.pdf"])

    def test_organizar_rechaza_una_plantilla_con_marcas_desconocidas(self):
        orig = crear_pdf(self.ruta("in", "x.pdf"), 1)
        _, _, fin = self.correr("organizar", [orig], {"plantilla_nombre": "{nombre}_{proveedor}"})
        self.assertEqual((fin["estado"], fin["codigo"]), ("error", "plantilla"))
        self.assertIn("proveedor", fin["mensaje"])

    def test_organizar_no_permite_salir_de_la_carpeta_con_puntos_o_barras(self):
        orig = crear_pdf(self.ruta("in", "x.pdf"), 1)
        m, _, fin = self.correr("organizar", [orig], {"plantilla_carpeta": "../../fuera", "plantilla_nombre": "{nombre}"})
        self.assertEqual(fin["estado"], "ok", fin)
        self.assertFalse(fin["salidas"][0].startswith(".."))
        self.assertEqual(S.verificar_salidas(m["preparacion"], fin["salidas"]), [])

    @unittest.skipUnless(os.path.isdir(os.path.join(CODIGO, "tessdata")), "faltan los datos de OCR (carpeta tessdata del código probado)")
    def test_ocr_agrega_texto_a_un_escaneo(self):
        import pymupdf
        base = pymupdf.open()
        p = base.new_page()
        p.insert_text((72, 120), "FACTURA 2026 TOTAL PAGADO", fontsize=28)
        pix = p.get_pixmap(dpi=150)
        base.close()
        esc = pymupdf.open()
        q = esc.new_page(width=pix.width, height=pix.height)
        q.insert_image(q.rect, pixmap=pix)
        ruta = self.ruta("in", "escaneo.pdf")
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        esc.save(ruta)
        esc.close()
        m, _, fin = self.correr("ocr", [ruta], {"idioma": "spa+eng", "precision": "rapida", "enderezar": False},
                                timeout=180)
        self.assertEqual(fin["estado"], "ok", fin)
        d = pymupdf.open(os.path.join(m["preparacion"], fin["salidas"][0]))
        try:
            self.assertIn("FACTURA", d[0].get_text().upper())
        finally:
            d.close()

    # ---------------------------------------------------------------- errores
    def test_archivo_que_ya_no_existe(self):
        _, _, fin = self.correr("comprimir", [self.ruta("in", "no_esta.pdf")])
        self.assertEqual((fin["estado"], fin["codigo"]), ("error", "no_existe"))

    def test_pdf_danado_es_un_error_con_mensaje_claro(self):
        malo = self.ruta("in", "malo.pdf")
        os.makedirs(os.path.dirname(malo))
        with open(malo, "wb") as f:
            f.write(b"%PDF-1.4 basura basura basura")
        _, _, fin = self.correr("comprimir", [malo])
        self.assertEqual((fin["estado"], fin["codigo"]), ("error", "invalido"))
        self.assertTrue(fin["mensaje"])

    def test_operacion_desconocida(self):
        orig = crear_pdf(self.ruta("in", "a.pdf"), 1)
        _, _, fin = self.correr("magia_negra", [orig])
        self.assertEqual((fin["estado"], fin["codigo"]), ("error", "operacion_desconocida"))

    def test_una_salida_vacia_no_se_acepta(self):
        orig = crear_pdf(self.ruta("in", "a.pdf"), 1)
        _, _, fin = self.correr("vacia", [orig])
        self.assertEqual((fin["estado"], fin["codigo"]), ("error", "resultado_invalido"))

    def test_un_error_inesperado_no_mata_al_trabajador_que_sigue_con_la_siguiente(self):
        orig = crear_pdf(self.ruta("in", "a.pdf"), 1)
        pid = self.w.listo["pid"]
        _, _, f1 = self.correr("fallar", [orig])
        self.assertEqual((f1["estado"], f1["codigo"]), ("error", "inesperado"))
        _, _, f2 = self.correr("comprimir", [orig])
        self.assertEqual(f2["estado"], "ok", f2)
        self.assertIsNone(self.w.proc.poll())
        self.assertEqual(pid, self.w.listo["pid"])

    def test_el_ruido_en_la_salida_estandar_no_rompe_el_protocolo(self):
        orig = crear_pdf(self.ruta("in", "a.pdf"), 1)
        _, _, fin = self.correr("ruidosa", [orig])
        self.assertEqual(fin["estado"], "ok", fin)
        for linea in self.w.crudo:
            self.assertTrue(linea.startswith("{"), linea)          # solo JSON por el canal

    # ---------------------------------------------------------------- cancelación y avance
    def test_cancelar_a_mitad_de_una_tarea(self):
        orig = crear_pdf(self.ruta("in", "a.pdf"), 1)
        m = self.msg("dormir", [orig], {"segundos": 60})
        t0 = time.time()
        enviado = []

        def pedir(ev):
            if not enviado:
                enviado.append(1)
                self.w.enviar({"cmd": "cancelar", "id": m["id"]})
        _, fin = self.w.correr(m, alprogreso=pedir, timeout=20)
        self.assertEqual(fin["estado"], "cancelado")
        self.assertLess(time.time() - t0, 10)

    def test_una_cancelacion_para_otra_tarea_no_afecta_a_la_actual(self):
        orig = crear_pdf(self.ruta("in", "a.pdf"), 1)
        self.w.enviar({"cmd": "cancelar", "id": 999})
        _, _, fin = self.correr("comprimir", [orig])
        self.assertEqual(fin["estado"], "ok", fin)

    def test_el_avance_llega_con_fracciones_crecientes(self):
        orig = crear_pdf(self.ruta("in", "a.pdf"), 1)
        _, prog, fin = self.correr("dormir", [orig], {"segundos": 1.2})
        self.assertEqual(fin["estado"], "ok", fin)
        fr = [p["f"] for p in prog]
        self.assertTrue(len(fr) >= 2)
        self.assertEqual(fr, sorted(fr))
        self.assertTrue(all(0 <= f <= 1 for f in fr))
        self.assertLess(len(fr), 40)                                 # limitado: no una línea por cada 50 ms


if __name__ == "__main__":
    unittest.main()
