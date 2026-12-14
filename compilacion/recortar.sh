#!/bin/sh
# Quita del Python empaquetado todo lo que no hace falta para ejecutar el programa.
set -e
R="$1"
cd "$R"
find . -name "*.pdb" -delete
find . -name "__pycache__" -type d -prune -exec rm -rf {} +
rm -rf include libs Scripts Tools conda-meta share Library/include Library/share
find Library/lib -maxdepth 1 -name "*.lib" -delete
rm -f Library/lib/*.sh
rm -rf Library/lib/tk8.6/demos Library/lib/tk8.6/images
rm -f Library/bin/openssl.exe Library/bin/tclsh*.exe Library/bin/wish*.exe Library/bin/sqlite3.exe \
      Library/bin/xz*.exe Library/bin/lz*.exe Library/bin/unxz*.exe Library/bin/bzip2*.exe Library/bin/c_rehash* \
      Library/bin/*.exe
rm -rf Lib/test Lib/idlelib Lib/ensurepip Lib/lib2to3 Lib/turtledemo Lib/pydoc_data Lib/venv Lib/tkinter/test \
       Lib/unittest/test Lib/distutils/tests Lib/turtle.py
SP=Lib/site-packages
rm -rf $SP/pip $SP/pip-* $SP/setuptools $SP/setuptools-* $SP/wheel $SP/wheel-* $SP/_distutils_hack \
       $SP/distutils-precedence.pth $SP/pkg_resources $SP/bin $SP/share $SP/README.txt
rm -f $SP/cv2/opencv_videoio_ffmpeg*.dll
find $SP -type d -name tests -path "*numpy*" -prune -exec rm -rf {} +
find $SP -type d -name tests -path "*fontTools*" -prune -exec rm -rf {} +
find $SP -name "*.pyi" -delete
find $SP/numpy -name "*.h" -delete 2>/dev/null || true
rm -rf $SP/numpy/_core/include $SP/numpy/f2py $SP/lxml/includes $SP/fitz/__pycache__
echo "recortado"
rm -rf bin Library/lib/pkgconfig Library/lib/tdbc*/tdbcConfig.sh
echo "recorte extra"
# --- 3.3.1 (H-26): sobrantes que NO usa nadie. Demostrado en evidencias/H26 (0 importaciones en 1544 archivos .py, sin .pth
#     activos, fuera de sys.path y la batería completa pasa sin ellos):
#     · «lib\python3.12»: pip, setuptools, wheel y packaging que conda instaló con la convención de Linux (880 archivos);
#       el Python de Windows busca en «Lib\site-packages», no ahí;
#     · «Library\lib\nmake»: plantillas para COMPILAR extensiones de Tcl.
rm -rf lib/python3.12 Library/lib/nmake
rmdir lib 2>/dev/null || true
echo "recorte 3.3.1 (H-26)"
