"""
Uso de memoria del motor masivo frente a la cantidad de documentos: la memoria del proceso principal NO debe crecer
con la cantidad de archivos (ni al importarlos ni al consultar el estado de un trabajo grande).

Se mide con `tracemalloc` (bytes que reserva Python mientras se hace la operación), que es repetible; la memoria real
de un equipo concreto se mide con `rendimiento/benchmark_lotes.py`. Aquí se usan archivos VACÍOS: lo que se prueba es
el trabajo de bases de datos y listas, no la lectura de documentos.

Nota de proceso: estas pruebas se escribieron DESPUÉS de implementar el importador y la consulta de estado (comprueban
una propiedad que ya existía), no antes; por eso se verificó con mutantes que pueden fallar (ver el informe).
"""
import os
import time
import tracemalloc
import unittest

from _comun import ConCarpeta
import lotes_db as L
import lotes_importar as I
import lotes_servicio as V

MB = 1024 * 1024


class MemoriaEscala(ConCarpeta):
    def vacios(self, n, carpeta="origen"):
        base = self.ruta(carpeta)
        for i in range(n):
            d = os.path.join(base, f"c{i % 40:02d}")
            if i < 40:
                os.makedirs(d, exist_ok=True)
            open(os.path.join(d, f"d_{i:06d}.pdf"), "wb").close()
        return base

    def pico_al_importar(self, n):
        origen = self.vacios(n, f"origen_{n}")
        base = L.BaseLotes(self.ruta(f"importar_{n}.db"))
        self.addCleanup(base.cerrar)
        tid = base.crear_trabajo("t", "organizar", {}, self.ruta(f"salida_{n}"))
        filtros = I.normalizar_filtros({"extensiones": [".pdf"]})
        tracemalloc.start()
        try:
            resumen = I.importar(base, tid, [origen], filtros)
            _, pico = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(resumen["nuevos"], n)
        return pico

    def test_importar_mas_archivos_no_necesita_mas_memoria(self):
        pequeno = self.pico_al_importar(2_000)
        grande = self.pico_al_importar(20_000)
        # 10 veces más archivos: el pico no puede ser proporcional (con una lista completa en memoria rondaría 10×)
        self.assertLess(grande, 2 * pequeno + 1 * MB, f"2.000 archivos: {pequeno / MB:.2f} MB; 20.000: {grande / MB:.2f} MB")
        self.assertLess(grande, 6 * MB)

    def test_consultar_el_estado_de_un_trabajo_grande_es_rapido_y_no_carga_las_tareas(self):
        n = 20_000
        origen = self.vacios(n)
        s = V.Servicio(self.ruta("datos"))
        self.addCleanup(s.apagar)
        r = s.crear_trabajo("grande", "organizar", {}, self.ruta("salida"), [origen], empezar=False)
        tid = r["trabajo_id"]
        s.base.crear_tareas(tid)
        self.assertEqual(s.base.contadores(tid)["total"], n)
        tiempos = []
        tracemalloc.start()
        try:
            for _ in range(20):
                t = time.perf_counter()
                filas = s.resumen_trabajos()
                tiempos.append(time.perf_counter() - t)
            _, pico = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(filas[0]["contadores"]["total"], n)
        self.assertLess(pico, 1 * MB, f"la consulta reservó {pico / MB:.2f} MB")
        self.assertLess(sorted(tiempos)[-2], 0.25, f"p95 de la consulta: {sorted(tiempos)[-2] * 1000:.1f} ms")

    def test_la_lista_de_tareas_se_pide_por_ventanas(self):
        n = 5_000
        origen = self.vacios(n)
        s = V.Servicio(self.ruta("datos"))
        self.addCleanup(s.apagar)
        r = s.crear_trabajo("v", "organizar", {}, self.ruta("salida"), [origen], empezar=False)
        s.base.crear_tareas(r["trabajo_id"])
        ventana = s.base.lista_tareas(r["trabajo_id"], None, 0, 200)
        self.assertEqual(len(ventana), 200)
        siguiente = s.base.lista_tareas(r["trabajo_id"], None, ventana[-1]["id"], 200)
        self.assertEqual(len(siguiente), 200)
        self.assertEqual(set(t["id"] for t in ventana) & set(t["id"] for t in siguiente), set())


if __name__ == "__main__":
    unittest.main()
