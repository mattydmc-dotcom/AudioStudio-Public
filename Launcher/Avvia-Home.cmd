@echo off
setlocal
cd /d "%~dp0"
set "PREP=%~1"
if not defined PREP if exist "%~dp0..\.portable-build\python\tools\python.exe" set "PREP=%~dp0.."
if not defined PREP (
  echo Incolla il percorso della cartella Music Library gia preparata
  echo quella che contiene .portable-build.
  set /p "PREP=Cartella precedente: "
)
if not defined PREP goto fail
set "PREP=%PREP:"=%"
if exist "%PREP%\portable.flag" for %%I in ("%PREP%\..") do set "PREP=%%~fI"
set "PY=%PREP%\.portable-build\python\tools\python.exe"
if not exist "%PY%" goto fail
"%PY%" -I -c "import PySide6.QtWidgets" || goto fail
"%PY%" -I "%~dp0home.py"
if errorlevel 1 goto fail
exit /b 0
:fail
echo Runtime Qt locale non trovato o avvio non riuscito.
echo Nessun componente verra installato.
pause
exit /b 1
