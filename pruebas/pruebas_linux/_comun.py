"""Ayudas comunes de las pruebas de compatibilidad con Linux (solo biblioteca estándar)."""
import os
import shutil
import sys
import tempfile
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
# Igual que en las demás baterías: UNIFICADOR_CODIGO apunta al código que se quiere probar (p. ej. el instalado por el .deb).
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
if CODIGO not in sys.path:
    sys.path.insert(0, CODIGO)


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="linux_prueba_")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def ruta(self, *partes):
        return os.path.join(self.dir, *partes)

    def crear(self, *partes, contenido=b"contenido"):
        r = self.ruta(*partes)
        os.makedirs(os.path.dirname(r), exist_ok=True)
        with open(r, "wb") as f:
            f.write(contenido)
        return r
