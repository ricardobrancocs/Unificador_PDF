#!/bin/bash
# Regresión del código de DESARROLLO (carpeta /home/claude/UnificadorPDF_4) con el Python de pruebas de Linux.
export DISPLAY=:77 KMP_AFFINITY=disabled UNIFICADOR_CODIGO=/home/claude/UnificadorPDF_4
unset UNIFICADOR_GS
PY=/tmp/v128/bin/python
R=/tmp/verif_dev_421_resultado.txt; : > $R; rm -f /tmp/verif_dev421_*.log
echo "gs del sistema: $(command -v gs) $(gs --version)" >> $R
unittest_() { n="$1"; d="$2"; ini=$(date +%s); (cd /home/claude/UnificadorPDF_4 && HOME=$(mktemp -d) timeout 1500 $PY -W error -X dev -m unittest discover -s "$d" -p 'test_*.py') > /tmp/verif_dev421_$n.log 2>&1; rc=$?
  echo "$n | rc=$rc | $(( $(date +%s) - ini )) s | $(grep -E '^Ran |^OK|^FAILED' /tmp/verif_dev421_$n.log | tr '\n' ' ')" >> $R; }
unittest_ color_tapado pruebas_color_tapado
unittest_ linux pruebas_linux
unittest_ lotes pruebas_lotes
unittest_ marca pruebas_marca
unittest_ recuperacion pruebas_recuperacion
correr() { n="$1"; shift; ini=$(date +%s); HOME=$(mktemp -d) timeout 900 "$@" > "/tmp/verif_dev421_$n.log" 2>&1; rc=$?
  echo "$n | rc=$rc | ✓=$(grep -c '✓' /tmp/verif_dev421_$n.log) ✗=$(grep -c '✗' /tmp/verif_dev421_$n.log) | $(( $(date +%s) - ini )) s | $(grep -E 'RESULTADO|TODO OK|FALLA' /tmp/verif_dev421_$n.log | tail -1 | cut -c1-80)" >> $R; }
cd /tmp/oldsuite_dev/calidad
for t in marca seguridad cancelar nuevo extras reparar ocr fidelidad word integridad calidad; do correr "vieja_$t" env PYTHONPATH=/tmp/pil_only $PY -X utf8 /tmp/oldsuite_dev/calidad/probar_$t.py; done
cd /tmp/oldsuite_dev/pruebas
for t in gui2 gui3 gui4 gui5 gui6 gui7; do correr "vieja_$t" $PY -X utf8 /tmp/oldsuite_dev/pruebas/probar_$t.py; done
correr vieja_carga_grilla $PY -X utf8 /tmp/oldsuite_dev/pruebas/probar_carga_grilla.py
echo FIN >> $R
