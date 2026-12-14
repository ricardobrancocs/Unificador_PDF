# Diseño 4.2.0 — «Recientes y recuperación»

Pedido (Ricardo, 10-dic-2026): un apartado para ver los últimos documentos trabajados o modificados y poder **recuperar un documento si se va la luz o si se
equivocan**. Aclaró que quiere **las dos cosas**: recuperar trabajo sin guardar **y** volver a una versión anterior de un archivo ya guardado.
Las actualizaciones en masa para su equipo de TI quedan para la 4.3.0 (otra versión: cambia la promesa «no usa red» y necesita decisiones de TI).

## Objetivos
1. Lista de **documentos recientes** (los que el programa generó, guardó o abrió en el editor), con «Abrir» y «Mostrar carpeta».
2. **Copia de seguridad automática antes de reemplazar** un archivo, y «Restaurar versión anterior» (reversible).
3. **Trabajo sin guardar** del editor recuperable tras un corte de luz o cierre brusco, **por documento** (hoy hay una sola ranura que el siguiente documento pisa).
4. Todo **local**, con límites de espacio y de tiempo, botón de vaciar y opción de apagarlo.

## No objetivos / anti-objetivos
- No usa red, no sube nada, no hay telemetría.
- **Nunca debe dejar un dato censurado recuperable.** «Censurar» y las edición «Tapar» **no** guardan copia del original: el sentido de esas herramientas es que lo tapado no se pueda recuperar.
- No sustituye un respaldo del equipo; no hay sincronización entre equipos.
- No recupera (en esta versión): la lista de la pestaña 1, la disposición de páginas de la pestaña 2 ni los trabajos de Lotes (Lotes ya tiene su cola persistente).

## Enfoques considerados
- **A (elegido): módulo propio sin interfaz (`recuperacion_pdf.py`) + un punto de enganche en el motor** (`reemplazar_archivo`, por donde pasan casi todos los reemplazos, también los de Lotes) + pestaña «7 · Recientes».
  Se prueba entera sin Tk; Lotes y la interfaz comparten la misma carpeta; una copia por carpeta con su propio `meta.json` (sin archivo común que los procesos pisen).
- B: guardar una copia en una carpeta «.versiones» junto a cada archivo. Ensucia las carpetas del usuario, puede no tener permiso de escritura y deja copias de datos sensibles repartidas: descartado.
- C: usar el historial de versiones del sistema (Windows/OneDrive/Linux): no existe de forma uniforme ni controlable por TI: descartado.

## Decisiones mías (se pueden cambiar)
1. **Dónde:** `…/UnificadorPDF/recuperacion` bajo la carpeta de datos **local** (Windows `%LOCALAPPDATA%`, Linux `~/.local/share`), **no** la de configuración: en Windows esa viaja con el perfil
   móvil y pueden ser GB. Variable `UNIFICADOR_RECUPERACION` para cambiarla (pruebas y TI).
2. **Valores iniciales:** copias activadas; 5 versiones por archivo; 30 días; 2 GB en total; los archivos de más de 300 MB no se copian (se avisa en el registro). Recordar recientes: activado, 100 como máximo.
3. **Restaurar** deja la versión anterior en su sitio **y guarda antes el archivo actual como otra versión** (se puede deshacer); también «Guardar copia…» sin tocar nada.
4. **Copia que falla (disco lleno, permiso):** se sigue guardando el trabajo nuevo y se anota en el registro; perder el trabajo nuevo sería peor.
5. **Sin duplicados:** si el archivo es idéntico (SHA-256) a la última versión guardada no se vuelve a copiar.
6. **Recuperación del editor:** una ranura por documento; al abrir se ofrece la más reciente y la pestaña lista todas. Si el PDF cambió desde la última edición (fecha o tamaño) se avisa antes de aplicar.
   El archivo viejo `recuperacion_editor.json` (4.1.1 y anteriores) se importa y se borra.
7. **Quién anota recientes:** los resultados de cada trabajo (`_terminar`) y los documentos abiertos en el editor. Lotes no anota archivo por archivo (miles): ya tiene su historial.
8. **Desinstalar:** «borrar también mis datos» elimina también `recuperacion` (hay copias de documentos).

## Piezas
- `recuperacion_pdf.py` (nuevo, sin Tk): `Almacen` (recientes, versiones, trabajo sin guardar, ajustes, limpieza) y `almacen()`.
- `motor_pdf.py`: `reemplazar_archivo` hace la copia antes de reemplazar (salvo dentro de `sin_copia_de_seguridad()`), `ejecutar_trabajo` anota el motivo.
- `unificador_pdf.py`: pestaña 7 + enganches (editor, `_terminar`, arranque) + `ARCHIVO_RECUPERACION` migrado.
- `UnificadorPDF.nsi`: borra `recuperacion` junto con `lotes` si el usuario lo pide.

## Corrección de diseño encontrada al mirar capturas (ventana más pequeña: 900×600)
Con el aviso «Trabajo sin guardar» visible, a 900×600 las listas se quedaban de ~58 px de alto y varios botones quedaban fuera del cuadro
(«Guardar copia…», «Borrar copia», «Abrir carpeta de copias», «Borrar todas las copias…»). Las pruebas automáticas anteriores no lo veían porque
miraban datos, no el tamaño de los widgets. Se escribieron primero pruebas rojas (`ConLaVentanaMasPequena`: listas de al menos 80 px, ningún botón ni campo recortado,
ajustes plegados al empezar, uso de espacio siempre visible) y luego se cambió el diseño: Ajustes plegables, aviso compacto (botones a la derecha de la lista),
título y explicación en la misma línea, botones con texto corto y ayuda emergente, alto mínimo para la fila de listas y pestañas del cuaderno un poco más juntas
(7 pestañas). Medido solo en Linux/Xvfb y Wine; con otra tipografía o escala de pantalla de un Windows real puede variar.
