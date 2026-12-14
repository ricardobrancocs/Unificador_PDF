#!/bin/bash
# Verificación del paquete INSTALADO: código de /usr/lib/unificador-pdf/app, Python del paquete, Ghostscript del sistema.
export DISPLAY=:77 KMP_AFFINITY=disabled UNIFICADOR_CODIGO=/usr/lib/unificador-pdf/app
unset UNIFICADOR_GS
PY=/usr/lib/unificador-pdf/python/bin/python3
R=/tmp/verif421_resultado.txt; : > $R; rm -f /tmp/verif421_*.log
echo "gs del sistema: $(command -v gs) $(gs --version)" >> $R
unittest_() { n="$1"; d="$2"; ini=$(date +%s); (cd /home/claude/UnificadorPDF_4 && HOME=$(mktemp -d) timeout 1500 $PY -I -W error -m unittest discover -s "$d" -p 'test_*.py') > /tmp/verif421_$n.log 2>&1; rc=$?
  echo "$n | rc=$rc | $(( $(date +%s) - ini )) s | $(grep -E '^Ran |^OK|^FAILED' /tmp/verif421_$n.log | tr '\n' ' ')" >> $R; }
unittest_ color_tapado pruebas_color_tapado
unittest_ linux pruebas_linux
unittest_ recuperacion pruebas_recuperacion
unittest_ lotes pruebas_lotes
unittest_ marca pruebas_marca
correr() { n="$1"; shift; ini=$(date +%s); HOME=$(mktemp -d) timeout 900 "$@" > "/tmp/verif421_$n.log" 2>&1; rc=$?
  echo "$n | rc=$rc | ✓=$(grep -c '✓' /tmp/verif421_$n.log) ✗=$(grep -c '✗' /tmp/verif421_$n.log) | $(( $(date +%s) - ini )) s | $(grep -E 'RESULTADO|TODO OK|FALLA' /tmp/verif421_$n.log | tail -1 | cut -c1-80)" >> $R; }
cd /home/claude/calidad
for t in marca seguridad cancelar nuevo extras reparar ocr fidelidad word; do correr "vieja_$t" $PY -I /tmp/oldsuite_inst/calidad/probar_$t.py; done
# integridad y calidad usan Pillow (dependencia SOLO de las pruebas, no del programa): sin -I y con una carpeta que solo contiene Pillow
for t in integridad calidad; do correr "vieja_$t" env PYTHONPATH=/tmp/pil_only $PY -X utf8 /tmp/oldsuite_inst/calidad/probar_$t.py; done
cd /home/claude/pruebas
for t in gui2 gui3 gui4 gui5 gui6 gui7; do correr "vieja_$t" $PY -I /tmp/oldsuite_inst/pruebas/probar_$t.py; done
correr vieja_carga_grilla $PY -I /tmp/oldsuite_inst/pruebas/probar_carga_grilla.py
echo FIN >> $R
