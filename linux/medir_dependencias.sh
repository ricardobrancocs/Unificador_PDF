#!/bin/bash
# Mide qué versiones mínimas de glibc y libstdc++ exigen TODOS los binarios del paquete, y qué bibliotecas del sistema
# cargan (para revisar la lista de «Depends»). Imprime en pantalla solo «<glibc> <libstdc++>» (lo lee construir_deb.sh);
# el detalle va al archivo indicado como segundo argumento.
RAIZ=$1; INFORME=$2
mapfile -d '' ELFS < <(find "$RAIZ" -type f \( -name '*.so' -o -name '*.so.*' -o -path '*/bin/*' \) -print0)
: > "$INFORME.tmp"
for f in "${ELFS[@]}"; do
    head -c4 "$f" 2>/dev/null | grep -q $'\x7fELF' || continue
    readelf -V "$f" 2>/dev/null | grep -oE 'Name: (GLIBC|GLIBCXX|CXXABI)_[0-9.]+' | sed 's/Name: //' >> "$INFORME.tmp"
done
GLIBC=$(grep '^GLIBC_' "$INFORME.tmp" | sed 's/GLIBC_//' | sort -Vu | tail -1)
GLIBCXX_FINO=$(grep '^GLIBCXX_' "$INFORME.tmp" | sed 's/GLIBCXX_//' | sort -Vu | tail -1)
# GLIBCXX_3.4.N -> versión de GCC (= versión de libstdc++6 en Debian/Ubuntu) que lo introdujo
case "${GLIBCXX_FINO:-3.4.0}" in
  3.4.[0-9]|3.4.1[0-9]|3.4.2[0-5]) GCC=8;; 3.4.26) GCC=9;; 3.4.27|3.4.28) GCC=10;; 3.4.29) GCC=11;; 3.4.30) GCC=12;;
  3.4.31|3.4.32) GCC=13;; 3.4.33) GCC=14;; 3.4.34) GCC=15;; *) GCC=15;;
esac
{
  echo "glibc máxima exigida:    GLIBC_${GLIBC:-?}"
  echo "libstdc++ máxima exigida: GLIBCXX_${GLIBCXX_FINO:-ninguna} (-> libstdc++6 >= $GCC)"
  echo; echo "== bibliotecas del SISTEMA que cargan los binarios (fuera del paquete) =="
  echo "   (se mide con LD_LIBRARY_PATH=python/lib: sin eso ldd resolvería el Tk del sistema y engañaría)"
  for f in "${ELFS[@]}"; do
      head -c4 "$f" 2>/dev/null | grep -q $'\x7fELF' || continue
      LD_LIBRARY_PATH="$RAIZ/python/lib" ldd "$f" 2>/dev/null | awk -v F="${f#$RAIZ/}" -v R="$RAIZ" '
          /not found/ {print "FALTA\t" $1 "\t" F}
          $3 ~ /^\// && index($3, R) != 1 {print "SISTEMA\t" $1 "\t" F}'
  done > "$INFORME.ldd"
  grep '^FALTA' "$INFORME.ldd" | sort -u
  echo "-- cuántos archivos del paquete necesitan cada una (y qué paquete de Ubuntu/Debian la trae, si dpkg lo sabe) --"
  cut -f2 "$INFORME.ldd" | grep -v '^FALTA' | sort | uniq -c | sort -rn | while read -r n lib; do
      pq=""
      # la copia de la distribución (un /usr/local/lib local puede tapar a la del sistema y no pertenece a ningún paquete)
      for d in /lib/x86_64-linux-gnu /usr/lib/x86_64-linux-gnu; do
          [ -e "$d/$lib" ] && pq=$(dpkg -S "$(readlink -f "$d/$lib")" 2>/dev/null | head -1 | cut -d: -f1) && [ -n "$pq" ] && break
      done
      printf '%5s  %-26s %s\n' "$n" "$lib" "${pq:-?}"
  done
  echo; echo "-- las que NO son de glibc/libstdc++/libgcc, con un ejemplo de archivo que las pide --"
  grep -v -E 'libc\.so|libm\.so|libdl|libpthread|librt|libutil|libgcc_s|libstdc\+\+|ld-linux|linux-vdso' "$INFORME.ldd" \
      | awk -F'\t' '$1=="SISTEMA" && !v[$2]++ {print "  " $2 "  <- " $3}'
} > "$INFORME"
rm -f "$INFORME.tmp" "$INFORME.ldd"
echo "${GLIBC:-2.28} $GCC"
