; ============================================================================
;  Unificador PDF - ejecutable autocontenido (un solo .exe)           v4.1.1
;  - Trae dentro su propio Python y todas las librerías: no descarga nada.
;  - La primera vez (o al cambiar de COMPILACIÓN) se prepara en
;    %LOCALAPPDATA%\UnificadorPDF\programa-<versión>-<compilación> con una barra de progreso.
;  - Las siguientes veces abre el programa directamente.
;  - Acepta archivos arrastrados sobre el .exe.
;  - Se puede quitar desde «Aplicaciones instaladas» de Windows. Al quitarlo NUNCA se tocan tus documentos.
;  Seguridad (auditoría v3.3 y v3.3.1):
;  - CRCCheck on: si el .exe llegó incompleto o alterado, Windows lo avisa y no se prepara nada.
;  - La carpeta de destino es fija (se ignora /D=): nunca se borra una carpeta elegida por otra persona.
;  - Se prepara en una carpeta temporal y recién al terminar se publica: un corte de luz no deja
;    una instalación a medias.
;  - H-25 (v3.3.1): la carpeta lleva el IDENTIFICADOR DE COMPILACIÓN (hash de todos los archivos del paquete). Dos .exe
;    de la misma versión pero con código distinto ya no comparten carpeta: una actualización nunca conserva código viejo.
;  - H-28 (v3.3.1): NINGÚN borrado usa «RMDir /r» (sigue «junctions» y enlaces simbólicos y borra lo que hay al otro lado).
;    Todo pasa por borrado_seguro.nsh: no entra en enlaces, valida la ruta (hija directa de la carpeta propia,
;    nombre «programa-*», sin «..», con nuestra marca) y nunca borra una carpeta que sea un enlace.
;  - Las versiones anteriores solo se borran si nadie las está usando.
; ============================================================================
Target amd64-unicode
Unicode true
!define VERSION "4.2.1"
!define NOMBRE "Unificador PDF"
!define CLAVE_DESINST "Software\Microsoft\Windows\CurrentVersion\Uninstall\UnificadorPDF"
!ifndef BUILD_ID
  !error "Falta -DBUILD_ID=<12 hex>: lo calcula generar_compilacion.py (ver COMO_COMPILAR.txt)"
!endif
!ifndef MB_NECESARIOS
  !define MB_NECESARIOS 700
!endif
; Solo para las pruebas del instalador: un paquete y una salida distintos (los valores por defecto son los de la entrega).
!ifndef PAQUETE
  !define PAQUETE "paquete"
!endif
!ifndef SALIDA
  !define SALIDA "salida\UnificadorPDF_${VERSION}.exe"
!endif

Name "${NOMBRE}"
Caption "${NOMBRE} — preparando por primera vez"
OutFile "${SALIDA}"
Icon "${PAQUETE}\app\icono.ico"
UninstallIcon "${PAQUETE}\app\icono.ico"
SetCompressor /SOLID lzma
SetCompressorDictSize 64
RequestExecutionLevel user
CRCCheck on
XPStyle on
ManifestDPIAware true
ManifestSupportedOS {8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}
BrandingText "${NOMBRE} ${VERSION}  ·  compilación ${BUILD_ID}"
InstallDir "$LOCALAPPDATA\UnificadorPDF\programa-${VERSION}-${BUILD_ID}"
AutoCloseWindow true
ShowInstDetails nevershow
SubCaption 3 " "
SubCaption 4 " "

VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${NOMBRE}"
VIAddVersionKey "FileDescription" "${NOMBRE}: unir, organizar, dividir, editar y convertir PDF"
VIAddVersionKey "FileVersion" "${VERSION}.0"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "Comments" "Compilación ${BUILD_ID}"
VIAddVersionKey "LegalCopyright" "Uso libre"

!include "FileFunc.nsh"
!include "LogicLib.nsh"

Page instfiles
UninstPage instfiles
LoadLanguageFile "${NSISDIR}\Contrib\Language files\SpanishInternational.nlf"

Var Parametros
Var Listo
Var Base            ; %LOCALAPPDATA%\UnificadorPDF
Var Ruta            ; carpeta que se está examinando
Var Nombre          ; nombre de esa carpeta
Var Busq            ; manejador de FindFirst
Var Marca           ; 1 = lleva nuestra marca
Var Tmp
Var Tmp2
Var Avisos          ; texto con lo que no se pudo borrar (desinstalador)
Var BorradoFallos   ; lo usa borrado_seguro.nsh

; Borrado seguro (H-28). Las funciones que una de las dos partes no usa generan el aviso 6010: es normal.
!pragma warning disable 6010
!include "borrado_seguro.nsh"
!insertmacro BORRADO_SEGURO ""
!insertmacro BORRADO_SEGURO "un."
!pragma warning enable 6010

; ---------------------------------------------------------------------------------------------- comprobaciones
; Pone $Listo en 1 si $INSTDIR ya tiene un programa completo y de ESTA compilación: su listo.txt dice exactamente
; «<versión> <compilación>», tiene el Python, el programa y el manifiesto, y la carpeta es real (no un enlace).
Function Comprobar
  StrCpy $Listo 0
  ${If} ${FileExists} "$INSTDIR\listo.txt"
  ${AndIf} ${FileExists} "$INSTDIR\runtime\pythonw.exe"
  ${AndIf} ${FileExists} "$INSTDIR\app\unificador_pdf.py"
  ${AndIf} ${FileExists} "$INSTDIR\app\compilacion.json"
    StrCpy $R0 "$INSTDIR"
    Call AtributosDe
    IntOp $Tmp $R1 & ${ATRIB_ENLACE}
    IntOp $Tmp2 $R1 & ${ATRIB_DIRECTORIO}
    ${If} $R1 <> -1
    ${AndIf} $Tmp = 0
    ${AndIf} $Tmp2 <> 0
      ClearErrors
      FileOpen $Tmp "$INSTDIR\listo.txt" r
      ${IfNot} ${Errors}
        FileRead $Tmp $Tmp2
        FileClose $Tmp
        ${If} $Tmp2 S== "${VERSION} ${BUILD_ID}"
          StrCpy $Listo 1
        ${EndIf}
      ${EndIf}
    ${EndIf}
  ${EndIf}
FunctionEnd

; Un LOCALAPPDATA vacío o relativo haría que las rutas se resolvieran contra la carpeta actual del proceso.
Function ValidarEntorno
  StrCpy $R0 "$LOCALAPPDATA"
  Call RutaAbsoluta
  ${If} $R1 = 0
    MessageBox MB_ICONSTOP "Windows no indica una carpeta de datos de aplicaciones válida para tu usuario ($LOCALAPPDATA).$\r$\n$\r$\nPor seguridad no se instala nada." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Function .onInit
  Call ValidarEntorno
  ; La carpeta es SIEMPRE la de esta compilación (ignora /D=): así nunca se borra una carpeta elegida a mano.
  StrCpy $Base "$LOCALAPPDATA\UnificadorPDF"
  StrCpy $INSTDIR "$Base\programa-${VERSION}-${BUILD_ID}"
  ${GetParameters} $Parametros
  ; ¿Ya está preparado? -> abrir directo, sin mostrar ninguna ventana
  Call Comprobar
  ${If} $Listo == 1
    Call Abrir
    Abort
  ${EndIf}
FunctionEnd

Function Abrir
  ClearErrors
  SetOutPath "$INSTDIR\app"
  Exec '"$INSTDIR\runtime\pythonw.exe" -I -X utf8 "$INSTDIR\app\unificador_pdf.py" $Parametros'
  ${If} ${Errors}
    MessageBox MB_ICONSTOP "No se pudo abrir ${NOMBRE}.$\r$\n$\r$\nBorra la carpeta:$\r$\n$INSTDIR$\r$\ny vuelve a abrir este archivo." /SD IDOK
  ${EndIf}
FunctionEnd

; ---------------------------------------------------------------------------------------------- versiones anteriores
; $Nombre = nombre de una entrada «programa-*» de $Base. Se borra solo si es una carpeta REAL y es nuestra:
;   · nunca la de esta compilación ni su carpeta de trabajo;
;   · nunca un enlace (ni se renombra ni se entra);
;   · «….borrar»: restos de una limpieza anterior -> se borran directamente (la macro vuelve a validar);
;   · el resto: debe llevar nuestra marca; se RENOMBRA primero a «….borrar» (si algún programa de esa carpeta sigue abierto
;     Windows no deja renombrar y se queda para otra vez) y recién entonces se borra con la macro.
Function LimpiarAnterior
  StrCpy $Ruta "$Base\$Nombre"
  ${If} $Nombre == "programa-${VERSION}-${BUILD_ID}"
  ${OrIf} $Nombre == "programa-${VERSION}-${BUILD_ID}.preparando"
    Return
  ${EndIf}

  StrCpy $R0 "$Ruta"
  Call AtributosDe
  ${If} $R1 = -1
    Return
  ${EndIf}
  IntOp $Tmp $R1 & ${ATRIB_ENLACE}
  ${If} $Tmp <> 0
    Return
  ${EndIf}
  IntOp $Tmp $R1 & ${ATRIB_DIRECTORIO}
  ${If} $Tmp = 0
    Return
  ${EndIf}

  StrLen $Tmp $Nombre
  IntOp $Tmp $Tmp - 7
  StrCpy $Tmp2 $Nombre "" $Tmp
  ${If} $Tmp2 == ".borrar"
    StrCpy $R0 "$Ruta"
    StrCpy $R2 "$Base"
    Call BorrarProgramaSeguro
    Return
  ${EndIf}

  StrCpy $Marca 0
  ${If} ${FileExists} "$Ruta\listo.txt"
  ${OrIf} ${FileExists} "$Ruta\app\unificador_pdf.py"
    StrCpy $Marca 1
  ${EndIf}
  StrLen $Tmp $Nombre
  IntOp $Tmp $Tmp - 11
  StrCpy $Tmp2 $Nombre "" $Tmp
  ${If} $Tmp2 == ".preparando"      ; instalación anterior que quedó a medias
    ${If} ${FileExists} "$Ruta\app\*.*"
    ${OrIf} ${FileExists} "$Ruta\runtime\*.*"
      StrCpy $Marca 1
    ${EndIf}
  ${EndIf}
  ${If} $Marca = 0
    Return                          ; no parece nuestra: no se toca
  ${EndIf}

  StrCpy $R0 "$Ruta.borrar"         ; por si quedaron restos de un intento anterior
  StrCpy $R2 "$Base"
  Call BorrarProgramaSeguro
  ${If} $R1 <> 0
    Return
  ${EndIf}
  ClearErrors
  Rename "$Ruta" "$Ruta.borrar"
  ${IfNot} ${Errors}
    StrCpy $R0 "$Ruta.borrar"
    StrCpy $R2 "$Base"
    Call BorrarProgramaSeguro
  ${EndIf}
FunctionEnd

; ---------------------------------------------------------------------------------------------- INSTALAR
Section "Preparar"
  DetailPrint "Preparando ${NOMBRE} (solo la primera vez)…"
  ; ¿hay espacio? (el programa ocupa varios cientos de MB ya descomprimido)
  ClearErrors
  ${DriveSpace} "$LOCALAPPDATA" "/D=F /S=M" $0
  ${IfNot} ${Errors}
  ${AndIf} $0 < ${MB_NECESARIOS}
    MessageBox MB_ICONSTOP "No hay espacio suficiente en el disco para preparar ${NOMBRE}.$\r$\n$\r$\nNecesita unos ${MB_NECESARIOS} MB libres en:$\r$\n$LOCALAPPDATA$\r$\n$\r$\nLibera espacio y vuelve a abrir este archivo." /SD IDOK
    Abort
  ${EndIf}

  ClearErrors
  CreateDirectory "$Base"
  ${If} ${Errors}
    MessageBox MB_ICONSTOP "No se pudo crear la carpeta del programa en:$\r$\n$Base$\r$\n$\r$\nRevisa que tengas permiso para escribir ahí (o que un antivirus no la esté bloqueando)." /SD IDOK
    Abort
  ${EndIf}

  ; 1) Se prepara en una carpeta temporal propia. Restos de un intento anterior se limpian CON validación (no se sigue
  ;    ningún enlace y no se toca nada que no sea nuestro).
  StrCpy $R0 "$INSTDIR.preparando"
  StrCpy $R2 "$Base"
  Call BorrarProgramaSeguro
  ${If} $R1 <> 0
    MessageBox MB_ICONSTOP "No se pudo limpiar la carpeta de trabajo de un intento anterior:$\r$\n$INSTDIR.preparando$\r$\n$\r$\nSi no la reconoces como del programa, no se toca. Ciérrala si la tienes abierta, bórrala tú mismo y vuelve a abrir este archivo." /SD IDOK
    Abort
  ${EndIf}
  ClearErrors
  CreateDirectory "$INSTDIR.preparando"
  ${If} ${Errors}
    MessageBox MB_ICONSTOP "No se pudo crear la carpeta de trabajo en:$\r$\n$Base$\r$\n$\r$\nRevisa que tengas permiso para escribir ahí (o que un antivirus no la esté bloqueando)." /SD IDOK
    Abort
  ${EndIf}
  ; debe ser una carpeta REAL: si algo la convirtió en un enlace, no se instala dentro de lo que apunta a otra parte
  StrCpy $R0 "$INSTDIR.preparando"
  Call AtributosDe
  IntOp $Tmp $R1 & ${ATRIB_ENLACE}
  IntOp $Tmp2 $R1 & ${ATRIB_DIRECTORIO}
  ${If} $R1 = -1
  ${OrIf} $Tmp <> 0
  ${OrIf} $Tmp2 = 0
    MessageBox MB_ICONSTOP "La carpeta de trabajo no es una carpeta normal (¿es un enlace?):$\r$\n$INSTDIR.preparando$\r$\n$\r$\nPor seguridad no se instala nada." /SD IDOK
    Abort
  ${EndIf}

  SetOutPath "$INSTDIR.preparando"
  SetOverwrite on
  File /r "${PAQUETE}\*.*"
  FileOpen $0 "$INSTDIR.preparando\listo.txt" w
  FileWrite $0 "${VERSION} ${BUILD_ID}"
  FileClose $0

  ; Windows no deja renombrar ni borrar la carpeta que un programa tiene como «carpeta actual».
  ; SetOutPath la dejó dentro de «.preparando», así que se mueve afuera antes de publicar.
  ; (Comprobado: sin esta línea el Rename falla; con ella funciona.)
  SetOutPath "$Base"

  ; 2) Se publica. Si otra ventana ya la dejó lista mientras tanto, se usa esa.
  Call Comprobar
  ${If} $Listo == 1
    StrCpy $R0 "$INSTDIR.preparando"
    StrCpy $R2 "$Base"
    Call BorrarProgramaSeguro
  ${Else}
    ; Lo que haya con este nombre (a medias, dañado, con otro listo.txt) se borra solo si es nuestro y no es un enlace.
    StrCpy $R0 "$INSTDIR"
    StrCpy $R2 "$Base"
    Call BorrarProgramaSeguro
    ${If} $R1 <> 0
      MessageBox MB_ICONSTOP "No se pudo reemplazar la carpeta anterior del programa:$\r$\n$INSTDIR$\r$\n$\r$\nCierra los programas que la estén usando (o el antivirus). Si no la reconoces como del programa, no se toca: bórrala tú mismo. Después vuelve a abrir este archivo." /SD IDOK
      Abort
    ${EndIf}
    ClearErrors
    Rename "$INSTDIR.preparando" "$INSTDIR"
    ${If} ${Errors}
      MessageBox MB_ICONSTOP "No se pudo terminar de preparar ${NOMBRE}.$\r$\n$\r$\nCierra los programas que estén usando esa carpeta (o el antivirus) y vuelve a abrir este archivo:$\r$\n$INSTDIR" /SD IDOK
      Abort
    ${EndIf}
    Call Comprobar
    ${If} $Listo <> 1
      MessageBox MB_ICONSTOP "La preparación de ${NOMBRE} no quedó completa:$\r$\n$INSTDIR$\r$\n$\r$\nVuelve a abrir este archivo para intentarlo de nuevo." /SD IDOK
      Abort
    ${EndIf}
  ${EndIf}

  ; 3) Desinstalador y entrada en «Aplicaciones instaladas» (solo para este usuario: no pide permisos de administrador)
  WriteUninstaller "$INSTDIR\desinstalar.exe"
  WriteRegStr HKCU "${CLAVE_DESINST}" "DisplayName" "${NOMBRE}"
  WriteRegStr HKCU "${CLAVE_DESINST}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${CLAVE_DESINST}" "Comments" "Compilación ${BUILD_ID}"
  WriteRegStr HKCU "${CLAVE_DESINST}" "Publisher" "Uso libre"
  WriteRegStr HKCU "${CLAVE_DESINST}" "DisplayIcon" "$INSTDIR\app\icono.ico"
  WriteRegStr HKCU "${CLAVE_DESINST}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${CLAVE_DESINST}" "UninstallString" '"$INSTDIR\desinstalar.exe"'
  WriteRegDWORD HKCU "${CLAVE_DESINST}" "NoModify" 1
  WriteRegDWORD HKCU "${CLAVE_DESINST}" "NoRepair" 1

  ; Accesos en el menú Inicio (para encontrarlo escribiendo «Unificador» en la búsqueda de Windows)
  CreateShortCut "$SMPROGRAMS\${NOMBRE}.lnk" "$INSTDIR\runtime\pythonw.exe" \
    '-I -X utf8 "$INSTDIR\app\unificador_pdf.py"' "$INSTDIR\app\icono.ico" 0 SW_SHOWNORMAL "" \
    "Unir, organizar, dividir, editar y convertir PDF"

  ; 4) Versiones y compilaciones anteriores: solo carpetas «programa-*» propias y solo si nadie las está usando
  ;    (tus ajustes y modelos de traducción están en otra parte y no se tocan)
  FindFirst $Busq $Nombre "$Base\programa-*"
  ${DoWhile} $Nombre != ""
    Call LimpiarAnterior
    FindNext $Busq $Nombre
  ${Loop}
  FindClose $Busq
SectionEnd

Function .onInstSuccess
  Call Abrir
FunctionEnd

; ============================================================================ DESINSTALAR
Function un.onInit
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "¿Quitar ${NOMBRE} de este equipo?$\r$\n$\r$\nTus documentos (PDF, Word, Excel, imágenes…) NO se tocan." /SD IDYES IDYES +2
  Abort
  ; las tres carpetas que se usan como punto de partida deben ser absolutas
  StrCpy $R0 "$LOCALAPPDATA"
  Call un.RutaAbsoluta
  ${If} $R1 = 1
    StrCpy $R0 "$APPDATA"
    Call un.RutaAbsoluta
  ${EndIf}
  ${If} $R1 = 1
    StrCpy $R0 "$TEMP"
    Call un.RutaAbsoluta
  ${EndIf}
  ${If} $R1 = 0
    MessageBox MB_ICONSTOP "Windows no indica carpetas de usuario válidas.$\r$\n$\r$\nPor seguridad no se quita nada." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

; Suma al aviso final lo que no se pudo borrar. $R1 = resultado de la macro; $Tmp2 = descripción.
Function un.Anotar
  ${If} $R1 = 2
    StrCpy $Avisos "$Avisos$\r$\n · $Tmp2: quedaron archivos (¿abiertos o de solo lectura?)."
  ${ElseIf} $R1 = 1
    StrCpy $Avisos "$Avisos$\r$\n · $Tmp2: no se tocó (no es una carpeta normal del programa; ¿es un enlace?)."
  ${EndIf}
FunctionEnd

Section "Uninstall"
  ; Una carpeta que es la «carpeta actual» del proceso no se puede borrar: se sale de ella primero.
  SetOutPath "$TEMP"
  StrCpy $Base "$LOCALAPPDATA\UnificadorPDF"
  StrCpy $Avisos ""
  ; Solo se borra lo que el programa creó: su carpeta, su acceso y su entrada en Windows. Nunca documentos.
  Delete "$SMPROGRAMS\${NOMBRE}.lnk"
  DeleteRegKey HKCU "${CLAVE_DESINST}"

  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "¿Borrar también tus ajustes, los modelos de traducción descargados, el registro de errores y el historial del procesamiento por lotes (la lista de trabajos y los nombres de los documentos que procesaste), la lista de documentos recientes, las copias de seguridad de versiones anteriores de tus archivos (contienen el texto de esos documentos) y el trabajo del editor que quedó sin guardar?$\r$\n$\r$\nSi piensas volver a usar el programa, elige «No».$\r$\nTus documentos NO se tocan en ningún caso." /SD IDNO IDNO conservar
    StrCpy $R0 "$Base\modelos"
    StrCpy $R2 "$Base"
    StrCpy $R3 "modelos"
    Call un.BorrarCarpetaFija
    StrCpy $Tmp2 "los modelos de traducción"
    Call un.Anotar
    ; 4.0.0: el historial del procesamiento por lotes (lotes.db guarda rutas y nombres de documentos, nunca su contenido)
    StrCpy $R0 "$Base\lotes"
    StrCpy $R2 "$Base"
    StrCpy $R3 "lotes"
    Call un.BorrarCarpetaFija
    StrCpy $Tmp2 "el historial de lotes"
    Call un.Anotar
    ; 4.2.0: recientes, copias de seguridad de versiones anteriores (copias exactas de tus archivos) y trabajo sin guardar
    StrCpy $R0 "$Base\recuperacion"
    StrCpy $R2 "$Base"
    StrCpy $R3 "recuperacion"
    Call un.BorrarCarpetaFija
    StrCpy $Tmp2 "los recientes y las copias de seguridad"
    Call un.Anotar
    StrCpy $R0 "$APPDATA\UnificadorPDF"
    StrCpy $R2 "$APPDATA"
    StrCpy $R3 "UnificadorPDF"
    Call un.BorrarCarpetaFija
    StrCpy $Tmp2 "los ajustes"
    Call un.Anotar
  conservar:

  ; copias temporales de documentos convertidos y vistas previas (pueden contener texto tuyo)
  StrCpy $R0 "$TEMP\UnificadorPDF_previas"
  StrCpy $R2 "$TEMP"
  StrCpy $R3 "UnificadorPDF_previas"
  Call un.BorrarCarpetaFija
  StrCpy $Tmp2 "las vistas previas temporales"
  Call un.Anotar
  StrCpy $R0 "$TEMP\UnificadorPDF_conversiones"
  StrCpy $R2 "$TEMP"
  StrCpy $R3 "UnificadorPDF_conversiones"
  Call un.BorrarCarpetaFija
  StrCpy $Tmp2 "las conversiones temporales"
  Call un.Anotar

  ; el programa: esta carpeta (la macro exige que sea «<base>\programa-*», real y con nuestra marca)
  StrCpy $R0 "$INSTDIR"
  StrCpy $R2 "$Base"
  Call un.BorrarProgramaSeguro
  StrCpy $Tmp2 "la carpeta del programa"
  Call un.Anotar
  ; y versiones anteriores olvidadas (la macro rechaza sin tocar lo que no sea nuestro: un rechazo aquí no es un aviso)
  FindFirst $Busq $Nombre "$Base\programa-*"
  ${DoWhile} $Nombre != ""
    ${If} "$Base\$Nombre" != "$INSTDIR"          ; la de esta instalación ya se trató arriba
      StrCpy $R0 "$Base\$Nombre"
      StrCpy $R2 "$Base"
      Call un.BorrarProgramaSeguro
      ${If} $R1 = 2
        StrCpy $Tmp2 "$Nombre"
        Call un.Anotar
      ${EndIf}
    ${EndIf}
    FindNext $Busq $Nombre
  ${Loop}
  FindClose $Busq
  StrCpy $R0 "$Base"
  Call un.QuitarSiVacia      ; solo si quedó vacía, y nunca si es un enlace

  ${If} $Avisos != ""
    MessageBox MB_ICONEXCLAMATION "El programa se quitó, pero esto no se pudo borrar del todo:$Avisos$\r$\n$\r$\nCierra lo que lo esté usando y bórralo a mano. Tus documentos no se tocaron." /SD IDOK
  ${EndIf}
SectionEnd
