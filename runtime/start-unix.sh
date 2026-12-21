#!/bin/bash
# ======================================================================
#  ATAMYA Cloud Academy - Start des Installers/Uninstallers auf macOS
#  (gemeinsames Startskript fuer Installer.command und Uninstall.command)
#
#  Benoetigt KEIN installiertes Python: beim ersten Start wird die
#  mitgelieferte portable Python-Laufzeit (python-build-standalone,
#  runtime/cpython-3.12.*-<arch>-apple-darwin-install_only.tar.gz) nach
#  runtime/mac-<arch>/ entpackt. Die Python-Skripte sind dieselben wie
#  unter Windows (install.py, uninstall.py).
#
#  Aufruf:  start-unix.sh install|uninstall [Parameter fuer das Python-Skript]
# ======================================================================
set -u
TOOL="${1:-install}"; shift || true
RT="$(cd "$(dirname "$0")" && pwd)"            # .../runtime
DIR="$(dirname "$RT")"                          # Paketordner
cd "$DIR" || exit 1

case "$(uname -s)" in
  Darwin) OS="apple-darwin" ;;
  Linux)  OS="unknown-linux-gnu" ;;             # nur fuer Tests; ausgeliefert werden die macOS-Laufzeiten
  *) echo " FEHLER: Betriebssystem $(uname -s) wird nicht unterstuetzt."; exit 1 ;;
esac
case "$(uname -m)" in
  arm64|aarch64) ARCH="aarch64" ;;
  x86_64)        ARCH="x86_64" ;;
  *) echo " FEHLER: Prozessor $(uname -m) wird nicht unterstuetzt."; exit 1 ;;
esac
PYDIR="$RT/mac-$ARCH"
[ "$OS" = "unknown-linux-gnu" ] && PYDIR="$RT/linux-$ARCH"
PY="$PYDIR/python/bin/python3"

pause() { [ -t 0 ] && read -r -p " Weiter mit der Eingabetaste ... " _; }

setup() {
  echo
  echo " Erster Start: portable Python-Laufzeit wird eingerichtet ..."
  local archive
  archive="$(ls "$RT"/cpython-3.12.*-"$ARCH"-"$OS"-install_only.tar.gz 2>/dev/null | sort | tail -1)"
  if [ -z "$archive" ]; then
    echo " FEHLER: Laufzeit fuer $ARCH-$OS fehlt im Ordner runtime."
    return 1
  fi
  rm -rf "$PYDIR" && mkdir -p "$PYDIR" || return 1
  tar -xzf "$archive" -C "$PYDIR" || { echo " FEHLER: Entpacken fehlgeschlagen."; return 1; }
  if [ "$OS" = "apple-darwin" ]; then
    # Gatekeeper: Download-Kennzeichnung der eigenen Laufzeit entfernen, sonst blockiert macOS python3
    xattr -dr com.apple.quarantine "$PYDIR" 2>/dev/null
    # Zertifikate aus dem macOS-Schluesselbund (inkl. Firmen-Zertifikaten im System-Schluesselbund)
    security find-certificate -a -p /System/Library/Keychains/SystemRootCertificates.keychain > "$PYDIR/certs.pem" 2>/dev/null
    security find-certificate -a -p /Library/Keychains/System.keychain >> "$PYDIR/certs.pem" 2>/dev/null
  fi
  env_setup
  "$PY" -c "import ssl, openpyxl, sys; print('  Python', sys.version.split()[0], '/ openpyxl', openpyxl.__version__, '- bereit')" \
    || { echo " FEHLER: Python-Laufzeit startet nicht."; return 1; }
}

env_setup() {
  local wheels=""
  for w in "$RT"/openpyxl-*.whl "$RT"/et_xmlfile-*.whl; do [ -f "$w" ] && wheels="$wheels${wheels:+:}$w"; done
  export PYTHONPATH="$wheels"                   # openpyxl laeuft direkt aus den Wheel-Dateien
  export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 PYTHONIOENCODING=utf-8
  if [ -s "$PYDIR/certs.pem" ]; then
    export SSL_CERT_FILE="$PYDIR/certs.pem"
  elif [ -f /etc/ssl/certs/ca-certificates.crt ]; then
    export SSL_CERT_FILE="${SSL_CERT_FILE:-/etc/ssl/certs/ca-certificates.crt}"
  fi
}

if [ ! -f "$DIR/demo-target.txt" ] && [ ! -f "$DIR/data-target.txt" ]; then
  echo
  echo " FEHLER: demo-target.txt nicht gefunden."
  echo " Die Datei muss im selben Ordner wie Installer.command liegen."
  pause; exit 1
fi
if [ ! -x "$PY" ]; then setup || { pause; exit 1; }; fi
env_setup

if [ "$TOOL" = "uninstall" ]; then SCRIPT="$DIR/uninstall.py"; TITLE="Dataset Uninstaller"; else SCRIPT="$DIR/install.py"; TITLE="Dataset Installer"; fi
printf '\033]0;ATAMYA %s\007' "$TITLE"

result() {
  echo
  case "$1" in
    0) echo " Ergebnis: OK" ;;
    1) echo " Ergebnis: FEHLER - Details im Protokoll unter _work/runs/" ;;
    2) echo " Ergebnis: unvollstaendig bzw. Abweichungen - Details im Protokoll unter _work/runs/" ;;
  esac
  echo
}

if [ $# -gt 0 ]; then                           # Parameter: direkt ausfuehren, kein Menue
  "$PY" "$SCRIPT" "$@"; rc=$?; result $rc; exit $rc
fi

while true; do
  echo
  echo " =============================================="
  echo "  ATAMYA Cloud Academy - $TITLE"
  echo " =============================================="
  if [ "$TOOL" = "uninstall" ]; then
    echo "  1  Plan anzeigen  (es wird nichts geloescht)"
    echo "  2  Deinstallieren"
  else
    echo "  1  Plan anzeigen  (es wird nichts geschrieben)"
    echo "  2  Plan mit Details (Dateizuordnung je Objekt)"
    echo "  3  Installieren"
    echo "  4  Pruefen (Soll/Ist-Vergleich)"
  fi
  echo "  0  Beenden"
  echo
  read -r -p "  Auswahl: " choice || exit 0
  args=()
  if [ "$TOOL" = "uninstall" ]; then
    case "$choice" in
      1) args=(--mode plan) ;;
      2) echo
         echo "  ACHTUNG: Die Deinstallation LOESCHT im Zielsystem aus demo-target.txt"
         echo "  die installierten Domains mit allen Daten - auch manuell ergaenzte."
         echo "  Das kann nicht rueckgaengig gemacht werden. Vorher Plan (1) pruefen."
         echo
         read -r -p "  Zum Bestaetigen LOESCHEN eingeben: " ok
         if [ "$ok" != "LOESCHEN" ]; then echo "  Abgebrochen - es wurde nichts geloescht."; continue; fi
         args=(--mode uninstall) ;;
      0) exit 0 ;;
      *) continue ;;
    esac
  else
    case "$choice" in
      1) args=(--mode plan) ;;
      2) args=(--mode plan --verbose) ;;
      3) echo
         echo "  ACHTUNG: Die Installation schreibt in das Zielsystem aus demo-target.txt."
         echo "  Vorher sollte der Plan (1) geprueft worden sein."
         read -r -p "  Wirklich installieren? (J/N): " ok
         case "$ok" in J|j) args=(--mode install) ;; *) continue ;; esac ;;
      4) args=(--mode verify) ;;
      0) exit 0 ;;
      *) continue ;;
    esac
  fi
  echo
  "$PY" "$SCRIPT" "${args[@]}"; rc=$?
  result $rc
  pause
done
