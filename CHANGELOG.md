# Registro de cambios — Unificador PDF

## 4.2.1 (10 de diciembre de 2026) — «Recuperación reforzada»: avisos visibles, privacidad de las copias, límite configurable y pantallas con escala

> **Entorno de las pruebas: Linux de 2 CPU y 8 GB (Ubuntu 24.04, pantalla virtual Xvfb) y Wine para el instalador de Windows.
> No hubo un Windows real ni un escritorio Linux real.** El número **4.2.1** es decisión mía (la 4.2.0 ya se entregó y no se reutiliza su nombre).
> Sin pestañas nuevas, sin red nueva y sin cambios en las bases SQLite de Lotes. **No** hay actualizaciones centralizadas ni sincronización entre computadoras (4.3.0 sigue sin empezar).

### 1. Avisos visibles cuando falla una copia de seguridad
- **Al terminar la operación** sale **un solo cuadro** con los archivos que quedaron sin copia de la versión anterior y el motivo (hasta 6 líneas y «… y N más»), también cuando son muchísimos.
- **En «7 · Recientes»** queda un bloque «⚠ En esta sesión» (hasta 4 líneas y «… y N más») que se cierra con un botón. Mientras no lo cierres, los avisos siguen ahí.
- **Trabajo del editor que no se pudo guardar** (el que se recupera si se va la luz): un aviso por documento y sesión, no uno por cada cambio.
- Los fallos viven **solo en la memoria de la sesión** (máximo 500): fallar no escribe rutas nuevas en disco. El registro técnico sigue existiendo, pero ya no es lo único.

### 2. ¿Puede continuar una operación si no se guardó la versión anterior? Ahora se elige
En «7 · Recientes» → ⚙ Ajustes → «Si no se puede guardar la copia de la versión anterior»:
- **Continuar y avisarme** (por defecto; igual que la 4.2.0, pero ahora con aviso visible).
- **Preguntarme:** una sola pregunta por operación (no una por archivo). «Sí» sigue sin copia en el resto de esa operación; «No» detiene y deja el archivo como está.
  Sin respuesta en 15 minutos se detiene y el original no se toca. Sin ventana delante (uso desde código) se comporta como «Detener».
- **Detener la operación:** el archivo original queda intacto y el mensaje explica por qué.
- Un valor ilegible en el archivo de ajustes vuelve a «Continuar». Un error inesperado al hacer la copia se trata como un fallo de copia (se registra y se aplica la regla elegida), no tumba la operación.

### 3. Confidencialidad de la carpeta de recuperación (sin cifrado propio)
- **Linux/macOS:** carpeta en 0700 y archivos en 0600; lo que dejó abierto una versión anterior se corrige al abrir el programa. Antes, otras cuentas del mismo equipo podían leer las copias.
  **Restaurar** devolvía el archivo con los permisos privados de la copia: ahora conserva los del archivo que reemplaza (o los normales del sistema si es nuevo).
- **Windows:** el programa no cambia permisos; se apoya en que `%LOCALAPPDATA%` es del usuario. **No se pudo comprobar en Windows real** (Wine no aplica ACL como Windows).
- **Temporales huérfanos:** un cierre brusco dejaba `.xxxx.tmp` (con rutas o ediciones) dentro de la carpeta de recuperación y `.restaurando-*.tmp` junto al documento, **para siempre**. Ahora se apuntan en un diario
  y el mantenimiento al abrir el programa los borra (nunca lo reciente, nunca algo que no se parezca a un temporal del programa, aunque el diario esté manipulado).
- **Panel «Privacidad»** (Ajustes): dónde está la carpeta (avisa si parece una unidad de red, una carpeta sincronizada con la nube o si se fijó con `UNIFICADOR_RECUPERACION`), si los permisos son los correctos,
  cuántas rutas completas se recuerdan y por qué (sin ellas no se puede devolver una copia a su sitio), y que **el programa no cifra** —un cifrado casero daría falsa seguridad—: para robo o pérdida del equipo usa BitLocker (Windows) o LUKS (Linux).
- **Borrar todos los datos de recuperación…** (con confirmación): copias, lista de recientes, trabajo sin guardar, diario y rutas. Tus documentos no se tocan. Aviso honesto: en SSD y sistemas con registro de cambios no se puede garantizar un borrado seguro.
- **Metadatos:** `meta.json`, `recientes.json` y `trabajo/*.json` siguen guardando rutas completas (hace falta para restaurar). No hay telemetría ni red.

### 4. Censurar y Tapar: siguen sin copiar y ahora avisan de lo que ya existía
- Se mantiene que **no guardan copia** de lo que reemplazan (lo tapado no debe poder recuperarse) y que las vistas previas tampoco.
- Pero las copias que **otras operaciones hicieron antes** sobre ese mismo archivo (rotar, comprimir…) siguen teniendo lo que querías ocultar. Al terminar de censurar/tapar, el programa **las marca** («anterior a censurar»),
  **te avisa** y te ofrece **borrarlas, solo esas, con tu confirmación** (nunca se borran solas). Restaurar una copia marcada pide confirmación y se ve marcada en la lista.
- Una **auditoría** recorre todo el almacén (copias, trabajo sin guardar, diario y temporales) y comprueba que el texto censurado no aparece en ningún sitio salvo en las copias previas ya avisadas.

### 5. El límite de 300 MB por documento es configurable y las condiciones se ven
- «Límite por documento (MB)» en Ajustes (1 a 10 000 000; por defecto 300). Un documento más grande se procesa igual, sin copia, y **se avisa** (punto 1).
- Cada documento de la lista dice si supera el límite. El panel **«Condiciones de recuperación»** explica con palabras claras, según tus ajustes actuales, qué se respalda y qué no (copias sí/no, límite, versiones/días/espacio, qué pasa si falla la copia,
  Censurar/Tapar, Lotes, trabajo sin guardar, recientes y que todo es local) y avisa si el límite por documento es mayor que el espacio total.

### 6. «7 · Recientes» en pantallas pequeñas y con escala de Windows al 125 % y 150 %
- El factor de escala sale de la configuración de Tk (en Windows, la escala de pantalla); tamaño inicial, tamaño mínimo, posición y alto de las filas se multiplican sin salirse de la pantalla ni tapar la barra de tareas. Al 100 % todo es igual que antes.
- El contenido de la pestaña es **desplazable** si no cabe (la barra solo aparece cuando hace falta; rueda del ratón) y los textos largos se reajustan al ancho en vez de cortarse.
- La barra de pestañas elige sola **entre 4 niveles de compactación** (de «como siempre» a letra de 9 y sin el «N · ») el menos compacto que quepa: a 150 % las 7 etiquetas ya no se salen de la ventana. El botón de conversión de la barra superior ya no se corta a 150 %.
- Se probó con la aplicación real a **escala 1,0 · 1,25 · 1,5 · 1,75 · 2,0** (Tk entre 96 y 192 ppp) y **11 combinaciones de pantalla y ventana** (desde 1280×720 y el tamaño mínimo hasta 2560×1440), midiendo que
  las 7 pestañas se vean enteras, que el botón «Conversión» se vea entero, que nada se corte por la derecha, que las filas sean más altas que la letra y que, con todo abierto (avisos, trabajo sin guardar, ajustes, condiciones y privacidad), se pueda llegar a todo.
  **No se probó en un Windows real** (otra tipografía y DPI reales pueden cambiar medidas).

### 7. Rendimiento y estabilidad con muchos documentos (lo que apareció al medir con 1 000 y 10 000)
- **Restaurar** hacía una limpieza de TODA la carpeta cada vez: con 10 000 documentos, 100 restauraciones tardaban **173,8 s**; ahora solo aplica el límite a lo que agregó (**8,5 s**).
- **Escribir JSON** de la carpeta con el codificador lento de Python (5 veces más lento que el de C): corregido.
- **«7 · Recientes»** recalculaba todo hasta 4 veces por refresco y también con paneles ocultos: ahora una vez y solo lo visible. Con 10 000 documentos: refrescar bajó de ~8,6 s a ~2,6 s, cambiar un ajuste de ~17,6 s a ~2,7 s.
- El mantenimiento al abrir el programa corre **en segundo plano**, no detiene la ventana.
- **Defecto grave que encontré yo (medido con pruebas de mutación):** en el nuevo contenedor desplazable, mientras la pestaña seguía oculta, un texto que se reajusta al ancho podía **oscilar sin fin** y dejar la ventana al 100 % de CPU.
  Corregido (ancho inicial fijo + un «disyuntor» que corta la oscilación) y cubierto con una prueba que antes se colgaba. **En la 4.2.0 no pude reproducir ese cuelgue**: no sé si estaba afectada.

### 8. Lo que se conserva
Todas las funciones de la 4.2.0 y anteriores; **las bases SQLite de Lotes no cambian** (ni su esquema); cada computadora tiene su almacén y sus bases, sin sincronización; el programa sigue sin usar red salvo la descarga (con permiso) de modelos de traducción.
La suite antigua da lo mismo que con la 4.2.0.

### Qué se comprobó y qué NO (Linux 2 CPU/8 GB, Ubuntu 24.04, Python 3.12.3, PyMuPDF 1.28.2, pantalla virtual)
- **Pruebas de recuperación: 580** (en la 4.2.0 eran 172), todas OK con `-W error -X dev`. Regresión: color/Tapar 34 · Linux 56 · Lotes 239 (2 omitidas) · marca 20 · pruebas antiguas sin diferencias frente a la 4.2.0.
- **Mutación (se rompe el código a propósito y se comprueba que alguna prueba lo detecta):** **159 de 159 cambios detectados, 0 sobrevivientes** sobre el código final: lógica del almacén 63 de 63, enganche del motor 20 de 20, plataforma y escala 19 de 19, interfaz 57 de 57. Por el camino aparecieron 14 sobrevivientes iniciales: cada uno se resolvió con una prueba nueva o quitando código sobrante (que no cambiaba nada); uno equivalente (un «disyuntor» redundante) se eliminó junto con su código. Un mutante («sin vigilante») no se estaba evaluando porque su texto ya no coincidía con el código: se corrigió y se evaluó (detectado).
- **Volumen** (Linux 2 CPU / 8 GB, documentos PDF reales generados): 1 000 y 10 000 documentos con historial, copias, trabajo sin guardar, restaurar, privacidad y borrado; la cola de Lotes en SQLite con cierres `kill -9`;
  40 cierres `kill -9` × 5 corridas sobre 1 000 documentos; y un disco de 3 MB que se llena de verdad. Cifras y limitaciones en el informe.
- **NO comprobado — pendiente en Windows real:** las ACL de `%LOCALAPPDATA%`; el dibujo real al 125 % y 150 % (tipografía y DPI reales); si con 10 000 documentos la ventana llega a mostrar «No responde» (aquí la primera apertura de la lista tarda 4–7 s y no hay búsqueda ni carga en segundo plano);
  el instalador y los permisos en Windows real; un corte de luz de verdad; reemplazar o restaurar un archivo abierto en otro programa; carpetas de red, OneDrive o discos USB.
- Se escribió parte del código de interfaz (contenedor desplazable, cableado de ajustes, compactación de pestañas) **antes o a la vez que sus pruebas**, no después de verlas en rojo; se cubrió después con pruebas y mutaciones.

## 4.2.0 (10 de diciembre de 2026) — «Recientes y recuperación»: volver atrás y no perder trabajo si se va la luz

> **Entorno de las pruebas: Linux de 2 CPU y 8 GB (Ubuntu 24.04, pantalla virtual Xvfb) y Wine para el instalador de Windows.
> No hubo un Windows real ni un escritorio Linux real.** El número **4.2.0** es decisión mía (la 4.1.1 ya se entregó y no se reutiliza su nombre).

### Nuevo: pestaña «7 · Recientes»
Pedido: ver lo último que se hizo y poder recuperar un documento si se va la luz o si alguien se equivoca. Son **dos cosas distintas** y las dos están:

- **Documentos recientes.** Lista los archivos que el programa generó (Unir, Organizar, Dividir, Rotar, Herramientas, etc.) y los que abriste en el editor, con
  «qué se hizo», cuándo y en qué carpeta. Botones: **Editar** (se abre en «Editar y marcar»; también con doble clic), **Mostrar carpeta**, **Quitar de la lista** y **Vaciar lista**
  (los textos de los botones son cortos para que quepan en la ventana más pequeña; lo que hace cada uno sale en la ayuda emergente).
  Se puede apagar («Recordar documentos recientes»).
- **Volver a una versión anterior de un archivo ya guardado.** Cuando el programa va a **reemplazar un archivo que ya existía** (guardar el editor sobre el
  original, comprimir o reparar sobre un resultado anterior, etc.) guarda antes una **copia de seguridad** de ese archivo. En la pestaña eliges el documento,
  ves sus versiones (cuándo, qué se hizo, tamaño) y puedes **Restaurar** (antes de restaurar guarda como otra versión el archivo actual: se puede deshacer),
  **Guardar copia…** (sin tocar nada) o **Borrar copia**. Restaurar pide confirmación y no se permite si el archivo está abierto en el editor o hay un proceso en marcha.
- **Trabajo del editor sin guardar (corte de luz, cierre brusco).** Antes había **una sola** ranura de recuperación y el siguiente documento la pisaba; ahora hay **una por documento**.
  Al abrir el programa se ofrece recuperar el más reciente (**Sí** = abrirlo con los cambios puestos · **No** = descartarlo · **Cancelar** = decidir después). La pestaña
  muestra todos los pendientes (**Recuperar** / **Descartar**). Si el PDF cambió desde la última edición se avisa antes de aplicar los cambios. El archivo viejo de la 4.1.1 (`recuperacion_editor.json`) se importa y se borra.
- **Ajustes de la pestaña** (un botón «⚙ Ajustes» los despliega; empiezan plegados para dejar sitio a las listas): copias activadas o no, cuántas versiones por archivo (5), cuántos días (30) y espacio total (2 GB). Un botón borra todas las copias. El espacio usado y la nota de privacidad quedan siempre a la vista.

### Reglas de privacidad y de seguridad (las decisiones importantes)
- **Todo es local.** No se sube nada y no hay telemetría; el programa sigue sin usar red salvo la descarga de modelos de traducción que ya pedía permiso.
- **Censurar y «Tapar» NO guardan copia del original**, a propósito: lo tapado no debe poder recuperarse. Las vistas previas de las herramientas tampoco guardan copias.
- **Lotes no pisa archivos** (siempre escribe archivos nuevos sin sobrescribir): no genera copias y no anota archivo por archivo (ya tiene su historial).
- Las copias son copias exactas de tus PDF (contienen su texto): viven en `%LOCALAPPDATA%\UnificadorPDF\recuperacion` (Linux: `~/.local/share/UnificadorPDF/recuperacion`),
  **no** en la carpeta de configuración que en Windows viaja con el perfil móvil. Se puede cambiar con la variable `UNIFICADOR_RECUPERACION`.
  El **desinstalador** las borra si eliges «borrar también mis datos» (ahora lo dice el cuadro); en silencio (`/S`) se conservan, como el resto de tus datos. No sigue enlaces de carpeta.
- **Si la copia falla** (disco lleno, sin permiso) el trabajo nuevo se guarda igual y se anota un aviso en el registro: perder el trabajo nuevo sería peor.
  Los archivos de más de **300 MB** no se copian (también con aviso). Si el archivo es idéntico a la última versión guardada no se vuelve a copiar.
- El límite de espacio es «blando»: se revisa al guardar cada copia y con una pasada completa como mucho cada hora (o antes si el cálculo indica que se pasaría), no es un tope exacto al byte.

### Qué se comprobó y qué NO (Linux 2 CPU/8 GB, Ubuntu 24.04, Python 3.12.3, PyMuPDF 1.28.2, pantalla virtual)
- **172 pruebas nuevas** en `pruebas_recuperacion/` (almacén sin interfaz 81, enganche del motor con operaciones reales 28, interfaz real manejada con ratón simulado 63),
  escritas antes del código y vistas en rojo. Se probó además **rompiendo el código a propósito**: almacén 25 de 25 cambios detectados; motor 15 de 16 (el que sobrevive es
  equivalente: una comprobación repetida de «el archivo existe»); interfaz 31 de 31. Cada superviviente se arregló con una prueba nueva o quitando código sobrante.
- **Defecto de diseño encontrado al mirar capturas de pantalla (no lo veían las pruebas de datos):** a 900×600 (el tamaño mínimo de la ventana), con el aviso «Trabajo sin guardar» a la vista, las listas
  quedaban de ~58 px de alto y varios botones salían del cuadro. Se escribieron primero 5 pruebas rojas (listas de al menos 80 px, nada recortado, Ajustes plegados al empezar, espacio usado siempre visible,
  botón de Ajustes) y se rediseñó: Ajustes plegables, aviso compacto, título y explicación en una línea, botones con texto corto y ayuda emergente, y las pestañas del cuaderno un poco más juntas
  (con 7 pestañas, a menos de ~1075 px de ancho las etiquetas se siguen cortando —con 1088 px se vieron completas—; con 6 pestañas ya ocurría por debajo de ~990 px; cifras calculadas en Linux). Medido solo en Linux/Xvfb y Wine, con la tipografía de sustitución de allí:
  en un Windows real (otra tipografía, escala de pantalla del 125 % o 150 %) puede variar y **no se comprobó**.
- Desinstalador en **Wine** con 53 comprobaciones: con el desinstalador de la 4.1.1 fallan justo las dos de «recuperacion» (rojo); con el nuevo pasan todas; 5 de 5 cambios a propósito detectados
  (no borrar, seguir enlaces, nombre equivocado, borrar también en silencio, borrar fuera de la confirmación).
- Regresión con el código de esta versión: suite antigua 781 ✓ / 0 ✗; Linux 56; color 34; marca 20; Lotes 239 (2 omitidas). **Tres pruebas de Lotes se tuvieron que corregir:** suponían que «Lotes» era la última pestaña
  y que había 6; ahora hay 7. Era la prueba la desactualizada, no un fallo del programa.
- **NO comprobado:** ningún Windows real ni escritorio Linux real; un **corte de luz de verdad** (se comprobó que la ranura se escribe en cada cambio y que se ofrece al arrancar, no se apagó ningún equipo);
  restaurar o reemplazar un archivo que otro programa (Acrobat, Word…) tiene abierto en Windows (en el motor solo hay una prueba con un reemplazo fallido simulado, y no se probó
  el cuadro de aviso de «Restaurar» en ese caso ni con un visor real); carpetas de red, OneDrive o discos USB; el rendimiento con miles de documentos (solo se midió con 80 documentos que guardar una copia
  no lee las demás).
  Esta versión no trae todavía las actualizaciones en masa para el equipo de TI: están previstas para la 4.3.0.

## 4.1.1 (10 de diciembre de 2026) — Tapar y censurar con el color que elijas (también blanco)

> **Entorno de las pruebas: Linux de 2 CPU y 8 GB (Ubuntu 24.04, pantalla virtual Xvfb) y Wine para el instalador de Windows.
> No hubo un Windows real ni un escritorio Linux real.** El número **4.1.1** es decisión mía: la 4.1.0 ya se entregó y no se reutiliza su nombre.

### Corregido: solo se podía tapar en negro
- **Censurar (pestaña 5 · Herramientas):** los recuadros salían siempre negros. Ahora hay **«Color de los recuadros»** (Negro, Blanco, Rojo, Gris, Azul,
  Verde, Naranja u «Otro color…»). Por defecto sigue siendo **negro** y el color elegido se recuerda. Con **blanco** el dato se elimina igual que
  con negro (texto y píxeles de imagen borrados del archivo, no solo tapados); simplemente no se nota que había algo. La vista previa dice con qué
  color quedó («tapados en blanco»). Si un valor de color llegara raro o incompleto, se usa negro: ante la duda el dato nunca queda a la vista.
- **Tapar (pestaña 4 · Editar y marcar):** solo respetaba el negro; con cualquier otro color borraba y dejaba el color del fondo. Ahora:
  - Con el color **blanco** el recuadro es blanco puro (antes tomaba el color del fondo: se notaba en celdas con sombreado).
  - Aparece una fila **«Tapar con:»** (solo con la herramienta Tapar) con dos formas: **Automático** (como siempre: negro tapa en negro; con otro
    color se borra dejando el fondo; y ahora blanco tapa en blanco) y **Color elegido** (tapa con el color que elegiste arriba, cualquiera).
    La fila va aparte, y no dentro de la barra de colores, porque ahí ya no cabía («✕ Quitar» quedaba cortado: lo detectó una prueba).
- No cambia nada más: el resto de herramientas, Lotes, la marca de agua y el .exe/.deb conservan su comportamiento.

### Qué se comprobó y qué NO (Linux 2 CPU/8 GB, Ubuntu 24.04, Python 3.12.3, PyMuPDF 1.28.2, pantalla virtual)
- **34 pruebas nuevas** (`pruebas_color_tapado/`), escritas **antes** del código y vistas en rojo por la razón correcta: el color blanco sobre una franja
  gris (si no se pintó de verdad, se ve gris), que el texto se borre del archivo (no solo se tape), imágenes escaneadas, valores inválidos, el camino
  completo de la vista previa y del guardado, la regla del editor y la interfaz real manejada con el ratón simulado. Una mutación (que el recuadro
  blanco solo tape sin borrar el texto) hace fallar 3 de ellas.
- Regresión completa con el código de esta versión: pruebas de Linux 56 OK; Lotes 239 OK (2 omitidas); marca «Debajo» 20 OK; suite antigua
  781 o 782 ✓ / 0 ✗ (14 programas de prueba con recuento, más 4 de medición sin fallos; la cifra exacta depende de «cancelar», que cuenta 42 o 43 según los tiempos); Word 438/438 palabras en su sitio. Sin textos cortados en la interfaz a tamaño normal (1280×900).
- **NO comprobado:** ningún Windows real ni escritorio Linux real; a ventanas muy pequeñas (menos de unos 1.000 px de ancho) algunos textos de la
  interfaz ya se cortaban antes de esta versión y siguen igual (con la herramienta Tapar activa se suma una fila de unos 30 px);
  visualización de los PDF resultantes en Acrobat, Foxit, Edge o Chrome (se midió con el motor de PyMuPDF/MuPDF); cambiar el color de un recuadro
  de «Tapar» ya dibujado (hay que borrarlo con Supr y dibujarlo de nuevo).

## 4.1.0 (26 de noviembre de 2026) — Linux (paquete .deb) y arreglo de la marca de agua «Debajo»

> **Entorno de las pruebas: Linux de 2 CPU y 8 GB (Ubuntu 24.04, pantalla virtual Xvfb) y Wine para el instalador de Windows.
> No hubo un Windows real ni un escritorio Linux real** (GNOME, KDE, Wayland). Lo que sigue sin comprobarse está al final de esta entrada.
> El número **4.1.0** es decisión mía: la 4.0.0 ya se entregó como `.exe` con otro contenido y no se reutiliza su nombre.

### Nuevo: Unificador PDF para Linux (un solo paquete `.deb`)

- **Para quién:** Ubuntu 24.04 o más nuevo, Debian 13 o más nuevo y derivados recientes (Linux Mint). Solo **amd64**.
  Se instala con `sudo apt install ./unificador-pdf_4.1.0_amd64.deb` y se quita con `sudo apt remove unificador-pdf`.
- **Qué trae:** su propio Python 3.12 (CPython 3.12.12) y las mismas versiones de bibliotecas que el `.exe` (PyMuPDF, etc.), sin tocar el
  Python del sistema. El código se instala en `/usr/lib/unificador-pdf`, el lanzador en `/usr/bin/unificador-pdf`, y hay entrada de menú
  (categoría Oficina), iconos y asociación con `application/pdf` («Abrir con»).
- **Tcl/Tk lo pone la distribución** (paquetes `libtcl8.6` y `libtk8.6`, versión 8.6.14 o más nueva), y `apt` los instala solo. Motivo:
  el Tk que viene con el Python empaquetado se compila **sin Xft/fontconfig**; así el programa no veía las letras instaladas, los símbolos
  salían como «\uXXXX» y, al activar arrastrar-y-soltar, se cerraba al abrir. Se descubrió **instalando el paquete real y mirándolo**
  (las pruebas del paquete por sí solas no lo detectaban), y por eso ahora hay una prueba de arranque (`pruebas_deb/test_arranque_deb.py`).
- **Dependencias declaradas** (medidas con `ldd` sobre cada biblioteca del paquete, no a ojo): `libc6`, `libstdc++6`, `libgcc-s1`,
  `libcrypt1`, `zlib1g`, `libtcl8.6`, `libtk8.6`, `libx11-6`, `libxcursor1`, `libxfixes3`, `libxrender1`, `ghostscript`, `xdg-utils` y una
  fuente (`fonts-dejavu-core`, `fonts-liberation` o `fonts-noto-core`). **LibreOffice es recomendado, no obligatorio:** sin él, Word, Excel
  y PowerPoint se convierten con la conversión básica incluida (comprobado en Ubuntu 24.04 limpio, sin LibreOffice).
- **Tus datos:** ajustes en `~/.config/UnificadorPDF` y modelos de traducción y trabajos en `~/.local/share/UnificadorPDF`. Desinstalar
  (incluso con `purge`) **no los toca**. Nada de esto se crea al instalar, solo al usar el programa. El paquete no escribe en tu carpeta personal.
- **Qué es distinto respecto a Windows** (todo lo demás funciona igual):
  - «Enviar a la Papelera» usa la Papelera estándar de Linux (freedesktop) y **nunca borra para siempre**; si no puede, no borra.
  - Word y Excel como programas (COM) solo existen en Windows; en Linux se usa LibreOffice si está, y si no la conversión básica.
  - Ghostscript es el del sistema (`/usr/bin/gs`) y se puede cambiar con la variable `UNIFICADOR_GS`.
  - «Lotes»: en Linux el límite de memoria por trabajador es **«suave»** (el supervisor mide y detiene al que se pase; no hay un tope duro del
    sistema como el Job Object de Windows).
  - Arrastrar archivos desde el gestor de archivos necesita X11 o XWayland. Si no está disponible, el programa lo dice y se usan los botones;
    el texto del editor vacío solo promete «arrastrarlo aquí» cuando el equipo puede hacerlo.
  - Las tipografías de Windows («Segoe UI», «Consolas»…) se sustituyen por las del sistema, y el botón del editor «✕ Quitar lo seleccionado»
    se acorta a «✕ Quitar» porque las letras son más anchas.
- **Licencias:** PyMuPDF y pymupdf4llm son **AGPL-3.0**; el código del programa va como `.py` legible dentro del paquete (`/usr/lib/unificador-pdf/app`).
  Esto es una nota técnica, no una revisión legal.
- **Mantenedor del paquete:** figura un valor neutro, «Unificador PDF <unificador-pdf@invalid>»; se cambia en una línea (`plantillas/control.in`).

### Corregido: marca de agua «Debajo» (en Windows y en Linux)

- **Qué pasaba:** con «Debajo» la marca se dibujaba *antes* que el contenido de la hoja. Si la hoja pintaba un fondo blanco (o era un escaneo, o tenía
  celdas rellenas de blanco), ese fondo la tapaba por completo: con «Debajo» se veía 0 % de la marca aunque la transparencia fuera 76 %. «Encima» no tenía el problema.
- **Qué cambia (solo `marca_avanzada` y 3 funciones nuevas en `herramientas2_pdf.py`):** con «Debajo», en cada hoja se comprueba si su fondo taparía la marca; si
  se vería menos del 85 % de ella, en esa hoja la marca se coloca por encima con mezcla «multiplicar» (se ve con la transparencia pedida y el texto negro sigue negro).
  Si la hoja no tiene fondo, la marca sigue yendo realmente debajo, como antes. «Encima» no cambia. Vale para marca de texto, de imagen, mosaico, hojas giradas y «Texto vectorial».
- **Costo medido (Linux, 2 CPU / 8 GB, PDF sintéticos):** unos 1,5 a 2,8 ms más por hoja normal y 8 a 15 ms más por hoja escaneada; 10.000 hojas con fondo blanco tardan unos 41 s; la
  memoria se mantiene plana (≈ 245 MB) y el archivo casi no crece. Detalle en `INFORME_marca_debajo_calidad_2026-11-26.md`. **No está medido en Windows.**
- **Pruebas:** `pruebas_marca/test_marca_debajo.py` (20 pruebas). Contra el código de la 4.0.0, 15 comprobaciones fallan; con el arreglo pasan. Una optimización de rendimiento
  (guardar la máscara una vez por documento) la escribí **antes** de su prueba; luego comprobé que la prueba falla sin ella.

### Otros cambios que también llegan a Windows (sin cambio de funciones)

- El texto de la pantalla vacía del editor se genera con una función (`texto_sin_documento`); en Windows, con arrastrar-y-soltar disponible, es el mismo texto de antes.
- La línea de ayuda de la pestaña 1 («El orden de la lista es el orden del resultado…») ahora baja a una segunda línea si no cabe, en vez de cortarse.
- La ventana declara su clase con el nombre `Unificador_pdf` en Linux (para que el menú agrupe la ventana con su icono); en Windows sigue igual.
- Código común de las diferencias entre sistemas: módulo nuevo `plataforma.py` (carpetas, papelera, rueda del ratón, tipografías). Con Windows devuelve lo mismo que antes.

### Qué se comprobó y qué NO

- **Comprobado en Linux (Ubuntu 24.04, Xvfb, 2 CPU / 8 GB):** el paquete se instala con `apt` en un sistema mínimo y limpio resolviendo todas sus dependencias solo desde el repositorio
  `main`; ninguna biblioteca del paquete queda sin resolver; `dpkg -V` sin diferencias; abre su ventana, sigue vivo y no escribe errores; la clase de ventana coincide con la entrada de menú;
  las letras y los símbolos salen bien; arrastrar-y-soltar real entre dos ventanas (con nombres con espacios, tildes y «%»); `remove` y `purge` no tocan los datos del usuario y no dejan nada; el
  archivo `.desktop` valida sin avisos; y las baterías de pruebas del programa (Linux, Lotes, marca de agua, calidad, interfaz) pasan con el código **instalado**, usando el Ghostscript real del sistema.
- **NO comprobado:** un escritorio real (GNOME, KDE, Cinnamon), Wayland puro, soltar archivos desde Nautilus, Dolphin o Thunar (solo se probó entre dos ventanas con el ratón simulado), Debian 13
  y Linux Mint (en el entorno no había forma de instalarlos), arm64 (no existe el paquete), rendimiento en Linux de 1.000 a 10.000 documentos con el código instalado, y todo lo que ya figuraba
  como pendiente en un Windows real (ver `INFORME_v4.0.0_fase1.md`, sección 5). La marca «Debajo» tampoco se miró en Edge, Chrome, Acrobat ni Foxit de Windows: un visor que ignore la
  mezcla «multiplicar» mostraría la marca sin mezclar, por encima del texto, con la transparencia pedida.

## 4.0.0 (21 de noviembre de 2026) — Fase 1 del motor de procesamiento masivo

> **Identificación de esta entrega:** `UnificadorPDF_4.0.0.exe` · SHA-256 `daad05582d0583fe0131fcbe5336df7e276b67995f98b4a4dc65980fcfd81ce7`
> · 115 369 889 bytes · compilación `89896c0f3544`. Se llama distinto de todos los .exe anteriores; el 3.3.1 (`87f3aff3…`) y el 3.3 (`70727c7c…`) **no se tocaron** (se volvió a comprobar su SHA-256).
> **Entorno de las pruebas: Linux y Wine 9.0. No hubo un Windows real**; lo que sigue pendiente está en `INFORME_v4.0.0_fase1.md`, sección 5.
> El número **4.0.0** es una decisión provisional mía (salto desde la 3.3.1 por añadir un motor nuevo); cambiarlo es una línea.

### Nuevo: pestaña «6 · Lotes» (procesar desde unos pocos archivos hasta miles)

Cada instalación es independiente: nada de servidor, nube ni sincronización. Los documentos **nunca** se guardan en la base de datos.

- **Importación masiva** de carpetas y archivos sueltos, con filtros por tipo, tamaño, fecha de modificación, texto en el nombre (incluir y excluir) y subcarpetas.
  Omite archivos temporales, ocultos y «solo en la nube». No abre los documentos al importar (lee solo metadatos): 10 000 archivos se importaron en 0,13-0,38 s en las mediciones.
- **9 operaciones por lotes:** comprimir, proteger con contraseña, quitar la contraseña, OCR, dividir, reparar, convertir a PDF, unir en bloques y organizar/renombrar **copias**
  (los originales no se mueven ni se renombran). Reutilizan el motor de las herramientas de la 3.3.1.
- **Cola persistente** en SQLite local (`%LOCALAPPDATA%\UnificadorPDF\lotes\lotes.db`, solo rutas, nombres, estados y recuentos): **pausar, reanudar, cancelar y reintentar los errores**.
- **Recuperación después de un cierre inesperado:** al abrir la pestaña, las tareas que estaban a medias vuelven a la cola, se descartan sus carpetas de preparación y el trabajo queda **en pausa**
  para que tú decidas. Si se cerró justo al mover un resultado, se completa sin duplicar o la tarea queda marcada como «resultado perdido» (nunca como hecha sin estarlo).
- **Paralelismo controlado:** por defecto `núcleos // 2` procesos (máximo 4, nunca más que los núcleos), cada uno con **un solo documento abierto a la vez** y reiniciado cada 200 tareas;
  presupuesto de memoria (60 % de la libre al abrir) y tope por proceso; una sola conversión de Office a la vez; en Windows, los procesos se asignan a un *Job Object* que los cierra si el programa muere.
  La memoria del proceso que aloja el motor creció solo unos 3-4 MB mientras los documentos se multiplicaban por 100 (62-67 MB entre 100 y 10 000 documentos en las mediciones).
- **Originales protegidos y sin resultados parciales:** los resultados se escriben en una carpeta de preparación dentro de la de salida, se verifican (se abren, tienen páginas, la copia pesa igual) y solo
  entonces se mueven **sin pisar** nada; si algo falla o se cancela, se descarta toda la preparación. Nombres repetidos: numerar «(2)» u omitir; **nunca sobrescribir**.
- **Privacidad:** las contraseñas **nunca se guardan** (viven solo en memoria; al reabrir un trabajo de proteger/quitar contraseña en pausa hay que escribirlas otra vez); la configuración guardada
  no incluye rutas de documentos; las rutas borradas no quedan legibles en el archivo de la base (`secure_delete`); «Quitar de la lista» y «Quitar terminados» limpian el historial; el desinstalador borra la
  carpeta `lotes` si eliges borrar tus datos. Sin telemetría, sin anuncios, sin servicios de pago.
- **Independiente del resto:** las herramientas de las pestañas 1 a 5 no usan SQLite ni dependen de este motor; si la pestaña Lotes no se puede crear, el resto del programa abre igual. Al cerrar el programa con trabajos en marcha, pregunta antes de salir.
- Diseño completo, estados, garantías, limitaciones y mediciones: `ARQUITECTURA_LOTES.md`.

### Qué NO cambió

- 6 de los 7 módulos del programa (`motor_pdf`, `herramientas_pdf`, `herramientas2_pdf`, `editor_pdf`, `grilla_paginas`, `compilacion_pdf`) son **idénticos byte a byte** a los de la 3.3.1 (comprobado con `cmp`).
  `unificador_pdf.py` cambió en la versión (4.0.0), en la creación de la pestaña «6 · Lotes» (+31 / −3 líneas en total) y en la pregunta al salir si hay trabajos en marcha.
- Ninguna dependencia nueva (el motor masivo usa solo la biblioteca estándar y lo que ya trae el .exe). Funcionan sin conexión a internet.
- Las suites anteriores (calidad, seguridad, integridad, cancelación, OCR, interfaz…) pasan igual: **781 ✓ / 0 ✗** en Linux y **783 ✓ / 0 ✗** sobre la instalación hecha por el .exe final (Wine).

### Corregido durante la verificación de esta versión (no afecta a la 3.3.1)

- «Organizar/renombrar» fallaba con todos los archivos por el camino completo (el supervisor no enviaba la fecha de cada archivo); lo reveló una medición de 100 documentos.
- `memoria_proceso_mb` devolvía 0 MB para un proceso ya terminado en Windows (ahora «desconocido»).
- El desinstalador no borraba la carpeta `lotes` al elegir borrar los datos (probado en rojo y en verde, 52 ✓ / 0 ✗ en Wine).
- La base de trabajos dejaba legibles las rutas ya borradas: activado `secure_delete` (rojo → verde).
- Mis pruebas: un ayudante solo funcionaba en Linux (en Windows no comprobaba nada), una prueba del *Job Object* tenía una condición de carrera y otra comprobaba el OCR con una ruta equivocada. Corregidas.

### Pruebas y mediciones (resumen; detalle en `INFORME_v4.0.0_fase1.md`)

- **239 pruebas del motor masivo** (15 archivos en `pruebas_lotes/`): OK en Linux, en el Python de Windows bajo Wine (carpeta de desarrollo) y sobre la instalación hecha por el .exe final. Cubren integridad, cancelación,
  pausa/reanudación, concurrencia, recuperación tras cierre brusco, uso de memoria y privacidad; se omiten solo las que Wine o Linux no pueden ejecutar, cada una con su motivo escrito.
- **Rendimiento medido** (lotes sintéticos de PDF, **Linux/Wine, 2 núcleos, 8 GB, disco virtual**; no es Windows ni un equipo de oficina), todos con comprobación de integridad:
  10 000 documentos mixtos (2 768 MB, 51 862 páginas): organizar 52-53 s, unir en bloques 15 s, dividir 83-84 s, reparar 159 s, proteger 253 s, comprimir 734 s (las tres últimas solo en la primera medición).
  Con 2 procesos, comprimir 1 000 documentos fue ≈2 veces más rápido que con 1. Tabla completa y dispersión: `ARQUITECTURA_LOTES.md`, sección 10.
- **No se afirma capacidad más allá de lo medido:** no se midió OCR en lote, conversión de Word/Excel/PowerPoint en lote ni «quitar contraseña» en lote; no hay mediciones en Windows, ni con más de 10 000 documentos, ni con documentos reales.
- **Compilación reproducible:** reconstruir el paquete da el mismo .exe, byte a byte (mismo equipo y mismo NSIS 3.09).

### Todavía NO existe (fases 2 a 5, solo planificadas)

Agrupación por reglas, detección de duplicados por hash, informes CSV/Excel, centro de procesamiento completo (detalle por documento), modo offline verificable y temas.
Pendiente de la v3.4 (privacidad/temas): sigue en espera; ver `ARQUITECTURA_LOTES.md`, sección 12.

## 3.3.1 (20 de noviembre de 2026) — versión de estabilización

**Solo correcciones; no se agregó ninguna función.** Las herramientas, los ajustes y los modelos de traducción son los
mismos que en la 3.3: de los 6 módulos del programa, 5 tienen **el mismo bytecode** que en la 3.3 (comprobado,
`evidencias/comparacion_33_vs_331/`); el sexto, `unificador_pdf.py`, solo cambió en la versión, el título de la ventana y la
comprobación de la instalación. El archivo se llama `UnificadorPDF_3.3.1.exe` (no reutiliza el nombre de ningún .exe anterior).
Ver `AUDITORIA.md` (hallazgos H-25 a H-30 y la sección 5.4) e `INFORME_v3.3.1.md` (condición por condición).

> **Identificación de esta entrega:** `UnificadorPDF_3.3.1.exe` · SHA-256 `87f3aff3c9ffc45eeac2458839fd6c2c9755cfd3dfe2cbfdd1eab171fb69c15c`
> · 115 248 240 bytes · compilación `cfeede2fbfe4`.

### H-25 — una actualización ya no conserva código antiguo (corregido de raíz)

- **Qué pasaba (3.3):** el instalador daba por buena cualquier carpeta `programa-3.3` que tuviera `listo.txt`, `pythonw.exe` y
  `unificador_pdf.py`; si ya existía una instalación de otra compilación de la misma versión, abría esa y **dejaba el código viejo**
  (reproducido con el instalador 3.3 en Wine: tras «actualizar», seguía el código de la compilación anterior).
- **Identificador de compilación.** Cada .exe lleva un identificador de 12 caracteres hexadecimales calculado del **contenido de
  todos sus archivos** (SHA-256 de la lista ordenada «ruta, SHA-256, tamaño»). Mismo contenido ⇒ mismo identificador; cualquier archivo
  cambiado, añadido o quitado ⇒ otro. Esta compilación: **`cfeede2fbfe4`**.
- **Una carpeta por compilación:** `%LOCALAPPDATA%\UnificadorPDF\programa-3.3.1-cfeede2fbfe4`. `listo.txt` debe decir exactamente
  `3.3.1 cfeede2fbfe4` y deben existir `app\compilacion.json`, `pythonw.exe` y `unificador_pdf.py`; si no, se repara (se vuelve a
  instalar). Al instalar una compilación nueva se retiran las compilaciones y versiones anteriores del programa (solo carpetas
  `programa-*` propias y solo si nadie las usa); **ajustes y modelos no se tocan**.
- **`app\compilacion.json`**: lista de todos los archivos con su SHA-256 y tamaño. El programa lo comprueba **al abrirse** (modo rápido:
  el código del programa por contenido y los archivos grandes por tamaño; 49 archivos; ≈0,6 a 1,0 s en total en Wine, incluido el arranque de Wine y de Python (medido: 1,02 s y 0,57 s; la comprobación completa de 5 096 archivos tardó 19,5 s); en Windows real NO está medido). Si algo no coincide, avisa una sola vez,
  en español, qué hacer, lo anota en `registro.log` y **sigue abriendo**. A pedido se comprueba todo:
  `runtime\python.exe -I app\compilacion_pdf.py --completa` (5 096 archivos).
- **La barra de título** dice ahora `Unificador PDF  v3.3.1  ·  compilación cfeede2f` y «Aplicaciones instaladas» muestra
  «Compilación cfeede2fbfe4».
- **Para que no se repita al compilar:** `generar_compilacion.py` calcula el identificador y escribe el manifiesto, y **se niega a
  construir** si faltan los `.pyc`, si no son de Python 3.12 o no corresponden a su `.py` (código 4), o si existe algo de
  `prohibidos.txt` (código 3: lo quitado en H-26 no puede volver a colarse). `construir.sh` hace todo en orden; compilar a mano con
  `makensis` ya no es posible (falta `-DBUILD_ID`).
- **Compilación reproducible (hallazgo nuevo, H-30):** dos compilaciones del mismo paquete daban .exe distintos porque NSIS guarda la
  fecha de cada archivo. `construir.sh` normaliza las fechas: reconstruir este paquete (mismo equipo, misma versión de NSIS) da **el mismo
  .exe, byte a byte** (comprobado).
- **Comprobado:** `probar_compilacion.py` (74 ✓), `probar_compilacion_app.py` (16 ✓), 16 mutantes de la comprobación (todos detectados); el instalador, con paquetes
  de prueba que usan el mismo `.nsi`: misma versión + otra compilación ⇒ se instala **solo** el código nuevo (el control con el script 3.3 conserva el viejo);
  y con el .exe final real: actualizar sobre una instalación 3.3.1 de otra compilación deja solo la nueva, con ajustes y modelo intactos (mismos SHA-256).

### H-26 — archivos sobrantes quitados (885 archivos, 9,15 MB)

- Quitados únicamente los que se **demostró** que el programa no usa: `pip`, `setuptools`, `wheel`, `packaging` y `_distutils_hack` de
  `runtime\lib\python3.12\site-packages` (880 archivos; ninguna entrada de `sys.path` del Python incluido apunta ahí; cero importaciones
  de esos módulos en los 1 544 `.py` restantes) y las 5 plantillas de compilación de `runtime\Library\lib\nmake`. El .exe baja de
  116 381 155 a 115 248 240 bytes (−1,1 MB; descomprimido −9,15 MB).
- **No se quitó nada más.** Quedaron candidatos que no pude demostrar innecesarios (archivos `.lib` de MuPDF, fuentes `.c` de fontTools,
  `.lib` de numpy): siguen dentro (ver `AUDITORIA.md`).
- Comprobado: la lista de 885 coincide exactamente con la diferencia entre el inventario del .exe 3.3 y el del 3.3.1; `prohibidos.txt` impide
  que reaparezcan; las 15 suites sobre la instalación hecha por el .exe final (783 ✓ / 0 ✗) incluyen interfaz, OCR, PDF/A y Word (con el Python incluido, sin LibreOffice).

### H-27 — `_tkinter.pyd` restaurado al archivo original de conda-forge (sí se puede corregir sin incompatibilidades, comprobado en Wine)

- En la 3.3, `runtime\DLLs\_tkinter.pyd` lo había modificado el instalador de paquetes (micromamba): sustituyó 58 bytes por la ruta de **mi equipo de compilación**
  (`/home/claude/build/runtime\Library\lib\tcl8.6`). Ahora es **el archivo original de conda-forge**, byte a byte (SHA-256 `d1a2cae4…`, 57 856 bytes, idéntico al que publica conda-forge).
- **Qué sigue incrustado:** el original lleva la ruta de compilación **de conda-forge** (`D:\bld\python-split_…\Library\lib\tcl8.6`). No es de mi equipo, no existe en tu PC y
  no se usa: el programa indica por sí mismo dónde está Tcl/Tk (`TCL_LIBRARY`/`TK_LIBRARY` en `unificador_pdf.py`). Por eso no hay riesgo de incompatibilidad: es el mismo archivo que usa
  cualquier Python 3.12.16 de conda-forge, y se probó que Tk arranca con la carpeta de compilación inexistente y también sin esa lógica del programa.
- **Alcance de la comprobación:** en Wine (Tk arranca, `ttk`, imagen PNG y acentos; las 15 suites incluyen la interfaz completa). **No se pudo comprobar en un Windows real.**

### H-28 — el instalador y el desinstalador ya no pueden borrar carpetas ajenas ni seguir enlaces (junctions / enlaces simbólicos)

- **Qué había:** `RMDir /r` sobre carpetas del programa (instalación anterior, versiones viejas, carpeta de trabajo; y, al desinstalar, el programa, los ajustes y los modelos).
  La propia documentación de NSIS advierte que `RMDir /r` en el desinstalador no es seguro. **En Wine**, con enlaces simbólicos de carpeta, el `RMDir /r` **entró al enlace y borró lo que había al otro lado**
  (control rojo: 5 comprobaciones ✗ en el arnés del borrado; instalador 3.3 completo: 8 ✗). *En un Windows real, con «junctions», no se ha podido repetir: ver «Pendiente».*
- **Borrado seguro (`borrado_seguro.nsh`)**: ningún `RMDir /r`. Se recorre el árbol; cada entrada se examina con sus atributos
  (`GetFileAttributesW`): un **enlace** (junction, enlace simbólico de carpeta o de archivo) se quita **sin entrar**; una carpeta real se recorre; un
  archivo se borra (quitando antes «solo lectura»). Los fallos se cuentan y se avisan, nunca se ocultan.
- **Validación de rutas antes de borrar (`BorrarProgramaSeguro`)**: solo una carpeta que (a) esté **directamente** dentro de
  `%LOCALAPPDATA%\UnificadorPDF`, (b) se llame `programa-*` (o `programa-*.preparando` / `.borrar`), (c) **no sea un enlace**, (d) lleve la marca de nuestra
  instalación (`listo.txt`, `app\unificador_pdf.py`, o los restos de trabajo con `app\`/`runtime\`/`desinstalar.exe`), y (e) no contenga `..`, `/`, `:` ni
  rutas relativas. Una carpeta ajena llamada `programa-notas` (sin la marca) **no se toca ni se renombra**.
- **Rutas de partida**: `%LOCALAPPDATA%`, `%APPDATA%` y `%TEMP%` deben ser rutas absolutas (`X:\…` o `\\servidor\…`) o el instalador/desinstalador se detiene.
  La carpeta de instalación sigue siendo fija (se ignora `/D=`) y ahora **no puede ser un enlace**.
- **Desinstalar**: borra el programa y las demás `programa-*` con el borrado seguro; «modelos», ajustes y copias temporales con un borrado
  que **se niega** a seguir enlaces; un aviso único si algo no pudo borrarse; no toca nada fuera de lo suyo.
- **Comprobado** (`pruebas/nsis/`, en Wine): arnés del borrado 58 ✓ / 0 ✗ (el control con `RMDir /r`: 5 ✗); instalador 3.3.1 con paquetes de prueba 51 ✓ / 0 ✗ (el control con el script 3.3: 8 ✗);
  mutantes del borrado 20 de 20 detectados; mutantes del instalador 14 de 15 detectados; el único que sobrevive (N1) es un mutante equivalente, explicado abajo. **Wine no puede quitar enlaces de carpeta**, así que lo que se comprueba es que **nada del otro lado se toca**; que
  el enlace desaparezca solo se puede comprobar en Windows real (`PRUEBA_JUNCTION_WINDOWS.ps1`, **sin ejecutar**).

### Otros hallazgos corregidos durante esta versión

- **H-29 — la comprobación completa marcaba «sobrante: desinstalar.exe»** en una instalación real (el desinstalador lo crea el instalador, no es del paquete).
  Lo encontré al comprobar la primera instalación real del .exe; corregido con prueba rojo-verde: solo se acepta `desinstalar.exe` en la **raíz** de la instalación
  (en `app\`, `runtime\` o con otro nombre sigue siendo un sobrante).
- **H-30 — compilación no reproducible** (ver arriba): corregido normalizando fechas.
- Los `.pyc` de la 3.3 llevaban incrustada la ruta de compilación (`paquete/app/…`); ahora llevan `app/…` (mismo bytecode, comprobado).

### Qué NO cambió

- Ninguna herramienta, ajuste ni modelo. `/D=` sigue ignorado. El desinstalador sigue sin tocar documentos. Sin conexiones nuevas a internet.
- Los ajustes (`%APPDATA%\UnificadorPDF`) y los modelos (`%LOCALAPPDATA%\UnificadorPDF\modelos`) se conservan al actualizar (comprobado con SHA-256 antes y después, en Wine).

### Cómo actualizar desde la 3.3

Abre `UnificadorPDF_3.3.1.exe`: instala `programa-3.3.1-cfeede2fbfe4` y retira `programa-3.3` (y cualquier compilación anterior de la 3.3.1) si nadie las usa.
Si la 3.3 estaba abierta mientras actualizas, Windows puede no dejar retirarla: queda como resto inofensivo (hasta ≈440 MB) que se retira en la
siguiente instalación de otra compilación o al desinstalar; ciérrala antes para evitarlo. (No se pudo probar con una versión abierta: Wine no bloquea carpetas como Windows.)

### Pendiente de comprobar en Windows real (no se pudo aquí)

Ver `INFORME_v3.3.1.md`, sección «Pendiente en Windows real», y `AUDITORIA.md` sección 6.

---

## 3.3 (noviembre 2026)

> **Revisión del 20-nov-2026 (sin cambios en el programa).** La v3.3 se entregó dos veces con **distinto .exe**: el de la
> primera entrega (`d85cddb7…`) y el definitivo (`70727c7c…`, con la corrección de la marca de agua en LibreOffice, H-24).
> Si ya tenías instalada la primera, el instalador **no reemplaza** esa instalación (H-25, aún sin corregir): borra la
> carpeta `%LOCALAPPDATA%\UnificadorPDF\programa-3.3` (solo el programa) y vuelve a ejecutar el .exe. Detalles y manifiesto
> en `verificacion_exe/`.

> **Actualización escrita en la 3.3.1:** el problema H-25 que menciona la revisión de arriba (un .exe nuevo que abre la versión ya instalada) está corregido en la 3.3.1: cada compilación se prepara en su propia carpeta y ya no hace falta borrar nada a mano. También se corrigió en la 3.3.1 que el instalador y el desinstalador de esta versión borraran carpetas con `RMDir /r`, que en Wine siguió enlaces simbólicos (H-28; en Windows real no está comprobado). Lo que sigue es el texto original de la 3.3.

Esta versión reúne las herramientas nuevas, el cuidado de la calidad e integridad de tus archivos y una
**auditoría de seguridad** completa. Cada corrección de seguridad tiene una prueba automática en
`probar_seguridad.py` (ver `AUDITORIA.md`, con la tabla de problemas y la matriz de pruebas).

### Seguridad (auditoría)

- **Modelos de traducción (.argosmodel = .zip)** — `herramientas_pdf.py`
  - Antes solo se descartaban los nombres con `..` separados por `/`. Ahora todo el .zip se **valida antes
    de escribir nada**: se rechazan rutas absolutas, letras de unidad (`C:`), barras invertidas, `..`, nombres
    reservados de Windows (`CON`, `NUL`, `COM1`…), caracteres raros, nombres repetidos, enlaces simbólicos,
    archivos especiales y entradas cifradas.
  - Solo se extrae lo que el modelo necesita (`metadata.json`, `sentencepiece.model`, `model/*`); lo demás
    (ejecutables, carpetas ajenas) se ignora.
  - Límites contra «bombas ZIP»: máximo de archivos (400), tamaño comprimido (400 MB), descomprimido (1,5 GB),
    por archivo (1 GB) y razón de compresión (400×). Comprobado con el código anterior: un .zip de 299 KB escribía
    300 MB en el disco; ahora se rechaza.
  - Comprobación de espacio en disco antes de instalar; se verifica que cada archivo quede dentro de su carpeta.
  - Instalación atómica: si algo falla, no quedan carpetas temporales y el modelo que ya tenías **sigue intacto**.
  - **SHA-256**: se calcula y se guarda el de cada modelo instalado, y se **exige** si hay un valor conocido
    (parámetro, tabla `SHA256_CONOCIDOS` o un archivo `.sha256` junto al modelo). La tabla está vacía a propósito:
    no existe una fuente oficial de sumas para estos modelos y no se inventa una.
- **Descarga del modelo**: solo HTTPS, tope de tamaño (también si el servidor no avisa el tamaño), redirecciones
  solo a HTTPS, el SHA-256 de lo descargado se muestra en el registro. Sigue pidiendo confirmación antes de bajar.
- **Programas externos** — `motor_pdf._ejecutar()`
  - Antes devolvía «éxito» sin mirar el código de salida. Ahora devuelve un `ResultadoProceso`: solo es éxito
    con código 0 y a tiempo. Un LibreOffice o Office que falla se informa (con su mensaje) y se usa el método
    alternativo; nunca se da por buena una conversión a medias.
  - Tiempo máximo; al cancelar o vencer el tiempo se detiene **todo el árbol de procesos** (`taskkill /T`), no solo
    el primero (soffice.com deja un soffice.bin abierto).
  - Los comandos son **siempre una lista de argumentos** (sin consola): un nombre de archivo con comillas, `$()`,
    `;` o `&` no puede ejecutar nada. Si se pasa un texto en vez de una lista, se rechaza.
  - Las rutas hacia PowerShell/Office viajan en variables de entorno (ya era así) y ahora también se comprueba su
    código de salida.
- **Descargas de HTML a PDF** — `herramientas2_pdf.py`: solo `http://` y `https://` (antes, `urllib` también
  abría `file://` y `ftp://` si una página los pedía en una imagen); redirecciones restringidas; una página de
  internet ya no puede hacer que el programa consulte tu red interna (router, impresoras…). Comprobado con el
  código anterior: una página con `<img src="file:///…">` hacía que el programa **leyera ese archivo local y lo
  copiara** a su carpeta de trabajo; ahora se rechaza.
- **Privacidad**: las copias en PDF de tus Word/Excel/PowerPoint (vista previa) se borran al abrir el programa
  si tienen más de 12 horas (antes quedaban para siempre en la carpeta temporal); el desinstalador las borra.
- **Registro de errores** (`registro.log`): ya no crece sin límite (se rota a 512 KB). Comprobado que ni las
  contraseñas ni el contenido de los documentos aparecen en los mensajes del programa.
- **Cancelar un Excel a mitad**: dejaba hojas abiertas y `openpyxl`/`lxml` escribían en el registro hasta 42 KB de
  trazas técnicas por cada cancelación (con el .exe, `stderr` va a `registro.log`). Ahora se cierran las hojas
  (`cerrar_libro`). Comprobado con rojo-verde en `probar_cancelar.py` (código anterior: 3 fallas; nuevo: 0). No
  quedaban archivos temporales ni contenido de tus documentos en `TEMP` (comprobado).
- **Errores comprensibles**: disco lleno, sin permiso, archivo abierto en otro programa, ruta demasiado larga o
  carpeta inexistente ahora se explican en español (también los códigos de error de Windows 5, 32, 112, 206…).

### Corrección: la marca de agua de texto salía sólida en LibreOffice y Word

- **Problema (reportado con captura):** al abrir el PDF marcado en LibreOffice (y en convertidores a Word), la
  palabra de la marca de agua («HOLA») salía en **rojo sólido** tapando el formulario, aunque en el visor de PDF se
  veía tenue. Causa confirmada reproduciéndolo: la transparencia del *texto* se guarda en el PDF como un estado
  gráfico (`/ca 0.2`) que la importación de PDF de LibreOffice **ignora**; las *imágenes* con canal alfa sí se
  respetan.
  (MuPDF, el motor del propio programa, respeta ambas formas: por eso la vista previa se veía bien; no se
  probaron otros visores.)
- **Solución** — `herramientas2_pdf.py` (`_png_texto`, `marca_avanzada`): la marca de texto se dibuja ahora como una
  **imagen PNG con transparencia incorporada** (288 ppp, mismo tipo de letra, color, giro, tamaño y posición;
  el relleno va incluido en la imagen). Se reutiliza **una sola imagen** para todas las páginas del mismo tamaño y
  para el mosaico, así el archivo casi no crece (menos de 60 KB extra en el caso de prueba).
- **Casilla nueva «Texto vectorial (se puede seleccionar y buscar)»** (desactivada por defecto) en la marca de
  agua: dibuja el texto como texto de verdad, como antes. Se puede buscar y copiar, pero LibreOffice y Word pueden
  mostrarlo sin transparencia. Se avisa en la propia pantalla.
- **Comprobado** (`probar_marca.py`, 20 comprobaciones —17 sin LibreOffice—; ver `AUDITORIA.md`): color y transparencia exactos sobre
  hoja en blanco; la imagen coincide con el texto vectorial en las 4 rotaciones de página (<0,3 % de píxeles
  distintos); tamaños de hoja mezclados, mosaico, texto largo y rango de páginas; el original no cambia (SHA-256);
  **al convertir con LibreOffice real, la marca queda tenue** (verde más oscuro 209 de 255, frente a 25 con la forma
  anterior) y **0 píxeles de rojo sólido sobre el formulario**; en modo vectorial se sigue pudiendo buscar el texto.
  También se comprobó el camino PDF → Word → PDF: con la marca como imagen, 0 píxeles de rojo sólido en los dos
  métodos de conversión («Fluido» y «Automático»).
- **Los PDF que ya marcaste con la versión anterior no se arreglan solos:** hay que volver a aplicar la marca
  sobre el original.

### Instalador (`UnificadorPDF.nsi`)

- `CRCCheck on` (antes `off`): si el .exe llegó incompleto o alterado, no se prepara nada. Costo medido (en Wine,
  3 repeticiones): ≈1,0 s hasta abrir la ventana con la comprobación frente a ≈0,6–0,9 s sin ella.
- La carpeta de destino es **fija** (se ignora `/D=`). Comprobado con el patrón del instalador anterior
  (`InstallDir` + `RMDir /r "$INSTDIR"`): `UnificadorPDF.exe /D=C:\Mis_Documentos` **borraba el contenido** de esa
  carpeta antes de extraer. Con el instalador nuevo la carpeta y sus archivos quedan intactos.
- **Corregido durante la verificación (defecto de la reescritura del instalador en esta misma versión, detectado antes de entregar):** el
  instalador nuevo preparaba la carpeta «.preparando» y la publicaba con `Rename`, pero NSIS dejaba esa carpeta como
  «carpeta actual» del proceso y Windows no deja renombrar la carpeta actual de un programa: la primera ejecución
  terminaba en «No se pudo terminar de preparar». Reproducido con un instalador mínimo (sin la corrección: falla;
  con ella: funciona), corregido con `SetOutPath` fuera de la carpeta antes de publicar, y el desinstalador sale
  de su carpeta antes de borrarla. Probado de principio a fin en Wine (ver `AUDITORIA.md`).
- Se prepara en una carpeta temporal y se publica al final (un corte de luz ya no deja una instalación a medias;
  dos ventanas abiertas a la vez ya no se pisan).
- Comprobación de espacio libre antes de extraer, y mensajes claros si no hay permiso o algo bloquea la carpeta.
- Versiones anteriores: solo se borran las carpetas `programa-*` y **solo si nadie las está usando**.
- **Desinstalador** y entrada en «Aplicaciones instaladas» de Windows (por usuario, sin administrador). Quitar el
  programa **nunca toca tus documentos**; pregunta si además quieres borrar ajustes y modelos de traducción.

### Dependencias

- Nuevo `requirements.txt` con las **versiones exactas** que lleva el .exe; el lanzador `.bat` ya no actualiza
  `pip` ni instala versiones sin fijar, y exige paquetes ya compilados (`--only-binary`).
- `pip-audit` sobre esas versiones: sin vulnerabilidades conocidas (base de avisos de PyPI, 19-nov-2026).
- Ghostscript 10.08.0 (versión final, compilación del 8-sep-2026): corrige un fallo crítico de JPEG 2000
  (CVE-2026-39919) y un salto de `-dSAFER`. Se usa siempre con `-dSAFER`.

### Funciones nuevas

- **PDF a PDF/A** (1, 2 o 3, o automático) con Ghostscript incluido: conserva imágenes, y compara el resultado con
  el original avisando de lo que la norma obliga a cambiar.
- **Marca de agua** de texto o imagen (posición, mosaico, transparencia, tipografía, giro, encima/debajo, páginas).
- **Números de página** con tipografía, negrita/cursiva, color y margen.
- **Recortar PDF** (oculta sin destruir: la página completa sigue por detrás).
- **Formularios PDF**: detectar campos, crear campos rellenables, rellenar y aplanar.
- **HTML a PDF** (archivos .html o una dirección web), con enlaces.
- **Organizar**: insertar una página en blanco; borrar y agregar páginas.

### Calidad e integridad de tus archivos

- Los originales **no se modifican** nunca (salvo guardar encima en el editor, que lo pide, o «Borrar», que va a la
  Papelera). Imágenes sin recomprimir, texto, enlaces, notas, marcadores, formularios, adjuntos y metadatos se
  conservan: `probar_integridad.py` lo comprueba herramienta por herramienta.
- Un error inesperado no cierra el programa: se registra y se sigue. El editor guarda una copia de recuperación.

### Cambios de comportamiento (y por qué)

| Cambio | Justificación |
|---|---|
| Un LibreOffice/Office que termina con error ya no se acepta aunque haya dejado un archivo | Podía ser una conversión incompleta presentada como correcta |
| El .exe comprueba su integridad (CRC) al abrir | Detectar un archivo dañado o alterado |
| `/D=` ya no cambia la carpeta de instalación | Evitar que se borre una carpeta elegida a mano |
| Las copias convertidas en la carpeta temporal se borran a las 12 h | Contienen texto de tus documentos |
| Los modelos de traducción solo se descargan por HTTPS | Evitar que un intermediario los cambie |
| La marca de agua de **texto** ahora es una imagen con transparencia (el texto ya no se puede buscar, salvo con la casilla «Texto vectorial») | LibreOffice y Word ignoraban la transparencia del texto y lo mostraban sólido; una imagen con alfa se respeta en todos los programas |

### Limitaciones conocidas

- Pendiente de probar en un Windows real (el entorno de desarrollo es Linux + Wine): desinstalador y entrada en
  «Aplicaciones instaladas», renombrado de carpetas con antivirus, PowerShell/Office reales, LibreOffice real,
  rutas de más de 260 caracteres y el lanzador `.bat`.
- La conversión de Word/Excel a PDF para la vista previa solo se detiene por tiempo (15 min), no con «Cancelar».
- Importar un modelo desde archivo se hace en la ventana principal (tarda unos segundos).
- La comprobación de «red interna» consulta el nombre de dominio antes de descargar; un servidor malicioso podría
  cambiar la respuesta entre la comprobación y la descarga («DNS rebinding»). Riesgo bajo en un programa de escritorio.
- La calidad de la traducción no se verificó con el modelo real (no hay internet en el entorno de desarrollo).
- La transparencia de la marca se comprobó en visores de PDF (MuPDF) y en LibreOffice real; **no** se probó la importación
  de PDF de Word (no hay Word en el entorno de desarrollo). Otras limitaciones de la importación de LibreOffice, ajenas
  al programa: el texto resaltado y algunos símbolos (como ✓) pueden cambiar de aspecto.
- `pip-audit` solo revisa paquetes de Python, no Python/Tcl-Tk/Ghostscript/LibreOffice como programas.

## 3.2
- Herramientas nuevas: Reparar, OCR, Censurar, Firmar, Comparar, PDF a Markdown, Resumir y Traducir.
- «Tapar» en el editor con el color negro = censurar a mano.

## 3.1
- «Tapar» ya no borra las líneas de tablas ni los recuadros de los formularios, ni las letras de la fila de al lado.
- Al pasar un PDF a Word, las líneas y fondos de celdas de algunos formularios quedaban corridos 1 cm: corregido.

## 3.0 y anteriores
- Unir, organizar, dividir, convertir (Word, Excel), editor «Editar y marcar», vistas previas, borrar tras la
  acción, cualquier tipo de documento, LibreOffice/.odt, herramientas básicas (comprimir, proteger, rotar…).
