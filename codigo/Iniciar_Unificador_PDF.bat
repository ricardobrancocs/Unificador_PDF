@echo off
setlocal EnableExtensions
title Unificador PDF
cd /d "%~dp0"

rem ==========================================================================
rem  Unificador PDF - lanzador
rem  La primera vez crea un entorno de Python propio e instala los componentes.
rem  Las siguientes veces abre el programa directamente.
rem  Puedes arrastrar PDF sobre este archivo para abrirlos ya cargados.
rem  Para ver errores en pantalla: Iniciar_Unificador_PDF.bat /consola
rem ==========================================================================

set "APP=%~dp0unificador_pdf.py"
set "BASE=%LOCALAPPDATA%\UnificadorPDF"
set "VENV=%BASE%\venv"
set "VPY=%VENV%\Scripts\python.exe"
set "VPYW=%VENV%\Scripts\pythonw.exe"

if not exist "%~dp0unificador_pdf.py" goto :faltan
if not exist "%~dp0motor_pdf.py" goto :faltan
if not exist "%~dp0grilla_paginas.py" goto :faltan
if not exist "%~dp0requirements.txt" goto :faltan

rem Si el entorno existe pero quedo inservible (por ejemplo, se desinstalo Python), se rehace
if exist "%VPY%" (
    "%VPY%" -c "import sys" >nul 2>nul || rmdir /s /q "%VENV%"
)
if exist "%VPY%" goto :revisar

call :buscar_python
if not defined PY goto :sin_python

:crear
echo.
echo  Preparando el programa por primera vez. Esto solo ocurre una vez...
if not exist "%BASE%" mkdir "%BASE%"
%PY% -m venv "%VENV%"
if errorlevel 1 goto :error_venv

:revisar
"%VPY%" -c "import tkinter" >nul 2>nul
if errorlevel 1 goto :sin_tk
"%VPY%" -c "import pymupdf, pdf2docx, openpyxl" >nul 2>nul
if not errorlevel 1 goto :dnd

echo.
echo  Instalando los componentes necesarios (PyMuPDF, pdf2docx, openpyxl).
echo  La primera vez puede tardar varios minutos segun tu internet.
echo  No cierres esta ventana.
echo.
rem Versiones EXACTAS y probadas (requirements.txt): no se actualiza pip ni se instala nada sin fijar.
"%VPY%" -m pip install --disable-pip-version-check --only-binary=:all: -r "%~dp0requirements.txt"
if errorlevel 1 goto :error_pip
"%VPY%" -c "import pymupdf, pdf2docx, openpyxl" >nul 2>nul
if errorlevel 1 goto :error_pip

:dnd
rem Arrastrar y soltar desde el Explorador (opcional: si no se instala, el programa funciona igual)
"%VPY%" -c "import tkinterdnd2" >nul 2>nul
if errorlevel 1 "%VPY%" -m pip install --disable-pip-version-check -q --only-binary=:all: "tkinterdnd2==0.7.0" >nul 2>nul

if /i "%~1"=="/consola" goto :consola
if not exist "%VPYW%" set "VPYW=%VPY%"
start "" "%VPYW%" "%APP%" %*
exit /b 0

:consola
echo  Abriendo en modo consola (los errores se veran aqui)...
"%VPY%" "%APP%"
pause
exit /b 0

rem --------------------------------------------------------------------------
:buscar_python
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul && set "PY=py -3" && goto :eof
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul && set "PY=python" && goto :eof
for %%V in (314 313 312 311 310 39) do (
    if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" (
        set PY="%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
        goto :eof
    )
    if exist "%ProgramFiles%\Python%%V\python.exe" (
        set PY="%ProgramFiles%\Python%%V\python.exe"
        goto :eof
    )
)
goto :eof

:sin_python
echo.
echo  No se encontro Python 3.9 o superior en este equipo.
echo.
where winget >nul 2>nul
if errorlevel 1 goto :python_manual
choice /C SN /N /M " Deseas instalar Python automaticamente ahora? [S/N]: "
if errorlevel 2 goto :python_manual
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
call :buscar_python
if defined PY goto :crear
echo.
echo  Python se instalo. Cierra esta ventana y vuelve a abrir el programa.
pause
exit /b 0

:python_manual
echo.
echo  1. Descarga Python desde https://www.python.org/downloads/
echo  2. Durante la instalacion marca la casilla "Add python.exe to PATH".
echo  3. Vuelve a abrir este archivo.
start "" "https://www.python.org/downloads/"
pause
exit /b 1

:sin_tk
echo.
echo  [ERROR] Tu Python no incluye la parte grafica (tcl/tk).
echo  Abre de nuevo el instalador de Python, elige "Modify" y marca "tcl/tk and IDLE".
pause
exit /b 1

:faltan
echo.
echo  [ERROR] Faltan archivos del programa. Deja juntos en la misma carpeta:
echo    Iniciar_Unificador_PDF.bat, unificador_pdf.py, motor_pdf.py y grilla_paginas.py
pause
exit /b 1

:error_venv
echo.
echo  [ERROR] No se pudo preparar el entorno de Python en:
echo    %VENV%
pause
exit /b 1

:error_pip
echo.
echo  [ERROR] No se pudieron instalar los componentes.
echo  Revisa tu conexion a internet y vuelve a abrir este archivo.
echo  Si estas en una red con proxy o firewall, prueba desde otra red.
pause
exit /b 1
