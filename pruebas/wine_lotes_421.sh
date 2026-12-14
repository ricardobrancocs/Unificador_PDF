#!/bin/bash
export DISPLAY=:77 KMP_AFFINITY=disabled
cd /home/claude/build
INST='C:\users\root\AppData\Local\UnificadorPDF\programa-4.2.1-e8cd5088c273'
SAL=/tmp/wine_lotes_421.txt; : > $SAL; rm -f /tmp/winst_421_*.log
for t in /home/claude/UnificadorPDF_4/pruebas_lotes/test_*.py /home/claude/UnificadorPDF_4/pruebas_marca/test_marca_debajo.py /home/claude/UnificadorPDF_4/pruebas_color_tapado/test_color_tapado.py /home/claude/UnificadorPDF_4/pruebas_recuperacion/test_*.py; do
  n=$(basename $t .py); ini=$(date +%s)
  z='Z:'$(echo $t | tr / '\\')
  timeout 900 ./w cmd /c "set UNIFICADOR_CODIGO=$INST\\app&& $INST\\runtime\\python.exe -X utf8 -W error $z > Z:\\tmp\\winst_421_$n.log 2>&1" </dev/null >/dev/null 2>&1; rc=$?
  echo "$n | rc=$rc | $(( $(date +%s) - ini )) s | $(grep -E '^Ran ' /tmp/winst_421_$n.log | tr '\n' ' ')$(grep -E '^(OK|FAILED)' /tmp/winst_421_$n.log | tr '\n' ' ')" >> $SAL
done
echo FIN >> $SAL
