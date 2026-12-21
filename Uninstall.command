#!/bin/bash
# ATAMYA Cloud Academy - Dataset Uninstaller (macOS). Start per Doppelklick.
# Beim ersten Mal ggf. im Terminal: chmod +x Installer.command Uninstall.command
exec /bin/bash "$(cd "$(dirname "$0")" && pwd)/runtime/start-unix.sh" uninstall "$@"
