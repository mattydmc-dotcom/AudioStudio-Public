@echo off
setlocal
cd /d "%~dp0"
set "PREP=%~dp0.."
if exist "%PREP%\.portable-build\python\tools\python.exe" goto build
echo Incolla il percorso della cartella Music Library gia preparata
echo (quella che contiene .portable-build).
set /p "PREP=Cartella: "
set "PREP=%PREP:"=%"
if exist "%PREP%\portable.flag" for %%I in ("%PREP%\..") do set "PREP=%%~fI"
:build
set "PY=%PREP%\.portable-build\python\tools\python.exe"
if not exist "%PY%" goto fail
"%PY%" -I "%~dp0assemble_v1.py"
if errorlevel 1 goto fail
pause
exit /b 0
:fail
echo Creazione non completata. La versione di collaudo non e stata modificata.
pause
exit /b 1
