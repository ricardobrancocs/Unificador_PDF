# Informe de la versión 4.2.1 — «Recuperación reforzada»: avisos visibles, privacidad de las copias, límite configurable y pantallas con escala (10-dic-2026)

**Estado:** el `.exe` de Windows y el `.deb` de Linux están construidos y verificados **en Linux y con Wine 9.0**. **Nada se ejecutó en un Windows real ni en un escritorio Linux real.**
Todas las cifras son de un entorno Linux de 2 CPU y 8 GB (Ubuntu 24.04, pantalla virtual Xvfb) y no representan una PC de oficina con Windows.
Como pediste, **no** avancé hacia actualizaciones centralizadas ni sincronización entre computadoras: la prioridad fue privacidad, estabilidad y procesamiento local.

## 1. Qué se entrega

| Archivo | Para qué | SHA-256 |
|---|---|---|
| `UnificadorPDF_4.2.1.exe` (115 464 818 bytes; compilación `e8cd5088c273`) | Windows 10/11 de 64 bits | `aef9955f8f0ce92464060e8ef2e7ae09efbdc099d3305d7dde2de5e233b63d21` |
| `unificador-pdf_4.2.1_amd64.deb` (186 401 868 bytes) | Linux: Ubuntu 24.04+, Debian 13+, Mint (solo amd64) | `f5716966f3973ae02cf64d12f40ab8874201e2bc793f445e3b23442e17d4ff61` |
| `UnificadorPDF_4.2.1_codigo_informes_evidencias.zip` | código, documentos, pruebas, guiones de volumen y registros de esta verificación (sin el `.exe` ni el `.deb`) | en `SHA256SUMS_4.2.1.txt` |

Los de la 4.2.0 (`58b5cc7a…` y `012f5e8c…`) **no se tocaron** y su nombre no se reutiliza.

## 2. Lo que pediste y en qué quedó cada punto

| # | Pedido | Quedó implementado | Cómo se comprobó (Linux/Wine) | Pendiente en Windows real |
|---|---|---|---|---|
| 1 | Avisos visibles si falla una copia | Cuadro al terminar la operación con los archivos y el motivo; bloque «⚠ En esta sesión» en «7 · Recientes» que se cierra con un botón; aviso único por documento cuando no se puede guardar el trabajo del editor; con muchísimos fallos se resume («… y N más») | `test_fallos_y_politica`, `test_avisos_gui` (interfaz real con ratón simulado); con un disco de 3 MB lleno de verdad: 231 fallos contados y avisados | Ver el cuadro en un Windows real |
| 2 | ¿Puede continuar la operación si no se guardó la versión anterior? | Ajuste con 3 valores: **Continuar y avisarme** (por defecto), **Preguntarme** (una pregunta por operación; sin respuesta en 15 min se detiene), **Detener la operación** (el original no se toca) | Disco lleno de verdad, 300 documentos: «continuar» reemplaza los 300; «preguntar» y «detener» reemplazan 69 y detienen 231, originales intactos | — |
| 3 | Confidencialidad de la carpeta, rutas, temporales y metadatos, **sin cifrado propio** | Linux: carpeta 0700 y archivos 0600 (se corrigen al abrir); temporales huérfanos apuntados en un diario y borrados por el mantenimiento; panel «Privacidad» (ubicación, nube/red, permisos, rutas, aviso de que **no hay cifrado**: usa BitLocker o LUKS); «Borrar todos los datos de recuperación…» | `test_privacidad`, `test_almacen`; 5 corridas × 40 `kill -9` sobre 1 000 documentos: 112 restos dejados por los cortes, 0 después del mantenimiento, 0 copias dañadas | **Permisos de `%LOCALAPPDATA%` en Windows (ACL): no comprobable en Wine** |
| 4 | Censurar y Tapar: sin copias recuperables con lo eliminado y avisar de respaldos previos | Siguen sin guardar copia; marcan como «anterior a censurar» las copias hechas antes por otras operaciones, avisan y ofrecen borrarlas **solo con tu confirmación**; restaurar una marcada pide confirmación; una auditoría recorre copias, trabajo sin guardar, diario y temporales buscando el texto censurado | `test_censura_respaldos`, `test_avisos_gui` | — |
| 5 | Límite de 300 MB configurable y condiciones visibles | «Límite por documento (MB)» en Ajustes; la lista dice qué documentos lo superan; panel «Condiciones de recuperación» con las reglas según tus ajustes | `test_condiciones`, `test_ajustes_gui` | — |
| 6 | «Recientes» en pantallas pequeñas y a 125 % / 150 % | Escala tomada de Tk (en Windows, la escala de pantalla); tamaños, mínimos y alto de fila escalados; contenido desplazable; la barra de pestañas elige entre 4 niveles de compactación; el botón «Conversión» ya no se corta | `test_escala_pantalla`, `test_escala_gui`, `test_maquetacion_gui`: escalas 1,0–2,0 y 11 combinaciones de pantalla y ventana (hasta 1280×720 y 1366×768 al 150 %); capturas en Linux | **Dibujo real al 125 % y 150 % con la tipografía y el DPI de Windows** |
| 7 | Pruebas con 1 000 y 10 000 documentos | Guiones en `pruebas/pruebas_volumen/` (historial, copias, trabajo sin guardar, restaurar, privacidad, cola de Lotes en SQLite, `kill -9`, disco lleno) | Tablas de la sección 4 | Repetir en un equipo real con discos y antivirus reales |
| 8 | Conservar funciones, SQLite local e independencia de cada computadora | Sin tocar `lotes_db.py` ni su esquema; el almacén sigue siendo de archivos JSON (no SQLite); nada se sincroniza ni usa red nueva | Suite antigua idéntica a la de la 4.2.0 (sección 4) | — |

## 3. Decisiones mías que conviene que revises

1. **Número 4.2.1** (4.2.0 ya se entregó). 4.3.0 sigue reservada y **sin empezar**.
2. **Valor por defecto: «Continuar y avisarme».** Conserva el comportamiento de la 4.2.0 (no perder trabajo nuevo) y añade el aviso. Quien prefiera máxima prudencia puede elegir «Detener la operación» en cada equipo; no hay valor central porque no hay actualizaciones centralizadas.
3. **«Preguntarme» pregunta una vez por operación**, no por archivo; «Sí» sigue sin copia en el resto de esa operación. Sin respuesta en 15 minutos, o sin ventana delante, se **detiene** (lo seguro es no tocar el original).
4. **No hay cifrado propio** (un cifrado casero da falsa seguridad). La recomendación es el cifrado del disco (BitLocker, LUKS). El programa **no promete borrado seguro** (en SSD y sistemas con registro no se puede garantizar).
5. **En Windows el programa no cambia permisos**: confía en que `%LOCALAPPDATA%` es del usuario. Es la parte que más necesita una comprobación en Windows real.
6. **Las rutas completas se siguen guardando** (sin ellas no se puede devolver una copia a su sitio). Se ven en «Privacidad» y se borran con «Borrar todos los datos de recuperación…».
7. **Censurar/Tapar nunca borran copias previas por su cuenta**: avisan y preguntan (borrar sin preguntar podría destruir una copia que querías conservar).
8. **Límite por documento** entre 1 MB y 10 000 000 MB; un valor mayor que el espacio total se marca como aviso en «Condiciones».
9. **No añadí búsqueda ni carga en segundo plano a la lista de «Recientes»** (no la pediste). Con 10 000 documentos la primera apertura tarda varios segundos (sección 4): si en la práctica hay equipos con tantos documentos, conviene añadirlas.
10. **Textos y ayudas** de los nuevos paneles en español llano; si quieres otro tono, es cambiar cadenas.

## 4. Verificación

### Pruebas de recuperación: 580 (en la 4.2.0 eran 172) — `pruebas/pruebas_recuperacion/`
Almacén, motor, interfaz real con ratón simulado, escala de pantalla, maquetación, privacidad, censura y avisos. Todas con `-W error -X dev`. Los fallos que aparecieron se escribieron como prueba antes de corregirlos y se vieron fallar por la razón correcta
(salvo lo declarado en la sección 5: parte del código de interfaz se escribió antes o a la vez que sus pruebas).

### Mutación: 159 de 159 detectados, 0 sobrevivientes (código final) — `resultados/mutacion/`
| Qué se rompió | Resultado |
|---|---|
| Almacén (`recuperacion_pdf`): políticas, privacidad, temporales, censura, límites | 63 de 63 |
| Enganche del motor (`motor_pdf`) | 20 de 20 |
| Plataforma y escala (`plataforma`) | 19 de 19 |
| Interfaz (avisos, ajustes, escala, contenedor desplazable, textos que se reajustan, arranque) | 57 de 57 |

Por el camino aparecieron **14 sobrevivientes**: cada uno se resolvió con una prueba nueva o quitando código sobrante (código que no cambiaba nada). Un mutante equivalente (un «disyuntor» redundante) se eliminó con su código.
Un mutante («sin vigilante») **no se estaba evaluando** porque su texto ya no coincidía con el código tras un cambio mío: lo vi en el informe del propio script («patrón 0 veces»), lo corregí y quedó detectado.

### Regresión del código de desarrollo (Linux 2 CPU / 8 GB, Python 3.12.3, PyMuPDF 1.28.2) — `resultados/dev_regresion/`
| Comprobación | Resultado |
|---|---|
| `pruebas_recuperacion` | 580 de 580 |
| `pruebas_color_tapado` | 34 de 34 |
| `pruebas_linux` | 56 de 56 |
| Lotes con el Ghostscript real del sistema (10.02.1) | 239 OK (2 omitidas, son de Windows) |
| Marca «Debajo» | 20 de 20 |
| Pruebas antiguas (14 programas con recuento) | **781 ✓ / 0 ✗** (idénticas a la 4.2.0) |
| Fidelidad, calidad, Word y carga de la grilla | terminan sin error (miden, no cuentan) |

### Volumen — Linux 2 CPU / 8 GB (entorno de pruebas, no una PC de oficina con Windows) — `resultados/volumen/`
**Almacén sin interfaz** (`volumen_recuperacion.py`: cada documento se reemplaza dos veces con copia y se anota en recientes y en trabajo sin guardar):

| Medida | 1 000 documentos | 10 000 documentos |
|---|---|---|
| Copias guardadas · uso en disco | 2 000 · 1,6 MB (2,3 MB reales) | 20 000 · 16,4 MB (21,8 MB reales) |
| Tiempo por documento (copia + reciente) | 21,6 ms | 56,0 ms |
| Listar todas las copias · calcular el espacio usado | 0,13 s · 0,20 s | 1,4 s · 2,0 s |
| Copias de un documento (medio) | 2,8 ms | 26,2 ms |
| Guardar 1 trabajo sin guardar por documento · listarlos | 0,78 s · 0,12 s | 5,1 s · 1,3 s |
| Restaurar 100 documentos | 1,2 s | 8,5 s (antes de corregirlo: 173,8 s) |
| Aplicar el límite de espacio a toda la carpeta | 0,5 s | 9,5 s |
| Revisar privacidad · corregir permisos en todo el almacén | 0,39 s · 0,16 s | 1,8 s · 0,36 s |
| Borrar todos los datos | 0,76 s | 2,8 s |
| Memoria (RSS máximo) | 84 MB | 262 MB |

**Pestaña «7 · Recientes» con la aplicación real** (`volumen_gui.py`; 10 000 documentos = 20 000 copias; rango de 3 corridas):

| Medida | 1 000 documentos | 10 000 documentos |
|---|---|---|
| Abrir la pestaña (armar la lista · dibujarla) | 0,25 s · 0,31 s | 4,4–6,8 s · 2,6–4,4 s |
| Refrescar | 0,26 s | 2,6–4,4 s |
| Cambiar un ajuste y refrescar | 0,27 s | 2,7–4,7 s |
| Abrir «Condiciones» y «Privacidad» | 0,44 s | 4,2–9,1 s |
| Elegir un documento | 0,01 s | 0,04 s |
| Memoria (RSS máximo) | 100 MB | 182–203 MB |

Antes de las correcciones de esta versión, con 10 000 documentos la primera apertura tardaba ~23 s, refrescar ~8,6 s y cambiar un ajuste ~17,6 s.

**Cierres inesperados** (`cierre_inesperado.py`: un proceso reemplaza documentos sin parar y se le manda `SIGKILL` a deshoras; después un «programa nuevo» comprueba todo): **5 corridas × 40 cierres = 200 cierres sobre 1 000 documentos**, ~4 300–4 400 copias por corrida.
Resultado: 0 documentos a medias (siempre la versión anterior completa o la nueva completa), 0 copias dañadas (SHA-256), 112 temporales dejados por los cortes y **0 después del mantenimiento**. En 5 cierres quedó un `meta.json` a medio escribir **dentro de una carpeta temporal `.tmp-…`**
(no es una copia: el listado la ignora y el mantenimiento la borra); ninguno fuera de ella ni después del mantenimiento. *Ver sección 5: mi comprobador lo contó mal al principio.*

**Disco lleno de verdad** (`espacio.py`: sistema de archivos de 3 MB, 300 documentos de ~40 KB): «continuar» reemplaza 300 y avisa 231 copias que faltaron; «preguntar» y «detener» reemplazan 69 y detienen 231 con los originales intactos; sin restos a medias,
sin excepciones inesperadas, y al liberar espacio vuelve a copiar.

**Cola de Lotes en SQLite** (`volumen_lotes.py`, con cierres `kill -9`): 1 000 documentos con 2 cierres → 1 000 OK en 5,0 s; **10 000 documentos con 3 cierres → 10 000 OK, 0 errores, 0 duplicados, 0 trabajadores huérfanos, base íntegra, originales sin cambios** en 36,0 s (base de 3,7 MB).

### Paquete Linux `.deb` — `resultados/deb/` y `resultados/linux_deb_instalado/`

| Comprobación | Resultado |
|---|---|
| Inspección del paquete (`test_paquete_deb.py`) | 20 de 20 |
| Instalar el `.deb` con `dpkg -i` **sobre la 4.2.0 real** (4.2.0 → 4.2.1) | `dpkg --audit` y `dpkg -V` vacíos; los 20 módulos instalados = las fuentes |
| Arranque del programa instalado (`test_arranque_deb.py`) | 7 de 7 |
| Con el código **instalado**: color 34, Linux 56, recuperación 580, Lotes 239 (2 omitidas), marca 20, pruebas antiguas **781 ✓ / 0 ✗** | todo OK |
| Dependencias | los campos `Depends`, `Recommends`, `Suggests`, `Pre-Depends` y `Conflicts` del `.deb` 4.2.1 son **idénticos** a los del 4.2.0 (`dpkg-deb -f`; `resultados/deb/comparacion_depends_deb.txt`). No volví a medir las bibliotecas con `ldd` |
| Tres copias del código | fuentes, paquete del `.exe` y `.deb` instalado: **20 módulos idénticos** en las tres (`comparacion_tres_copias_del_codigo.txt`) |

### Instalador de Windows `.exe` (Wine 9.0, no Windows real) — `resultados/windows_wine/`

| Comprobación | Resultado |
|---|---|
| `verificar_exe.py`: lo de **dentro** del `.exe` = el paquete y el manifiesto | 5 123 y 5 123 archivos, 0 distintos |
| Reconstruir con `SOLO_EMPAQUETAR=1` | `.exe` **idéntico byte a byte** (`cmp` y SHA-256) |
| Punta a punta: `.exe` **4.2.0 real** instalado y el **4.2.1 real** encima (`e2e_exe_4.2.1_sobre_4.2.0.py`) | **38 ✓ / 0 ✗**: se instala `programa-4.2.1-e8cd5088c273` y se retira la 4.2.0 sin restos; ajustes, modelos, una carpeta ajena **y los archivos de `recuperacion`** quedan idénticos (SHA-256), también tras desinstalar en silencio con el `desinstalar.exe` real; volver a ejecutar el mismo `.exe` no cambia nada (5 125 archivos) |
| Mantenimiento de restos al abrir (nuevo en esta versión) | con 3 temporales viejos de un cierre brusco y 1 reciente puestos a propósito, el programa 4.2.1 borró los 3 viejos y dejó el reciente. **Control:** con el programa 4.2.0 real los 3 viejos siguen ahí tras 40 s, es decir, la prueba habría fallado con la versión anterior |
| Comprobación de la instalación | rápida 1,02 s y 0,62 s; completa 17,66 s (5 122 archivos): «coincide con su compilación» |
| Batería de 15 suites contra la instalación hecha por el `.exe` (Python de Windows incluido) | **783 ✓ / 0 ✗** (seguridad 102, marca 17, integridad 370, cancelar 44, nuevo 22, extras 38, reparar 11, OCR 13, gui_win 20, gui3 18, gui4 45, gui5 8, gui6 21, gui7 35, motor 19), 0 archivos escritos fuera de la instalación; **las mismas cifras que con el `.exe` 4.2.0** (`RESUMEN_bateria_instalada_420.txt` de la entrega anterior) |
| Lotes, marca, color y recuperación con el Python de Windows del `.exe` | **873 pruebas, 0 fallos**: Lotes 239 (15 módulos), marca 20, color 34, recuperación 580 (15 módulos, con la interfaz real). **23 omitidas** (motivos reales, sacados repitiendo esas pruebas con `-v`, en `resultados/windows_wine/lotes/`): 17 son de permisos 0700/0600, que son de Linux/macOS (en Windows manda la ACL); 1 de Job Objects que Wine no hace cumplir; 3 de enlaces simbólicos y uniones que Wine no crea o no lista; 1 que solo vale en Linux; 2 de marca «Debajo» que necesitan Ghostscript y LibreOffice, que ese Python no encuentra |
| Instalador y desinstalador | el `.nsi` solo cambió el número de versión (`VERSION "4.2.1"`). **No repetí** la batería de 53 comprobaciones del desinstalador con sus mutantes; lo cubre la desinstalación silenciosa real del punta a punta (E3). Los avisos 6010 de `makensis` (dos funciones sin usar) ya salían en la 4.2.0 |

**Consecuencia importante:** las pruebas de permisos 0700/0600 **no se ejecutaron en ningún sistema Windows ni Wine**; solo en Linux (580 de 580 con el código de desarrollo y con el `.deb` instalado). En Windows lo que protege la carpeta de recuperación es la ACL heredada de `%LOCALAPPDATA%`, y eso es lo primero que hay que mirar en un equipo real (sección 6).



## 5. Defectos míos y hallazgos del método (todos corregidos; los anoto porque cambian cuánto debes fiarte)

**De la 4.2.0 (encontrados al analizarla o medirla):**
- Si fallaba una copia, solo quedaba una línea en el registro técnico: nadie se enteraba. Si el editor no podía guardar el trabajo sin guardar, tampoco.
- Un cierre brusco dejaba para siempre `.xxxx.tmp` (con rutas o ediciones) en la carpeta de recuperación y `.restaurando-*.tmp` junto al documento.
- En Linux, las copias eran legibles por otras cuentas del equipo.
- **Restaurar recorría y podaba TODA la carpeta cada vez:** con 10 000 documentos, 100 restauraciones tardaban 173,8 s (ahora 8,5 s).
- Escribir JSON usaba el codificador lento de Python (5 veces más lento); «Recientes» recalculaba todo hasta 4 veces por refresco y también los paneles ocultos.
- Con la escala de pantalla al 150 % se cortaban el botón de conversión y las etiquetas de las pestañas, y las filas de 26 px cortaban la letra.

**Míos, de esta versión:**
- **Restaurar con permisos 0600:** al introducir los permisos privados, el archivo restaurado heredaba los de la copia. Lo detectó una prueba mía antes de entregar; ahora conserva los del archivo que reemplaza.
- **Cuelgue por oscilación de maquetación (el más serio).** En el nuevo contenedor desplazable de «Recientes», mientras la pestaña seguía oculta, un texto que se reajusta al ancho podía oscilar sin fin y dejar la ventana al 100 % de CPU.
  Lo descubrió un escenario de prueba (se colgó 240 s), lo seguí hasta la causa con un barrido de tamaños, escribí una prueba roja con un oscilador sintético que se colgaba y lo corregí (ancho inicial fijo + un «disyuntor»).
  **En la 4.2.0 no pude reproducirlo con ninguna de mis pruebas** (el contenedor desplazable es de esta versión); no puedo afirmar que la 4.2.0 estuviera libre de él.
- **Rompí la limpieza de las pruebas de Lotes** (3 errores `image "pyimage5" doesn't exist`): mi contenedor programaba tareas en un widget hijo y al destruir la ventana quedaban comandos de Tcl borrados. Lo vi en la regresión completa, escribí la prueba roja y programé las tareas en la ventana principal.
- **Mi comprobador de cierres inesperados contaba mal:** la primera corrida con 1 000 documentos terminó con «HAY FALLOS» (1 JSON inválido en 3 de 40 cierres). Lo investigué en vez de ignorarlo: era el `meta.json` a medio escribir dentro de la carpeta temporal `.tmp-…`.
  Hice que registrara la ruta exacta, que lo cuente aparte y que **después del mantenimiento no admita ningún JSON inválido en toda la carpeta**; comprobé que sigue detectando un `meta.json` real roto (a propósito) y repetí 5 corridas. La corrida «HAY FALLOS» **no** está entre las 5 cifras de arriba; su registro queda en `resultados/volumen/`.
- **Un guion de mutación quedó desactualizado** (patrón «0 veces»): ese mutante no se evaluaba; corregido (ver mutación).
- **Pruebas con hilos que fallaban ~5 % de las veces** (un ayudante mío) habían producido «mutantes detectados» falsos; se corrigió el ayudante y se repitió la mutación.
- **14 mutantes sobrevivientes** al principio (motor, plataforma, interfaz): faltaban pruebas para casos reales (p. ej. NaN o infinito como escala, ajustes ilegibles, errores inesperados al copiar, la pregunta sin respuesta); se añadieron.
- **Parte del código de interfaz se escribió antes o a la vez que sus pruebas** (el contenedor desplazable, el cableado de los ajustes, la compactación de la barra de pestañas), en contra del orden «prueba primero». Lo cubrí después con pruebas y mutaciones, pero no es lo mismo que haberlas visto fallar primero.
- **Limitaciones medidas que no corregí:** (a) `versiones(ruta)` lista toda la carpeta, así que el costo por documento crece con el total (21,6 ms/doc con 1 000 → 56 ms/doc con 10 000); (b) con 10 000 documentos la interfaz tarda varios segundos en abrir y refrescar y no tiene búsqueda ni carga en segundo plano;
  (c) el verificador de cierres limpia los temporales «con edad 0»; en el programa real un temporal dentro de la carpeta espera 1 hora (junto al documento, 10 minutos) antes de borrarse, para no tocar lo que otra ventana esté escribiendo.

## 6. Pendiente de pruebas en Windows real (lo que NO está comprobado)

- **Permisos (ACL) de `%LOCALAPPDATA%\UnificadorPDF\recuperacion`:** que solo el usuario (y SYSTEM/administradores) la lea. Wine no lo reproduce.
- **Dibujo real al 125 % y 150 %** con la tipografía y el DPI de Windows (las pruebas fijan la escala de Tk entre 96 y 192 ppp, en Linux y también con el Python de Windows bajo Wine; **no** probé cambiando la resolución lógica de Wine y ninguna de las dos cosas es Windows): barra de pestañas, botón «Conversión», listas, avisos y paneles.
- **«No responde» con muchos documentos:** la lista se arma en el hilo de la ventana; con 10 000 documentos aquí son varios segundos. No sé qué hará Windows con la ventana en esos segundos.
- **Un corte de luz de verdad** (los `kill -9` simulan un cierre brusco, no un apagón con la caché del disco sin escribir).
- **Reemplazar o restaurar un archivo abierto en otro programa** (Acrobat, Word…): en el motor solo hay una prueba con un reemplazo fallido simulado.
- **Carpetas de red, OneDrive o discos USB** como origen o destino de las copias (el aviso de «Privacidad» por red/nube es una heurística por nombre, no probada con servicios reales).
- **Instalador y desinstalador en Windows real,** antivirus y permisos de usuario estándar. Firma digital: ni el `.exe` ni el `.deb` van firmados (puede salir «Windows protegió su PC»).
- **Rendimiento con discos, antivirus y equipos reales** (aquí: 2 CPU y disco virtual).
- Siguen pendientes las comprobaciones en Windows real de la 4.0.0 (W-L1…W-L11 y W1–W12), **Debian 13 y Mint** sin probar, y si vas a publicar el `.deb`, el correo real del mantenedor (hoy `Unificador PDF <unificador-pdf@invalid>`).

## 7. Qué hacer ahora

1. Windows: cierra el programa y abre `UnificadorPDF_4.2.1.exe`; actualiza sobre la 4.2.0 sin tocar ajustes, modelos ni la carpeta `recuperacion`. En «7 · Recientes» → ⚙ Ajustes verás las novedades.
2. Linux: `sudo apt install ./unificador-pdf_4.2.1_amd64.deb`.
3. **Si puedes, haz las comprobaciones de la sección 6 en un equipo real** antes de repartirla: sobre todo los permisos y el dibujo al 125 %/150 %.
4. Las actualizaciones en masa (4.3.0) y la sincronización **no se empezaron**. Quedan en pausa tus pedidos de privacidad/sin conexión/temas (3.4).
