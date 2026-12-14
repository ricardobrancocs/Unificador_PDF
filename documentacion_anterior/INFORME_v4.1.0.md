# Informe de la versión 4.1.0 — Linux (.deb) y marca de agua «Debajo» (26-nov-2026)

**Estado:** el paquete `.deb` para Linux y el `.exe` de Windows están construidos y verificados **en Linux y con Wine 9.0**. Nada se ejecutó en un
Windows real ni en un escritorio Linux real. Todas las cifras son de un entorno Linux de 2 CPU y 8 GB (Ubuntu 24.04, pantalla virtual Xvfb).

## 1. Qué se entrega

| Archivo | Para qué | SHA-256 |
|---|---|---|
| `unificador-pdf_4.1.0_amd64.deb` (186 344 984 bytes) | Linux: Ubuntu 24.04+, Debian 13+, Mint (solo amd64) | `e2c53a0706c7bc7b10b7f5fa1311f77d98a826c250859f2f28f65b5d48c8bbff` |
| `UnificadorPDF_4.1.0.exe` (115 385 302 bytes; compilación `4eb299b4c60e`) | Windows 10/11 de 64 bits | `afdf8a67294fe2a0988d9f4801f4ce8b48572a5d7fa5481e46b6b9c5b752ffbe` |
| `UnificadorPDF_4.1.0_codigo_informes_evidencias.zip` | código, documentos, pruebas y registros de esta verificación | en `SHA256SUMS_4.1.0.txt` |

El `.exe` de la 4.0.0 que ya tenías (`daad0558…`) **no se tocó** y sigue sin el arreglo de la marca «Debajo».

## 2. Qué cambió respecto a la 4.0.0

- **Linux:** paquete `.deb` con su propio Python 3.12.12 y las mismas 17 bibliotecas, en las mismas versiones, que el `.exe` (comprobado). Detalle y diferencias con Windows: `CHANGELOG.md` y `linux/plantillas/LEEME_LINUX.txt`.
- **Marca de agua «Debajo»** (también en Windows): ya no queda tapada por fondos blancos, escaneos o celdas rellenas. Causa comprobada, pruebas y mediciones en
  `documentacion_anterior/INFORME_marca_debajo_calidad_2026-11-26.md` (entregado antes) y resumidas en `CHANGELOG.md`.
- **Código:** 6 módulos cambian (`editor_pdf`, `grilla_paginas`, `herramientas2_pdf`, `herramientas_pdf`, `lotes_recursos`, `unificador_pdf`) y 1 es nuevo (`plataforma`); los otros 11 son idénticos byte a byte a la 4.0.0 (comparado con `cmp`).
  En Windows, `plataforma.py` devuelve lo mismo que hacía el código antes; el único cambio visible fuera de la marca es que la línea de ayuda de la pestaña 1 baja a una segunda línea si no cabe.

## 3. Decisiones mías que conviene que revises

1. **Número de versión 4.1.0** (no 4.0.1 ni 5.0): añadir un sistema operativo es una función nueva y la 4.0.0 ya es un `.exe` entregado con otro contenido. Cambiarlo es una línea.
2. **El paquete usa el Tcl/Tk de la distribución** (`libtcl8.6`, `libtk8.6` ≥ 8.6.14), no el del Python empaquetado. Ese Tk se compila sin Xft/fontconfig: no veía las letras instaladas, los símbolos salían como «\uXXXX»
   y, al activar arrastrar-y-soltar, el programa se cerraba al abrir. No lo detectaba la inspección del paquete; lo vi **instalándolo y mirándolo**, y por eso existe `test_arranque_deb.py`.
3. **Mantenedor del paquete:** valor neutro `Unificador PDF <unificador-pdf@invalid>` (en `linux/plantillas/control.in`). Ponle tu nombre o correo si lo vas a publicar.
4. **Licencias:** PyMuPDF y pymupdf4llm son AGPL-3.0; el código va como `.py` legible dentro del paquete. Está anotado en los documentos del paquete; **no es una revisión legal**.
5. **LibreOffice es «recomendado», no obligatorio** en Linux: sin él se usa la conversión básica (comprobado con un Word real en un Ubuntu limpio).
6. **Wayland puro:** arrastrar-y-soltar necesita X11 o XWayland; si no está, el programa lo dice y quedan los botones.
7. **Solo amd64.** No hay paquete para arm64.

## 4. Verificación del paquete Linux (.deb)

Todo con el `.deb` final (`e2c53a07…`), instalado con `apt`. Registros en `resultados/deb/` y `resultados/linux_deb_instalado/`.

| Comprobación | Resultado |
|---|---|
| Instalar con `apt` en un **Ubuntu 24.04 mínimo y limpio** (`debootstrap`, solo el repositorio `main`) | resuelve todas las dependencias; `dpkg --audit` y `dpkg -V` vacíos |
| `ldd` de las 64 bibliotecas y programas ELF del paquete en ese sistema limpio | **0 con bibliotecas que faltan** |
| Inspección del paquete (`test_paquete_deb.py`) | 20 de 20 |
| Arranque del programa instalado (`test_arranque_deb.py`: ventana, sigue vivo, sin errores, clase de ventana = menú, carpeta de configuración, fuentes, tkdnd) | 7 de 7 en el sandbox (104 familias de letra) **y** 7 de 7 en el Ubuntu limpio (14 familias) |
| Suite Linux (`pruebas_linux`, con `-W error -X dev`), incluye arrastrar-y-soltar real con el ratón simulado entre dos ventanas (nombres con espacios, ñ y «%») | 56 de 56, salida sin avisos |
| Lotes con el código instalado y el Ghostscript real del sistema (10.02.1) | 239 OK (2 omitidas: son de Windows) |
| Marca «Debajo» (`pruebas_marca`) | 20 OK |
| Pruebas antiguas contra el código instalado | **782 ✓ / 0 ✗** (630 de calidad + 152 de interfaz) |
| Word → PDF → Word con LibreOffice del sistema | 438 de 438 palabras en su sitio |
| Word → PDF **sin** LibreOffice (Ubuntu limpio) | convierte con el método «básico»; texto con tildes y ñ correcto (comprobado con la construcción anterior del paquete, idéntica a la final salvo el CHANGELOG) |
| `apt remove` y `apt purge` | no dejan nada del paquete y **no tocan** `~/.config/UnificadorPDF` ni `~/.local/share/UnificadorPDF` |
| Archivo `.desktop` | `desktop-file-validate` sin una sola línea de salida |

### Defectos míos que encontré (y corregí) durante la verificación
- Las pruebas «de paquete» daban verde con un programa que **no abría** (el Tk sin Xft, punto 2 de arriba).
- Dos dependencias (`libcrypt1`, `zlib1g`) se me escapaban porque mi filtro de medición ignoraba `/usr/local/lib`; ahora las dependencias se **derivan de `ldd`** y una prueba lo comprueba.
- Mi prueba de «familias de letra» comparaba con un número (60), válido solo en un escritorio con muchas fuentes; falló en el Ubuntu mínimo (14). La cambié por «el Tk ve todas las que ve fontconfig»,
  comprobé en rojo que falla con el Tk sin Xft (no ve 104 familias) y luego descubrí que `fc-list` escapa los guiones («Unifont\-JP»); usa ahora un formato sin escapes. 104 = 104 en el sandbox, 14 = 14 en el limpio.
- Dos veces un resultado «verde» no lo era: una prueba de `purge` que se ejecutó sobre un paquete ya quitado, y una corrida en el Ubuntu limpio con las 7 pruebas **omitidas** (Xvfb no arrancó por un archivo de bloqueo viejo). Ambas se repitieron bien.
- Una prueba de arrastrar-y-soltar dejaba abierto el pipe de errores de un proceso hijo (`ResourceWarning`); arreglado y comprobado (0 avisos).

## 5. Verificación del `.exe` de Windows (Wine 9.0, no Windows real)

Registros en `resultados/windows_wine/`.

| Comprobación | Resultado |
|---|---|
| `verificar_exe.py`: lo que hay **dentro** del `.exe` = el paquete y el manifiesto | 5 119 y 5 119 archivos, 0 distintos |
| Reconstruir el paquete con `SOLO_EMPAQUETAR=1` | `.exe` **idéntico byte a byte** (`cmp`) |
| Punta a punta con el `.exe` **4.0.0 real** instalado primero y el **4.1.0 real** encima (`e2e_exe_4.1.0_sobre_4.0.0.py`) | 28 ✓ / 0 ✗: se instala `programa-4.1.0-4eb299b4c60e`, se retira la 4.0.0, ajustes, modelos, metadatos y una carpeta ajena quedan **idénticos (SHA-256)**; «Aplicaciones instaladas» y el acceso del menú al día; volver a abrir no reinstala; desinstalar en silencio conserva tus datos |
| Comprobación de la instalación | rápida 1,22 s y 0,77 s; completa 21,98 s (5 118 archivos), «coincide con su compilación» |
| Batería de 15 suites contra la instalación hecha por el `.exe` (Python de Windows incluido) | **783 ✓ / 0 ✗**, la misma cifra que con el `.exe` 4.0.0 |
| Pruebas de Lotes con el Python de Windows del `.exe` | 239 OK en 15 módulos (4 omitidas) |
| Marca «Debajo» con el Python de Windows del `.exe` | 20 pruebas: 18 OK y 2 omitidas (las que necesitan Ghostscript y LibreOffice, que no hay en Wine; en Linux sí corrieron y pasaron) |

## 6. Lo que NO está comprobado

- **Windows real:** nada de esto se ejecutó en un Windows real; Wine no equivale (p. ej. no bloquea carpetas en uso). Sigue vigente la lista de la sección 5 de `documentacion_anterior/INFORME_v4.0.0_fase1.md`.
- **Linux real:** un escritorio (GNOME, KDE, Cinnamon), Wayland puro, soltar archivos desde Nautilus, Dolphin o Thunar (solo se probó entre dos ventanas con el ratón simulado), la integración del menú «Abrir con» en un escritorio, **Debian 13 y Linux Mint** (no había forma de instalarlos aquí), arm64 (no existe el paquete).
- **Rendimiento:** Lotes de 1.000 a 10.000 documentos con el código **instalado** en Linux no se midió (sí se midió con el de desarrollo en la 4.0.0); la marca «Debajo» solo en Linux y con PDF sintéticos.
- **Marca «Debajo» en visores:** un visor que ignore la mezcla «multiplicar» mostraría la marca sin mezclar, por encima del texto y con la transparencia pedida; no se miró en Edge, Chrome, Acrobat ni Foxit.
- **Lotes en Linux:** el límite de memoria por trabajador es «suave» (el supervisor mide y detiene al que se pase); en Windows es un tope duro del sistema.
- **Instalar en tu equipo:** el `.deb` y el `.exe` no llevan firma digital; Windows puede avisar («Windows protegió su PC») y `apt` mostrará el paquete como no firmado por un repositorio.

## 7. Qué hacer ahora

1. Linux: `sudo apt install ./unificador-pdf_4.1.0_amd64.deb`. Si falla algo, dime el mensaje exacto y la versión de tu distribución.
2. Windows: cierra el programa y abre `UnificadorPDF_4.1.0.exe`; actualiza sobre la 4.0.0 sin tocar ajustes ni modelos. Prueba la marca «Debajo» con tu `xd.pdf`.
3. Si todo va bien, queda pendiente lo de siempre: revisar en un Windows real la lista de la 4.0.0 (W-L1…W-L11 y W1–W12) y, si vas a publicar el `.deb`, poner el correo real del mantenedor.
