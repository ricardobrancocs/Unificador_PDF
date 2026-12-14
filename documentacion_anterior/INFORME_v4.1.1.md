# Informe de la versión 4.1.1 — Tapar y censurar con el color que elijas, también blanco (10-dic-2026)

**Estado:** el `.exe` de Windows y el `.deb` de Linux están construidos y verificados **en Linux y con Wine 9.0**. Nada se ejecutó en un Windows real ni en un escritorio
Linux real. Todas las cifras son de un entorno Linux de 2 CPU y 8 GB (Ubuntu 24.04, pantalla virtual Xvfb).

## 1. Qué se entrega

| Archivo | Para qué | SHA-256 |
|---|---|---|
| `UnificadorPDF_4.1.1.exe` (115 422 644 bytes; compilación `c60cff15e166`) | Windows 10/11 de 64 bits | `6531b3a73b6b81cd4f456c2c28f3102962fcad6a749f4c2dca8430770e811d65` |
| `unificador-pdf_4.1.1_amd64.deb` (186 287 008 bytes) | Linux: Ubuntu 24.04+, Debian 13+, Mint (solo amd64) | `61b56ffd094021dfa8e02a596284a21c094ac2f33a68e0c86b40eb380e194c6e` |
| `UnificadorPDF_4.1.1_codigo_informes_evidencias.zip` | código, documentos, pruebas y registros de esta verificación (sin el `.exe` ni el `.deb`) | en `SHA256SUMS_4.1.1.txt` |

Los de la 4.1.0 (`afdf8a67…` y `e2c53a07…`) **no se tocaron**: siguen sin este arreglo.

## 2. Qué cambió respecto a la 4.1.0

Pediste poder tapar en blanco; el programa solo tapaba en negro. Lo que hay ahora:

- **Censurar (pestaña de herramientas):** nueva línea **«Color de los recuadros»** (Negro, Blanco, Rojo, Gris, Azul, Verde, Naranja u «Otro color…»). Por defecto sigue siendo
  negro y recuerda el último que usaste. Con blanco el dato se **elimina igual** (texto y píxeles de imagen), simplemente no se nota que había algo.
- **Tapar (pestaña «Editar y marcar»):** al elegir la herramienta aparece la fila **«Tapar con:»** con dos formas:
  - **Automático** (la de siempre, ahora con blanco): negro tapa en negro; **blanco tapa en blanco**; cualquier otro color borra lo de debajo y deja el fondo de la hoja.
  - **Color elegido:** tapa siempre con el color que marcaste en la paleta.
- **Código:** 3 módulos cambian (`editor_pdf`, `herramientas_pdf`, `unificador_pdf`); los otros 15 son idénticos byte a byte a los de la 4.1.0 (`resultados/comparacion_codigo_frente_a_4.1.0.txt`).
  Las tres copias del código (fuentes, `.deb` instalado, paquete del `.exe`) son idénticas byte a byte en los 18 módulos.

## 3. Decisiones mías que conviene que revises

1. **Número de versión 4.1.1:** la 4.1.0 ya está entregada y no reutilizo su nombre. Cambiarlo es una línea.
2. **«Automático» no cambia lo que ya hacía** con colores distintos de negro y blanco (borra y deja el fondo). Lo hice así para no alterar tus documentos de siempre; si prefieres que
   «Tapar» use siempre el color de la paleta, dime y dejo «Color elegido» como valor inicial.
3. **La fila «Tapar con:» va aparte**, no dentro de la barra de colores: ahí no cabía y cortaba «✕ Quitar» (lo detectó una prueba, ver §5).
4. **Un recuadro «Tapar» ya dibujado no cambia de color:** se borra (Supr) y se dibuja de nuevo. No lo implementé.
5. **Un color inválido o incompleto se trata como negro**: ante la duda, el dato nunca queda a la vista.
6. **Aviso sobre el blanco:** un recuadro blanco sobre una hoja blanca no deja rastro de que había algo; para quien lea el documento no hay forma de saber que se eliminó un dato.
   Si lo necesitas como constancia, usa un color visible.

## 4. Verificación

### Pruebas nuevas (34, en `pruebas/pruebas_color_tapado/`)
Escritas **antes** del código y vistas fallar por la razón correcta. Cubren: el motor de «Censurar» (blanco, otro color, relleno inválido, páginas escaneadas), el camino completo de vista previa y guardado, el
motor de «Tapar», la regla de «Tapar con» y la **interfaz real** manejada con un ratón simulado (16 pruebas). Mutaciones comprobadas: si el recuadro blanco solo tapa sin borrar el texto, fallan 3 pruebas;
si «Censurar» no guarda el color, falla la de persistencia.

### Código de desarrollo (Linux 2 CPU / 8 GB, Python 3.12.3, PyMuPDF 1.28.2) — `resultados/dev_regresion/`

| Comprobación | Resultado |
|---|---|
| `pruebas_color_tapado` | 34 de 34 |
| `pruebas_linux` (con `-W error -X dev`) | 56 de 56 |
| Lotes con el Ghostscript real del sistema (10.02.1) | 239 OK (2 omitidas, son de Windows) |
| Marca «Debajo» | 20 de 20 |
| Pruebas antiguas (14 programas con recuento) | **781 ✓ / 0 ✗** en esta corrida (en otra salió 782: la de «cancelar» cuenta 42 o 43 según los tiempos) |
| Word → PDF → Word (LibreOffice del sistema) | 438 de 438 palabras en su sitio |
| Fidelidad, calidad y carga de la grilla | terminan sin error (miden, no cuentan) |

### Paquete Linux `.deb` — `resultados/deb/` y `resultados/linux_deb_instalado/`

| Comprobación | Resultado |
|---|---|
| Inspección del paquete (`test_paquete_deb.py`) | 20 de 20 |
| Actualizar el `.deb` 4.1.0 (el entregado) con el 4.1.1 (`dpkg -i`) | actualiza sobre la marcha; `dpkg --audit` y `dpkg -V` vacíos; 18 módulos instalados = fuentes |
| Arranque del programa instalado (`test_arranque_deb.py`) | 7 de 7 |
| Con el código **instalado**: color 34/34, Linux 56/56, Lotes 239 OK (2 omitidas), marca 20/20, pruebas antiguas **781 ✓ / 0 ✗** | todo OK |
| Dependencias | `Depends` y las dependencias medidas con `ldd` **idénticas** a las de la 4.1.0 |

### Instalador de Windows `.exe` (Wine 9.0, no Windows real) — `resultados/windows_wine/`

| Comprobación | Resultado |
|---|---|
| `verificar_exe.py`: lo de **dentro** del `.exe` = el paquete y el manifiesto | 5 119 y 5 119 archivos, 0 distintos |
| Reconstruir con `SOLO_EMPAQUETAR=1` | `.exe` **idéntico byte a byte** (`cmp`) |
| Punta a punta: `.exe` **4.1.0 real** instalado primero y el **4.1.1 real** encima (`e2e_exe_4.1.1_sobre_4.1.0.py`) | 28 ✓ / 0 ✗: se instala `programa-4.1.1-c60cff15e166`, se retira la 4.1.0; ajustes, modelos y una carpeta ajena quedan **idénticos (SHA-256)**; «Aplicaciones instaladas» y acceso del menú al día; volver a abrir no reinstala; desinstalar en silencio conserva ajustes y modelos |
| Comprobación de la instalación | rápida 1,27 s y 0,72 s; completa 21,90 s (5 118 archivos): «coincide con su compilación» |
| Batería de 15 suites contra la instalación hecha por el `.exe` (Python de Windows incluido) | **783 ✓ / 0 ✗**, la misma cifra que con el `.exe` 4.1.0 |
| Pruebas de Lotes con el Python de Windows del `.exe` | 239 OK en 15 módulos (4 omitidas) |
| Marca «Debajo» con el Python de Windows | 20: 18 OK y 2 omitidas (necesitan Ghostscript y LibreOffice, que no hay en Wine) |
| **Pruebas nuevas de color con el Python de Windows, incluida la interfaz real** | 34 de 34 |

## 5. Defectos míos y hallazgos del método (todos corregidos)

- Mi primer diseño ponía el selector dentro de la barra de colores del editor y **cortaba «✕ Quitar»** (necesita 79 px y tenía 24). Una prueba de interfaz lo detectó en rojo; por eso la fila va aparte.
- En el conductor de la interfaz, dos pulsaciones en el mismo punto las toma Tk como doble clic y no arrastran; y el programa pregunta por recuperar trabajo a los 900 ms de abrir. Ajusté el conductor (posiciones distintas, espera de 2 s, cuadros de mensaje sustituidos).
- Las pruebas antiguas **se contaminaban entre sí**: la de seguridad instala modelos de traducción de prueba en la carpeta de datos y hacía fallar a `extras` y `gui6`. Ahora cada una corre con un HOME limpio.
- Al correr mis pruebas nuevas bajo Wine, la de interfaz falló por **mi prueba, no por el programa**: el subproceso escribía en cp1252 y la prueba lo leía como UTF-8. Lo corregí en la prueba (codificación UTF-8 en ambos lados), repetí en Linux (34 OK) y en Wine (34 OK). Es el único cambio en las pruebas posterior a la batería del `.deb` instalado; por eso repetí `pruebas_color_tapado` con el archivo final contra el paquete instalado (34 OK).
- La cifra «782 ✓» del CHANGELOG era la de una sola corrida: la de «cancelar» depende de tiempos (42 o 43). Corregí el `CHANGELOG.md` de esta entrega a «781 o 782». **El `changelog.gz` dentro del `.deb` ya construido conserva «782»**; no reconstruí el paquete por una cifra de una línea.

## 6. Lo que NO está comprobado

- **Windows real y escritorio Linux real:** nada se ejecutó allí. Wine no equivale a Windows (p. ej. no bloquea carpetas en uso). Sigue vigente la lista de la sección 6 de `documentacion_anterior/INFORME_v4.1.0.md` y la sección 5 de `documentacion_anterior/INFORME_v4.0.0_fase1.md`.
- **Cómo se ve el PDF resultante** en Acrobat, Foxit, Edge o Chrome: se midió con el motor de PyMuPDF/MuPDF, no con esos visores.
- **Ventanas pequeñas:** por debajo de unos 1 000 px de ancho algunos textos de la interfaz ya se cortaban antes de esta versión y siguen igual (con la herramienta Tapar activa se suma una fila de unos 30 px). A 1280×900 no se corta ninguno. Las capturas son de Linux (`resultados/capturas_interfaz_linux/`), no de Windows.
- **Instalar el `.deb` con `apt` en un Ubuntu limpio** no se repitió para la 4.1.1: las dependencias son idénticas a las de la 4.1.0 (comprobado), que sí se instaló así. **Debian 13 y Mint** siguen sin probarse.
- **Firma digital:** ni el `.exe` ni el `.deb` van firmados; Windows puede avisar («Windows protegió su PC»).

## 7. Qué hacer ahora

1. Windows: cierra el programa y abre `UnificadorPDF_4.1.1.exe`; actualiza sobre la 4.1.0 sin tocar ajustes ni modelos. Para tapar en blanco: **Censurar → «Color de los recuadros: Blanco»**, o en **Editar y marcar** elige la herramienta Tapar y el color Blanco (o «Tapar con: Color elegido»).
2. Linux: `sudo apt install ./unificador-pdf_4.1.1_amd64.deb`.
3. Sigue pendiente lo de siempre: revisar en un Windows real la lista de la 4.0.0 (W-L1…W-L11 y W1–W12) y, si vas a publicar el `.deb`, poner el correo real del mantenedor.
4. Quedan dos preguntas tuyas sin responder (no empecé nada): cómo repartir **actualizaciones en masa** (¿personas sueltas o una organización con TI?) y qué debe cubrir el apartado de **documentos recientes y recuperación** (¿trabajo sin guardar, versiones anteriores de un archivo guardado, o ambas?).
