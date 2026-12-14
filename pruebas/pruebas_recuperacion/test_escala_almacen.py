"""Que restaurar no cueste más cuanto más grande es la carpeta de copias (4.2.1).

Medido con 10.000 documentos (20.000 copias): restaurar tardaba ~1,7 s porque, después de volver a poner la copia, hacía una
limpieza COMPLETA de toda la carpeta (leer y medir las 20.000 copias). Guardar una copia ya evitaba eso (solo poda ese archivo y
revisa todo si hace falta); restaurar debe hacer lo mismo y conservar exactamente las mismas garantías.

Qué cambio de código hace fallar cada prueba:
  * test_restaurar_no_revisa_toda_la_carpeta: volver a llamar a limpiar() incondicional en restaurar().
  * test_restaurar_sigue_respetando_el_espacio_total: quitar la revisión total (o no aplicar ninguna poda) tras restaurar.
  * test_restaurar_sigue_podando_las_copias_de_ese_archivo: dejar de aplicar el límite de versiones por archivo.
  * test_restaurar_conserva_lo_actual_aunque_ella_sola_pase_del_espacio_total: no proteger la copia «Antes de restaurar…».
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_almacen import Base  # noqa: E402

MB = 1024 * 1024


class RestaurarEnCarpetasGrandes(Base):
    def preparar(self, contenido_bueno=b"%PDF version buena", contenido_malo=b"%PDF version con el error"):
        ruta = self.archivo(contenido=contenido_bueno)
        meta = self.a.guardar_version(ruta, "Rotar")
        self.reloj.avanzar(60)
        with open(ruta, "wb") as f:
            f.write(contenido_malo)
        return ruta, meta

    def test_restaurar_no_revisa_toda_la_carpeta(self):
        for i in range(30):                               # otras copias de otros archivos: lo que hace crecer la carpeta
            self.a.guardar_version(self.archivo(f"otro_{i}.pdf", contenido=f"%PDF otro {i}".encode()), "Rotar")
        ruta, meta = self.preparar()
        llamadas = {"limpiar": 0, "versiones_de_todo": 0}
        original_limpiar, original_versiones = self.a.limpiar, self.a.versiones

        def limpiar(*a, **k):
            llamadas["limpiar"] += 1
            return original_limpiar(*a, **k)

        def versiones(*a, **k):
            if not a and not k.get("ruta"):
                llamadas["versiones_de_todo"] += 1
            return original_versiones(*a, **k)

        self.a.limpiar, self.a.versiones = limpiar, versiones
        self.a.restaurar(meta["id"])
        self.assertEqual(llamadas, {"limpiar": 0, "versiones_de_todo": 0})
        self.assertEqual(self.leer(ruta), b"%PDF version buena")

    def test_restaurar_sigue_respetando_el_espacio_total(self):
        self.a.guardar_ajustes({"max_mb_total": 1, "max_mb_archivo": 50, "max_versiones": 50})
        grande = b"%PDF " + b"x" * (600 * 1024)
        ruta = self.archivo(contenido=grande + b"a")
        meta = self.a.guardar_version(ruta, "Rotar")          # una copia de ~600 KB: cabe
        self.reloj.avanzar(60)
        with open(ruta, "wb") as f:
            f.write(grande + b"error")
        self.a.restaurar(meta["id"])                          # guardar lo actual (~600 KB más) pasaría del 1 MB total
        self.assertEqual(self.leer(ruta), grande + b"a")
        self.assertLessEqual(self.a.uso_bytes(), 1 * MB)
        conservada = [v for v in self.a.versiones(ruta) if "restaurar" in v["motivo"].lower()]
        self.assertEqual(len(conservada), 1, "la copia de lo que había antes de restaurar debe seguir allí")
        self.assertEqual(self.leer(self.a.ruta_de_version(conservada[0]["id"])), grande + b"error")

    def test_restaurar_sigue_podando_las_copias_de_ese_archivo(self):
        ruta = self.archivo(contenido=b"%PDF v0")
        copias = [self.a.guardar_version(ruta, "Rotar")]
        for i in range(1, 6):
            self.reloj.avanzar(60)
            with open(ruta, "wb") as f:
                f.write(f"%PDF v{i}".encode())
            copias.append(self.a.guardar_version(ruta, "Rotar"))
        self.a.guardar_ajustes({"max_versiones": 3})
        self.reloj.avanzar(60)
        with open(ruta, "wb") as f:
            f.write(b"%PDF actual con error")
        self.a.restaurar(copias[-1]["id"])
        self.assertLessEqual(len(self.a.versiones(ruta)), 3)

    def test_restaurar_conserva_lo_actual_aunque_ella_sola_pase_del_espacio_total(self):
        self.a.guardar_ajustes({"max_mb_total": 1, "max_mb_archivo": 50, "max_versiones": 50})
        ruta = self.archivo(contenido=b"%PDF corto bueno")
        meta = self.a.guardar_version(ruta, "Rotar")
        self.reloj.avanzar(60)
        grande_con_error = b"%PDF " + b"y" * (1200 * 1024)              # lo actual pesa más que todo el espacio permitido
        with open(ruta, "wb") as f:
            f.write(grande_con_error)
        self.a.restaurar(meta["id"])
        self.assertEqual(self.leer(ruta), b"%PDF corto bueno")
        conservada = [v for v in self.a.versiones(ruta) if "restaurar" in v["motivo"].lower()]
        self.assertEqual(len(conservada), 1, "lo que había antes de restaurar nunca se borra en el mismo paso")
        self.assertEqual(self.leer(self.a.ruta_de_version(conservada[0]["id"])), grande_con_error)

    def test_restaurar_no_borra_la_copia_que_conserva_lo_actual(self):
        ruta, meta = self.preparar()
        self.a.guardar_ajustes({"max_versiones": 1})
        self.reloj.avanzar(60)
        self.a.restaurar(meta["id"])
        quedan = self.a.versiones(ruta)
        self.assertEqual(len(quedan), 1)
        self.assertEqual(self.leer(self.a.ruta_de_version(quedan[0]["id"])), b"%PDF version con el error")


if __name__ == "__main__":
    unittest.main()
