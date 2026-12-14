; ============================================================================
;  borrado_seguro.nsh — borrado de carpetas que NUNCA sigue enlaces (hallazgo H-28, v3.3.1)
; ----------------------------------------------------------------------------
;  Problema: «RMDir /r» de NSIS 3.09 no mira FILE_ATTRIBUTE_REPARSE_POINT. Si dentro de la carpeta que se borra hay una
;  «junction» o un enlace simbólico de carpeta hacia otra parte, entra por el enlace y borra el CONTENIDO del otro lado
;  (comprobado en el código fuente de NSIS —myDelete, util.c— y con la prueba probar_borrado_nsis.py).
;
;  Solución: se recorre la carpeta a mano. Cada elemento se mira con GetFileAttributesW:
;     · enlace (bit 0x400)  -> se quita EL ENLACE (RemoveDirectoryW / DeleteFileW); no se entra y nada de lo que hay al otro
;                              lado se toca;
;     · carpeta real        -> se vacía recursivamente y se quita;
;     · archivo             -> se le quita «solo lectura» y se borra.
;  Además, antes de borrar una carpeta «programa-*» se valida la ruta (ver BorrarProgramaSeguro).
;
;  Uso:  Var BorradoFallos            (una vez, antes de la macro)
;        !insertmacro BORRADO_SEGURO ""      -> funciones para el instalador
;        !insertmacro BORRADO_SEGURO "un."   -> las mismas para el desinstalador (NSIS exige copias «un.»)
;  Funciones (entradas y salidas por registros, que se conservan salvo los de salida):
;     AtributosDe            $R0 = ruta                  -> $R1 = atributos de Windows (-1 = no existe)
;     BorrarArbolSeguro      $R0 = carpeta REAL          -> suma a $BorradoFallos cada elemento que no se pudo borrar
;     BorrarProgramaSeguro   $R0 = ruta, $R2 = base      -> $R1 = 0 borrada (o no existía) · 1 rechazada, NO se tocó
;                                                              nada · 2 quedaron restos
;     BorrarCarpetaFija      $R0 = ruta, $R2 = padre,    -> igual; solo borra EXACTAMENTE «<padre>\<nombre>»
;                            $R3 = nombre
;     QuitarSiVacia          $R0 = ruta                  -> RMDir sin /r, y solo si NO es un enlace
;     RutaAbsoluta           $R0 = ruta                  -> $R1 = 1 si es «X:\algo» o «\\servidor\algo»; 0 si no
; ============================================================================
!ifndef BORRADO_SEGURO_NSH
!define BORRADO_SEGURO_NSH

!include "LogicLib.nsh"

!define ATRIB_DIRECTORIO 0x10
!define ATRIB_ENLACE     0x400      ; FILE_ATTRIBUTE_REPARSE_POINT: junction o enlace simbólico
!define ATRIB_NORMAL     0x80

!macro BORRADO_SEGURO P

; ---------------------------------------------------------------------------------------------- atributos
Function ${P}AtributosDe
  Push $0
  System::Call 'kernel32::GetFileAttributesW(w R0) i .r0'
  StrCpy $R1 $0
  Pop $0
FunctionEnd

; ---------------------------------------------------------------------------------------------- árbol
Function ${P}BorrarArbolSeguro
  ; $R0 = carpeta real. Se conservan $0-$5.
  Push $0        ; carpeta
  Push $1        ; manejador de búsqueda
  Push $2        ; nombre
  Push $3        ; ruta completa del elemento
  Push $4        ; atributos
  Push $5        ; auxiliar
  StrCpy $0 $R0
  FindFirst $1 $2 "$0\*.*"
  ${DoWhile} $2 != ""
    ${If} $2 != "."
    ${AndIf} $2 != ".."
      StrCpy $3 "$0\$2"
      System::Call 'kernel32::GetFileAttributesW(w r3) i .r4'
      ${If} $4 = -1
        IntOp $BorradoFallos $BorradoFallos + 1
      ${Else}
        IntOp $5 $4 & ${ATRIB_ENLACE}
        ${If} $5 <> 0
          ; ENLACE: se quita el enlace mismo; lo que hay al otro lado NO se toca
          IntOp $5 $4 & ${ATRIB_DIRECTORIO}
          ${If} $5 <> 0
            System::Call 'kernel32::RemoveDirectoryW(w r3) i .r5'
          ${Else}
            System::Call 'kernel32::DeleteFileW(w r3) i .r5'
          ${EndIf}
          ${If} $5 = 0
            IntOp $BorradoFallos $BorradoFallos + 1
          ${EndIf}
        ${Else}
          IntOp $5 $4 & ${ATRIB_DIRECTORIO}
          ${If} $5 <> 0
            StrCpy $R0 $3
            Call ${P}BorrarArbolSeguro
          ${Else}
            System::Call 'kernel32::SetFileAttributesW(w r3, i ${ATRIB_NORMAL}) i .r5'
            System::Call 'kernel32::DeleteFileW(w r3) i .r5'
            ${If} $5 = 0
              IntOp $BorradoFallos $BorradoFallos + 1
            ${EndIf}
          ${EndIf}
        ${EndIf}
      ${EndIf}
    ${EndIf}
    FindNext $1 $2
  ${Loop}
  FindClose $1
  ; la propia carpeta, ya vacía
  System::Call 'kernel32::SetFileAttributesW(w r0, i ${ATRIB_DIRECTORIO}) i .r5'
  System::Call 'kernel32::RemoveDirectoryW(w r0) i .r5'
  ${If} $5 = 0
    IntOp $BorradoFallos $BorradoFallos + 1
  ${EndIf}
  StrCpy $R0 $0
  Pop $5
  Pop $4
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; ---------------------------------------------------------------------------------------------- texto de la ruta
; $R0 = ruta. $R1 = 1 si el texto es aceptable; 0 si tiene «/», «..», «.» como componente, o es demasiado corta.
Function ${P}RutaLimpia
  Push $0
  Push $1
  Push $2
  Push $3
  StrCpy $R1 1
  StrLen $0 $R0
  ${If} $0 < 12
    StrCpy $R1 0
  ${EndIf}
  StrCpy $1 0
  ${While} $1 < $0
    StrCpy $2 $R0 1 $1
    ${If} $2 == "/"
      StrCpy $R1 0
    ${EndIf}
    ${If} $2 == "\"
      ; componente que empieza aquí: «.» o «..» exactos
      IntOp $3 $1 + 1
      StrCpy $2 $R0 3 $3
      ${If} $2 == "..\"
        StrCpy $R1 0
      ${EndIf}
      StrCpy $2 $R0 2 $3
      ${If} $2 == ".\"
        StrCpy $R1 0
      ${EndIf}
      StrCpy $2 $R0 "" $3
      ${If} $2 == ".."
      ${OrIf} $2 == "."
        StrCpy $R1 0
      ${EndIf}
    ${EndIf}
    IntOp $1 $1 + 1
  ${EndWhile}
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; ---------------------------------------------------------------------------------------------- ¿carpeta vacía?
; $R0 = carpeta. $R1 = 1 si no tiene nada dentro, 0 si tiene algo.
Function ${P}EstaVacia
  Push $0
  Push $1
  StrCpy $R1 1
  FindFirst $0 $1 "$R0\*.*"
  ${DoWhile} $1 != ""
    ${If} $1 != "."
    ${AndIf} $1 != ".."
      StrCpy $R1 0
      ${Break}
    ${EndIf}
    FindNext $0 $1
  ${Loop}
  FindClose $0
  Pop $1
  Pop $0
FunctionEnd

; ---------------------------------------------------------------------------------------------- carpeta del programa
; $R0 = carpeta a borrar, $R2 = base (p. ej. $LOCALAPPDATA\UnificadorPDF).
; Solo se borra si: la base y la ruta son textos limpios; la ruta es «<base>\programa-<algo>» (hija directa, sin más
; barras); existe y es una carpeta REAL (no un enlace); y tiene nuestra marca (listo.txt o app\unificador_pdf.py) o está
; vacía, o es una carpeta de trabajo propia («….preparando» / «….borrar») a medias con algún rastro nuestro.
; Estado interno $6:  0 = todo bien hasta ahora · 1 = RECHAZAR (no se toca nada) · 9 = no existe (nada que borrar)
Function ${P}BorrarProgramaSeguro
  Push $0
  Push $1
  Push $2
  Push $3
  Push $4
  Push $5
  Push $6
  Push $R0
  Push $R2
  StrCpy $0 $R0          ; ruta
  StrCpy $1 $R2          ; base
  StrCpy $2 $0 1 -1      ; sin barra final
  ${If} $2 == "\"
    StrCpy $0 $0 -1
  ${EndIf}
  StrCpy $2 $1 1 -1
  ${If} $2 == "\"
    StrCpy $1 $1 -1
  ${EndIf}
  StrCpy $6 0

  ; 1) textos limpios (sin «/», «..», «.»; no vacíos)
  StrCpy $R0 $1
  Call ${P}RutaLimpia
  ${If} $R1 = 0
    StrCpy $6 1
  ${EndIf}
  ${If} $6 = 0
    StrCpy $R0 $0
    Call ${P}RutaLimpia
    ${If} $R1 = 0
      StrCpy $6 1
    ${EndIf}
  ${EndIf}

  ; 2) debe empezar por «<base>\»
  ${If} $6 = 0
    StrLen $2 $1
    IntOp $2 $2 + 1
    StrCpy $3 $0 $2
    ${If} $3 != "$1\"
      StrCpy $6 1
    ${EndIf}
  ${EndIf}

  ; 3) el resto es el nombre: «programa-», algo más, y sin «\»
  ${If} $6 = 0
    StrCpy $4 $0 "" $2
    StrCpy $3 $4 9
    StrLen $5 $4
    ${If} $3 != "programa-"
    ${OrIf} $5 <= 9
      StrCpy $6 1
    ${Else}
      StrCpy $3 0
      ${While} $3 < $5
        StrCpy $2 $4 1 $3
        ${If} $2 == "\"
          StrCpy $6 1
        ${EndIf}
        IntOp $3 $3 + 1
      ${EndWhile}
    ${EndIf}
  ${EndIf}

  ; 4) ¿existe?  ¿es una carpeta real y no un enlace?
  ${If} $6 = 0
    StrCpy $R0 $0
    Call ${P}AtributosDe
    ${If} $R1 = -1
      StrCpy $6 9
    ${Else}
      IntOp $3 $R1 & ${ATRIB_ENLACE}
      IntOp $4 $R1 & ${ATRIB_DIRECTORIO}
      ${If} $3 <> 0
      ${OrIf} $4 = 0
        StrCpy $6 1
      ${EndIf}
    ${EndIf}
  ${EndIf}

  ; 5) nuestra marca, o carpeta de trabajo propia, o carpeta vacía
  ${If} $6 = 0
    StrCpy $3 1          ; 1 = todavía sin motivo para borrar
    ${If} ${FileExists} "$0\listo.txt"
    ${OrIf} ${FileExists} "$0\app\unificador_pdf.py"
      StrCpy $3 0
    ${EndIf}
    ; carpetas de trabajo propias («….preparando» / «….borrar»): pueden estar a medias, así que basta con que quede
    ; ALGUNO de los rastros de nuestro programa (app, runtime, listo.txt, desinstalar.exe); si solo hay cosas ajenas, no.
    StrLen $5 $0
    IntOp $5 $5 - 11
    StrCpy $2 $0 "" $5
    StrCpy $4 0
    ${If} $2 == ".preparando"
      StrCpy $4 1
    ${EndIf}
    StrLen $5 $0
    IntOp $5 $5 - 7
    StrCpy $2 $0 "" $5
    ${If} $2 == ".borrar"
      StrCpy $4 1
    ${EndIf}
    ${If} $4 = 1
      ${If} ${FileExists} "$0\app\*.*"
      ${OrIf} ${FileExists} "$0\runtime\*.*"
      ${OrIf} ${FileExists} "$0\desinstalar.exe"
        StrCpy $3 0
      ${EndIf}
    ${EndIf}
    ${If} $3 = 1
      StrCpy $R0 $0
      Call ${P}EstaVacia
      ${If} $R1 = 1
        StrCpy $3 0
      ${EndIf}
    ${EndIf}
    ${If} $3 = 1
      StrCpy $6 1
    ${EndIf}
  ${EndIf}

  ; 6) todo en orden: se borra sin seguir enlaces
  ${If} $6 = 0
    StrCpy $BorradoFallos 0
    StrCpy $R0 $0
    Call ${P}BorrarArbolSeguro
    ${If} $BorradoFallos = 0
      StrCpy $R1 0
    ${Else}
      StrCpy $R1 2
    ${EndIf}
  ${ElseIf} $6 = 9
    StrCpy $R1 0
  ${Else}
    StrCpy $R1 1
  ${EndIf}

  ; $R1 es la salida: se restauran todos los demás registros
  Pop $R2
  Pop $R0
  Pop $6
  Pop $5
  Pop $4
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; ---------------------------------------------------------------------------------------------- carpeta de datos fija
; $R0 = ruta, $R2 = carpeta padre, $R3 = nombre. Solo se borra EXACTAMENTE «<padre>\<nombre>», si es una carpeta real
; (no un enlace). Para los ajustes, los modelos y las copias temporales que el programa creó.
; Estado interno $6:  0 = bien · 1 = RECHAZAR · 9 = no existe
Function ${P}BorrarCarpetaFija
  Push $0
  Push $1
  Push $2
  Push $3
  Push $4
  Push $6
  Push $R0
  Push $R2
  Push $R3
  StrCpy $0 $R0
  StrCpy $1 $R2
  StrCpy $4 $R3
  StrCpy $2 $0 1 -1
  ${If} $2 == "\"
    StrCpy $0 $0 -1
  ${EndIf}
  StrCpy $2 $1 1 -1
  ${If} $2 == "\"
    StrCpy $1 $1 -1
  ${EndIf}
  StrCpy $6 0
  ${If} $4 == ""
    StrCpy $6 1
  ${EndIf}
  ${If} $6 = 0
    StrCpy $R0 $1
    Call ${P}RutaLimpia
    ${If} $R1 = 0
      StrCpy $6 1
    ${EndIf}
  ${EndIf}
  ${If} $6 = 0
    StrCpy $R0 $0
    Call ${P}RutaLimpia
    ${If} $R1 = 0
      StrCpy $6 1
    ${EndIf}
  ${EndIf}
  ${If} $6 = 0
    ${If} $0 != "$1\$4"
      StrCpy $6 1
    ${EndIf}
  ${EndIf}
  ${If} $6 = 0
    StrCpy $R0 $0
    Call ${P}AtributosDe
    ${If} $R1 = -1
      StrCpy $6 9
    ${Else}
      IntOp $2 $R1 & ${ATRIB_ENLACE}
      IntOp $3 $R1 & ${ATRIB_DIRECTORIO}
      ${If} $2 <> 0
      ${OrIf} $3 = 0
        StrCpy $6 1
      ${EndIf}
    ${EndIf}
  ${EndIf}
  ${If} $6 = 0
    StrCpy $BorradoFallos 0
    StrCpy $R0 $0
    Call ${P}BorrarArbolSeguro
    ${If} $BorradoFallos = 0
      StrCpy $R1 0
    ${Else}
      StrCpy $R1 2
    ${EndIf}
  ${ElseIf} $6 = 9
    StrCpy $R1 0
  ${Else}
    StrCpy $R1 1
  ${EndIf}
  Pop $R3
  Pop $R2
  Pop $R0
  Pop $6
  Pop $4
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; ---------------------------------------------------------------------------------------------- ruta absoluta
; $R0 = ruta. $R1 = 1 si es absoluta de verdad: «X:\algo» (unidad, barra y algo más) o «\\servidor\algo» (red).
; Una ruta relativa («carpeta\x», «\x», «C:x») se resolvería contra la carpeta ACTUAL del proceso: nunca se acepta.
Function ${P}RutaAbsoluta
  Push $0
  Push $1
  StrCpy $R1 0
  StrLen $0 $R0
  StrCpy $1 $R0 1 1
  ${If} $1 == ":"
    StrCpy $1 $R0 1 2
    ${If} $1 == "\"
    ${AndIf} $0 >= 4
      StrCpy $R1 1
    ${EndIf}
  ${EndIf}
  StrCpy $1 $R0 2
  ${If} $1 == "\\"
  ${AndIf} $0 >= 5
    StrCpy $1 $R0 1 2
    ${If} $1 != "\"
      StrCpy $R1 1
    ${EndIf}
  ${EndIf}
  Pop $1
  Pop $0
FunctionEnd

; ---------------------------------------------------------------------------------------------- carpeta vacía
; $R0 = ruta. RMDir sin /r (solo quita si está vacía), y nunca si la ruta es un enlace.
Function ${P}QuitarSiVacia
  Push $0
  Push $1
  Call ${P}AtributosDe
  StrCpy $0 $R1
  ${If} $0 <> -1
    IntOp $1 $0 & ${ATRIB_ENLACE}
    ${If} $1 = 0
      RMDir "$R0"
    ${EndIf}
  ${EndIf}
  Pop $1
  Pop $0
FunctionEnd

!macroend

!endif
