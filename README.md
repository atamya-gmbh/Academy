# ATAMYA Cloud Academy

Die **ATAMYA Cloud Academy** ist die Self-Learning-Plattform für die ATAMYA Cloud. Schulungsunterlagen, Lernpfade und Übungen werden über die **ATAMYA Academy** bereitgestellt, damit Kunden, Partner und Mitarbeitende die ATAMYA Cloud eigenständig und im eigenen Tempo kennenlernen können.

Dieses Repository enthält den **Dataset Installer**, der die Lerndaten der Academy in einem ATAMYA-System anlegt, zusammen mit den Basisdaten.

---

## Download

Unter **[Releases](https://github.com/atamya-gmbh/Academy/releases)** die neueste Version wählen und **Source code (zip)** herunterladen. Das ZIP enthält den kompletten Installer für Windows und macOS samt Basisdaten – es muss nichts zusammenkopiert werden.

Alternativ: grüner Button **Code › Download ZIP** (aktueller Entwicklungsstand) oder `git clone`.

---

## Inhalt des Repositorys

| Datei / Ordner | Beschreibung |
|---|---|
| `Installer.bat` / `Uninstall.bat` | Start bzw. Deinstallation unter Windows (Doppelklick, kein Python nötig) |
| `Installer.command` / `Uninstall.command` | Start bzw. Deinstallation unter macOS |
| `demo-target.txt` | Zielsystem, API-Key, Domains – **vor dem Start anpassen** |
| `Anleitung Dataset Installer.pdf` | Anleitung mit allen Details |
| `install.py`, `uninstall.py`, `installer/` | Programmcode des Installers |
| `runtime/` | portable Python-Laufzeiten für Windows und macOS |
| `Academy Master - Basisdaten/` | Basisdaten: `Assets`, `Data_Object`, `Domain`, `System`, `Workflow` |

---

## Installation

1. **Release-ZIP herunterladen und entpacken**
   (siehe *Download*). Unter Windows das ZIP vorher nicht aus dem Browser heraus öffnen, sondern zuerst speichern und dann *Alle extrahieren*.

2. **`demo-target.txt` anpassen**
   Die Datei im entpackten Ordner mit einem Texteditor öffnen und mindestens eintragen:
   - `Url:` Adresse des ATAMYA-Zielsystems
   - `API-Key:` API-Schlüssel des Zielsystems mit Schreibrechten (vertraulich, nicht weitergeben)

   Optional lassen sich dort Domains, Installer-Rolle und der Pfad zu den Basisdaten festlegen.

3. **`Installer.bat` ausführen**
   Per Doppelklick starten (Mac: `Installer.command`). Im Menü zuerst mit **1** den Plan prüfen, dann mit **3** installieren. Der Installer prüft das Ergebnis anschließend selbst und kann beliebig oft wiederholt werden.

> 📄 **Alle Details** zu Voraussetzungen, Konfiguration, Deinstallation und Fehlerbehebung stehen in **`Anleitung Dataset Installer.pdf`**.

> ⚠️ Wer den Installer direkt aus einem geklonten Repository startet: `demo-target.txt` mit eingetragenem API-Key **nie committen**. Am einfachsten vorher `git update-index --skip-worktree demo-target.txt` ausführen.

---

## Versionierung

Jede ausgelieferte Version ist ein **GitHub-Release** mit einem Tag (z. B. `v1.5.0` oder `2026-12-21`). Das Release-ZIP erstellt GitHub automatisch aus dem Stand des Tags.

---

## Support & Kontakt

Fragen, Fehler oder Verbesserungsvorschläge bitte als **[Issue](https://github.com/atamya-gmbh/Academy/issues)** in diesem Repository anlegen.
Sicherheitslücken bitte **nicht** als Issue melden, sondern wie in **[SECURITY.md](SECURITY.md)** beschrieben.

**ATAMYA GmbH** – Product Cloud Unit

---

## Lizenz

Lizenziert unter der **[Apache License 2.0](LICENSE)**, Hinweise siehe **[NOTICE](NOTICE)**.
Die mitgelieferten Laufzeiten in `runtime/` (Python, openpyxl, et_xmlfile) stehen unter ihren eigenen Lizenzen.

© 2026 ATAMYA GmbH
