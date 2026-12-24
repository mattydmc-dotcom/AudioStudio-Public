@echo off
setlocal
cd /d "%~dp0"
set "PREP=%~1"
if not defined PREP if exist "%~dp0..\.portable-build\python\tools\python.exe" set "PREP=%~dp0.."
if not defined PREP (
  echo Incolla il percorso della cartella Music Library gia preparata
  set /p "PREP=Cartella precedente: "
)
if not defined PREP goto fail
set "PREP=%PREP:"=%"
if exist "%PREP%\portable.flag" for %%I in ("%PREP%\..") do set "PREP=%%~fI"
set "PY=%PREP%\.portable-build\python\tools\python.exe"
if not exist "%PY%" goto fail
"%PY%" -I -c "import sys; sys.path.insert(0,sys.argv[1]); import mutagen,imageio_ffmpeg" "%~dp0PlayerDeps" && goto done
echo Scarico solo le due dipendenze del Player in Launcher\PlayerDeps.
echo Nessuna installazione di sistema o nuova build.
"%PY%" -I -m pip install --disable-pip-version-check --only-binary=:all: --target "%~dp0PlayerDeps" mutagen==1.47.0 imageio-ffmpeg==0.6.0
if errorlevel 1 goto fail
"%PY%" -I -c "import sys; sys.path.insert(0,sys.argv[1]); import mutagen,imageio_ffmpeg" "%~dp0PlayerDeps"
if errorlevel 1 goto fail
:done
echo Player pronto. Ora puoi avviare Avvia-Home.cmd.
pause
exit /b 0
:fail
echo Preparazione Player non completata. Nessun programma di sistema e stato modificato.
pause
exit /b 1
