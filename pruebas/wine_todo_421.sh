#!/bin/bash
export DISPLAY=:77
cd /tmp
python3 /tmp/instalar_grande_421.py > /tmp/instalar_grande_421.txt 2>&1
cd /home/claude/build/pruebas_nsis && ./bateria_instalada.sh 'C:\users\root\AppData\Local\UnificadorPDF\programa-4.2.1-e8cd5088c273' /tmp/final_inst_421.txt > /tmp/bateria_inst_421_run.log 2>&1
/tmp/wine_lotes_421.sh > /tmp/wine_lotes_421_run.log 2>&1
echo FIN > /tmp/wine_todo_421_FIN
