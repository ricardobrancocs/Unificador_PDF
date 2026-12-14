# Marca de agua «Debajo»: arreglo y pruebas de calidad (26-nov-2026)

Estado: **arreglo en el código, verificado en Linux. Todavía NO está en un instalador**: el .exe 4.0.0 que tienes instalado sigue con el defecto.
Todas las mediciones son de un entorno Linux de 2 CPU y 8 GB (Python 3.12, PyMuPDF 1.28.2). No son números de tu Windows.

## 1. Qué pasaba (causa comprobada)
Con «Debajo», la marca se dibuja *antes* que el contenido de la hoja. Si la hoja pinta un fondo blanco (o es un escaneo, o tiene
celdas rellenas de blanco), ese fondo tapa la marca. Reproducido con el código real y también desde la interfaz moviendo el deslizador a 76 %:
«Encima» se ve; «Debajo» sobre fondo blanco muestra 0.00 % de marca. La app no avisaba. La transparencia (76 %) no era el problema.
No sé qué tenía exactamente tu xd.pdf: tú confirmaste que usabas «Debajo», que encaja con esto.

## 2. Qué cambia
`herramientas2_pdf.py` (solo `marca_avanzada` y 3 funciones nuevas; los otros 5 módulos siguen idénticos a 3.3.1):
- Con «Debajo», por cada hoja se mira (dibujándola con fondo transparente) si el fondo taparía la marca.
- Si se ve menos del 85 % de la marca, en esa hoja se pone por encima con mezcla «multiplicar»: se ve con la transparencia pedida y el texto negro sigue negro.
- Si la hoja no tiene fondo, la marca sigue yendo realmente debajo, como antes (sin mezcla). «Encima» no cambia.
- Funciona para marca de texto, de imagen (logo), mosaico, hojas giradas y «Texto vectorial».

## 3. Pruebas (primero las pruebas)
`pruebas_marca/test_marca_debajo.py`: 20 pruebas, `python -W error`, 20 OK.
- Funcionales (16): fondo blanco, escaneo, celdas blancas tapando la mitad, giros 90/180/270, mosaico, logo, texto vectorial, transparencia exacta
  (20 % vs 76 %), el texto negro no se aclara, recursos gráficos previos conservados, documento mixto, y también Ghostscript y LibreOffice.
- Rendimiento y escala (4): tiempo relativo debajo/encima, decodificación de la marca una sola vez, crecimiento lineal, tamaño del archivo.
- **Rojo → verde:** contra el código 4.0.0 originalmente fallan 15 comprobaciones (todas por «0.00 % visible» o 255); con el arreglo pasan.
  Las pruebas de guarda (hoja transparente sigue sin mezcla, «Encima» sin mezcla) pasan antes y después, a propósito.
- **Lo que no fue test-first, dicho tal cual:** la optimización de rendimiento (guardar la máscara una vez por documento) la escribí tras perfilar, antes de su prueba.
  Luego escribí las pruebas y comprobé que fallan sin ella en una copia reconstruida (36.8 veces más lento; 60 decodificaciones para 60 hojas) y pasan con ella.
  Además, dos de mis pruebas estaban mal escritas la primera vez (medían el texto negro en vez de la marca; contaban la máscara como imagen). Las corregí y repetí el ciclo.
- **Batería anterior contra el código actual:** 630 ✓ de calidad + 152 ✓ de interfaz = 782 ✓, 0 ✗ (la ejecución anterior de la 4.0.0 dio 781; la diferencia es +1 en la suite «cancelar»,
  43 vs 42, que no toca marcas; no investigué ese +1).

## 4. Escala y rendimiento (medidos)
Cada medición en un proceso aparte, comparando con el código 4.0.0 en la misma máquina. «Marca vista» = hojas de una muestra de 12 donde se ve la marca.

| Caso | Hojas | 4.0.0 (ms/hoja) | Con arreglo (ms/hoja) | Veces | Marca vista (4.0.0 → ahora) | RAM pico |
|---|---|---|---|---|---|---|
| Debajo, fondo blanco | 1,000 | 0.86 | 2.76 | 3.2 | 0/12 → 12/12 | 244 MB |
| Debajo, fondo blanco | 5,000 | 0.90 | 3.30 | 3.7 | 0/12 → 12/12 | 247 MB |
| Debajo, fondo blanco | 10,000 | 1.33 | 4.10 (41 s en total) | 3.1 | 0/12 → 12/12 | 252 MB |
| Debajo, hoja sin fondo | 10,000 | 1.24 | 2.88 | 2.3 | 12/12 → 12/12 | 251 MB |
| Encima, fondo blanco | 5,000 | 0.96 | 1.01 | 1.05 | 12/12 → 12/12 | 246 MB |
| Debajo, mosaico | 1,000 | 42.0 | 53.5 | 1.3 | 0/12 → 12/12 | 108 MB |
| Debajo, texto vectorial | 1,000 | 0.60 | 3.14 | 5.2 | 0/12 → 12/12 | 244 MB |
| Debajo, escaneos 150 ppp | 200 | 1.51 | 9.22 | 6.1 | 0/12 → 12/12 | 243 MB |
| Debajo, escaneos 300 ppp | 100 | 2.5 | 17.1 | 6.8 | 0/12 → 12/12 | 243 MB |
| Debajo, mixto (1/3 cada tipo) | 6,000 (583 MB) | 1.11 | 5.29 (32 s) | 4.8 | 4/12 → 12/12 | 396 MB |

Lo que muestran:
- **Escala en línea recta.** De 1,000 a 10,000 hojas el coste por hoja sube ~49 % con el arreglo y ~55 % en la 4.0.0 (viene de la biblioteca, no de la comprobación).
- **Memoria plana.** 243 → 252 MB de 100 a 10,000 hojas. En el mixto con escaneos sube a 354 MB (1,500 hojas), 395 MB (3,000) y 396 MB (6,000): se estabiliza.
  La atribuyo a la caché de imágenes de MuPDF al decodificar escaneos; no lo comprobé.
- **El archivo casi no crece:** la marca se guarda una sola vez; +0.7 MB por cada 10,000 hojas (≈70 bytes/hoja) frente a la 4.0.0.
- **Coste:** la comprobación suma ≈1.5–2.8 ms por hoja normal y 8–15 ms por hoja escaneada (decodificar el escaneo). Poner marca a 10,000 hojas tarda unos 29–41 s.
- **El pico de ≈245 MB** de memoria viene de generar la imagen de la marca grande en diagonal, y ya existía en la 4.0.0 (242 MB). Con «Texto vectorial» + «Debajo» ahora también ocurre (antes 83 MB).

## 5. Lo que NO está verificado
- Nada en un Windows real: ni Edge/Chrome/Acrobat/Foxit ni LibreOffice para Windows. Sí lo vi en MuPDF, Ghostscript y LibreOffice (Linux).
  Un visor que ignore la mezcla «multiplicar» mostraría la marca sin mezclar, encima del texto (con la transparencia pedida).
- Documentos reales: usé PDFs sintéticos (texto, fondo blanco, escaneos con ruido). Tu xd.pdf y facturas reales no están entre ellos.
- Rendimiento en Windows y con discos lentos; PDFs de más de ~600 MB; hojas gigantes (planos).
- El umbral del 85 % es una decisión mía; con él, una hoja con muy poco fondo se queda con la marca realmente debajo.
- Las pruebas de tiempo comparan contra «Encima» en la misma máquina (umbral 5 veces); en un equipo muy cargado podrían dar un falso fallo.

## 6. Qué falta para que lo uses
Compilar un instalador nuevo (propongo 4.0.1; el nombre 4.0.0 ya se entregó con otro contenido y no se reutiliza) y repetir con él las baterías del instalador. No lo hecho todavía.
