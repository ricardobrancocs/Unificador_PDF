#!/usr/bin/env python3
"""Mutantes del bloque 4.2.0 del desinstalador (carpeta «recuperacion»): cada uno rompe a propósito una defensa;
probar_instalador_nsis_4.2.0.py nuevo DEBE fallar. Los ejecutables mutantes se crean en salida_pruebas_420/mut/.
Uso: DISPLAY=:77 python3 mutantes_instalador_4.2.0.py [carpeta_evidencias] [R1 R2 ...]"""
import os, shutil, subprocess, sys

RAIZ = "/home/claude/build"
AQUI = RAIZ + "/pruebas_nsis/instalador"
MUT = RAIZ + "/salida_pruebas_420/mut"
EVID = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("R") else "/home/claude/ev420/desinstalador"
SOLO = [a for a in sys.argv[1:] if a.startswith("R")]
IDS = {"A": "aaaaaaaaaaaa", "B": "bbbbbbbbbbbb"}

# (id, nombre, original (UNA vez), mutante)
MUTANTES = [
    ("R1", "recuperacion_no_se_borra",
     '    StrCpy $R0 "$Base\\recuperacion"\n    StrCpy $R2 "$Base"\n    StrCpy $R3 "recuperacion"\n    Call un.BorrarCarpetaFija\n    StrCpy $Tmp2 "los recientes y las copias de seguridad"\n    Call un.Anotar\n',
     ""),
    ("R2", "recuperacion_con_RMDir_r_sigue_enlaces",
     '    StrCpy $R0 "$Base\\recuperacion"\n    StrCpy $R2 "$Base"\n    StrCpy $R3 "recuperacion"\n    Call un.BorrarCarpetaFija\n',
     '    RMDir /r "$Base\\recuperacion"\n    StrCpy $R1 0\n'),
    ("R3", "recuperacion_nombre_equivocado",
     '    StrCpy $R0 "$Base\\recuperacion"\n    StrCpy $R2 "$Base"\n    StrCpy $R3 "recuperacion"\n',
     '    StrCpy $R0 "$Base\\recuperaciones"\n    StrCpy $R2 "$Base"\n    StrCpy $R3 "recuperaciones"\n'),
    ("R4", "recuperacion_se_borra_tambien_en_silencio",
     '/SD IDNO IDNO conservar', '/SD IDYES IDNO conservar'),
    ("R5", "recuperacion_fuera_de_la_rama_de_confirmacion",
     '  conservar:\n', '  conservar:\n  RMDir /r "$Base\\recuperacion"\n'),
]


def construir(nsi, letra):
    r = subprocess.run(["makensis", "-V1", f"-DBUILD_ID={IDS[letra]}", f"-DPAQUETE=pruebas_nsis/instalador/mini/{letra}",
                        f"-DSALIDA=salida_pruebas_420/mut/mini_{letra}.exe", "-DMB_NECESARIOS=10", nsi], cwd=RAIZ, capture_output=True, text=True)
    return r.returncode == 0, r.stdout + r.stderr


def main():
    os.makedirs(EVID, exist_ok=True)
    os.makedirs(MUT, exist_ok=True)
    original = open(RAIZ + "/UnificadorPDF.nsi", encoding="utf-8").read()
    resumen = []
    for ident, nombre, viejo, nuevo in MUTANTES:
        if SOLO and ident not in SOLO:
            continue
        if original.count(viejo) != 1:
            resumen.append((ident, nombre, "ERROR: el texto a mutar aparece %d veces" % original.count(viejo)))
            print(resumen[-1])
            continue
        open(RAIZ + "/_mutante.nsi", "w", encoding="utf-8").write(original.replace(viejo, nuevo))
        bien = True
        for letra in "AB":
            ok_, log = construir("_mutante.nsi", letra)
            bien = bien and ok_
            if not ok_:
                resumen.append((ident, nombre, "ERROR: el mutante no compila\n" + log[-500:]))
                print(resumen[-1])
                break
        if not bien:
            continue
        env = dict(os.environ, DISPLAY=os.environ.get("DISPLAY", ":77"), UP_EXE_DIR=MUT)
        r = subprocess.run([sys.executable, AQUI + "/probar_instalador_nsis_4.2.0.py", "nuevo"], env=env, capture_output=True, text=True,
                           timeout=1500)
        salida = r.stdout + r.stderr
        fallos = [l.strip() for l in salida.splitlines() if "✗ FALLA" in l]
        murio = bool(fallos) or "RESULTADO: OK" not in salida
        with open(os.path.join(EVID, "04_mutante_desinstalador_%s_%s.txt" % (ident, nombre)), "w", encoding="utf-8") as f:
            f.write("MUTANTE %s (%s): %s\n" % (ident, nombre, "MUERTO (las pruebas lo detectan)" if murio else "SOBREVIVE"))
            f.write("-" * 70 + "\n- ORIGINAL:\n%s\n+ MUTANTE:\n%s\n" % (viejo, nuevo) + "-" * 70 + "\n" + salida)
        resumen.append((ident, nombre, "MUERTO" if murio else "SOBREVIVE", len(fallos)))
        print(resumen[-1], flush=True)
    if os.path.exists(RAIZ + "/_mutante.nsi"):
        os.remove(RAIZ + "/_mutante.nsi")
    vivos = [r for r in resumen if r[2] != "MUERTO"]
    with open(os.path.join(EVID, "04_mutantes_desinstalador_RESUMEN.txt"), "w", encoding="utf-8") as f:
        for r in resumen:
            f.write("%-4s %-46s %s%s\n" % (r[0], r[1], r[2], ("  (%d comprobaciones fallan)" % r[3]) if len(r) > 3 else ""))
        f.write("\nTotal: %d mutantes, %d muertos, %d sobreviven/error\n" % (len(resumen), len(resumen) - len(vivos), len(vivos)))
    print("TOTAL: %d mutantes, %d sobreviven/error" % (len(resumen), len(vivos)))
    return 1 if vivos else 0


if __name__ == "__main__":
    sys.exit(main())
