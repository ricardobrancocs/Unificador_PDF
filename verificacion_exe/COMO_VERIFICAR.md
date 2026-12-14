# Cómo comprobar que tienes el ejecutable correcto (UnificadorPDF 4.2.1)

Esta carpeta trae tres cosas distintas; no las mezcles:

| Qué | Dónde | Para qué sirve |
|---|---|---|
| El ejecutable | `UnificadorPDF_4.2.1.exe` (se entrega **aparte** del ZIP) | Es el instalador/lanzador. |
| El manifiesto del .exe | `MANIFIESTO_SHA256_EXE.txt` | Dice qué SHA-256 debe tener el .exe y las entradas con las que se compiló. |
| El inventario de su contenido | `INVENTARIO_EXE.csv` y `INVENTARIO_EXE.sha256` | Lista de los 5 122 archivos que el .exe instala (ruta, SHA-256, tamaño). |

## 1. ¿Es este el .exe de la 4.2.1?

Debe dar exactamente:

```
aef9955f8f0ce92464060e8ef2e7ae09efbdc099d3305d7dde2de5e233b63d21   (115 464 818 bytes)
```

- Windows (PowerShell): `Get-FileHash .\UnificadorPDF_4.2.1.exe -Algorithm SHA256`
- Windows (símbolo del sistema): `certutil -hashfile UnificadorPDF_4.2.1.exe SHA256`
- Linux / Mac, con el .exe en esta carpeta: `sha256sum -c MANIFIESTO_SHA256_EXE.txt`

Estos comandos son los habituales de cada sistema. En esta entrega **solo se ejecutó la versión de Linux (`sha256sum`)**; los de Windows no se probaron aquí.

Un .exe **distinto** pero con el mismo nombre de versión no debe aceptarse: por eso el nombre lleva `4.2.1` y el identificador de compilación (`e8cd5088c273`) está dentro del programa.

**No confundir** con las versiones anteriores (otros archivos, otros hashes; no se sustituyen por este):
`6531b3a73b6b81cd4f456c2c28f3102962fcad6a749f4c2dca8430770e811d65` (`UnificadorPDF_4.1.1.exe`),
`afdf8a67294fe2a0988d9f4801f4ce8b48572a5d7fa5481e46b6b9c5b752ffbe` (`UnificadorPDF_4.1.0.exe`),
`daad05582d0583fe0131fcbe5336df7e276b67995f98b4a4dc65980fcfd81ce7` (`UnificadorPDF_4.0.0.exe`),
`87f3aff3c9ffc45eeac2458839fd6c2c9755cfd3dfe2cbfdd1eab171fb69c15c` (`UnificadorPDF_3.3.1.exe`) y
`70727c7ca41f1846bbbad51b3f812bcb67aa1e2de4c5c95870c625e946f2e7e0` (`UnificadorPDF.exe`, 3.3 definitivo).

## 2. ¿Qué es el identificador de compilación?

Son 12 caracteres hexadecimales (`e8cd5088c273` en esta compilación): el SHA-256 de la lista ordenada «ruta, SHA-256, tamaño» de los 5 122 archivos del paquete (sin `app\compilacion.json` ni `listo.txt`).
**Si cambia un solo byte de un archivo del paquete, cambia el identificador.** Aparece en:

- la barra de título de la ventana (`Unificador PDF  v4.2.1  ·  compilación e8cd5088`);
- «Aplicaciones instaladas» de Windows (versión y «Compilación …»);
- el nombre de la carpeta instalada: `%LOCALAPPDATA%\UnificadorPDF\programa-4.2.1-e8cd5088c273`;
- el archivo `listo.txt` de esa carpeta (`4.2.1 e8cd5088c273`).

## 3. ¿Está completa mi instalación?

Al abrirse, el programa hace una comprobación **rápida** (el código del programa por contenido y los archivos grandes por tamaño). Si algo no coincide, avisa una sola vez y sigue abriendo.

La comprobación **completa** (los 5 122 archivos, además de detectar sobrantes) se lanza a mano, desde la carpeta instalada:

```
runtime\python.exe -I -X utf8 app\compilacion_pdf.py --completa
```

Sin `--completa` hace la rápida. Medido bajo Wine con el .exe 4.2.1 REAL instalado: la rápida tardó 1,22 s y 0,77 s (dos ejecuciones) y la completa 20,98 s, con el arranque de Python y de Wine incluidos (`../resultados/windows_wine/e2e_420_sobre_411.log`); en Windows real nunca se midió.

## 4. ¿Es el .exe lo que se probó aquí?

Sin ejecutarlo, `compilacion/verificar_exe.py` abre el .exe con 7-Zip y comprueba archivo por archivo (SHA-256 y tamaño) que lo de dentro es exactamente el paquete y el manifiesto:

```
python3 verificar_exe.py UnificadorPDF_4.2.1.exe <carpeta paquete> <ruta a 7z>
```

El resultado de esa comprobación está en `../resultados/windows_wine/verificar_exe_411.log` (5 119 y 5 119 entradas, 0 distintas).
Reconstruir el paquete con `construir.sh` (con `SOLO_EMPAQUETAR=1` y otra ruta de salida) da el mismo .exe byte a byte, comprobado con `cmp` (`../resultados/windows_wine/reproducibilidad_411.txt`; mismo equipo y misma versión de NSIS).

## 5. Qué NO prueba esto

El hash demuestra que el archivo es el que se generó y probó aquí; **no** demuestra que funcione en tu Windows. Todas las pruebas se hicieron en Linux y con Wine 9.0.
Lo que sigue pendiente de comprobar en Windows real está en `../INFORME_v4.2.1.md` (sección «Lo que NO está comprobado») y en `../documentacion_anterior/INFORME_v4.0.0_fase1.md`, sección 5.
