"""
Los textos de ayuda no deben prometer algo que el equipo no puede hacer: sin arrastrar y soltar (Linux), la pantalla
vacía del editor no puede decir «o arrastrándolo aquí».
"""
import unittest

import _comun  # noqa: F401  (prepara sys.path)
import editor_pdf as E


class TextoDelEditorSinDocumento(unittest.TestCase):
    def test_con_arrastrar_y_soltar_lo_menciona(self):
        self.assertIn("arrastrándolo aquí", E.texto_sin_documento(True))

    def test_sin_arrastrar_y_soltar_no_lo_promete(self):
        t = E.texto_sin_documento(False)
        self.assertNotIn("arrastr", t.lower())
        self.assertIn("Abrir documento", t)          # sigue diciendo cómo abrir uno
        self.assertIn("Desde la lista", t)

    def test_el_resto_del_texto_es_igual_en_ambos_casos(self):
        # solo cambia la frase de arrastrar: lo demás (qué se puede hacer con el documento) se conserva
        for t in (E.texto_sin_documento(True), E.texto_sin_documento(False)):
            self.assertIn("escribir, marcar", t)
            self.assertIn("poner tu firma", t)


if __name__ == "__main__":
    unittest.main()
