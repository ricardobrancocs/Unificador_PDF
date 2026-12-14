#!/bin/sh
# Construye UnificadorPDF_4.2.1.exe a partir de la carpeta «paquete» (runtime + app). Ejecutar en Linux con NSIS 3.09 y Python 3.12.
# Orden OBLIGATORIO (el identificador de compilación depende de todos los archivos: nada puede cambiar después del paso 3):
#   1. app\*.py = las fuentes (se copian y se comprueba byte a byte)      4. --comprobar: el manifiesto corresponde al paquete
#   2. .pyc «unchecked-hash» de app\ con Python 3.12                      5. makensis con -DBUILD_ID=<id>
#   3. generar_compilacion.py: prohibidos, .pyc al día, app\compilacion.json + id   6. SHA-256 del .exe
# Uso: ./construir.sh [carpeta_con_las_fuentes]        (por defecto /home/claude/UnificadorPDF)
set -eu
AQUI=$(cd "$(dirname "$0")" && pwd)
FUENTES=${1:-/home/claude/UnificadorPDF}
PY=${PY:-python3.12}
cd "$AQUI"

if [ "${SOLO_EMPAQUETAR:-0}" = "1" ]; then        # solo para comprobar la reproducibilidad: usa el paquete y el manifiesto tal como están
  ID=$("$PY" generar_compilacion.py paquete --prohibidos prohibidos.txt --comprobar | sed -n 's/^ID=//p' | tail -1)
  test -n "$ID" || { echo "ERROR: el manifiesto no corresponde al paquete"; exit 1; }
  echo "== (solo empaquetar) ID=$ID"
else
echo "== 1. fuentes -> paquete/app"
for f in "$FUENTES"/*.py; do
  b=$(basename "$f")
  cp "$f" "paquete/app/$b"
  cmp "$f" "paquete/app/$b"
done
test -f paquete/runtime/pythonw.exe || { echo "ERROR: falta paquete/runtime/pythonw.exe"; exit 1; }

echo "== 2. .pyc de app (unchecked-hash, Python 3.12)"
rm -rf paquete/app/__pycache__
( cd paquete && "$PY" -m compileall -q -f --invalidation-mode unchecked-hash -d app app/*.py )

echo "== 3. identificador de compilación y manifiesto"
"$PY" generar_compilacion.py paquete --prohibidos prohibidos.txt | tee /tmp/generar_compilacion.out
ID=$(sed -n 's/^ID=//p' /tmp/generar_compilacion.out | tail -1)
test -n "$ID" || { echo "ERROR: no se obtuvo el identificador"; exit 1; }

echo "== 4. comprobación del manifiesto"
"$PY" generar_compilacion.py paquete --prohibidos prohibidos.txt --comprobar

fi
echo "== 4b. fechas de los archivos normalizadas (NSIS guarda la fecha de cada archivo dentro del .exe: sin esto, dos construcciones del"
echo "      mismo paquete no salen idénticas byte a byte; el contenido y el identificador no cambian)"
SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-1795132800}      # 2026-11-20 00:00:00 UTC
find paquete -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +

echo "== 5. makensis (BUILD_ID=$ID)"
SALIDA=${SALIDA:-salida/UnificadorPDF_4.2.1.exe}
rm -f "$SALIDA"
makensis -V2 -DMB_NECESARIOS=590 -DBUILD_ID="$ID" -DSALIDA="$SALIDA" UnificadorPDF.nsi > "${SALIDA%.exe}.makensis.log" 2>&1 || { tail -20 "${SALIDA%.exe}.makensis.log"; exit 1; }
grep -E "^(warning|error)" "${SALIDA%.exe}.makensis.log" || true

echo "== 6. resultado"
sha256sum "$SALIDA"
ls -l "$SALIDA"
echo "BUILD_ID=$ID"
