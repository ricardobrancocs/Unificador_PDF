#!/bin/bash
# =============================================================================================================
#  Construye  unificador-pdf_<versión>_amd64.deb   (Ubuntu 24.04+, Debian 13+, Linux Mint 22+; solo 64 bits x86)
#
#  Uso:   ./construir_deb.sh [carpeta_con_las_fuentes]        (por defecto /home/claude/UnificadorPDF_4)
#  Pasos: 1. Python propio (CPython 3.12.12 de «python-build-standalone»), con SHA-256 verificado. El Tcl/Tk NO se
#            lleva: se usa el de la distribución (libtcl8.6/libtk8.6), porque el del Python portátil no tiene Xft
#         2. instalar EXACTAMENTE las versiones de requirements.txt (ruedas guardadas en ruedas/, con SHA-256)
#         3. quitar lo que sobra (pruebas, cabeceras, pip) y copiar el programa + tessdata + íconos
#         4. precompilar el bytecode (en /usr el sistema no deja escribirlo al ejecutar)
#         5. documentos: COMPONENTES.txt (qué lleva, versión y SHA-256 de cada pieza) y licencias reales
#         6. metadatos (control, md5sums), permisos y dpkg-deb
#  Necesita: bash, dpkg-deb, curl, ImageMagick («convert»), acceso a PyPI y a github.com (solo la primera vez).
# =============================================================================================================
set -euo pipefail
AQUI=$(cd "$(dirname "$0")" && pwd)
FUENTES=${1:-/home/claude/UnificadorPDF_4}
VERSION=$(sed -n 's/^APP_VERSION = "\(.*\)"/\1/p' "$FUENTES/unificador_pdf.py")
[ -n "$VERSION" ] || { echo "No se pudo leer APP_VERSION"; exit 1; }

# --- el Python que se lleva (última publicación de python-build-standalone con CPython 3.12.12 y Tcl/Tk 8.6; ver informe) ---
PBS_ETIQUETA=20251217
PBS_ARCHIVO="cpython-3.12.12+${PBS_ETIQUETA}-x86_64-unknown-linux-gnu-install_only.tar.gz"
PBS_SHA256=e065aa467072547dfcc1ebc58d5302b02e89e40bfc972e179d2bfce204e03450      # el publicado en SHA256SUMS de esa release
PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_ETIQUETA}/${PBS_ARCHIVO//+/%2B}"

DESCARGAS=$AQUI/descargas/python_tk86
RUEDAS=$AQUI/ruedas
ARBOL=$AQUI/arbol
SALIDA=$AQUI/salida
DEB=$SALIDA/unificador-pdf_${VERSION}_amd64.deb
DEST=/usr/lib/unificador-pdf              # dónde queda instalado
RAIZ=$ARBOL$DEST
PY=$RAIZ/python/bin/python3
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(date +%s)}
export PIP_DISABLE_PIP_VERSION_CHECK=1
export LC_ALL=C.UTF-8

echo "== 1. Python propio"
mkdir -p "$DESCARGAS" "$RUEDAS" "$SALIDA"
if [ ! -f "$DESCARGAS/$PBS_ARCHIVO" ]; then curl -fsSL -o "$DESCARGAS/$PBS_ARCHIVO" "$PBS_URL"; fi
REAL=$(sha256sum "$DESCARGAS/$PBS_ARCHIVO" | cut -d' ' -f1)
[ "$REAL" = "$PBS_SHA256" ] || { echo "SHA-256 del Python NO coincide: $REAL"; exit 1; }
rm -rf "$ARBOL"; mkdir -p "$RAIZ"
tar -xzf "$DESCARGAS/$PBS_ARCHIVO" -C "$RAIZ"            # crea $RAIZ/python

echo "== 2. Dependencias fijadas (requirements.txt)"
"$PY" -I -m pip download -q --no-deps --only-binary=:all: -r "$FUENTES/requirements.txt" -d "$RUEDAS"
"$PY" -I -m pip install -q --no-index --find-links "$RUEDAS" --no-deps --no-compile --only-binary=:all: \
      -r "$FUENTES/requirements.txt"
"$PY" -I -m pip check

echo "== 3. Quitar lo que sobra y copiar el programa"
LIB=$RAIZ/python/lib/python3.12
rm -rf "$RAIZ/python/include" "$RAIZ/python/share" "$LIB/test" "$LIB/idlelib" "$LIB/turtledemo" "$LIB/lib2to3" \
       "$LIB/tkinter/test" "$LIB/unittest/test" "$LIB/ensurepip" "$LIB"/config-3.12-*/*.a \
       "$RAIZ/python/lib/pkgconfig" "$RAIZ/python/lib/libpython3.so"
# pip y sus herramientas: no se necesitan al usar el programa (y así nadie modifica /usr por accidente)
rm -rf "$LIB/site-packages/pip" "$LIB"/site-packages/pip-*.dist-info "$LIB/site-packages/setuptools" \
       "$LIB"/site-packages/setuptools-*.dist-info "$LIB/site-packages/wheel" "$LIB"/site-packages/wheel-*.dist-info \
       "$LIB/site-packages/_distutils_hack" "$LIB/site-packages/pkg_resources" "$LIB/site-packages/distutils-precedence.pth"
# Tcl/Tk: se usa el de la distribución. El que trae este Python portátil se compiló SIN Xft ni fontconfig: solo ve las
# fuentes X de servidor (37 familias; todo cae en «fixed 9»), no dibuja símbolos (⚙ ▶ ⇅ salen como «\u2699») y, con tkdnd,
# mezcla dos copias de Xlib y el programa aborta al arrancar («[xcb] Unknown sequence number … Aborting»).
# Sin estas bibliotecas, _tkinter (que las pide por nombre) las encuentra en /usr/lib/x86_64-linux-gnu.
rm -rf "$RAIZ/python/lib/libtcl8.6.so" "$RAIZ/python/lib/libtk8.6.so" "$RAIZ"/python/lib/tcl8 "$RAIZ"/python/lib/tcl8.6 \
       "$RAIZ"/python/lib/tk8.6 "$RAIZ"/python/lib/itcl* "$RAIZ"/python/lib/thread*
# arrastrar y soltar: de la rueda de tkinterdnd2 solo se queda el binario de Linux x86-64 para Tcl 8.6
TKDND=$LIB/site-packages/tkinterdnd2/tkdnd
find "$TKDND" -mindepth 1 -maxdepth 1 ! -name linux-x64 -exec rm -rf {} +
# scripts de consola creados por pip: llevan la ruta de compilación en la primera línea; el programa no los usa
find "$RAIZ/python/bin" -maxdepth 1 -type f ! -name 'python3*' -delete
find "$RAIZ/python/bin" -maxdepth 1 -type l ! -name 'python*' -delete

mkdir -p "$RAIZ/app"
for f in "$FUENTES"/*.py; do cp -p "$f" "$RAIZ/app/"; done
cp -rp "$FUENTES/tessdata" "$RAIZ/app/tessdata"
cp -p "$FUENTES/icono.png" "$FUENTES/icono_32.png" "$FUENTES/icono_512.png" "$RAIZ/app/"
find "$RAIZ" -name '__pycache__' -type d -prune -exec rm -rf {} +

echo "== 4. Bytecode (sin comprobar la fecha del .py: en /usr nada cambia después de instalar)"
"$PY" -I -m compileall -q -f --invalidation-mode unchecked-hash -d "$DEST/app" "$RAIZ/app"
"$PY" -I -m compileall -q -f --invalidation-mode unchecked-hash -d "$DEST/python/lib/python3.12" "$LIB"

echo "== 5. Lanzador, menú, íconos y documentos"
install -D -m 755 "$AQUI/plantillas/unificador-pdf" "$ARBOL/usr/bin/unificador-pdf"
install -D -m 644 "$AQUI/plantillas/unificador-pdf.desktop" "$ARBOL/usr/share/applications/unificador-pdf.desktop"
for t in 32 48 64 128 256 512; do
    d=$ARBOL/usr/share/icons/hicolor/${t}x${t}/apps; mkdir -p "$d"
    convert "$FUENTES/icono_512.png" -filter Lanczos -resize ${t}x${t} -strip "PNG32:$d/unificador-pdf.png"
done
DOC=$ARBOL/usr/share/doc/unificador-pdf; mkdir -p "$DOC/licencias"
install -m 644 "$AQUI/plantillas/LEEME_LINUX.txt" "$DOC/LEEME.txt"
[ -f "$FUENTES/CHANGELOG.md" ] && gzip -9n -c "$FUENTES/CHANGELOG.md" > "$DOC/changelog.gz"
PYV=$("$PY" -I -c "import sys;print('%d.%d.%d' % sys.version_info[:3])")
AQUI="$AQUI" FUENTES="$FUENTES" DOC="$DOC" RUEDAS="$RUEDAS" RAIZ="$RAIZ" VERSION="$VERSION" PYV="$PYV" \
PBS_ARCHIVO="$PBS_ARCHIVO" PBS_SHA256="$PBS_SHA256" PBS_URL="$PBS_URL" PBS_ETIQUETA="$PBS_ETIQUETA" \
"$PY" -I "$AQUI/documentos_deb.py"

echo "== 6. Permisos, md5sums, control"
find "$ARBOL" -type d -exec chmod 755 {} +
find "$ARBOL" -type f -perm /111 -exec chmod 755 {} +
find "$ARBOL" -type f ! -perm /111 -exec chmod 644 {} +
find "$ARBOL" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
mkdir -p "$ARBOL/DEBIAN"
( cd "$ARBOL" && find usr -type f -print0 | sort -z | xargs -0 md5sum ) > "$ARBOL/DEBIAN/md5sums"
# versiones mínimas de las bibliotecas del sistema que de verdad hacen falta (se miden, no se suponen)
read -r GLIBC GLIBCXX < <(bash "$AQUI/medir_dependencias.sh" "$RAIZ" "$AQUI/salida/dependencias_medidas.txt")
TAMANO_KB=$(du -sk --exclude=DEBIAN "$ARBOL" | cut -f1)
sed -e "s/@VERSION@/$VERSION/" -e "s/@TAMANO_KB@/$TAMANO_KB/" -e "s/@GLIBC@/$GLIBC/" -e "s/@GLIBCXX@/$GLIBCXX/" \
    "$AQUI/plantillas/control.in" > "$ARBOL/DEBIAN/control"
chmod 644 "$ARBOL/DEBIAN/control" "$ARBOL/DEBIAN/md5sums"

echo "== 7. Empaquetar"
rm -f "$DEB"
dpkg-deb --root-owner-group -Zxz -z6 --build "$ARBOL" "$DEB"
( cd "$SALIDA" && sha256sum "$(basename "$DEB")" > "$(basename "$DEB").sha256" )
ls -l "$DEB"; cat "$DEB.sha256"
echo "Python $PYV · Tcl/Tk: el de la distribución · glibc >= $GLIBC · libstdc++ >= $GLIBCXX"
