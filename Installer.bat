@echo off
rem ======================================================================
rem  ATAMYA Cloud Academy - Dataset Installer
rem  Start per Doppelklick. Benoetigt KEIN installiertes Python:
rem  beim ersten Start wird die mitgelieferte portable Python-Laufzeit
rem  (runtime\python-3.12.8-embed-amd64.zip) nach runtime\python entpackt.
rem  Zielsystem, API-Key, Domains und Pfade: demo-target.txt (gleicher Ordner)
rem  Aufruf mit Parametern ist moeglich, z. B.:  Installer.bat --mode verify
rem ======================================================================
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
set "RT=%~dp0runtime"
set "PY=%RT%\python\python.exe"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONDONTWRITEBYTECODE=1"
title ATAMYA Dataset Installer

if not exist "%~dp0demo-target.txt" if not exist "%~dp0data-target.txt" (
  echo.
  echo  FEHLER: demo-target.txt nicht gefunden.
  echo  Die Datei muss im selben Ordner wie Installer.bat liegen.
  goto :fail
)

if not exist "%PY%" call :setup
if not exist "%PY%" goto :fail

if "%~1"=="" goto :menu
"%PY%" "%~dp0install.py" %*
set "RC=%ERRORLEVEL%"
goto :result

:menu
echo.
echo  ==============================================
echo   ATAMYA Cloud Academy - Dataset Installer
echo  ==============================================
echo   1  Plan anzeigen  (es wird nichts geschrieben)
echo   2  Plan mit Details (Dateizuordnung je Objekt)
echo   3  Installieren
echo   4  Pruefen (Soll/Ist-Vergleich)
echo   0  Beenden
echo.
set "CHOICE="
set /p "CHOICE=  Auswahl: "
if "%CHOICE%"=="1" set "ARGS=--mode plan" & goto :run
if "%CHOICE%"=="2" set "ARGS=--mode plan --verbose" & goto :run
if "%CHOICE%"=="3" goto :confirm
if "%CHOICE%"=="4" set "ARGS=--mode verify" & goto :run
if "%CHOICE%"=="0" goto :eof
goto :menu

:confirm
echo.
echo  ACHTUNG: Die Installation schreibt in das Zielsystem aus demo-target.txt.
echo  Vorher sollte der Plan (1) geprueft worden sein.
set "OK="
set /p "OK=  Wirklich installieren? (J/N): "
if /i not "%OK%"=="J" goto :menu
set "ARGS=--mode install"

:run
echo.
"%PY%" "%~dp0install.py" %ARGS%
set "RC=%ERRORLEVEL%"

:result
echo.
if "%RC%"=="0" echo  Ergebnis: OK
if "%RC%"=="1" echo  Ergebnis: FEHLER - Details im Protokoll unter _work\runs\
if "%RC%"=="2" echo  Ergebnis: Pruefung mit Abweichungen - Details im Protokoll unter _work\runs\
echo.
if not "%~1"=="" goto :eof
pause
goto :menu

rem ---------------------------------------------------------------------
:setup
echo.
echo  Erster Start: portable Python-Laufzeit wird eingerichtet ...
if not exist "%RT%\python-3.12.8-embed-amd64.zip" (
  echo  FEHLER: runtime\python-3.12.8-embed-amd64.zip fehlt.
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='Stop';" ^
  "Expand-Archive -LiteralPath '%RT%\python-3.12.8-embed-amd64.zip' -DestinationPath '%RT%\python' -Force;" ^
  "Copy-Item -LiteralPath '%RT%\python312._pth' -Destination '%RT%\python\python312._pth' -Force;" ^
  "Get-ChildItem -LiteralPath '%RT%' -Recurse -File | Unblock-File"
if errorlevel 1 (
  echo  FEHLER: Entpacken fehlgeschlagen.
  exit /b 1
)
"%PY%" -c "import ssl, openpyxl; print('  Python', __import__('sys').version.split()[0], '/ openpyxl', openpyxl.__version__, '- bereit')"
if errorlevel 1 (
  echo  FEHLER: Python-Laufzeit startet nicht. Wird python.exe im OneDrive-Ordner blockiert?
  exit /b 1
)
exit /b 0

:fail
echo.
pause
exit /b 1
