#!/bin/sh
# Wine con un prefijo AISLADO para probar el instalador (no toca el prefijo grande con la instalación completa).
# PREFIJO_WINE (por defecto /tmp/wp_inst) = carpeta del prefijo.
exec env -i HOME=/root PATH=/usr/lib/wine:/usr/bin:/bin DISPLAY="$DISPLAY" LANG=C.UTF-8 LC_ALL=C.UTF-8 \
  WINEPREFIX="${PREFIJO_WINE:-/tmp/wp_inst}" WINEDEBUG=-all WINEDLLOVERRIDES="ucrtbase=n,b" XAUTHORITY="$XAUTHORITY" /usr/lib/wine/wine64 "$@"
