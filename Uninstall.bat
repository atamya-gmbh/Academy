@echo off
rem ======================================================================
rem  ATAMYA Cloud Academy - Dataset Uninstaller
rem  Start per Doppelklick. Benoetigt KEIN installiertes Python
rem  (nutzt dieselbe portable Laufzeit wie Installer.bat, Ordner runtime).
rem  Entfernt genau das, was der Installer im Zielsystem aus demo-target.txt
rem  angelegt hat (Installationsprotokoll installation_<system>.json):
rem    - Domains mit ALLEN Daten (auch manuell ergaenzte Objekte)
rem    - nur die vom Installer hochgeladenen Assets
rem    - vom Installer angelegte Kategoriebaeume, Kontexte, Masssysteme
rem  Datensprachen bleiben erhalten.
rem ======================================================================
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
set "RT=%~dp0runtime"
set "PY=%RT%\python\python.exe"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONDONTWRITEBYTECODE=1"
title ATAMYA Dataset Uninstaller

if not exist "%~dp0demo-target.txt" if not exist "%~dp0data-target.txt" (
  echo.
  echo  FEHLER: demo-target.txt nicht gefunden.
  echo  Die Datei muss im selben Ordner wie Uninstall.bat liegen.
  goto :fail
)

if not exist "%PY%" call :setup
if not exist "%PY%" goto :fail

if "%~1"=="" goto :menu
"%PY%" "%~dp0uninstall.py" %*
set "RC=%ERRORLEVEL%"
goto :result

:menu
echo.
echo  ==============================================
echo   ATAMYA Cloud Academy - Dataset Uninstaller
echo  ==============================================
echo   1  Plan anzeigen  (es wird nichts geloescht)
echo   2  Deinstallieren
echo   0  Beenden
echo.
set "CHOICE="
set /p "CHOICE=  Auswahl: "
if "%CHOICE%"=="1" set "ARGS=--mode plan" & goto :run
if "%CHOICE%"=="2" goto :confirm
if "%CHOICE%"=="0" goto :eof
goto :menu

:confirm
echo.
echo  ACHTUNG: Die Deinstallation LOESCHT im Zielsystem aus demo-target.txt
echo  die installierten Domains mit allen Daten - auch manuell ergaenzte.
echo  Das kann nicht rueckgaengig gemacht werden. Vorher Plan (1) pruefen.
echo.
set "OK="
set /p "OK=  Zum Bestaetigen LOESCHEN eingeben: "
if not "%OK%"=="LOESCHEN" (
  echo  Abgebrochen - es wurde nichts geloescht.
  goto :menu
)
set "ARGS=--mode uninstall"

:run
echo.
"%PY%" "%~dp0uninstall.py" %ARGS%
set "RC=%ERRORLEVEL%"

:result
echo.
if "%RC%"=="0" echo  Ergebnis: OK
if "%RC%"=="1" echo  Ergebnis: FEHLER - Details im Protokoll unter _work\runs\
if "%RC%"=="2" echo  Ergebnis: unvollstaendig - Details im Protokoll unter _work\runs\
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
