# Procesamiento masivo («Lotes») — arquitectura de la Fase 1

Estado de este documento: describe lo que **está construido y probado** en la Fase 1. Lo que solo está planeado se dice
como plan (sección 12). Las cifras de rendimiento (sección 10) salen de los informes que genera
`pruebas_lotes/rendimiento/` en una máquina de pruebas Linux; **no son cifras de Windows ni de un equipo de oficina**.

## 1. Decisiones de base (dadas por el usuario)

| Decisión | Cómo se cumple |
|---|---|
| Cada instalación de Windows es 100 % independiente | No hay servidor, base compartida ni sincronización. La base de trabajos está en `%LOCALAPPDATA%\UnificadorPDF\lotes\lotes.db` (carpeta **local**, no la de itinerancia). |
| SQLite **solo** para administrar los trabajos masivos y su recuperación | `sqlite3` se importa **únicamente** en `lotes_db.py` (lo comprueba una prueba). Las herramientas individuales (unir, editar, OCR de una vez…) no lo cargan ni lo usan. |
| No guardar los documentos en la base | La base guarda **metadatos**: ruta, tamaño, fecha de modificación, estado, intentos, mensaje de error, rutas de salida. Nunca contenido. |
| Herramientas actuales intactas | 6 módulos de la 3.3.1 (`motor_pdf`, `herramientas_pdf`, `herramientas2_pdf`, `editor_pdf`, `grilla_paginas`, `compilacion_pdf`) **idénticos byte a byte**. `unificador_pdf.py` solo recibe 30 líneas de enganche (la pestaña) más la versión. El motor masivo **reutiliza** `motor_pdf` mediante adaptadores; no lo copia. |
| Modular | Todo el motor masivo vive en 10 módulos `lotes_*.py`; quitar la pestaña deja el programa como la 3.3.1 (hay una prueba de independencia estática y de ejecución). |
| Local y sin internet | Ningún módulo `lotes_*` abre conexiones de red (lo comprueba una prueba de independencia). Convertir Word/Excel/PowerPoint usa LibreOffice local, como ya hacía la 3.3.1. |

## 2. Diagnóstico de partida (v3.3.1)

Qué ya soportaba trabajo múltiple y qué no (resumen; el análisis completo se entregó antes de implementar):

- **Ya soportaban varios archivos:** unir, comprimir, proteger, OCR, dividir, convertir (cada herramienta recibe una lista de rutas),
  con progreso y cancelación cooperativa (`TrabajoPDF.revisar()`), escritura segura (temporal + sustitución) y la regla de no
  sobrescribir originales.
- **No servía para miles:** los archivos se mantienen en una lista en memoria de la interfaz (una fila por archivo); el progreso es de una
  sola ejecución (se pierde al cerrar); un solo proceso (sin paralelismo); si se cierra el programa a mitad no hay forma de saber qué se
  hizo; los resultados parciales de una ejecución cancelada dependen de cada herramienta.
- **Decisión de diseño (no una medición):** el motor masivo **no reutiliza la pantalla de herramientas actual** (lista en memoria, una fila
  por archivo, un solo proceso): trabaja con carpetas y una cola en disco. **No se midió** cómo se comporta esa pantalla con miles de filas; la
  decisión se apoya en cómo está construida, no en una prueba.

## 3. Vista general

```
 Pestaña «Lotes»  (lotes_pestana.py)               ← solo interfaz; consulta cada 600 ms
        │  llama a
        ▼
 Servicio         (lotes_servicio.py)              ← API sin tkinter: analizar / crear / pausar / reanudar / cancelar / reintentar
        │
        ├─ Importador (lotes_importar.py) ─ recorre carpetas con filtros, por lotes de 500, sin cargar la lista entera
        │
        ▼
 Motor/supervisor (lotes_cola.py)                  ← UN hilo; es el único que escribe en la base
        │   │            │
        │   │            └─ Recursos (lotes_recursos.py): memoria, núcleos, admisión, Job Object de Windows
        │   └─ Base de trabajos (lotes_db.py)  SQLite WAL, synchronous=FULL, solo metadatos
        │
        ├─► Trabajador 1 ┐  procesos aparte (lotes_trabajador.py), una tarea a la vez,
        ├─► Trabajador 2 ┘  JSON por stdin/stdout; se reciclan cada N tareas
        │        └─ Operaciones (lotes_operaciones.py) → reutilizan motor_pdf (herramientas 3.3.1)
        │              escriben SOLO en una carpeta de preparación
        ▼
 Salida segura (lotes_salida.py): verificar → plan (numerar/omitir) → diario → mover sin pisar → limpiar
```

## 4. Módulos

| Módulo | Qué hace | Qué NO hace |
|---|---|---|
| `lotes_catalogo.py` | Lista de operaciones, validación de opciones y destino, mensajes. | No importa PyMuPDF ni sqlite. |
| `lotes_db.py` | Esquema, transacciones, estados de trabajos y tareas, recuperación. | Es el único que importa `sqlite3`. |
| `lotes_importar.py` | Recorre carpetas/archivos con filtros (tipo, tamaño, fechas, nombre, subcarpetas), omite temporales/ocultos/solo-nube, guarda por lotes de 500. | No abre los documentos. |
| `lotes_salida.py` | Carpeta de preparación, verificación, plan de nombres (numerar u omitir), diario, movimiento sin pisar. | Nunca sobrescribe. |
| `lotes_operaciones.py` | Adaptadores de las herramientas 3.3.1 + organizar/renombrar. | No toca los originales. |
| `lotes_recursos.py` | Memoria libre y del proceso, reparto, admisión, Job Object (Windows). | Sin `psutil`: `ctypes` en Windows, `/proc` en Linux. |
| `lotes_cola.py` | Supervisor: cola, pausa/reanudación/cancelación/reintento, recuperación, vigilancia de trabajadores. | No procesa documentos. |
| `lotes_trabajador.py` | Proceso hijo: recibe una tarea, la ejecuta, informa. | No escribe en la base. |
| `lotes_servicio.py` | Une todo para la interfaz; traduce errores a mensajes. | Sin tkinter. |
| `lotes_pestana.py` | La pestaña: formulario, tabla de trabajos, botones. Se crea **al abrir la pestaña por primera vez**. | Si el motor no arranca, solo esa pestaña avisa; el resto del programa sigue. |

## 5. Garantías sobre los originales y los resultados

1. **Los originales nunca se abren para escribir.** Se leen; las operaciones escriben en
   `<salida>\~UnificadorPDF_pendiente\t<trabajo>_<tarea>\`.
2. **Sin resultados parciales:** una tarea solo «confirma» si su resultado está completo y **verificado** (el PDF se abre y tiene páginas;
   las copias tienen el mismo tamaño). Si algo falla o se cancela, se descarta la carpeta de preparación entera.
3. **Confirmación con diario:** antes de mover, el plan (qué archivo con qué nombre final) se guarda en la base (`confirmando`). Se mueve
   con «mover sin pisar» (nunca sobrescribe; en Windows `rename`, que falla si el destino existe). Si el programa muere en medio, al volver a
   abrir se completa lo que faltaba **sin duplicar** o la tarea queda marcada `resultado_perdido` (nunca como hecha sin estarlo).
4. **Nombres repetidos:** política elegida por el usuario: numerar (`nombre (2).pdf`) u omitir. Nunca reemplazar.
5. **La salida no puede estar dentro del origen** cuando se recorren subcarpetas (se rechaza al crear el trabajo).
6. **Espacio en disco:** se comprueba antes de cada tarea; si no alcanza, esa tarea falla con un mensaje claro y el resto sigue o se pausa.

## 6. Cola persistente y estados

- **Trabajo:** `preparando → listo → en_curso ⇄ pausado → terminado | cancelado` (más `cancelando`). Un solo trabajo activo a la vez;
  los demás esperan en `listo` (el orden se conserva en la base).
- **Tarea:** `pendiente → en_curso → confirmando → ok | error | omitido | cancelado`.
- **Pausar:** deja terminar las tareas en curso y no reparte más; **Reanudar** continúa donde quedó. **Cancelar:** pide cancelar a los
  trabajadores (cooperativo, con tiempo de gracia de 8 s) y, si no obedecen, los detiene; descarta lo que estaba a medias.
  **Reintentar:** devuelve a la cola las tareas con error o canceladas.
- **Caída de un trabajador** (cierre inesperado del proceso): la tarea se reintenta (máximo 2 intentos); si vuelve a caer, queda en error
  con el motivo.
- **Tiempo máximo por tarea** (900 s por defecto): se detiene el trabajador y la tarea falla con ese motivo.

## 7. Recuperación después de un cierre inesperado

Al abrir la pestaña **por primera vez en la sesión** el servicio llama a `recuperar()`:

- las tareas que estaban `en_curso` vuelven a `pendiente` y se **descartan sus carpetas de preparación**;
- los trabajos que estaban activos quedan **en pausa** (el usuario decide si reanuda);
- las tareas `confirmando` se completan según el diario o se marcan `resultado_perdido`;
- `PRAGMA quick_check` al abrir la base; SQLite en modo WAL con `synchronous=FULL`.

**Probado** con `kill -9` real del proceso principal y de los trabajadores en Linux, y con la terminación forzada del proceso principal
(`TerminateProcess`) con el Python de Windows bajo Wine (`test_lotes_cierre_brusco.py`, `test_lotes_cola.py`).
**No probado:** corte de corriente real, vaciado real a disco y cierre forzado en Windows real (ver pendientes W-L, sección 11).

## 8. Recursos: paralelismo, memoria, CPU, disco

- **Trabajadores:** por defecto `núcleos // 2` (mínimo 1), **máximo 4** y nunca más que los núcleos. Se cambia en la pestaña.
- **Memoria:** presupuesto por defecto = 60 % de la memoria libre al abrir. Cada tarea se **admite** solo si cabe en el presupuesto
  según una **estimación** por operación (heurística; la memoria real se mide mientras trabaja). Cada trabajador tiene un **tope**
  (`presupuesto / trabajadores`, mínimo 512 MB): si lo pasa, el supervisor lo detiene y la tarea falla con el código `memoria`.
- **Reciclaje:** cada trabajador se reinicia cada 200 tareas (limita fugas lentas de memoria en bibliotecas nativas).
- **Una sola conversión de Office a la vez** (Word/Excel/PowerPoint con LibreOffice comparten perfil y no son reentrantes).
- **Windows:** los trabajadores se asignan a un *Job Object* con tope de memoria por proceso y «matar al cerrar» (si el programa muere,
  mueren los trabajadores). Comprobado **solo bajo Wine 9.0 con el Python de Windows** (`pruebas_lotes/wine_humo_job.py` y
  `wine_humo_lotes.py`): se crea el objeto; el proceso asignado figura como miembro y uno de control no; al cerrar el objeto muere el asignado
  y el de control sigue vivo; y los 2 trabajadores reales del motor, lanzados con `pythonw.exe`, figuran dentro del Job. Eso describe a Wine,
  **no a Windows**. El *tope de memoria* del Job **no se hace cumplir bajo Wine** (medido: un proceso dentro del Job reserva 600 MB con un
  tope de 200 y termina bien), así que no se pudo comprobar en ningún sitio; la defensa que sí está probada es la del supervisor, que mide
  cada trabajador y lo detiene. Todo ello figura en la lista de pendientes de Windows real (sección 11).
- **Sin cargar todo en RAM:** el importador guarda por lotes de 500; la interfaz pide a la base ventanas de tareas (no la lista entera); cada
  trabajador abre **un** documento, lo procesa y lo cierra antes de recibir otro.

## 9. Privacidad

- **Contraseñas:** nunca se guardan en la base, en la configuración ni en el registro; viven solo en la memoria del supervisor
  (`definir_secretos`). Si se cierra el programa con un trabajo de proteger/desbloquear en pausa, **al reabrirlo hay que volver a escribirlas**
  (proteger la pide dos veces). Los campos del formulario se vacían al crear el trabajo.
- **Configuración guardada:** solo operación, carpeta de salida, política de nombres, nº de trabajadores y memoria. **No** las rutas de los documentos.
- **Registros:** `%LOCALAPPDATA%\UnificadorPDF\lotes\registros\` guarda nombres de archivo y códigos de error para diagnosticar; no guarda contenido.
  *(El informe CSV/Excel con control de datos sensibles es de la Fase 3.)*
- **Dónde queda lo que se guarda:** la cola está en `%LOCALAPPDATA%\UnificadorPDF\lotes\lotes.db` (solo rutas, nombres, estados y recuentos; **nunca
  el contenido de los documentos**). Se limpia desde la pestaña («Quitar de la lista», «Quitar terminados») y el **desinstalador la borra** si en su
  pregunta eliges borrar tus datos (si eliges «No», se conserva). Esto último se comprobó con el desinstalador real bajo Wine, no en Windows real.
- **Sin telemetría, sin publicidad, sin servicios de pago.**

## 10. Rendimiento medido

**Qué es esta medición.** Lotes de PDF **sintéticos** generados por `pruebas_lotes/rendimiento/generar_lote.py` (no son documentos reales; ver su descripción),
procesados por el motor de verdad (servicio + supervisor + procesos trabajadores) con `benchmark_lotes.py`, que además **comprueba la integridad** de cada resultado.
La tabla la genera `matriz_rendimiento.py` a partir de los informes JSON (ninguna cifra se escribió a mano). Máquina: **Linux 6.18, Python 3.12.3, PyMuPDF 1.28.2,
2 núcleos, 8 GB de memoria (8.024 MB), disco virtual** («sandbox»). **No es Windows ni un equipo de oficina.** Se usaron 2 trabajadores y un
presupuesto de memoria de 3.000 MB (tope de 1.500 MB por trabajador), salvo la fila de 1 trabajador. En los lotes de 10.000 documentos se vació la caché de disco antes de procesar
(lectura «en frío»).

- **Perfil «mixto»** (100, 1.000 y 10.000 documentos): 70 % PDF digitales de 1-3 páginas, 20 % escaneos de 2-8, 8 % escaneos de 10-30 y 2 % escaneos de 40-60 páginas.
  1.000 documentos = 272,8 MB y 5.152 páginas; **10.000 documentos = 2.767,9 MB y 51.862 páginas**.
- **Perfil «ligero»** (100, 1.000 y 10.000): 85 % digitales, 12 % escaneos de 2-6 páginas y 3 % de 8-20 (10.000 documentos = 1.028,2 MB y 26.094 páginas).
- Todos repartidos en carpetas Departamento/Año/Mes.
- Operaciones: organizar (copia con plantilla), comprimir (nivel bajo), dividir (cada página), proteger (AES-256), unir en bloques (25/100/500 archivos) y reparar.
  «Tareas/s» es por tarea; en «unir» una tarea es un bloque (100 archivos → 4 tareas; 1.000 → 10; 10.000 → 20).

| Documentos | Perfil | Operación | Trab. | MB entrada | Importar (s) | Procesar (s) | Tareas/s | MB/s | CPU % | Pico proceso principal (MB) | Pico árbol de procesos (MB) | Consulta de estado media / p95 / máx. (ms) | Base (MB) | Resultado |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 100 | ligero100 | comprimir | 2 | 12.2 | 0.01 | 3.07 | 32.58 | 3.98 | 99.2 | 62.4 | 205.8 | 0.15 / 0.16 / 0.29 | 0.09 | íntegro |
| 100 | ligero100 | comprimir | 2 | 12.2 | 0.01 | 2.97 | 33.63 | 4.11 | 99.2 | 62.4 | 205.9 | 0.15 / 0.15 / 0.31 | 0.09 | íntegro |
| 100 | ligero100 | comprimir | 2 | 12.2 | 0.01 | 2.92 | 34.26 | 4.19 | 97.6 | 62.3 | 205.8 | 0.18 / 0.22 / 0.31 | 0.09 | íntegro |
| 100 | ligero100 | organizar | 2 | 12.2 | 0.0 | 0.51 | 197.48 | 24.15 | 93.2 | 62.1 | 163.6 | 0.31 / 0.31 / 0.31 | 0.09 | íntegro |
| 100 | ligero100 | organizar | 2 | 12.2 | 0.02 | 0.56 | 179.44 | 21.94 | 93.9 | 62.1 | 163.5 | 0.06 / 0.06 / 0.06 | 0.09 | íntegro |
| 100 | ligero100 | organizar | 2 | 12.2 | 0.01 | 0.56 | 179.77 | 21.98 | 98.2 | 62.2 | 163.4 | 0.48 / 0.48 / 0.48 | 0.09 | íntegro |
| 100 | mixto100 | comprimir | 2 | 20.5 | 0.01 | 5.29 | 18.92 | 3.89 | 99.1 | 62.2 | 205.8 | 0.17 / 0.22 / 0.43 | 0.09 | íntegro |
| 100 | mixto100 | comprimir | 2 | 20.5 | 0.01 | 5.18 | 19.29 | 3.96 | 99.4 | 62.3 | 205.5 | 0.28 / 0.18 / 1.37 | 0.09 | íntegro |
| 100 | mixto100 | comprimir | 2 | 20.5 | 0.02 | 5.44 | 18.38 | 3.78 | 99.6 | 62.2 | 206.2 | 0.3 / 0.22 / 1.67 | 0.09 | íntegro |
| 100 | mixto100 | dividir | 2 | 20.5 | 0.01 | 0.76 | 131.74 | 27.07 | 95.4 | 62.6 | 170.6 | 0.24 / 0.08 / 0.39 | 0.13 | íntegro |
| 100 | mixto100 | organizar | 2 | 20.5 | 0.0 | 0.56 | 178.82 | 36.74 | 92.7 | 62.0 | 163.3 | 0.66 / 0.66 / 0.66 | 0.09 | íntegro |
| 100 | mixto100 | organizar | 2 | 20.5 | 0.01 | 0.61 | 165.17 | 33.94 | 89.5 | 62.0 | 163.4 | 0.29 / 0.1 / 0.48 | 0.09 | íntegro |
| 100 | mixto100 | organizar | 2 | 20.5 | 0.01 | 0.66 | 152.32 | 31.3 | 97.0 | 61.9 | 163.2 | 0.37 / 0.33 / 0.41 | 0.09 | íntegro |
| 100 | mixto100 | proteger | 2 | 20.5 | 0.01 | 2.41 | 41.49 | 8.53 | 99.2 | 62.0 | 179.8 | 0.26 / 0.43 / 0.55 | 0.09 | íntegro |
| 100 | mixto100 | reparar | 2 | 20.5 | 0.0 | 1.36 | 73.31 | 15.06 | 98.9 | 62.0 | 184.2 | 0.35 / 0.3 / 0.64 | 0.09 | íntegro |
| 100 | mixto100 | unir | 2 | 20.5 | 0.01 | 0.2 | 19.72 | 101.29 | 82.9 | n/d | n/d | 0.33 / 0.33 / 0.33 | 0.07 | íntegro |
| 1.000 | ligero1000 | comprimir | 2 | 112.1 | 0.02 | 29.54 | 33.85 | 3.8 | 99.6 | 63.2 | 225.2 | 0.58 / 0.91 / 15.38 | 0.48 | íntegro |
| 1.000 | ligero1000 | comprimir | 2 | 112.1 | 0.02 | 27.9 | 35.84 | 4.02 | 99.7 | 63.2 | 216.8 | 0.41 / 0.78 / 4.47 | 0.48 | íntegro |
| 1.000 | ligero1000 | comprimir | 2 | 112.1 | 0.02 | 25.51 | 39.2 | 4.4 | 99.4 | 63.1 | 225.2 | 0.18 / 0.27 / 0.49 | 0.48 | íntegro |
| 1.000 | ligero1000 | organizar | 2 | 112.1 | 0.03 | 5.54 | 180.54 | 20.25 | 97.5 | 62.9 | 181.7 | 0.49 / 0.88 / 1.27 | 0.46 | íntegro |
| 1.000 | ligero1000 | organizar | 2 | 112.1 | 0.02 | 6.04 | 165.48 | 18.56 | 97.4 | 62.9 | 167.5 | 0.56 / 0.98 / 2.52 | 0.46 | íntegro |
| 1.000 | ligero1000 | organizar | 2 | 112.1 | 0.02 | 5.3 | 188.57 | 21.15 | 97.2 | 62.9 | 164.6 | 0.19 / 0.2 / 0.48 | 0.46 | íntegro |
| 1.000 | mixto1000 | comprimir | 1 | 272.8 | 0.03 | 145.5 | 6.87 | 1.88 | 51.5 | 63.2 | 135.8 | 0.22 / 0.29 / 3.01 | 0.48 | íntegro |
| 1.000 | mixto1000 | comprimir | 2 | 272.8 | 0.02 | 73.45 | 13.61 | 3.71 | 99.0 | 63.2 | 207.4 | 0.95 / 0.55 / 85.42 | 0.47 | íntegro |
| 1.000 | mixto1000 | comprimir | 2 | 272.8 | 0.02 | 72.52 | 13.79 | 3.76 | 99.5 | 63.3 | 208.3 | 0.18 / 0.27 / 0.73 | 0.47 | íntegro |
| 1.000 | mixto1000 | comprimir | 2 | 272.8 | 0.02 | 70.6 | 14.16 | 3.86 | 99.5 | 63.2 | 218.6 | 0.18 / 0.27 / 1.73 | 0.47 | íntegro |
| 1.000 | mixto1000 | dividir | 2 | 272.8 | 0.03 | 6.78 | 147.4 | 40.22 | 97.5 | 64.0 | 179.5 | 0.41 / 0.72 / 2.65 | 0.96 | íntegro |
| 1.000 | mixto1000 | organizar | 2 | 272.8 | 0.03 | 5.15 | 193.99 | 52.93 | 97.8 | 62.1 | 174.4 | 0.32 / 0.61 / 0.68 | 0.46 | íntegro |
| 1.000 | mixto1000 | organizar | 2 | 272.8 | 0.01 | 5.59 | 178.81 | 48.78 | 98.0 | 62.5 | 173.2 | 0.26 / 0.47 / 0.52 | 0.46 | íntegro |
| 1.000 | mixto1000 | organizar | 2 | 272.8 | 0.01 | 6.16 | 162.35 | 44.29 | 98.6 | 62.5 | 181.3 | 0.56 / 1.54 / 2.46 | 0.46 | íntegro |
| 1.000 | mixto1000 | proteger | 2 | 272.8 | 0.02 | 23.11 | 43.27 | 11.81 | 99.6 | 62.9 | 191.6 | 0.18 / 0.25 / 0.9 | 0.47 | íntegro |
| 1.000 | mixto1000 | reparar | 2 | 272.8 | 0.01 | 14.01 | 71.38 | 19.48 | 99.3 | 62.9 | 193.7 | 0.2 / 0.3 / 0.74 | 0.47 | íntegro |
| 1.000 | mixto1000 | unir | 2 | 272.8 | 0.02 | 0.76 | 13.15 | 358.8 | 94.8 | 62.6 | 253.8 | 0.22 / 0.12 / 0.32 | 0.3 | íntegro |
| 10.000 | ligero10000 | comprimir | 2 | 1028.2 | 0.17 | 244.28 | 40.94 | 4.21 | 99.4 | 65.4 | 247.3 | 0.86 / 1.39 / 18.82 | 4.32 | íntegro |
| 10.000 | ligero10000 | dividir | 2 | 1028.2 | 0.38 | 63.51 | 157.45 | 16.19 | 95.7 | 65.5 | 186.7 | 2.16 / 2.4 / 125.9 | 6.04 | íntegro |
| 10.000 | ligero10000 | organizar | 2 | 1028.2 | 0.38 | 52.88 | 189.1 | 19.44 | 95.5 | 65.1 | 200.7 | 1.73 / 5.05 / 34.46 | 4.18 | íntegro |
| 10.000 | ligero10000 | proteger | 2 | 1028.2 | 0.23 | 231.88 | 43.12 | 4.43 | 99.0 | 64.9 | 195.7 | 0.93 / 1.5 / 23.54 | 4.32 | íntegro |
| 10.000 | ligero10000 | reparar | 2 | 1028.2 | 0.13 | 103.53 | 96.59 | 9.93 | 97.7 | 65.0 | 204.4 | 1.84 / 3.61 / 64.84 | 4.29 | íntegro |
| 10.000 | ligero10000 | unir | 2 | 1028.2 | 0.15 | 7.09 | 2.82 | 144.99 | 86.1 | 65.9 | 286.7 | 8.19 / 0.35 / 96.52 | 2.63 | íntegro |
| 10.000 | mixto10000 | comprimir | 2 | 2767.9 | 0.14 | 734.24 | 13.62 | 3.77 | 99.6 | 65.4 | 274.8 | 0.78 / 1.01 / 20.23 | 4.3 | íntegro |
| 10.000 | mixto10000 | dividir | 2 | 2767.9 | 0.17 | 84.08 | 118.94 | 32.92 | 92.1 | 65.5 | 238.7 | 11.4 / 53.34 / 449.33 | 9.12 | íntegro |
| 10.000 | mixto10000 | organizar | 2 | 2767.9 | 0.16 | 51.93 | 192.58 | 53.3 | 92.7 | 65.1 | 185.8 | 1.4 / 3.3 / 23.45 | 4.16 | íntegro |
| 10.000 | mixto10000 | proteger | 2 | 2767.9 | 0.13 | 253.42 | 39.46 | 10.92 | 98.4 | 65.1 | 226.8 | 1.84 / 4.03 / 44.16 | 4.29 | íntegro |
| 10.000 | mixto10000 | reparar | 2 | 2767.9 | 0.15 | 158.79 | 62.97 | 17.43 | 97.6 | 65.1 | 209.2 | 1.19 / 3.07 / 43.71 | 4.27 | íntegro |
| 10.000 | mixto10000 | unir | 2 | 2767.9 | 0.13 | 14.52 | 1.38 | 190.69 | 74.1 | 66.1 | 390.4 | 18.02 / 75.46 / 167.81 | 2.61 | íntegro |

**Lectura de la tabla (solo lo que ella muestra):**

1. **Los 45 informes (16 de 100, 17 de 1.000 y 12 de 10.000 documentos) pasaron la comprobación de integridad:** todas las tareas terminaron «ok»,
   los originales tienen la misma huella SHA-256 antes y después, cada resultado existe, se abre y la suma de páginas de salida coincide con la de entrada (en «organizar», cada copia es idéntica
   al original), no queda carpeta de preparación y la base pasa `integrity_check`.
2. **Memoria del proceso principal:** 61,9-62,6 MB con 100 documentos, 62,1-64,0 MB con 1.000 y 64,9-66,1 MB con 10.000: **crece unos 3-4 MB mientras los documentos se multiplican por 100.**
   Es la memoria del proceso que aloja el motor (intérprete incluido), no la de la aplicación completa con su interfaz.
3. **Árbol completo de procesos** (principal + trabajadores + Ghostscript): pico de 135,8 a 390,4 MB en todas las mediciones; el máximo (390,4 MB, de los cuales un
   trabajador 165,8 MB) es «unir» con bloques de 500 archivos (≈138 MB de PDF por bloque). La memoria libre de la máquina nunca bajó de 6.794 MB.
4. **Paralelismo:** comprimir 1.000 documentos mixtos con 1 trabajador tardó 145,5 s (CPU 51,5 %) y con 2 trabajadores
   70,6-73,5 s (CPU 99,0-99,5 %): **≈2 veces más rápido** en esta máquina de 2 núcleos.
   No se midió el escalado con 3-4 trabajadores (la máquina no tiene tantos núcleos).
5. **10.000 documentos mixtos (2.767 MB):** organizar 51,9 s · unir en 20 bloques 14,5 s · dividir 84,1 s ·
   reparar 158,8 s · proteger 253,4 s · comprimir 734,2 s (≈12,2 min).
   **10.000 documentos ligeros (1.028 MB):** organizar 52,9 s · unir 7,1 s · dividir 63,5 s ·
   reparar 103,5 s · proteger 231,9 s · comprimir 244,3 s.
   Una sola ejecución de cada una. Cada trabajador se reinició cada 200 tareas (49 reinicios por medición), sin trabajadores reemplazados por fallos ni errores internos del supervisor.
6. **La importación de 10.000 archivos tardó 0,13-0,38 s** (solo metadatos; no abre los documentos). La **base de trabajos pesa
   2,6-9,1 MB con 10.000 archivos importados** (≈0,3-1,0 KB por archivo; la de «dividir» es la mayor porque anota 51.862 salidas):
   guarda metadatos, no documentos.
7. **Consulta de estado como la hace la interfaz** (la pestaña pide el resumen cada 0,6 s, en el hilo de la pantalla): con 10.000 documentos la media fue de 0,8-18,0 ms
   y el máximo de 449,3 ms (en «dividir» de 10.000 mixtos, con los dos núcleos saturados; su p95 fue de 53,3 ms).
   **Es una limitación real:** la pantalla puede dar un tirón de casi medio segundo de vez en cuando mientras se procesa un lote grande en un equipo de 2 núcleos. No se bloquea, pero no es fluida al 100 %.
   Mejora prevista: consultar en un hilo aparte (Fase 4). No se midió con otra cantidad de trabajadores ni con la pantalla real abierta.
8. **«Comprimir» casi no redujo el tamaño** (0,6-0,7 %): los escaneos sintéticos ya son JPEG. Esa fila mide **tiempo**, no capacidad de ahorro; con papel real el resultado cambia.
   «Dividir» **aumenta** el tamaño total (4.678 MB de salida para 2.767 MB de entrada en el lote mixto de 10.000: cada página suelta lleva sus propios recursos);
   hay que prever espacio libre en el disco de salida.
9. **Dispersión (máximo menos mínimo, sobre el mínimo, entre las 3 repeticiones):** «comprimir» 5,0 % (100 mixtos), 5,1 % (100 ligeros), 4,0 % (1.000 mixtos) y 15,8 % (1.000 ligeros);
   «organizar» (copia, limitada por el disco virtual) varió **más**: 1.000 documentos mixtos tardaron entre 3,5 y 6,2 s en 7 ejecuciones distintas. Los tiempos cortos (unos segundos) tienen poca precisión.

**10.1 Re-medición con el código final (hecha después de la tabla).** La tabla de arriba se midió **antes** de tres cambios del código: se activó
`secure_delete` en la base de trabajos (para que las rutas borradas no queden legibles en el archivo), se corrigió la lectura de memoria de un proceso ya
terminado en Windows (`lotes_recursos.py`) y subió la versión a 4.0.0. Para no dar por buena una cifra que ya no describe el código entregado, se **volvió a medir**
con el código final (compilación `89896c0f3544`). Los `.py` no se modificaron durante las mediciones: antes de empezar se anotaron las huellas de los tres archivos tocados en las últimas rondas (`resultados/rendimiento/bench_remedida_md5_antes.txt`) y, al terminar, **todos** los `.py` del árbol de desarrollo seguían siendo idénticos byte a byte (`cmp`) a los del paquete con el que se compiló el .exe.
Mismos datos, mismo equipo, mismos ajustes (2 trabajadores, 3.000 MB). **Qué se volvió a medir:** la matriz completa de 100 y 1.000 documentos (33 informes), 3 repeticiones
extra de «dividir» 1.000 mixtos y, a 10.000 documentos, «organizar» (ligero y mixto), «dividir» (mixto) y «unir» (mixto), **con la caché de disco vaciada, como la primera vez**
(también se guardaron esas cuatro en «caliente» —sin vaciar la caché— y se ven en el JSON con el sufijo `_cacheCALIENTE`: no son comparables con la primera medición; «unir» de 10.000 mixtos tardó 9,8 s
en caliente frente a 14,8 s en frío, es decir, la caché importa). **Lo que NO se volvió a medir** y, por tanto, sigue siendo cifra del código anterior: comprimir, proteger y reparar a 10.000, y dividir/unir de 10.000 ligeros.

| Medición (segundos de procesamiento) | Primera | Con el código final |
|---|---|---|
| comprimir ligero 100 (3 rep.) | 3,1 / 2,9 / 3,0 | 3,2 / 3,0 / 3,0 |
| comprimir mixto 100 (3 rep.) | 5,2 / 5,3 / 5,4 | 5,3 / 5,6 / 5,9 |
| organizar mixto 100 (3 rep.) | 0,6 / 0,6 / 0,7 | 0,5 / 0,5 / 0,6 |
| proteger mixto 100 | 2,4 | 2,6 |
| comprimir ligero 1.000 (3 rep.) | 29,5 / 25,5 / 27,9 | 27,3 / 28,7 / 26,2 |
| comprimir mixto 1.000, 2 trabajadores (3 rep.) | 72,5 / 73,5 / 70,6 | 74,5 / 72,5 / 73,8 |
| comprimir mixto 1.000, 1 trabajador | 145,5 | 146,4 |
| organizar mixto 1.000 (3 rep.) | 5,2 / 6,2 / 5,6 | 4,0 / 4,7 / 5,9 |
| organizar ligero 1.000 (3 rep.) | 5,5 / 5,3 / 6,0 | 4,4 / 5,4 / 4,2 |
| dividir mixto 1.000 | 6,8 | 6,3 / 8,0 / 9,8 / 8,9 (4 ejec.) |
| proteger mixto 1.000 | 23,1 | 25,4 |
| reparar mixto 1.000 | 14,0 | 15,1 |
| unir mixto 1.000 | 0,8 | 0,9 |
| organizar ligero 10.000 (en frío) | 52,9 | 46,8 |
| organizar mixto 10.000 (en frío) | 51,9 | 53,4 |
| dividir mixto 10.000 (en frío) | 84,1 | 83,1 |
| unir mixto 10.000 (en frío) | 14,5 | 14,8 |

**Lectura (solo lo que muestra):** las 44 mediciones nuevas (40 comparables y 4 en caliente) terminaron todas «ok» y pasaron la misma comprobación de integridad (originales intactos, resultados que se abren,
páginas que suman, sin carpeta de preparación). Las operaciones largas (comprimir, proteger, reparar, dividir) quedan **dentro de la variación entre ejecuciones del mismo código**
(≈±10 %); no hay una pérdida de velocidad atribuible a `secure_delete`, pero **tampoco se puede aislar su costo** con estas mediciones: la base pesa ≤ 9,1 MB y el tiempo lo dominan los trabajadores.
La dispersión es grande en las operaciones cortas: «dividir» 1.000 mixtos dio 6,3-9,8 s con el mismo código (la primera cifra, 6,8 s, cae dentro de ese rango). Memoria: pico del proceso principal 62,6-66,6 MB
y del árbol de procesos 136,9-398,5 MB, como antes. **El tirón de la consulta de estado sigue existiendo:** máximo de 286 ms («organizar» 10.000 mixtos, en frío) y 210 ms («dividir» 10.000 mixtos);
la primera medición dio 449 ms, otra ejecución del mismo código dio menos: es una cola larga y variable, no una cifra fija.

**Lo que NO se midió (y por tanto no se afirma):** OCR sobre lotes (solo se probó que una operación de OCR de punta a punta funciona); convertir Word/Excel/PowerPoint/imágenes en lote;
«quitar contraseña» en lote; más de 10.000 documentos; documentos reales; ningún dato en Windows; discos mecánicos, USB o de red; equipos con menos de 8 GB o con más de 2 núcleos.
**No se afirma, por tanto, ninguna capacidad fuera de lo que muestra la tabla.** Para medir en su equipo:
`python pruebas_lotes\rendimiento\matriz_rendimiento.py --trabajo <carpeta> --resultados <carpeta>` (≈1 hora y ≈8 GB libres para la matriz completa).

## 11. Limitaciones conocidas

**Windows**
- Rutas de más de 260 caracteres, carpetas de red (UNC), discos USB y OneDrive «solo en la nube» **no están probados en Windows real**.
  El importador **omite** los archivos «solo en la nube» (para no descargarlos sin que el usuario lo pida) y lo informa.
- Antivirus o programas que tengan un archivo abierto (por ejemplo, Excel) pueden bloquear la lectura: esa tarea falla con un mensaje y se puede reintentar.
- Mover resultados es atómico **dentro del mismo volumen**; la carpeta de preparación se crea dentro de la carpeta de salida para que sea el mismo volumen.

**Pendiente de comprobar en Windows real (lista W-L).** Todo lo medido y probado en esta fase se hizo en Linux y en Wine 9.0; Wine imita Windows,
no lo es. Hasta que se haga esto no se puede afirmar que funciona en Windows:

| Id | Qué falta comprobar |
|---|---|
| W-L1 | *Job Object* real: pertenencia, «matar al cerrar» y que el tope de memoria se haga cumplir. |
| W-L2 | Que la aplicación **instalada** (Python embebido + carpeta del programa) lance los trabajadores con `pythonw.exe` sin ventana de consola. |
| W-L3 | Rutas largas (>260), carpetas de red (UNC), discos USB, OneDrive «solo en la nube». |
| W-L4 | Antivirus y archivos bloqueados por otro programa. |
| W-L5 | Rendimiento: los tiempos de la sección 10 son de un entorno Linux/Wine de 2 núcleos y 8 GB. |
| W-L6 | Conversión por lotes de Word/Excel/PowerPoint con el LibreOffice instalado (de uno en uno). |
| W-L7 | Cierre brusco real (`TerminateProcess` sí se probó bajo Wine; un corte de luz y el vaciado real a disco **no**). |
| W-L8 | Enlaces simbólicos y *uniones* (`mklink /J`): Wine no los lista ni los crea; sus pruebas se saltan allí (la de uniones **nunca se ejecutó hasta el final**). |
| W-L9 | Fluidez de la ventana con 10 000 documentos: en la prueba, con los 2 núcleos saturados, la lectura periódica del estado llegó a tardar 449 ms (en la re-medición con el código final, 286 ms como máximo). |
| W-L10 | Desinstalar en Windows real eligiendo «borrar mis datos»: debe borrar también `%LOCALAPPDATA%\UnificadorPDF\lotes` (la base de trabajos) y no tocar ningún documento. Bajo Wine pasó (52 ✓ / 0 ✗); en Windows real no se ha hecho. |
| W-L11 | Recorrido manual de la pestaña «6 · Lotes» en la aplicación **instalada** en Windows 10/11: agregar una carpeta, analizar, crear el trabajo con «▶ Crear y empezar trabajo», pausar, reanudar, cancelar, cerrar la aplicación a la fuerza y reabrirla (el trabajo debe recuperarse). Las pruebas automáticas llaman a los métodos de la pestaña y leen el texto del botón inferior; **ninguna hace clic real**. |

**Office / LibreOffice**
- Convertir Word, Excel y PowerPoint depende de **LibreOffice** instalado (el programa no incluye Office ni lo usa). Los documentos de Office se
  convierten **de uno en uno** (no se paralelizan). Un archivo con macros, protegido con contraseña, o que LibreOffice no abra, falla con mensaje claro.
- La fidelidad de la conversión depende de LibreOffice (tipografías, tablas complejas); no es idéntica a la de Microsoft Office.

**OCR**
- Es lo más lento y lo que más memoria usa (≈450 MB por trabajador como base, estimada). Con 2 trabajadores en un equipo de 8 GB cabe, pero **no se midió
  OCR sobre miles de documentos**; solo se probó que una operación de OCR de punta a punta funciona y deja el texto buscable.
- La calidad depende de la imagen (resolución, inclinación, manchas) y del idioma elegido.

**Hardware**
- Los tiempos de la sección 10 son de una máquina de pruebas de 2 núcleos y 8 GB con disco virtual; **en otro equipo serán distintos**. Con disco duro
  mecánico o de red, copiar y leer serán más lentos; con más núcleos, comprimir/proteger escalan hasta el máximo de 4 trabajadores.
- Hace falta espacio libre en el disco de salida de, como mínimo, el tamaño de los resultados **más** el de la carpeta de preparación de las tareas en curso.

## 12. Lo que NO está en la Fase 1 (plan)

| Fase | Contenido | Estado |
|---|---|---|
| 1 | Importación masiva, colas persistentes, recuperación, procesamiento por lotes (esta entrega) | Hecha y verificada en Linux/Wine |
| 2 | Agrupación por reglas (nombre, carpeta, fecha); extracción fiable de proveedor/cliente solo cuando sea comprobable | Plan |
| 3 | Duplicados por hash (sin borrar nada), informes CSV/Excel sin datos sensibles innecesarios | Plan |
| 4 | Centro de procesamiento completo (detalle por documento, acciones por lote) | Plan (la pestaña actual es la base) |
| 5 | Modo offline verificable, controles de privacidad, temas (lo que pedía la v3.4) | Plan |

## 13. Cómo se verificó y qué se encontró

**Qué se ejecutó sobre la compilación final (`89896c0f3544`) y con qué resultado** (los registros están en `evidencias/` de la entrega):

| Qué | Dónde | Resultado |
|---|---|---|
| Pruebas del motor masivo (`pruebas_lotes/`, 15 archivos) | Linux, Python 3.12 | **239 pruebas, OK** (2 omitidas, con motivo escrito: la de uniones de Windows y la del tope de memoria del *Job Object*, que solo existen en Windows) |
| Las mismas | Python de Windows bajo Wine, carpeta de desarrollo | **239, OK** (4 omitidas, con motivo escrito: enlaces simbólicos y uniones —Wine no los lista ni los crea—, el tope de memoria del *Job Object* —Wine no lo hace cumplir— y una comprobación que solo tiene sentido en Linux) |
| Las mismas | Python incluido, **sobre la instalación hecha por el .exe final** (bajo Wine) | **239, OK** (en la primera pasada, la prueba de OCR se omitió por un error mío de ruta; se corrigió la prueba y se repitió: 23/23 sin omitir) |
| Pruebas anteriores a la Fase 1 (regresión: calidad, seguridad, integridad, cancelar, OCR, interfaz…) | Linux | **781 ✓ / 0 ✗** |
| Las mismas | Sobre la instalación del .exe final, Wine | **783 ✓ / 0 ✗** |
| Instalador/desinstalador con el .exe de pruebas (mismo `.nsi`) | Wine | **52 ✓ / 0 ✗** (antes de corregir el `.nsi`: 50 ✓ / 2 ✗, ver abajo) |
| Arranque de la aplicación instalada (humo) y verificación del contenido del .exe | Wine / Linux | OK; 5.116 archivos, todos con la huella esperada |
| Reconstruir el paquete otra vez | Linux | **el mismo .exe, byte a byte** (SHA-256 `daad0558…1ce7`) |

Además: pruebas con `-W error`, `kill` real del proceso del motor (y `TerminateProcess` bajo Wine), mutaciones del código para comprobar que las pruebas detectan fallos,
y las pruebas de escala de memoria (`test_lotes_memoria_escala.py`), que **se escribieron después del código** y no antes.

**Hallazgos durante la verificación (todos corregidos salvo los marcados):**
1. Una medición de 100 documentos reveló que **Organizar/renombrar fallaba con todos los archivos** por el camino completo: el supervisor no enviaba al trabajador la fecha de cada archivo.
   Las pruebas por capas no lo veían (le daban la fecha a mano). Se corrigió con pruebas de punta a punta de las 9 operaciones (`test_lotes_operaciones_reales.py`), escritas **antes** de la corrección y comprobadas en rojo.
2. Mi ayudante de pruebas `proceso_vivo` solo funcionaba en Linux; en Windows las comprobaciones de «no quedó ningún proceso huérfano» **no comprobaban nada**. Lo descubrió Wine; se arregló con prueba (roja → verde).
3. Error de producto: `memoria_proceso_mb` devolvía 0,0 MB para un proceso ya terminado en Windows (en vez de «desconocido»). Corregido con `GetExitCodeProcess`.
4. El desinstalador no borraba la carpeta `lotes` (la base de trabajos) cuando el usuario elegía borrar sus datos. Se probó en rojo y se corrigió en el `.nsi`.
5. La base de trabajos conservaba legibles las rutas ya borradas (páginas libres de SQLite). Se activó `secure_delete` (rojo → verde) y hay dos pruebas de privacidad.
6. Mi propia afirmación de que «el *Job Object* no se puede verificar» era falsa: faltaba el permiso de consulta (0x0400) en mi prueba. Corregida; la comprobación real (pertenencia y «matar al cerrar») pasa en Wine. Lo que Wine **no** hace es hacer cumplir el tope de memoria del *Job*, y esa prueba se omite allí.
7. Un error mío de «alarma falsa»: durante la verificación concluí que la pestaña no tenía botón de crear trabajo (había buscado solo en `lotes_pestana.py`); el botón existe (`btn_accion`, pestaña de índice 5, en `unificador_pdf.py`) y ya lo había comunicado al usuario. Las pruebas automáticas **leen su texto, pero no hacen clic** en él: las de interfaz llaman a los métodos de la pestaña.
8. **No corregido / abierto:** el filtro por fecha de **creación** existe en el importador (`creado_desde`/`creado_hasta`) pero la pantalla solo ofrece fecha de **modificación**; la lectura periódica del estado puede tardar hasta ≈0,3-0,45 s con los dos núcleos saturados (sección 10).

**Honestidad del proceso:** la clase de interfaz (`PestanaLotes`) y las pruebas de escala de memoria se escribieron **antes de sus pruebas / después del código** (no siguieron «prueba primero»);
se compensó con pruebas posteriores y análisis de mutantes, pero conviene saberlo. El número de versión **4.0.0** es una decisión provisional mía (salto desde la 3.3.1 por añadir un motor nuevo); si prefieres otra numeración, es un cambio de una línea.
Las cifras de rendimiento son de un entorno Linux/Wine de 2 núcleos y 8 GB (sección 10), con una re-medición con el código final (10.1).
