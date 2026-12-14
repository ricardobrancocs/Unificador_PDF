"""Operaciones SOLO para pruebas (el trabajador las carga con --extra-modulo). No viajan en el programa final."""
import os
import sys
import time


def registrar(O):
    def dormir(ctx):
        t0 = time.time()
        total = float(ctx.opciones.get("segundos", 30))
        while time.time() - t0 < total:
            ctx.trabajo.revisar()
            ctx.progreso((time.time() - t0) / total, "durmiendo")
            time.sleep(0.05)
        return _salida(ctx, b"fin")

    def ruidosa(ctx):
        print("RUIDO en stdout que no debe romper el protocolo")
        sys.stderr.write("RUIDO en stderr\n")
        os.write(1, b"RUIDO directo al descriptor 1\n")
        return _salida(ctx, b"ok")

    def vacia(ctx):
        return _salida(ctx, b"")

    def fallar(ctx):
        raise RuntimeError("fallo inventado de la prueba")

    def morir(ctx):
        os._exit(9)

    def colgar(ctx):
        time.sleep(3600)

    def comer_memoria(ctx):
        bloque = bytearray(int(ctx.opciones.get("mb", 300)) * 1024 * 1024)
        for i in range(0, len(bloque), 4096):
            bloque[i] = 1                                   # tocar las páginas para que cuenten como memoria real
        time.sleep(float(ctx.opciones.get("segundos", 20)))
        return _salida(ctx, b"memoria")

    def escribir(ctx):
        """Operación rápida para pruebas de volumen: copia el tamaño del archivo de entrada a un archivo de salida."""
        ruta = ctx.archivos[0]["ruta"]
        nombre = os.path.splitext(os.path.basename(ruta))[0] + ".out"
        espera = float(ctx.opciones.get("espera", 0))
        if espera:
            t0 = time.time()
            while time.time() - t0 < espera:
                ctx.trabajo.revisar()
                time.sleep(0.01)
        with open(os.path.join(ctx.prep, nombre), "wb") as f:
            f.write(b"salida de " + os.path.basename(ruta).encode())
        return {"salidas": [nombre], "avisos": []}

    def eco_secreto(ctx):
        """Comprueba que la clave llegó (solo por memoria) y NO la repite en ninguna salida ni mensaje."""
        if ctx.opciones.get("clave") != "CLAVE-SECRETA-123":
            raise RuntimeError("la clave no llegó al trabajador")
        return escribir(ctx)

    def fallar_si_marca(ctx):
        """Falla mientras exista el archivo-marca indicado (para probar reintentos)."""
        if os.path.exists(ctx.opciones["marca"]):
            raise RuntimeError("falla mientras exista la marca")
        return escribir(ctx)

    def morir_si_marca(ctx):
        if os.path.exists(ctx.opciones["marca"]):
            os._exit(11)
        return escribir(ctx)

    def morir_una_vez(ctx):
        """Muere la primera vez (y borra la marca para que el reintento funcione)."""
        if os.path.exists(ctx.opciones["marca"]):
            os.remove(ctx.opciones["marca"])
            os._exit(12)
        return escribir(ctx)

    for nombre, f in {"dormir": dormir, "ruidosa": ruidosa, "vacia": vacia, "fallar": fallar, "morir": morir,
                      "colgar": colgar, "comer_memoria": comer_memoria, "escribir": escribir,
                      "fallar_si_marca": fallar_si_marca, "morir_si_marca": morir_si_marca,
                      "morir_una_vez": morir_una_vez, "eco_secreto": eco_secreto}.items():
        O.registrar(nombre, f)


def _salida(ctx, datos):
    nombre = f"salida_{ctx.id}.bin"
    with open(os.path.join(ctx.prep, nombre), "wb") as f:
        f.write(datos)
    return {"salidas": [nombre], "avisos": []}
