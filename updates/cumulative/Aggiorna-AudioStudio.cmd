@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0apply_update.py" (
  echo Estrai tutti i file dello ZIP prima di avviare questo aggiornamento.
  pause
  exit /b 1
)
echo Chiudi AudioStudio, Music Library, Player e Video Studio prima di continuare.
pause
set "ROOT="
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "Add-Type -AssemblyName System.Windows.Forms; $d=New-Object Windows.Forms.FolderBrowserDialog; $d.Description='Seleziona la cartella contenente AudioStudio.exe'; if($d.ShowDialog() -eq 'OK'){ $d.SelectedPath }"`) do set "ROOT=%%i"
if not defined ROOT exit /b 1
if not exist "%ROOT%\.portable-build\python\tools\python.exe" (
  echo Runtime AudioStudio non trovato. Seleziona la cartella giusta.
  pause
  exit /b 1
)
"%ROOT%\.portable-build\python\tools\python.exe" -I "%~dp0apply_update.py" "%ROOT%"
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
