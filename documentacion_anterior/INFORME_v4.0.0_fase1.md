# Informe de UnificadorPDF v4.0.0 — Fase 1 del motor de procesamiento masivo

Para: Ricardo · Preparado el 21 de noviembre de 2026 · Entorno: Linux + Wine 9.0 (**no hubo un Windows real**)

## 0. Resumen

- **Entregables:** `UnificadorPDF_4.0.0.exe` (SHA-256 `daad05582d0583fe0131fcbe5336df7e276b67995f98b4a4dc65980fcfd81ce7`, 115 369 889 bytes, compilación `89896c0f3544`) y
  `UnificadorPDF_4.0.0_codigo_informes_evidencias.zip` (código completo, pruebas, documentación, mediciones y evidencias). Ninguno reutiliza el nombre de un archivo anterior; el .exe 3.3.1
  (`87f3aff3…`) y el 3.3 (`70727c7c…`) **no se modificaron** (se volvió a comprobar su SHA-256).
- **Qué se hizo:** la Fase 1 que pediste: **importación masiva, colas persistentes, recuperación de trabajos y procesamiento por lotes**, como una pestaña nueva («6 · Lotes») y 10 módulos nuevos
  (`lotes_*.py`) que **no tocan** los 6 módulos de las herramientas existentes (idénticos byte a byte a los de la 3.3.1; `unificador_pdf.py` solo cambió en versión, en crear la pestaña y en preguntar al salir si hay trabajos en marcha: +31 / −3 líneas).
  Cada instalación es independiente (sin servidor, sin sincronización); SQLite guarda **solo** el estado de los trabajos (rutas, nombres, estados), nunca documentos, y las herramientas de las pestañas 1 a 5 no lo usan.
- **No se agregó** clasificación inteligente ni extracción contable, como pediste.
- **Pruebas finales sobre la compilación `89896c0f3544`:** 239 pruebas del motor masivo OK en tres entornos (Linux; Python de Windows bajo Wine en la carpeta de desarrollo; **sobre la instalación hecha por el .exe final** bajo Wine);
  pruebas anteriores 781 ✓ / 0 ✗ en Linux y 783 ✓ / 0 ✗ sobre la instalación; instalador/desinstalador 52 ✓ / 0 ✗; el contenido del .exe coincide archivo por archivo con el paquete (5 117 entradas); reconstruir el paquete da **el mismo .exe byte a byte**.
- **Rendimiento (solo lo medido):** lotes sintéticos de PDF de 100, 1.000 y 10.000 documentos en **Linux/Wine con 2 núcleos y 8 GB**; todos pasaron la comprobación de integridad. Ejemplo: 10.000 documentos mixtos (2.768 MB) →
  organizar ≈52-53 s, unir en bloques ≈15 s, dividir ≈83-84 s, reparar 159 s, proteger 253 s, comprimir 734 s. **No es una medición en Windows ni en un equipo de oficina** y **no cubre OCR, conversión de Office, «quitar contraseña» en lote ni más de 10.000 documentos.**
  Tras los últimos cambios de código se volvió a medir (sección 3); no hay pérdida de velocidad apreciable, pero no todo se repitió.
- **Lo que NO está comprobado** y debes validar tú en Windows real está en la **sección 5** (lo más importante: W-L11, usar la pestaña con la aplicación instalada y cerrarla a la fuerza; y W-L1, el *Job Object* real).
- **Una decisión mía que puedes cambiar:** el número de versión **4.0.0** (salto desde la 3.3.1). Y una pregunta tuya sigue sin respuesta (sección 9).

## 1. Tus requisitos, uno por uno

«Hecho» significa hecho **y probado en Linux/Wine**; nada de esto está probado en Windows real (sección 5).

| # | Requisito | Estado | Dónde se ve |
|---|---|---|---|
| 1 | Analizar la arquitectura actual: qué soporta ya procesamiento múltiple y qué hay que adaptar | **Hecho** (antes de implementar) | `ARQUITECTURA_LOTES.md` §2 |
| 2 | Importación masiva de archivos y carpetas, con filtros por extensión, tamaño y fechas | **Hecho**. Filtros: tipo, tamaño, fecha de **modificación**, nombre (incluir/excluir), subcarpetas. El filtro por fecha de **creación** existe en el importador pero **la pantalla no lo ofrece** (pendiente) | `lotes_importar.py`, `test_lotes_importar.py` (20), §10: importar 10.000 archivos tardó 0,13-0,38 s |
| 3 | Colas persistentes: pausar, reanudar, cancelar, reintentar | **Hecho** | `lotes_cola.py`, `lotes_db.py`; `test_lotes_cola.py` (32), `test_lotes_db.py` (30) |
| 4 | No cargar todos los documentos en RAM: apertura progresiva y cierre seguro | **Hecho**: un documento abierto por proceso, importación por tandas de 500, la interfaz pide ventanas de tareas. La memoria del proceso del motor creció 3-4 MB entre 100 y 10.000 documentos | `test_lotes_memoria_escala.py` (3), §10 |
| 5 | Paralelismo controlado con límites de memoria, CPU y procesos | **Hecho en Linux/Wine**; el **tope de memoria del *Job Object* no se pudo comprobar** (Wine no lo hace cumplir); sí está probada la vigilancia del supervisor | `lotes_recursos.py`; `test_lotes_recursos.py` (9) |
| 6 | Operaciones por lote: unir, dividir, convertir, OCR, comprimir, proteger, renombrar, organizar | **Hecho**: 9 operaciones, cada una probada de punta a punta con archivos pequeños. **Medidas a escala: 6** (organizar, comprimir, dividir, proteger, unir, reparar). **Sin medir a escala: OCR, quitar contraseña y convertir.** Word/Excel/PowerPoint en lote dependen de LibreOffice y **no se probaron** | `test_lotes_operaciones_reales.py` (9) |
| 7 | Agrupación por reglas (nombre, carpeta, fecha, proveedor/cliente) | **Planificado** (Fase 2). Hoy solo «organizar/renombrar copias» por plantilla (año/mes, nombre…) | `ARQUITECTURA_LOTES.md` §12 |
| 8 | Detección de duplicados por hash, sin borrar | **Planificado** (Fase 3) | §12 |
| 9 | Centro de procesamiento: cantidades, progreso real, estado, errores, acciones | **Base hecha** (pestaña con progreso, errores por tarea y acciones); el centro completo (detalle por documento, consulta en hilo aparte) es Fase 4 | `lotes_pestana.py`; `test_lotes_pestana_gui.py` (37), `test_lotes_pestana_ayudas.py` (23) |
| 10 | Registros y reportes exportables en CSV y Excel, sin datos sensibles innecesarios | **Parcial**: hay registros locales (nombres y códigos de error, sin contenido). **No hay exportación CSV/Excel** (Fase 3) | `ARQUITECTURA_LOTES.md` §9 |
| 11 | SQLite local para el estado de los trabajos, con recuperación tras cierres inesperados | **Hecho**: WAL, `synchronous=FULL`, `quick_check`, `secure_delete`; recuperación probada con `kill` real y `TerminateProcess` (Wine). **Corte de luz real: no probado** | `test_lotes_cierre_brusco.py`, `test_lotes_cola.py`; §7 |
| 12 | Proteger los originales; archivos temporales y guardado seguro, sin resultados parciales | **Hecho**: preparación → verificación → diario → «mover sin pisar»; nunca se abre un original para escribir; hashes de los originales idénticos antes y después en todas las mediciones | `lotes_salida.py`; `test_lotes_salida.py` (17); §5 |
| 13 | Modo offline y controles de privacidad verificables | **Parcial**: el motor no usa red (prueba estática: ningún módulo `lotes_*` importa módulos de red ni contiene direcciones `http`), las contraseñas no se guardan, las rutas borradas no quedan legibles, el desinstalador borra los datos de Lotes. **Controles de privacidad visibles y modo offline verificable: Fase 5** | `test_lotes_independencia.py` (8), `test_lotes_db.py` |
| 14 | Conservar funciones; sin dependencias de pago | **Hecho**: 6 de 7 módulos idénticos, regresión 781/783 ✓, ninguna dependencia nueva | `evidencias/regresion_suite_antigua`, `evidencias/suite_antigua_sobre_instalacion` |
| 15 | Medir con lotes de 100, 1.000 y 10.000 documentos | **Hecho para 6 operaciones, PDF sintéticos, Linux/Wine** (sección 3); **no** para OCR/Office/quitar contraseña, ni en Windows | `ARQUITECTURA_LOTES.md` §10; `resultados/` |
| 16 | Pruebas de integridad, cancelación, reanudación, concurrencia, recuperación y uso de memoria | **Hecho**: 239 pruebas, 15 archivos | sección 2 |
| 17 | Documentar limitaciones de Windows, Office, OCR y hardware | **Hecho** | `ARQUITECTURA_LOTES.md` §11 |

## 2. Resultados de las pruebas (todas del 21-nov-2026, sobre la compilación `89896c0f3544`)

| Qué | Dónde | Resultado |
|---|---|---|
| 15 archivos de `pruebas_lotes/` | Linux, Python 3.12.3, PyMuPDF 1.28.2 | **239 OK** (2 omitidas con motivo: uniones de Windows y tope de memoria del *Job Object*, que solo existen en Windows) |
| Los mismos | Python de Windows (3.12.16) bajo Wine, carpeta de desarrollo | **239 OK** (4 omitidas con motivo: enlaces simbólicos y uniones —Wine no los lista ni los crea—, tope de memoria del *Job Object* —Wine no lo hace cumplir— y una comprobación solo de Linux) |
| Los mismos | Python incluido, **sobre la instalación hecha por el .exe final**, bajo Wine | **239 OK**. En la primera pasada la prueba de OCR se omitió por un error mío de ruta en la prueba; corregida y repetida: 23/23 sin omitir |
| Los mismos, **desde la copia que se entrega** (`codigo/`, ya sin los datos de OCR) | Linux, con `-W error`, ejecutados al final, justo antes de armar el ZIP | **239 OK**, 3 omitidas con motivo (uniones de Windows, *Job Object* y OCR por no haber `tessdata` junto al código entregado) |
| Suites anteriores (calidad, seguridad, integridad, cancelar, OCR, marca, reparar, interfaz…) | Linux | **781 ✓ / 0 ✗** |
| Las mismas | Sobre la instalación hecha por el .exe final, bajo Wine | **783 ✓ / 0 ✗** |
| Instalador y desinstalador (mismo `.nsi`, .exe de prueba) | Wine | **52 ✓ / 0 ✗**. Antes de corregir el `.nsi`: 50 ✓ / 2 ✗ (el desinstalador no borraba `lotes`) |
| Contenido del .exe contra el paquete y el manifiesto (sin ejecutarlo) | Linux, 7-Zip | OK: 5 117 entradas idénticas en SHA-256 y tamaño; el manifiesto (5 116 archivos) coincide con lo de dentro |
| Integridad de la instalación (5 116 archivos) | Wine | OK |
| Arranque de la aplicación instalada (humo) | Wine | OK |
| Reconstruir el paquete y comparar el .exe | Linux, NSIS 3.09 | **idéntico byte a byte** |
| *Job Object*: pertenencia, «matar al cerrar», 2 trabajadores reales con `pythonw.exe` dentro del Job | Python de Windows bajo Wine | OK **(esto describe a Wine, no a Windows)** |

Método: pruebas primero (rojo antes de verde) en lo que se corrigió durante la verificación, `-W error`, procesos reales (no simulados) en las pruebas de cierre brusco, y mutaciones del código para comprobar que las pruebas detectan fallos.
**Excepciones que debes conocer:** la clase de la pestaña (`PestanaLotes`) se escribió **antes** de sus pruebas, y las pruebas de escala de memoria se escribieron **después** del código; se compensó con pruebas posteriores y mutantes, pero no siguieron «prueba primero».

## 3. Rendimiento medido

Resumen; las tablas completas (89 informes JSON: 45 de la primera medición y 44 de la re-medición) y su lectura están en `ARQUITECTURA_LOTES.md` §10 y en `resultados/`.
**Todo es de un entorno Linux/Wine («sandbox») con 2 núcleos, 8 GB y disco virtual, con PDF sintéticos.** No es Windows, no es un equipo de oficina y no son documentos reales.

- **Integridad:** las 45 mediciones iniciales y las 44 de la re-medición (sección siguiente) terminaron todas «ok» y pasaron la comprobación (originales con la misma huella antes y después; cada resultado existe, se abre y la suma de páginas coincide; sin carpeta de preparación; la base pasa `integrity_check`).
- **Memoria:** proceso principal 62-67 MB de 100 a 10.000 documentos; árbol de procesos (principal + trabajadores + Ghostscript) entre 136 y 399 MB; la memoria libre de la máquina nunca bajó de 6.794 MB.
- **Paralelismo:** comprimir 1.000 documentos mixtos con 1 trabajador 145,5 s; con 2, 70,6-74,5 s (≈2 veces más rápido en 2 núcleos). No se midió con 3-4 trabajadores (no hay tantos núcleos).
- **Dispersión:** la repetición del mismo código varió ±10 % en las operaciones largas y más en las cortas (por ejemplo, «dividir» 1.000 mixtos: 6,3-9,8 s en 4 ejecuciones del código final con los mismos datos, y 6,8 s en la medición anterior).
- **Limitación real:** con 10.000 documentos y los dos núcleos saturados, la lectura periódica del estado (cada 0,6 s, en el hilo de la pantalla) llegó a tardar 449 ms en la primera medición y 286 ms en la re-medición: la ventana puede dar un tirón de casi medio segundo. No se bloquea. La consulta en un hilo aparte está prevista (Fase 4).
- **«Comprimir» casi no redujo el tamaño** (0,6-0,7 %) porque los escaneos sintéticos ya son JPEG: esa fila mide **tiempo**, no capacidad de ahorro. «Dividir» **aumenta** el tamaño (4.678 MB de salida para 2.767 MB de entrada).

**Re-medición con el código final.** La primera tabla se midió **antes** de activar `secure_delete`, de corregir la lectura de memoria en Windows y de subir la versión. Para no dar por buena una cifra que ya no describe el código entregado, se **repitió**:
la matriz completa de 100 y 1.000 documentos, tres repeticiones extra de «dividir» 1.000 y, **en frío** como la primera vez, organizar (ligero y mixto), dividir y unir con 10.000 documentos. Resultado: las operaciones largas quedan **dentro de la variación entre ejecuciones del mismo código**;
no hay pérdida de velocidad atribuible a `secure_delete`, pero **tampoco se puede aislar su costo** con estas mediciones. **No se repitieron** comprimir, proteger y reparar a 10.000 ni dividir/unir de 10.000 ligeros: esas cifras son del código anterior.
Mi primera repetición de 10.000 se hizo **sin vaciar la caché de disco** (error mío: no era comparable con la primera medición); la detecté, la rehíce en frío y conservé la otra etiquetada `_cacheCALIENTE`. «Unir» 10.000 mixtos: 14,8 s en frío frente a 9,8 s en caliente.

## 4. Qué se encontró al verificar (y qué errores fueron míos)

1. **Defecto del producto, hallado por una medición:** «Organizar/renombrar» fallaba con **todos** los archivos por el camino completo (el supervisor no enviaba al trabajador la fecha de cada archivo). Mis pruebas por capas no lo veían porque le daban la fecha a mano. Corregido con pruebas de punta a punta de las 9 operaciones, escritas antes y vistas en rojo.
2. **Defecto del producto (Windows):** la lectura de memoria de un proceso ya terminado devolvía 0 MB en lugar de «desconocido». Corregido con `GetExitCodeProcess`.
3. **Defecto del instalador:** el desinstalador no borraba la carpeta `lotes` al elegir borrar los datos. Probado en rojo y corregido.
4. **Privacidad:** la base conservaba legibles rutas ya borradas. Activado `secure_delete` (rojo → verde, dos pruebas nuevas que leen el archivo de la base y su `-wal`).
5. **Errores míos de pruebas:** un ayudante (`proceso_vivo`) solo funcionaba en Linux, así que en Windows las comprobaciones de «no quedan procesos huérfanos» **no comprobaban nada** (lo descubrió Wine); una prueba del *Job Object* tenía una condición de carrera; la prueba de OCR miraba la carpeta equivocada y se omitía sin avisar en la instalación; la de enlaces simbólicos fallaba bajo Wine.
6. **Dos afirmaciones mías que tuve que retirar:** (a) dije que el *Job Object* «no se podía verificar»: faltaba un permiso en mi prueba, y con el permiso correcto la pertenencia y el «matar al cerrar» se comprueban en Wine; (b) **concluí por error que la pestaña no tenía botón para crear el trabajo** (busqué solo en `lotes_pestana.py`; el botón es el de acción de la ventana, `btn_accion`), llegué a detener una verificación en curso y te avisé; luego lo corregí y te escribí la corrección. Sirvió de lección: buscar en todo el código antes de afirmar que algo falta.
7. **Abierto:** el filtro por fecha de creación no tiene control en pantalla; el tirón de la consulta de estado (sección 3); ninguna prueba automática hace clic real en el botón «Crear y empezar trabajo» (llaman a los métodos de la pestaña y leen el texto del botón).

## 5. Pendiente en Windows real (lo que NO se pudo comprobar aquí)

Este entorno no tiene Windows. Todo lo marcado como «comprobado» lo fue en **Linux + Wine 9.0**. **No des por verificado** lo siguiente hasta hacerlo.

**Nuevo de la Fase 1 (W-L):**

| Id | Qué falta comprobar | Cómo |
|---|---|---|
| W-L11 | **Usar la pestaña «6 · Lotes» en la aplicación instalada** en Windows 10/11: agregar una carpeta de prueba (copias), «Analizar», «▶ Crear y empezar trabajo», pausar, reanudar, cancelar; **cerrar el programa a la fuerza** (Administrador de tareas → Finalizar tarea) con un trabajo en marcha, reabrir y entrar en la pestaña: debe aparecer **en pausa** y poder reanudarse | A mano, con 20-50 PDF de prueba |
| W-L1 | *Job Object* real: que el tope de memoria se haga cumplir y que, si el programa muere, mueran los trabajadores | Con el punto anterior, mirar el Administrador de tareas |
| W-L2 | Que los trabajadores se lancen con `pythonw.exe` **sin ventana de consola** en la instalación real | Se ve al hacer el punto anterior |
| W-L3 | Rutas de más de 260 caracteres, carpetas de red (UNC), discos USB, OneDrive «solo en la nube» | A mano |
| W-L4 | Antivirus y archivos abiertos por otro programa (por ejemplo, Excel) | A mano |
| W-L5 | **Rendimiento en tu equipo**: todos los tiempos de la sección 3 son de un entorno Linux/Wine | `python pruebas_lotes\rendimiento\matriz_rendimiento.py --trabajo <carpeta> --resultados <carpeta>` (≈1 h y ≈8 GB libres) |
| W-L6 | Conversión por lotes de Word/Excel/PowerPoint con tu LibreOffice (de uno en uno) | A mano con pocos archivos |
| W-L7 | Cierre brusco real con corte de luz y vaciado real a disco (se probó `kill` y `TerminateProcess` bajo Wine) | No hay forma simple; la base usa WAL con `synchronous=FULL` |
| W-L8 | Enlaces simbólicos y **uniones** (`mklink /J`): Wine no los lista ni los crea; esas pruebas se omiten allí. **La prueba de uniones nunca se ejecutó hasta el final** | `python pruebas_lotes\test_lotes_importar.py` en Windows |
| W-L9 | Fluidez de la ventana con 10.000 documentos (tirones de 0,3-0,45 s con los núcleos saturados) | Mirar la pestaña con un lote grande |
| W-L10 | Desinstalar eligiendo «borrar mis datos»: debe borrar `%LOCALAPPDATA%\UnificadorPDF\lotes` sin tocar documentos | A mano |

**Heredado de la 3.3.1 (siguen sin comprobarse en Windows real; el instalador y las herramientas son los mismos):**

| Id | Qué falta | Nota |
|---|---|---|
| W1 | Que un *junction* o enlace simbólico dentro de una carpeta del programa se QUITE sin tocar lo de al lado | Ejecutar `PRUEBA_JUNCTION_WINDOWS.ps1` (incluido) |
| W2 | Que `RMDir /r` siga *junctions* en Windows real como se vio en Wine | Parte «control» del mismo script |
| W3 | Instalar / abrir / **actualizar desde la 3.3.1** / desinstalar en Windows 10 **y** 11, incluida «Aplicaciones instaladas» | A mano |
| W4 | **Actualizar con la versión anterior abierta** (Windows bloquea carpetas en uso) | Puede quedar una carpeta `.borrar` inofensiva (hasta ≈440 MB) |
| W5 | `Rename` con antivirus o indexador activos | Instalar con Defender activo |
| W6 | SmartScreen / antivirus (el .exe **no está firmado**) | Abrir el .exe descargado |
| W7 | Usuario con espacios o tildes, rutas largas, OneDrive/escritorio protegido | Probar con ese tipo de usuario |
| W8 | Que Tk arranque con el `_tkinter.pyd` original (H-27) | Si abre la ventana, está comprobado |
| W9 | `taskkill /F /T` al cancelar con LibreOffice/Office | Cancelar una conversión larga |
| W10 | LibreOffice y Office reales; **Word no se probó** (marca de agua) | Abrir un PDF marcado en Word |
| W11 | Tiempos de primera ejecución, apertura y comprobación al abrir | Medir en el equipo real |
| W12 | El instalador reenvía al programa los parámetros de línea de comandos (incluido `/S`) | `UnificadorPDF_4.0.0.exe /S` |

## 6. Qué NO se afirma

- **No se afirma que el programa soporte 10.000 documentos «en general».** Lo medido: 10.000 PDF sintéticos, 6 operaciones, 2 núcleos, 8 GB, Linux/Wine, con comprobación de integridad (sección 3). Nada de OCR, Office, quitar contraseña, más de 10.000, documentos reales ni Windows.
- No se afirma que funcione en Windows: todo se probó en Linux y Wine.
- No se afirma que el tope de memoria del *Job Object* funcione (no pudo comprobarse en ningún sitio).
- No se afirma que sobreviva a un corte de luz.

## 7. Cómo comprobar lo entregado (5 minutos)

1. Huella del .exe: `Get-FileHash .\UnificadorPDF_4.0.0.exe -Algorithm SHA256` debe dar `daad05582d0583fe0131fcbe5336df7e276b67995f98b4a4dc65980fcfd81ce7`. (El archivo `SHA256SUMS.txt` y esta cifra deben llegarte por un camino distinto al del .exe para que sirvan de control.)
2. Ábrelo: la barra de título debe decir `Unificador PDF  v4.0.0  ·  compilación 89896c0f` y debe haber una pestaña «6 · Lotes».
3. Con una copia de 20-50 PDF (nunca tus originales), prueba una operación en «6 · Lotes» y cierra el programa a la fuerza a mitad de camino (W-L11).
4. Opcional: `PRUEBA_JUNCTION_WINDOWS.ps1` (W1).
5. Si algo no cuadra, dime qué viste y en qué paso: sirve para decidir la Fase 2.

## 8. Contenido del ZIP

`LEEME.txt`, `CHANGELOG.md`, este informe, `ARQUITECTURA_LOTES.md` (diseño, garantías, limitaciones y todas las mediciones), `SHA256SUMS.txt`, `PRUEBA_JUNCTION_WINDOWS.ps1`;
`codigo/` (código completo del programa, el motor masivo y `pruebas_lotes/` con sus pruebas y el generador y medidor de rendimiento; no incluye los datos de OCR, que sí trae el .exe);
`compilacion/` (`.nsi`, macro de borrado, generador del identificador, `construir.sh`, `COMO_COMPILAR.txt`, verificador del .exe);
`pruebas/` (pruebas anteriores, pruebas del instalador); `resultados/` (informes JSON y tablas de las mediciones); `evidencias/` (registros de todas las ejecuciones citadas aquí);
`verificacion_exe/` (manifiesto, inventario de los 5 116 archivos del .exe y cómo comprobarlo); `documentacion_anterior/` (auditoría e informe de la 3.3.1).
**El .exe se entrega aparte del ZIP.**

## 9. Decisiones mías y una pregunta pendiente

- **Número de versión 4.0.0** (provisional): cambiarlo es una línea en `unificador_pdf.py` y en el `.nsi`, y recompilar.
- **Valores por defecto** (elegidos por mí, ajustables en la pestaña): procesos = núcleos ÷ 2 con máximo 4; memoria = 60 % de la libre; tope por proceso ≥ 512 MB; 900 s máximo por tarea; 2 intentos; reinicio de cada proceso cada 200 tareas.
- **Una sola conversión de Office a la vez** (LibreOffice comparte perfil y no es reentrante).
- **Pregunta sin responder (de la v3.4, en pausa):** cuando LibreOffice/Word abren documentos, ¿qué alcance de «sin red» quieres? Opciones: 1) solo la aplicación; 2) además, un perfil de LibreOffice sin red y quitar referencias remotas de los documentos (mi recomendación); 3) una regla del Firewall de Windows. La v3.4 está plegada en la Fase 5.
- **Siguiente paso propuesto:** Fase 2 (agrupación por reglas de nombre, carpeta y fecha) **solo después** de que valides la Fase 1 en tu Windows (sección 5), empezando por W-L11. Mejor que antes: añadir el control de fecha de creación en pantalla.
