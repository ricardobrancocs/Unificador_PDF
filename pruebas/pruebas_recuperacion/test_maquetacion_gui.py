"""La maquetación de la pestaña «Recientes» siempre termina (4.2.1).

Hallazgo con las pruebas de mutación: con cierto contenido, la primera vez que se abría la pestaña Tk se quedaba dando
vueltas para siempre (100 % de CPU, la ventana no respondía). Causa: el contenedor con barra dejaba su contenido a su
ancho NATURAL mientras calculaba la primera maquetación, y los textos que se parten según el ancho que reciben (y a la vez
piden el ancho que les toca) pueden no ponerse de acuerdo nunca. Ahora el contenido mide desde el primer momento lo mismo
que el lienzo, y además hay un disyuntor que corta cualquier otro bucle parecido.

Uso:  python -W error -m unittest discover -s pruebas_recuperacion -p test_maquetacion_gui.py   (necesita DISPLAY)
"""
import os
import sys
import types
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
CODIGO = os.environ.get("UNIFICADOR_CODIGO") or os.path.dirname(AQUI)
sys.path.insert(0, CODIGO)
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)
from test_recientes_gui import _pantalla  # noqa: E402

PANTALLA = unittest.skipUnless(_pantalla(), "sin pantalla virtual (arranca Xvfb y define DISPLAY)")


GUION_OSCILANTE = r"""
import sys, tkinter as tk
from tkinter import ttk
sys.path.insert(0, %(codigo)r)
import pestana_recientes as PR

raiz = tk.Tk()
raiz.geometry("900x400+0+0")
marco = ttk.Frame(raiz)
marco.pack(fill="both", expand=True)
d = PR.Desplazable(marco)


class Oscilante(ttk.Frame):
    # pide un ancho que depende del que acaba de recibir y que nunca coincide con él: como un texto que se parte según su ancho
    # y que, al partirse, pide otro ancho. Si el contenedor le deja su ancho natural, esto no termina nunca.
    def __init__(self, padre):
        super().__init__(padre, width=400, height=30)
        self.vueltas = 0
        self.bind("<Configure>", self._al_cambiar)

    def _al_cambiar(self, e):
        self.vueltas += 1
        self.configure(width=300 if e.width >= 350 else 500)


o = Oscilante(d.cuerpo)
o.grid(row=0, column=0, sticky="ew")
d.cuerpo.columnconfigure(0, weight=1)
for _ in range(8):
    raiz.update()
print("TERMINO", o.vueltas, d.cuerpo.winfo_width(), d.lienzo.winfo_width())
"""


@PANTALLA
class LaPrimeraMaquetacionTermina(unittest.TestCase):
    def test_un_contenido_que_pide_un_ancho_distinto_del_que_recibe_no_deja_a_tk_dando_vueltas(self):
        """Sin el arreglo, esto no termina nunca (por eso corre en otro proceso con tope de tiempo)."""
        import subprocess
        try:
            r = subprocess.run([sys.executable, "-c", GUION_OSCILANTE % {"codigo": CODIGO}], capture_output=True, text=True,
                               encoding="utf-8", timeout=40)
        except subprocess.TimeoutExpired:
            self.fail("la maquetación no terminó en 40 s: Tk se quedó dando vueltas")
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("TERMINO", r.stdout)
        vueltas = int(r.stdout.split()[1])
        self.assertLess(vueltas, 40, f"{vueltas} cambios de ancho: no se pusieron de acuerdo hasta pasado un buen rato")


@PANTALLA
class ContenidoSiempreAlAnchoDelLienzo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tkinter as tk
        from tkinter import ttk
        import pestana_recientes as PR
        cls.tk, cls.ttk, cls.PR = tk, ttk, PR
        cls.raiz = tk.Tk()
        cls.raiz.geometry("1100x400+0+0")                 # distinto de los 900 px con los que empieza el contenedor

    @classmethod
    def tearDownClass(cls):
        cls.raiz.destroy()

    def montar(self):
        ttk = self.ttk
        marco = ttk.Frame(self.raiz, width=800, height=300)
        marco.pack(fill="both", expand=True)
        d = self.PR.Desplazable(marco)
        ttk.Label(d.cuerpo, text="x" * 3).grid(row=0, column=0, sticky="w")       # su ancho natural es mucho menor que el del lienzo
        vistos = []
        sin_espia = d.cuerpo.update_idletasks

        def espia():
            vistos.append((d.lienzo.winfo_width(), int(float(d.lienzo.itemcget(d._ventana, "width")))))
            sin_espia()
        d.cuerpo.update_idletasks = espia
        self.addCleanup(marco.destroy)
        return d, vistos

    def test_antes_de_calcular_nada_el_contenido_ya_mide_lo_que_el_lienzo(self):
        """Cada vez que el contenedor deja que Tk maquete, el ancho del contenido ya es el del lienzo (no uno anterior).
        mutante: «Desplazable: el ancho no sigue al lienzo»."""
        d, vistos = self.montar()
        for _ in range(6):
            self.raiz.update()
        con_tamano = [(lienzo, item) for lienzo, item in vistos if lienzo > 1]
        self.assertTrue(con_tamano, "el contenedor nunca maquetó con tamaño")
        malos = [(lienzo, item) for lienzo, item in con_tamano if abs(item - lienzo) > 1]
        self.assertEqual(malos, [], f"se maquetó con un ancho distinto del del lienzo (lienzo, contenido): {malos[:5]}")

    def test_si_la_ventana_cambia_de_ancho_el_contenido_la_sigue(self):
        d, _ = self.montar()
        for _ in range(4):
            self.raiz.update()
        for ancho in (700, 1100, 650):
            self.raiz.geometry(f"{ancho}x400+0+0")
            for _ in range(4):
                self.raiz.update()
            self.assertLessEqual(abs(d.cuerpo.winfo_width() - d.lienzo.winfo_width()), 1, ancho)


@PANTALLA
class BarraYAltoDelContenedor(unittest.TestCase):
    """La barra solo aparece si el contenido no cabe, desaparece cuando vuelve a caber y, si cabe, el contenido ocupa todo el alto
    (así las listas se siguen estirando con la ventana). Lo que pide más alto se nota aunque nadie avise (vigilante de 0,3 s)."""
    @classmethod
    def setUpClass(cls):
        import tkinter as tk
        from tkinter import ttk
        import pestana_recientes as PR
        cls.tk, cls.ttk, cls.PR = tk, ttk, PR
        cls.raiz = tk.Tk()
        cls.raiz.geometry("900x420+0+0")

    @classmethod
    def tearDownClass(cls):
        cls.raiz.destroy()

    def montar(self, alto_contenido):
        ttk = self.ttk
        marco = ttk.Frame(self.raiz, width=880, height=300)
        marco.pack(fill="both", expand=True)
        d = self.PR.Desplazable(marco)
        relleno = ttk.Frame(d.cuerpo, width=100, height=alto_contenido)
        relleno.grid(row=0, column=0, sticky="nsew")
        d.cuerpo.rowconfigure(0, weight=1)
        d.cuerpo.columnconfigure(0, weight=1)
        self.addCleanup(marco.destroy)
        self.asentar()
        return d, relleno

    def asentar(self, veces=8):
        for _ in range(veces):
            self.raiz.update()

    def esperar(self, segundos):
        import time
        t0 = time.time()
        while time.time() - t0 < segundos:
            self.raiz.update()
            time.sleep(0.02)

    def test_si_cabe_no_hay_barra_y_el_contenido_ocupa_todo_el_alto(self):
        """mutante: «Desplazable: contenido no se estira»"""
        d, _ = self.montar(alto_contenido=40)
        self.assertFalse(d.con_barra)
        self.assertFalse(d.barra.winfo_ismapped())
        self.assertLessEqual(abs(d.cuerpo.winfo_height() - d.lienzo.winfo_height()), 1)
        self.assertGreater(d.cuerpo.winfo_height(), 100)

    def test_si_no_cabe_aparece_la_barra(self):
        d, _ = self.montar(alto_contenido=2000)
        self.assertTrue(d.con_barra)
        self.assertTrue(d.barra.winfo_ismapped())
        self.assertGreaterEqual(d.cuerpo.winfo_height(), 2000)

    def test_cuando_vuelve_a_caber_la_barra_desaparece_y_se_vuelve_arriba(self):
        """mutante: «Desplazable: nunca oculta la barra»"""
        d, relleno = self.montar(alto_contenido=2000)
        d.lienzo.yview_moveto(0.5)
        self.assertGreater(d.lienzo.yview()[0], 0.2)
        relleno.configure(height=40)
        d.reajustar()
        self.asentar()
        self.assertFalse(d.con_barra)
        self.assertFalse(d.barra.winfo_ismapped())
        self.assertEqual(d.lienzo.yview()[0], 0.0, "al desaparecer la barra el contenido debe quedar arriba del todo")

    def test_si_algo_pide_mas_alto_y_nadie_avisa_el_vigilante_lo_nota(self):
        """mutante: «Desplazable: sin vigilante». Tk no avisa cuando cambia el alto que PIDE un contenido."""
        d, relleno = self.montar(alto_contenido=40)
        self.assertFalse(d.con_barra)
        relleno.configure(height=2000)                              # sin llamar a reajustar()
        self.esperar(1.0)
        self.assertTrue(d.con_barra, "el contenedor no se enteró de que el contenido pasó a no caber")

    def test_el_vigilante_se_apaga_al_destruir_el_contenedor(self):
        d, _ = self.montar(alto_contenido=40)
        marco = d.lienzo.master
        marco.destroy()
        self.esperar(0.8)                                           # si siguiera vigilando una ventana destruida daría error
        self.assertFalse(d._vivo)


@PANTALLA
class SeCierraLimpio(unittest.TestCase):
    """Las tareas del contenedor se programan en la ventana principal, como las del resto del programa: quien cancela todo
    desde la ventana y la destruye (las pruebas de Lotes lo hacen) no se encuentra con un error ni se queda con una ventana viva."""

    def test_cancelar_todo_desde_la_ventana_y_destruirla_no_falla(self):
        import tkinter as tk
        from tkinter import ttk
        import pestana_recientes as PR
        raiz = tk.Tk()
        try:
            marco = ttk.Frame(raiz)
            marco.pack(fill="both", expand=True)
            d = PR.Desplazable(marco)
            ttk.Label(d.cuerpo, text="algo").grid()
            for _ in range(4):
                raiz.update()
            d.reajustar()                                          # deja una tarea pendiente (after_idle)
            for pendiente in raiz.tk.splitlist(raiz.tk.call("after", "info")):
                raiz.after_cancel(pendiente)
            raiz.destroy()                                         # antes: TclError «can't delete Tcl command»
        except tk.TclError as e:
            self.fail(f"cerrar la ventana falló: {e}")
        finally:
            try:
                raiz.destroy()
            except tk.TclError:
                pass

    def test_una_tarea_pendiente_de_un_contenedor_destruido_no_da_error(self):
        """mutante: «Desplazable: sin guarda de destrucción»"""
        import tkinter as tk
        from tkinter import ttk
        import pestana_recientes as PR
        raiz = tk.Tk()
        errores = []
        raiz.report_callback_exception = lambda *a: errores.append(a[1])
        try:
            marco = ttk.Frame(raiz)
            marco.pack(fill="both", expand=True)
            d = PR.Desplazable(marco)
            for _ in range(4):
                raiz.update()
            d.reajustar()                                          # tarea pendiente…
            marco.destroy()                                        # …y el contenedor desaparece antes de que se ejecute
            for _ in range(4):
                raiz.update()
        finally:
            raiz.destroy()
        self.assertEqual(errores, [])


class Etiqueta:
    """Lo mínimo de una etiqueta de Tk para probar la lógica de _texto_que_se_ajusta sin pantalla."""
    def __init__(self):
        self.wraplength = 0
        self.cambios = 0
        self.eventos = {}

    def bind(self, evento, f):
        self.eventos[evento] = f

    def configure(self, **k):
        if "wraplength" in k:
            self.wraplength = k["wraplength"]
            self.cambios += 1

    def cget(self, clave):
        return self.wraplength


def evento(ancho):
    return types.SimpleNamespace(width=ancho)


class TextoQueSeAjusta(unittest.TestCase):
    def preparar(self, reloj=None):
        import pestana_recientes as PR
        peticiones = []
        yo = types.SimpleNamespace(px=lambda n: n, desplazable=types.SimpleNamespace(reajustar=lambda: peticiones.append(1)),
                                   _reloj=reloj)
        e = Etiqueta()
        PR.PestanaRecientes._texto_que_se_ajusta(yo, e)
        return e, e.eventos["<Configure>"], peticiones

    def test_parte_el_texto_al_ancho_que_recibe(self):
        e, al_cambiar, _ = self.preparar()
        al_cambiar(evento(500))
        self.assertEqual(e.wraplength, 496)

    def test_nunca_se_parte_en_menos_de_120(self):
        e, al_cambiar, _ = self.preparar()
        al_cambiar(evento(50))
        self.assertEqual(e.wraplength, 120)

    def test_si_el_ancho_no_cambia_no_pide_otra_maquetacion(self):
        """Cada Configure repetido sin cambio pedía recalcular todo: así se alimentaba el bucle."""
        e, al_cambiar, peticiones = self.preparar()
        al_cambiar(evento(500))
        antes = (e.cambios, len(peticiones))
        for _ in range(20):
            al_cambiar(evento(500))
        self.assertEqual((e.cambios, len(peticiones)), antes)

    def test_un_ancho_distinto_si_pide_maquetar_otra_vez(self):
        e, al_cambiar, peticiones = self.preparar()
        al_cambiar(evento(500))
        n = len(peticiones)
        al_cambiar(evento(430))
        self.assertEqual((e.wraplength, len(peticiones)), (426, n + 1))

    def test_disyuntor_un_texto_que_cambia_sin_parar_se_deja_quieto(self):
        """Si dos medidas se persiguen una a la otra (500, 400, 500, 400…) se corta: la CPU no se queda dando vueltas."""
        e, al_cambiar, peticiones = self.preparar()
        for i in range(400):
            al_cambiar(evento(500 if i % 2 == 0 else 400))
        self.assertLess(e.cambios, 60, f"{e.cambios} cambios seguidos: no se cortó")

    def test_el_disyuntor_no_estorba_a_quien_cambia_de_ancho_de_verdad_y_poco_a_poco(self):
        e, al_cambiar, _ = self.preparar()
        for ancho in range(900, 400, -20):                       # arrastrar el borde de la ventana: 25 cambios distintos
            al_cambiar(evento(ancho))
        self.assertEqual((e.wraplength, e.cambios), (416, 25))


if __name__ == "__main__":
    unittest.main()
