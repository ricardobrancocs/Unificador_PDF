# Diseño 4.2.1 — refuerzo del módulo de recuperación

Alcance: privacidad, estabilidad y procesamiento local. **No** incluye actualizaciones centralizadas ni
sincronización entre computadoras (siguen sin empezarse). Cada equipo conserva su propio almacén y sus propias
bases SQLite de Lotes.

## Qué se encontró en 4.2.0 (hechos del código, no suposiciones)

| Hallazgo | Dónde |
|---|---|
| Si una copia de seguridad falla, solo queda una línea en el registro técnico (y solo en «grande»/«error»). Si el editor no puede guardar el trabajo sin guardar, no se avisa a nadie. | `motor_pdf._copia_previa`, `recuperacion_pdf.guardar_trabajo` |
| Si la copia falla, la operación siempre continúa. No hay forma de elegir otra cosa. | `motor_pdf.reemplazar_archivo` |
| Los archivos y carpetas del almacén se crean con los permisos por defecto del sistema (en Linux, legibles por otros usuarios). | `open(..., "wb")`, `os.makedirs` |
| Un cierre brusco entre `mkstemp` y `os.replace` deja `.xxxx.tmp` con rutas/ediciones **para siempre**: nada los limpia (solo se limpian los `.tmp-<id>` de copias). | `_escribir_json_atomico` |
| Restaurar crea `.restaurando-*.tmp` en la carpeta del documento; un cierre brusco lo deja allí con una copia completa. | `_copiar_atomico` |
| `meta.json`, `recientes.json` y `trabajo/*.json` guardan rutas completas en texto (hace falta para restaurar). | formato del almacén |
| Censurar/Tapar no guardan copia **de lo que reemplazan**, pero las copias hechas antes por otras operaciones sobre el mismo archivo siguen en el almacén con el contenido que se quería eliminar. | `sin_copia_de_seguridad` |
| `max_mb_archivo` (300) existe en el almacén pero no se puede cambiar desde la interfaz. | `AJUSTES_INICIALES` |
| La interfaz marca DPI-aware (`SetProcessDpiAwareness(1)`) pero usa píxeles fijos: `minsize(900, 600)`, alto de fila 26 px, tamaño inicial. A 125 %/150 % el contenido útil se reduce. | `unificador_pdf.py` |
| Lotes no usa el almacén de copias y **no guarda contraseñas** en SQLite (`CLAVES_SECRETAS`). | `lotes_db.py` |
| El almacén es de archivos JSON, no SQLite. SQLite solo es Lotes. Ambos se conservan tal cual. | — |
| Línea base medida (Linux 2 CPU/8 GB): 1.000 copias 1,3 s; 10.000 copias 52,8 s (5,3 ms/copia); listar 10.000 copias 0,18 s. | `/tmp/base_escala.py` |

## Decisiones (son mías; se pueden corregir)

1. **Número de versión 4.2.1.** Es un refuerzo, sin pestañas nuevas. 4.3.0 queda reservada y sin empezar.
2. **Si falla la copia previa** hay un ajuste `si_falla_copia` con tres valores:
   - `continuar` (por defecto, mantiene el comportamiento de 4.2.0 pero **ahora con aviso visible**),
   - `preguntar` (una sola pregunta por operación, no por archivo),
   - `detener` (el archivo original queda intacto y esa operación sobre ese archivo se cancela con un mensaje claro).
   Aplica a lo que usa `reemplazar_archivo` (Unir, Herramientas, Editor…). Con `preguntar` y sin nadie delante
   (sin interfaz) se comporta como `detener`. Censurar/Tapar no hacen copia por diseño, así que no les afecta.
3. **Avisos visibles**: al terminar la operación, un solo cuadro con los archivos afectados y el motivo; un
   aviso que se queda en «7 · Recientes» hasta cerrarlo; el trabajo sin guardar que no se pudo guardar también
   avisa (una vez por sesión). Los fallos se guardan **solo en memoria** de la sesión (no se escriben rutas nuevas
   a disco por el hecho de fallar).
4. **Confidencialidad, sin cifrado propio**:
   - Linux/macOS: carpeta 0700 y archivos 0600, y se corrigen si estaban abiertos.
   - Windows: se confía en la ACL de `%LOCALAPPDATA%` (solo el usuario, SYSTEM y administradores). No se puede
     comprobar en Wine → queda como **pendiente en Windows real**.
   - Se limpian los temporales huérfanos (`.xxxx.tmp` dentro del almacén y `.restaurando-*.tmp` fuera, con un
     diario de temporales).
   - Se revisa dónde está la carpeta: red (UNC), carpetas sincronizadas con la nube (heurística por nombre) o
     permisos abiertos → aviso.
   - Las rutas completas se siguen guardando (sin ellas no se puede restaurar). Se pueden borrar todas con
     «Borrar todos los datos de recuperación».
   - Se recomienda cifrado de disco del sistema (BitLocker / LUKS) para quien lo necesite; el programa no
     promete borrado seguro (en SSD y sistemas con registro no se puede garantizar).
5. **Censurar/Tapar**: se mantiene que no guardan copia. Nuevo: al terminar, se **marcan** las copias anteriores
   del mismo archivo (`anterior_a_censura`), se avisa de que existen y se ofrece borrarlas **con tu confirmación**
   (nunca solas). Restaurar una copia marcada pide confirmación. Se añade una verificación que recorre todo el
   almacén (copias, trabajo sin guardar, temporales) y comprueba que el texto censurado no aparece en ningún lado
   salvo en las copias previas ya avisadas.
6. **Límite por documento**: `max_mb_archivo` se edita en Ajustes; cada documento de la lista muestra si supera el
   límite; un panel «Condiciones de recuperación» dice con palabras claras qué se respalda y qué no.
7. **Pantallas pequeñas/escala**: el factor de escala se deduce de `tk scaling`; `minsize`, tamaño inicial y alto
   de fila se escalan; el contenido de «7 · Recientes» pasa a ser desplazable si no cabe. Se prueba con
   `tk scaling` 1,25 y 1,5 en Linux y con LogPixels 120/144 en Wine (Wine ≠ Windows real).
8. **Volumen**: pruebas integradas con 1.000 y 10.000 documentos reales (PDF generados), con copias, historial
   (tope `max_recientes` = 1.000 como máximo permitido), cola Lotes en SQLite, trabajo sin guardar, cierres con
   `kill -9` a mitad de escritura y límites de espacio (tmpfs pequeño / ENOSPC).

## Qué NO se hace
- Cifrado propio, claves, ofuscación.
- Telemetría, red, nube, sincronización, actualizaciones centralizadas.
- Tocar el esquema SQLite de Lotes.
- Borrar nada del usuario sin pedirle confirmación.

## Estado al terminar (implementado y comprobado en Linux; pendiente en Windows real)

| # | Pedido | Estado | Dónde se comprueba |
|---|---|---|---|
| 1 | Avisos visibles si falla la copia | **Implementado** (cuadro al terminar, bloque «⚠ En esta sesión» en Recientes, aviso único del trabajo sin guardar) | `test_fallos_y_politica`, `test_avisos_gui` |
| 2 | Continuar o no si no se guardó la versión anterior | **Implementado** (`si_falla_copia`: continuar / preguntar / detener; sin respuesta en 15 min → detener) | `test_fallos_y_politica`, `test_avisos_gui`, `pruebas_volumen/espacio.py` |
| 3 | Confidencialidad (sin cifrado propio) | **Implementado** en Linux (0700/0600, temporales huérfanos, diario, panel «Privacidad», borrar todo). **En Windows: pendiente** (ACL no comprobable en Wine) | `test_privacidad`, `test_almacen`, `pruebas_volumen/cierre_inesperado.py` |
| 4 | Censurar/Tapar | **Implementado** (sin copia propia; marca, avisa y ofrece borrar las previas; auditoría del almacén) | `test_censura_respaldos`, `test_avisos_gui` |
| 5 | Límite por documento y condiciones | **Implementado** (`max_mb_archivo` editable; panel «Condiciones de recuperación») | `test_condiciones`, `test_ajustes_gui` |
| 6 | Recientes en pantallas pequeñas y 125 %/150 % | **Implementado** y medido en Linux con Tk a 96–192 ppp. **En Windows real: pendiente** | `test_escala_pantalla`, `test_escala_gui`, `test_maquetacion_gui` |
| 7 | Pruebas con 1 000 y 10 000 documentos | **Hechas** en Linux 2 CPU/8 GB (historial, copias, trabajo sin guardar, restaurar, cola Lotes SQLite, `kill -9`, disco lleno) | `pruebas_volumen/` |
| 8 | Conservar funciones, SQLite local, independencia | **Conservado** (suite antigua idéntica a la 4.2.0; sin tocar `lotes_db.py`; nada sincroniza ni usa red) | regresión completa |

Diferencias frente al diseño inicial (decididas durante el trabajo):
- El contenedor desplazable de «7 · Recientes» necesitó un ancho inicial fijo y un «disyuntor» en los textos que se reajustan; sin ellos podía oscilar sin fin (ver CHANGELOG).
- El mantenimiento al abrir el programa corre en un hilo aparte (no en la ventana).
- Restaurar ya no recorre toda la carpeta para aplicar el límite: solo aplica la regla a la copia que agregó.
