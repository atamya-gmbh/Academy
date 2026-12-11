# ATAMYA Cloud Academy

Die **ATAMYA Cloud Academy** ist die Self-Learning-Plattform für die ATAMYA Cloud. Schulungsunterlagen, Lernpfade und Übungen werden über die **ATAMYA Academy** bereitgestellt, damit Kunden, Partner und Mitarbeitende die ATAMYA Cloud eigenständig und im eigenen Tempo kennenlernen können.

Dieses Repository enthält den **Dataset Installer**, der die Lerndaten der Academy in einem ATAMYA-System anlegt.

---

## Inhalt des Repositorys

| Datei / Ordner | Beschreibung |
|---|---|
| `ATAMYA-Academy-Installer-<JJJJ-MM-TT>.zip` | Installer-Archiv mit den Lerndaten der Academy |
| `README.md` | Diese Datei |

---

## Installation

1. **ZIP herunterladen und entpacken**
   Das aktuelle ZIP-Archiv aus diesem Repository herunterladen und entpacken.

2. **`demo-target.txt` anpassen**
   Die Datei im entpackten Ordner mit einem Texteditor öffnen und mindestens eintragen:
   - `Url:` Adresse des ATAMYA-Zielsystems
   - `API-Key:` API-Schlüssel des Zielsystems mit Schreibrechten (vertraulich, nicht weitergeben)

   Optional lassen sich dort Domains, Installer-Rolle und der Pfad zu den Basisdaten festlegen.

3. **`Installer.bat` ausführen**
   Per Doppelklick starten (Mac: `Installer.command`). Im Menü zuerst mit **1** den Plan prüfen, dann mit **3** installieren. Der Installer prüft das Ergebnis anschließend selbst und kann beliebig oft wiederholt werden.

> 📄 **Alle Details** zu Voraussetzungen, Konfiguration, Deinstallation und Fehlerbehebung stehen in der Anleitung **`Anleitung Dataset Installer.pdf`** im Installer-Paket.

---

## Versionierung

Die Installer-Archive folgen dem Schema `ATAMYA-Academy-Installer-<JJJJ-MM-TT>.zip`.

---

## Support & Kontakt

Fragen, Fehler oder Verbesserungsvorschläge bitte als **[Issue](https://github.com/atamya-gmbh/Academy/issues)** in diesem Repository anlegen.

**ATAMYA GmbH** – Product Cloud Unit

---

© ATAMYA GmbH. Alle Rechte vorbehalten.
