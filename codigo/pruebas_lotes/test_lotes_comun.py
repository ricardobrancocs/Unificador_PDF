"""
Pruebas de las ayudas comunes de las pruebas. Existen porque `proceso_vivo` se usa para afirmar «no quedó ningún
trabajador huérfano»: si la ayuda siempre dijera «muerto» (como pasaba en Windows al leer /proc), esas afirmaciones
pasarían sin comprobar nada.
"""
import subprocess
import sys
import time
import unittest

import os

from _comun import es_wine, proceso_vivo


class PruebasProcesoVivo(unittest.TestCase):
    def test_distingue_un_proceso_vivo_de_uno_muerto(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            time.sleep(0.5)
            self.assertTrue(proceso_vivo(p.pid), "un proceso que sigue corriendo debe figurar como vivo")
            p.kill()
            p.wait(timeout=10)
            fin = time.time() + 5
            while proceso_vivo(p.pid) and time.time() < fin:
                time.sleep(0.05)
            self.assertFalse(proceso_vivo(p.pid), "un proceso terminado debe figurar como muerto")
        finally:
            if p.poll() is None:
                p.kill()
                p.wait(timeout=10)

    def test_un_proceso_que_termino_solo_figura_como_muerto(self):
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait(timeout=30)
        self.assertFalse(proceso_vivo(p.pid))


class PruebasEsWine(unittest.TestCase):
    def test_en_linux_no_es_wine(self):
        if os.name != "posix":
            self.skipTest("solo tiene sentido en Linux; bajo Windows/Wine se comprueba en la prueba del Job Object")
        self.assertIs(es_wine(), False)


if __name__ == "__main__":
    unittest.main()
