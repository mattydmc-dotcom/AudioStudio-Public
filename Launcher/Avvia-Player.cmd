@echo off
setlocal
cd /d "%~dp0"
set "PY="
if exist "%~dp0..\.portable-build\python\tools\python.exe" set "PY=%~dp0..\.portable-build\python\tools\python.exe"
if defined PY goto launch
if exist "%~dp0DATA\player-runtime.txt" set /p "PY="<"%~dp0DATA\player-runtime.txt"
if defined PY if exist "%PY%" goto launch
echo Apri almeno una volta Player dalla Home oppure indica il runtime gia preparato.
set /p "PREP=Cartella precedente: "
set "PREP=%PREP:"=%"
if exist "%PREP%\portable.flag" for %%I in ("%PREP%\..") do set "PREP=%%~fI"
set "PY=%PREP%\.portable-build\python\tools\python.exe"
if not exist "%PY%" goto fail
:launch
for %%I in ("%PY%") do set "PYW=%%~dpIpythonw.exe"
if exist "%PYW%" (
  start "" "%PYW%" -I "%~dp0player_standalone.py" %*
) else (
  "%PY%" -I "%~dp0player_standalone.py" %*
)
exit /b
:fail
echo Runtime Qt locale non trovato. Usa la cartella Music Library gia preparata.
pause
exit /b 1
