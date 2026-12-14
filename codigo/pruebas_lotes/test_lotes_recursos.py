"""Pruebas de la medición y el reparto de recursos (memoria, núcleos) del motor masivo."""
import os
import subprocess
import sys
import unittest

from _comun import ConCarpeta, es_wine
import lotes_recursos as R


class PruebasRecursos(ConCarpeta):
    def test_mide_la_memoria_de_un_proceso_ajeno(self):
        hijo = subprocess.Popen([sys.executable, "-c", "x = bytearray(60*1024*1024); import time; time.sleep(30)"])
        self.addCleanup(hijo.wait)
        self.addCleanup(hijo.kill)
        import time
        for _ in range(100):                                    # espera a que reserve la memoria
            mb = R.memoria_proceso_mb(hijo.pid)
            if mb and mb > 60:
                break
            time.sleep(0.05)
        self.assertGreater(mb, 60)
        self.assertLess(mb, 400)

    def test_memoria_de_un_proceso_que_no_existe_es_none(self):
        hijo = subprocess.Popen([sys.executable, "-c", "pass"])
        hijo.wait()
        self.assertIsNone(R.memoria_proceso_mb(hijo.pid))

    def test_memoria_libre_y_nucleos_son_razonables(self):
        self.assertGreater(R.memoria_libre_mb(), 100)
        self.assertGreaterEqual(R.nucleos(), 1)

    def test_configuracion_por_defecto_respeta_los_limites(self):
        c = R.configuracion_por_defecto(nucleos=8, libre_mb=16000)
        self.assertEqual(c["trabajadores"], 4)                 # mitad de los núcleos, máximo 4
        self.assertEqual(c["presupuesto_mb"], 9600)            # 60 % de la memoria libre
        c = R.configuracion_por_defecto(nucleos=1, libre_mb=2000)
        self.assertEqual(c["trabajadores"], 1)
        c = R.configuracion_por_defecto(nucleos=2, libre_mb=2000, trabajadores=6, presupuesto_mb=500)
        self.assertEqual((c["trabajadores"], c["presupuesto_mb"]), (2, 500))   # nunca más trabajadores que núcleos

    def test_estimacion_crece_con_el_tamano_y_la_operacion(self):
        chico = R.estimar_memoria_mb("comprimir", 1 * 1024 * 1024)
        grande = R.estimar_memoria_mb("comprimir", 800 * 1024 * 1024)
        self.assertLess(chico, grande)
        self.assertGreater(R.estimar_memoria_mb("ocr", 1024 * 1024), chico)
        self.assertGreater(R.estimar_memoria_mb("operacion_desconocida", 1024), 0)

    def test_admision_siempre_deja_pasar_la_primera_y_respeta_el_presupuesto(self):
        a = R.Admision(presupuesto_mb=1000, margen_libre_mb=0, libre=lambda: 10 ** 6)
        self.assertTrue(a.puede(5000))                         # la primera siempre (si no, nunca correría)
        a.reservar("t1", 5000)
        self.assertFalse(a.puede(10))                          # ya se pasó del presupuesto
        a.liberar("t1")
        a.reservar("t2", 400)
        self.assertTrue(a.puede(500))
        self.assertFalse(a.puede(700))
        self.assertEqual(a.en_uso(), 400)

    def test_admision_no_deja_pasar_si_queda_poca_memoria_libre_del_equipo(self):
        a = R.Admision(presupuesto_mb=10 ** 6, margen_libre_mb=500, libre=lambda: 700)
        a.reservar("t1", 100)
        self.assertFalse(a.puede(300))                         # dejaría menos de 500 MB libres
        self.assertTrue(a.puede(150))

    def test_las_extensiones_de_oficina_coinciden_con_las_del_programa(self):
        """El supervisor serializa LibreOffice según su propia lista (para no importar motor_pdf): no puede divergir."""
        import motor_pdf
        self.assertEqual(set(R.EXT_OFICINA), set(motor_pdf.EXT_OFFICE))

    @unittest.skipUnless(os.name == "nt", "los Job Objects son de Windows")
    def test_job_object_limita_la_memoria_de_un_proceso(self):
        if es_wine():
            self.skipTest("Wine no hace cumplir el tope de memoria de los Job Objects (comprobado: un proceso dentro del "
                          "Job reserva 600 MB con un tope de 200 y termina bien); solo se puede comprobar en Windows real")
        job = R.crear_job(limite_mb=200)
        self.assertTrue(job)
        # el hijo espera una orden ANTES de reservar memoria: así está garantizado que ya pertenece al Job
        hijo = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.readline(); x = bytearray(600*1024*1024)"],
                                stdin=subprocess.PIPE)
        try:
            self.assertTrue(R.asignar_job(job, hijo))
            hijo.stdin.write(b"\n")
            hijo.stdin.close()
            self.assertNotEqual(hijo.wait(timeout=60), 0)
        finally:
            if hijo.poll() is None:
                hijo.kill()
                hijo.wait(timeout=10)
            R.cerrar_job(job)


if __name__ == "__main__":
    unittest.main()
