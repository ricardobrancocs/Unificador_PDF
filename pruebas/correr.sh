#!/bin/bash
export DISPLAY=:77
cd /home/claude/UnificadorPDF_4
PY=/tmp/v128/bin/python
O=/tmp/final421
ej() { n="$1"; shift; ini=$(date +%s); HOME=$(mktemp -d) "$@" > $O/$n.log 2>&1; echo "$n rc=$? $(( $(date +%s) - ini )) s" >> $O/resumen.txt; }
: > $O/resumen.txt
ej espacio_300 $PY pruebas_volumen/espacio.py 300 --salida $O/espacio_300.json
ej lotes_1000 $PY pruebas_volumen/volumen_lotes.py 1000 --cortes 2 --salida $O/lotes_1000.json
ej lotes_10000 $PY pruebas_volumen/volumen_lotes.py 10000 --cortes 3 --salida $O/lotes_10000.json
ej cierre_1000 $PY pruebas_volumen/cierre_inesperado.py 40 1000 --salida $O/cierre_1000.json
ej rec_1000 $PY pruebas_volumen/volumen_recuperacion.py 1000 --salida $O/rec_1000.json
ej gui_1000 $PY pruebas_volumen/volumen_gui.py 1000 --salida $O/gui_1000.json
ej gui_10000 $PY pruebas_volumen/volumen_gui.py 10000 --dir /tmp/gui10k --salida $O/gui_10000.json
ej rec_10000 $PY pruebas_volumen/volumen_recuperacion.py 10000 --salida $O/rec_10000.json
echo FIN >> $O/resumen.txt
