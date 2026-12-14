#!/bin/bash
export DISPLAY=:77
cd /tmp/mut
for g in unit motor plataforma ui; do
  /tmp/v128/bin/python mutar_421.py $g > /tmp/mut_final_$g.log 2>&1
done
echo FIN > /tmp/mut_final_FIN
