"""
Cierre brusco REAL: un proceso aparte ejecuta el motor, se le mata a la fuerza (SIGKILL / TerminateProcess) en pleno trabajo (sin avisarle) y un
segundo proceso «reabre el programa». Se comprueba: no quedan trabajadores huérfanos, no se pierde ni se duplica
ningún resultado, los originales no cambian y no quedan carpetas de preparación.
"""
import json
import os
import subprocess
import sys
import time
import unittest

from _comun import AQUI, CODIGO, ConCarpeta, proceso_vivo, sha
import lotes_db as L

GUION = r'''
import json, os, sys, time
sys.path.insert(0, {codigo!r})
import lotes_db as L, lotes_cola as C, lotes_importar as I
accion, ruta_db, origen, salida, espera = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], float(sys.argv[5])
base = L.BaseLotes(ruta_db)
cfg = dict(trabajadores=2, presupuesto_mb=4000, limite_proceso_mb=1500, margen_libre_mb=0, tiempo_max_s=120,
           max_intentos=2, reciclar_cada=200, gracia_cancelar_s=5)
m = C.Motor(base, cfg, al_evento=lambda e: None, extra_modulo="ops_prueba", extra_ruta={aqui!r})
if accion == "empezar":
    tid = base.crear_trabajo("Cierre brusco", "escribir", {{"espera": espera}}, salida)
    I.importar(base, tid, [origen], I.normalizar_filtros({{}}))
    m.iniciar()
    m.encolar(tid)
    print(json.dumps({{"trabajo": tid, "pids": []}}), flush=True)
    while True:
        time.sleep(0.1)
        if len(m.pids_trabajadores()) >= 2 and base.contadores(tid)["en_curso"] >= 2:
            print(json.dumps({{"pids": m.pids_trabajadores(), "yo": os.getpid()}}), flush=True)
            time.sleep(3600)
else:
    tid = int(sys.argv[6])
    info = m.recuperar()
    m.iniciar()
    m.reanudar(tid)
    estado = m.esperar(tid, timeout=120)
    print(json.dumps({{"info": {{k: (v if not isinstance(v, list) else len(v)) for k, v in info.items()}},
                      "estado": estado, "contadores": base.contadores(tid)}}), flush=True)
    m.detener()
'''


class PruebasCierreBrusco(ConCarpeta):
    def setUp(self):
        super().setUp()
        self.origen, self.salida = self.ruta("origen"), self.ruta("salida")
        os.makedirs(self.origen)
        os.makedirs(self.salida)
        for i in range(10):
            with open(os.path.join(self.origen, f"doc_{i:02d}.dat"), "wb") as f:
                f.write(b"contenido " + str(i).encode())
        self.guion = self.ruta("guion.py")
        with open(self.guion, "w", encoding="utf-8") as f:
            f.write(GUION.format(codigo=CODIGO, aqui=AQUI))
        self.db = self.ruta("lotes.db")

    def lanzar(self, *args, **kw):
        return subprocess.Popen([sys.executable, "-I", self.guion, *map(str, args)], stdout=subprocess.PIPE,
                                text=True, encoding="utf-8", **kw)

    def test_kill9_del_supervisor_no_pierde_ni_duplica_nada(self):
        originales = {f: sha(os.path.join(self.origen, f)) for f in os.listdir(self.origen)}
        p = self.lanzar("empezar", self.db, self.origen, self.salida, 40)       # tareas largas: si el trabajador no se va solo, se nota
        try:
            tid = json.loads(p.stdout.readline())["trabajo"]
            info = json.loads(p.stdout.readline())
            hijos = info["pids"]
            self.assertEqual(len(hijos), 2)
            p.kill()                                                    # sin aviso ni limpieza: SIGKILL en Linux, TerminateProcess en Windows
            p.wait(timeout=10)
        finally:
            if p.poll() is None:
                p.kill()
            p.stdout.close()
        fin = time.time() + 15                                          # los trabajadores se dan cuenta y se van solos
        while any(proceso_vivo(h) for h in hijos) and time.time() < fin:
            time.sleep(0.1)
        self.assertFalse([h for h in hijos if proceso_vivo(h)], "quedaron trabajadores huérfanos")
        # lo que quedó en la base: tareas «en curso» y un trabajo marcado como en marcha
        b = L.BaseLotes(self.db)
        try:
            self.assertEqual(b.trabajo(tid)["estado"], L.T_EN_CURSO)
            self.assertEqual(b.contadores(tid)["en_curso"], 2)
            b._con.execute("UPDATE trabajos SET opciones=? WHERE id=?", ('{"espera": 0}', tid))   # ahora rápidas
        finally:
            b.cerrar()
        # «reabrir el programa»
        q = self.lanzar("recuperar", self.db, self.origen, self.salida, 0, tid)
        try:
            salida = json.loads(q.stdout.readline())
            q.wait(timeout=60)
        finally:
            if q.poll() is None:
                q.kill()
            q.stdout.close()
        self.assertEqual(salida["info"]["tareas_devueltas"], 2)
        self.assertEqual(salida["estado"], L.T_TERMINADO)
        self.assertEqual(salida["contadores"]["ok"], 10)
        self.assertEqual(salida["contadores"]["error"], 0)
        presentes = sorted(f for f in os.listdir(self.salida) if not f.startswith("~"))
        self.assertEqual(presentes, [f"doc_{i:02d}.out" for i in range(10)])    # ni faltan, ni sobran, ni «(1)»
        self.assertFalse(os.path.exists(os.path.join(self.salida, "~UnificadorPDF_pendiente")))
        self.assertEqual({f: sha(os.path.join(self.origen, f)) for f in os.listdir(self.origen)}, originales)


if __name__ == "__main__":
    unittest.main()
