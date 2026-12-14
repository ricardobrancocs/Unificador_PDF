#!/bin/bash
# Batería de pruebas contra la COPIA INSTALADA por el .exe (no contra el código fuente), en Wine.
# Uso: bateria_instalada.sh 'C:\users\root\AppData\Local\UnificadorPDF\programa-3.3.1-<id>' [resultados.txt]
export DISPLAY=:77 KMP_AFFINITY=disabled
cd /home/claude/build
INST="${1:?uso: bateria_instalada.sh <carpeta_de_la_instalación_en_formato_Windows> [archivo_de_resultados]}"
SAL="${2:-/tmp/final_inst.txt}"
PYI="$INST\\runtime\\python.exe"; PYW="$INST\\runtime\\pythonw.exe"; ENV='Z:\home\claude\pruebas\envoltura_inst.py'
: > "$SAL"; rm -f /tmp/fi_*.log
corre() { n="$1"; extra="$2"; sc="$3"; shift 3; ini=$(date +%s)
  timeout 1500 ./w cmd /c "${extra}$PYI -X utf8 $ENV $INST $sc $* > Z:\\tmp\\fi_$n.log 2>&1" </dev/null >/dev/null 2>&1; rc=$?
  echo "$n | rc=$rc | ✓=$(grep -c '✓' /tmp/fi_$n.log) ✗=$(grep -c '✗' /tmp/fi_$n.log) | fuera_de_instalación=$(grep -c 'FUERA DE LA INSTALACI' /tmp/fi_$n.log) | $(( $(date +%s) - ini )) s | $(grep -E 'RESULTADO|Traceback' /tmp/fi_$n.log | tail -1 | cut -c1-60)" >> "$SAL"; }
rm -f /home/claude/calidad/seguridad_win.log
corre seguridad "" 'Z:\home\claude\calidad\probar_seguridad.py' "$INST\\app"
cp /home/claude/calidad/seguridad_win.log /tmp/fi_seguridad_real.log
echo "seguridad(log propio) | ✓=$(grep -c '✓' /tmp/fi_seguridad_real.log) ✗=$(grep -c '✗' /tmp/fi_seguridad_real.log) | $(grep RESULTADO /tmp/fi_seguridad_real.log | tail -1)" >> "$SAL"
corre marca "" 'Z:\tmp\wintests\probar_marca.py' "$INST\\app"
corre integridad "set PYTHONPATH=Z:\\tmp\\pil_win&& " 'Z:\tmp\wintests\probar_integridad.py'
corre cancelar "" 'Z:\home\claude\calidad\probar_cancelar.py' "$INST\\app"
corre nuevo "" 'Z:\tmp\wintests\probar_nuevo.py'
corre extras "" 'Z:\tmp\wintests\probar_extras.py'
corre reparar "" 'Z:\tmp\wintests\probar_reparar.py'
corre ocr "" 'Z:\tmp\wintests\probar_ocr.py'
for g in gui_win gui3 gui4 gui5 gui6 gui7; do
  ini=$(date +%s); L=/home/claude/pruebas/${g}_win.log; [ "$g" = gui_win ] && L=/home/claude/pruebas/gui_win.log; rm -f $L
  S=/home/claude/pruebas/probar_$g.py; [ "$g" = gui_win ] && S=/home/claude/pruebas/probar_gui_win.py
  timeout 700 ./w cmd /c start /wait "$PYW" -X utf8 $ENV $INST $S </dev/null >/dev/null 2>&1; rc=$?
  cp $L /tmp/fi_$g.log 2>/dev/null
  echo "$g | rc=$rc | ✓=$(grep -c '✓' $L) ✗=$(grep -c '✗' $L) | fuera_de_instalación=$(grep -c 'FUERA DE LA INSTALACI' $L) | $(( $(date +%s) - ini )) s | $(grep RESULTADO $L | tail -1)" >> "$SAL"; done
ini=$(date +%s)
timeout 900 ./w cmd /c "$PYI -X utf8 $ENV $INST Z:\\home\\claude\\pruebas\\probar_motor_win.py > Z:\\tmp\\fi_motor.log 2>&1" </dev/null >/dev/null 2>&1
echo "motor_win | rc=$? | ✓=$(grep -c '✓' /tmp/fi_motor.log) ✗=$(grep -c '✗' /tmp/fi_motor.log) | fuera_de_instalación=$(grep -c 'FUERA DE LA INSTALACI' /tmp/fi_motor.log) | $(( $(date +%s) - ini )) s | $(grep -E 'RESULTADO|Traceback' /tmp/fi_motor.log | tail -1 | cut -c1-60)" >> "$SAL"
echo FIN >> "$SAL"
