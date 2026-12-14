# Informe de la versión 4.2.0 — «Recientes y recuperación»: volver atrás y no perder trabajo si se va la luz (10-dic-2026)

**Estado:** el `.exe` de Windows y el `.deb` de Linux están construidos y verificados **en Linux y con Wine 9.0**. Nada se ejecutó en un Windows real ni en un escritorio
Linux real. Todas las cifras son de un entorno Linux de 2 CPU y 8 GB (Ubuntu 24.04, pantalla virtual Xvfb).

## 1. Qué se entrega

| Archivo | Para qué | SHA-256 |
|---|---|---|
| `UnificadorPDF_4.2.0.exe` (115 442 998 bytes; compilación `1204895f0280`) | Windows 10/11 de 64 bits | `58b5cc7a9e0f220ba5d2f120a2fd524ce6b391c100cd839a608ee57b5c00b0dc` |
| `unificador-pdf_4.2.0_amd64.deb` (186 415 924 bytes) | Linux: Ubuntu 24.04+, Debian 13+, Mint (solo amd64) | `012f5e8c75b233de5a94a8051d8728e121b936b4433e3f89b1d477b1ce549dbf` |
| `UnificadorPDF_4.2.0_codigo_informes_evidencias.zip` | código, documentos, pruebas y registros de esta verificación (sin el `.exe` ni el `.deb`) | en `SHA256SUMS_4.2.0.txt` |

Los de la 4.1.1 (`6531b3a7…` y `61b56ffd…`) **no se tocaron**: siguen sin esta función. Durante el trabajo construí una primera versión del `.exe` y del `.deb` con el nombre 4.2.0
(compilación `693d15bb…`, antes de corregir el diseño de la pestaña, §5). **Nunca se entregaron** y se descartaron; por eso el nombre 4.2.0 es de estos archivos finales y solo de ellos.

## 2. Qué cambió respecto a la 4.1.1

Pediste ver lo último que se hizo y poder recuperar un documento si se va la luz o alguien se equivoca; me confirmaste que son **las dos cosas** (recuperar lo que no se guardó **y** volver a una versión anterior de un archivo ya guardado).

- **Pestaña «7 · Recientes»:** documentos recientes (qué se hizo, cuándo, dónde); versiones anteriores de cada archivo con **Restaurar** (guarda antes lo actual: se puede deshacer),
  **Guardar copia…** y **Borrar copia**; el trabajo del editor sin guardar, con **Recuperar** / **Descartar**; y los ajustes (copias sí/no, 5 por archivo, 30 días, 2 GB, borrar todo).
- **Trabajo sin guardar:** antes había **una sola** ranura de recuperación y el documento siguiente la pisaba; ahora hay **una por documento**. Al abrir el programa se ofrece recuperar el más reciente
  (Sí · No · Cancelar). El archivo viejo de la 4.1.1 se importa y se borra.
- **Código:** 3 módulos cambian (`motor_pdf`, `editor_pdf`, `unificador_pdf`), 2 son nuevos (`recuperacion_pdf`, `pestana_recientes`) y los otros 15 son idénticos byte a byte a los de la 4.1.1
  (`resultados/comparacion_codigo_frente_a_4.1.1.txt`). Las tres copias del código (fuentes, `.deb` instalado, paquete del `.exe`) son idénticas byte a byte en los 20 módulos.
- **Desinstalador:** con «borrar también mis datos» ahora borra además la carpeta `recuperacion` (sin seguir enlaces); en silencio (`/S`) se conserva. El cuadro lo dice.
- Las pestañas del cuaderno tienen un poco menos de relleno para que quepan las 7 (§5).

## 3. Decisiones mías que conviene que revises

1. **Número 4.2.0:** la 4.1.1 ya está entregada y no reutilizo su nombre. Cambiarlo es una línea (`APP_VERSION` y `VERSION` del `.nsi`).
2. **«Censurar» y «Tapar» NO guardan copia del original.** Lo hice a propósito: si guardara el original, lo tapado se podría recuperar. Costo: no se puede deshacer ese tipo de reemplazo desde esta pestaña.
3. **«Lotes» no genera copias** (nunca pisa archivos: siempre escribe archivos nuevos) y no anota archivo por archivo en «Recientes» (ya tiene su historial).
4. **Valores iniciales:** 5 copias por archivo, 30 días, 2 GB en total, archivos de hasta 300 MB. Los eligí yo; se cambian en «⚙ Ajustes» (salvo los 300 MB, que están en el código).
5. **El tope de espacio es «blando»:** se revisa al guardar cada copia y con una pasada completa como mucho cada hora; no es exacto al byte.
6. **Si la copia falla** (disco lleno, sin permiso) el trabajo nuevo se guarda igual y se anota un aviso en el registro: perder el trabajo nuevo me pareció peor.
7. **Dónde viven las copias:** `%LOCALAPPDATA%\UnificadorPDF\recuperacion` (Linux: `~/.local/share/UnificadorPDF/recuperacion`), **no** en la carpeta de configuración que en Windows viaja con el perfil móvil.
   Son copias exactas de tus PDF (contienen su texto). La variable `UNIFICADOR_RECUPERACION` cambia la carpeta.
8. **Textos cortos en los botones** (Editar, Restaurar, Guardar copia…, Borrar copia) con la explicación en la ayuda emergente, para que quepan en la ventana más pequeña.
9. **Actualizaciones en masa para tu equipo de TI: NO están en esta versión.** Es la 4.3.0 y cambia la promesa «el programa no usa red» (§7).

## 4. Verificación

### Pruebas nuevas — 172 en `pruebas/pruebas_recuperacion/`
Escritas **antes** del código y vistas en rojo: almacén sin interfaz (81), enganche del motor con operaciones reales (28), interfaz real manejada con ratón simulado (63).
Además se rompió el código a propósito (mutación; `resultados/mutacion/`):

| Qué se rompió | Resultado |
|---|---|
| Almacén (`recuperacion_pdf`) | 25 de 25 cambios detectados |
| Enganche del motor | 15 de 16 detectados; el que sobrevive es **equivalente** (una comprobación repetida de «el archivo existe») |
| Interfaz y editor | 31 de 31 detectados (27 de la lógica + 4 del diseño nuevo de la pestaña) |
| Desinstalador (Wine, 5 cambios) | 5 de 5 detectados (no borrar, seguir enlaces, nombre equivocado, borrar también en silencio, borrar fuera de la confirmación) |

Cada superviviente que apareció por el camino se arregló con una prueba nueva o quitando código sobrante.

### Código de desarrollo (Linux 2 CPU / 8 GB, Python 3.12.3, PyMuPDF 1.28.2) — `resultados/dev_regresion/`

| Comprobación | Resultado |
|---|---|
| `pruebas_recuperacion` | 172 de 172 |
| `pruebas_color_tapado` | 34 de 34 |
| `pruebas_linux` (con `-W error -X dev`) | 56 de 56 |
| Lotes con el Ghostscript real del sistema (10.02.1) | 239 OK (2 omitidas, son de Windows) |
| Marca «Debajo» | 20 de 20 |
| Pruebas antiguas (14 programas con recuento) | **781 ✓ / 0 ✗** («cancelar» depende de tiempos: cuenta 42 o 43; con el código instalado salió 43 y el total 782) |
| Word → PDF → Word (LibreOffice del sistema) | 438 de 438 palabras en su sitio |
| Fidelidad, calidad y carga de la grilla | terminan sin error (miden, no cuentan) |

### Paquete Linux `.deb` — `resultados/deb/` y `resultados/linux_deb_instalado/`

| Comprobación | Resultado |
|---|---|
| Inspección del paquete (`test_paquete_deb.py`) | 20 de 20 |
| Instalar el `.deb` final con `dpkg -i` (sobre la construcción anterior de la 4.2.0, la descartada) | `dpkg --audit` y `dpkg -V` vacíos; 20 módulos instalados = fuentes. La actualización desde la **4.1.1** se probó con la primera construcción; con la final no se repitió |
| Arranque del programa instalado (`test_arranque_deb.py`) | 7 de 7 |
| Con el código **instalado**: color 34, Linux 56, recuperación 172, Lotes 239 (2 omitidas), marca 20, pruebas antiguas **782 ✓ / 0 ✗** | todo OK |
| Dependencias | `Depends` y dependencias medidas con `ldd` **idénticas** a las de la 4.1.1 |

### Instalador de Windows `.exe` (Wine 9.0, no Windows real) — `resultados/windows_wine/`

| Comprobación | Resultado |
|---|---|
| `verificar_exe.py`: lo de **dentro** del `.exe` = el paquete y el manifiesto | 5 123 y 5 123 archivos, 0 distintos |
| Reconstruir con `SOLO_EMPAQUETAR=1` | `.exe` **idéntico byte a byte** (`cmp`) |
| Punta a punta: `.exe` **4.1.1 real** instalado y el **4.2.0 real** encima (`e2e_exe_4.2.0_sobre_4.1.1.py`) | 36 ✓ / 0 ✗: se instala `programa-4.2.0-1204895f0280`, se retira la 4.1.1; ajustes, modelos, una carpeta ajena **y la carpeta `recuperacion`** quedan idénticos (SHA-256), también tras desinstalar en silencio |
| Comprobación de la instalación | rápida 1,22 s y 0,77 s; completa 20,98 s (5 122 archivos): «coincide con su compilación» |
| Desinstalador (instaladores «mini» con el `.nsi` real) | 53 ✓ / 0 ✗; con el desinstalador de la 4.1.1 como control fallan justo 2 de 53 (recuperación sin borrar), lo esperado |
| Batería de 15 suites contra la instalación hecha por el `.exe` (Python de Windows incluido) | **783 ✓ / 0 ✗**, la misma cifra que con el `.exe` 4.1.1 |
| Pruebas de Lotes con el Python de Windows del `.exe` | 239 OK en 15 módulos (4 omitidas) |
| Marca «Debajo» con el Python de Windows | 20: 18 OK y 2 omitidas (necesitan Ghostscript y LibreOffice, que no hay en Wine) |
| Color 34 y **recuperación 172** (incluida la interfaz real) con el Python de Windows | 34 de 34 y 172 de 172 |

## 5. Defectos míos y hallazgos del método (todos corregidos; los anoto porque cambian cuánto debes fiarte)

- **Diseño de la pestaña en la ventana más pequeña — lo vi mirando capturas, no lo detectó ninguna prueba.** A 900×600 (el mínimo de la ventana), con el aviso «Trabajo sin guardar» a la vista,
  las listas quedaban de ~58 px de alto y cuatro botones salían del cuadro. Escribí primero 5 pruebas rojas (listas de al menos 80 px, nada recortado, Ajustes plegados al empezar, espacio usado a la vista, botón de Ajustes),
  las vi fallar por la razón correcta y rediseñé: Ajustes plegables, aviso compacto (botones a la derecha), título y explicación en una línea, botones con texto corto y ayuda emergente, alto mínimo de la fila de listas.
  Después **repetí todo lo que dependía del código** (regresión, `.deb`, `.exe`, Wine); lo anterior se descartó.
- **Etiquetas de las pestañas:** con 7 pestañas se cortaban las etiquetas por debajo de ~1100 px. Reduje el relleno horizontal (14 → 11 px): con 1088 px se ven completas (comprobado en captura). Por debajo de ~1075 px se siguen cortando
  (cálculo a partir de los anchos de texto; con 6 pestañas ya ocurría por debajo de ~990 px). Es una **medición en Linux con la tipografía de sustitución**; en Windows puede variar.
- **Tres pruebas de Lotes tuve que corregir:** suponían que «Lotes» era la última pestaña y que había 6. Era la prueba la desactualizada, no un fallo del programa (Lotes quedó en 239 OK).
- **Dos rojos de mi propio arnés bajo Wine** (no del programa): (1) el script de la interfaz imprimía su resultado y salía sin vaciar el búfer: en Windows el resultado se perdía (58 fallos falsos); (2) los scripts de color no aislaban
  `APPDATA`/`LOCALAPPDATA` y no tenían sustituido el nuevo cuadro de «¿recuperar?»: restos de ejecuciones anteriores en el prefijo de Wine hacían aparecer ese cuadro y la prueba se colgaba 200 s. Corregidos y repetidos en Linux (34 OK) y en Wine (34 OK; 172 OK).
  Que el programa pregunte por trabajo pendiente al abrir es el comportamiento previsto.
- **Un script de mutación quedó desactualizado** (un mutante del motor apuntaba a un nombre de función que renombré): al repetirlo para esta entrega no encontraba su pasaje y no se evaluaba. Lo corregí y corrí los 16: 15 detectados, 1 equivalente.
- **El registro de construcción del `.deb` (`linux/construccion_9.log`) está cortado al final:** el proceso de trabajo se reinició mientras `dpkg-deb` comprimía. El paquete terminó bien: su SHA-256 coincide con el `.sha256`
  generado, se extrae completo y pasa las 20 pruebas de inspección. Lo que falta en el registro son solo las líneas finales (tamaño y huella).
- En el entorno de pruebas, `dpkg` excluye `/usr/share/doc` (configuración de la máquina), así que `dpkg -V` marcaba los documentos como «faltantes»; instalé con `--path-include='/usr/share/doc/unificador-pdf/*'` y quedó vacío.

## 6. Lo que NO está comprobado

- **Windows real y escritorio Linux real:** nada se ejecutó allí. Wine no equivale a Windows (p. ej. no bloquea carpetas en uso). Sigue vigente la lista de la sección 6 de `documentacion_anterior/INFORME_v4.1.0.md` y la sección 5 de `documentacion_anterior/INFORME_v4.0.0_fase1.md`.
- **Un corte de luz de verdad:** no apagué ningún equipo. Se comprobó que la ranura de recuperación se escribe en cada cambio y que se ofrece al arrancar.
- **Restaurar o reemplazar un archivo que otro programa (Acrobat, Word…) tiene abierto en Windows:** en el motor solo hay una prueba con un reemplazo fallido simulado; no se probó el cuadro de aviso con un visor real.
- **Carpetas de red, OneDrive o discos USB** como origen o como destino de las copias.
- **Rendimiento con miles de documentos:** solo se midió con 80 documentos.
- **Aspecto en un Windows real:** otra tipografía o una escala de pantalla del 125 % o 150 % pueden cortar textos que aquí caben. Las capturas son de Linux; además a 900 px se corta el botón «⚙ Conversión: LibreOffice» de la barra superior (ya ocurría en la 4.1.1).
- **Instalar el `.deb` con `apt` en un Ubuntu limpio** no se repitió para la 4.2.0 (se usó `dpkg -i`); las dependencias son idénticas a las de la 4.1.1. **Debian 13 y Mint** siguen sin probarse.
- **Firma digital:** ni el `.exe` ni el `.deb` van firmados; Windows puede avisar («Windows protegió su PC»).
- Siguen pendientes las comprobaciones en Windows real de la 4.0.0 (W-L1…W-L11 y W1–W12) y, si vas a publicar el `.deb`, el correo real del mantenedor (hoy `Unificador PDF <unificador-pdf@invalid>`).

## 7. Qué hacer ahora

1. Windows: cierra el programa y abre `UnificadorPDF_4.2.0.exe`; actualiza sobre la 4.1.1 sin tocar ajustes ni modelos. Verás la pestaña **«7 · Recientes»**.
2. Linux: `sudo apt install ./unificador-pdf_4.2.0_amd64.deb`.
3. **Actualizaciones en masa (4.3.0), sin empezar.** Me dijiste que tienen equipo de TI; para diseñarlas necesito que decidan: dónde se alojan las versiones (carpeta de red compartida o web HTTPS),
   cómo se confía en ellas (firma y clave), si cada equipo las instala solo o con permiso del usuario, cómo se ejecuta el instalador en silencio y, en Linux, si montan un repositorio `apt`.
   Esto cambia la promesa de «sin red», así que prefiero que lo decidan ustedes antes de que yo construya nada.
4. Quedan en pausa tus pedidos de privacidad/sin conexión/temas (3.4) y la pregunta de hasta dónde llega LibreOffice/Word con la red; no empecé nada de eso.
