# ATAMYA Cloud Academy – Dataset Installer
 
Der Installer richtet in einem ATAMYA-System die Lerndaten für die Academy-Kurse ein.
Grundlage sind die Dateien im Ordner `Academy Master - Basisdaten` (nicht Teil dieses Pakets).
 
## Inhalt dieses Pakets
 
```
Installer.bat        Start per Doppelklick (Windows, kein Python nötig)
Uninstall.bat        Deinstallation per Doppelklick (entfernt, was der Installer angelegt hat)
Installer.command    Start auf dem Mac per Doppelklick (gleiche Funktion wie Installer.bat)
Uninstall.command    Deinstallation auf dem Mac (gleiche Funktion wie Uninstall.bat)
demo-target.txt      Zielsystem, API-Key, Domains, Pfad zu den Basisdaten
install.py           Installer
uninstall.py         Deinstallation
installer\           Installer-Module
runtime\             portable Python-Laufzeiten: Windows (zip, entpackt nach runtime\python\) und
                     macOS Apple Silicon/Intel (tar.gz, entpackt nach runtime/mac-<arch>/), start-unix.sh
README.md            diese Anleitung
Anleitung Dataset Installer.pdf  Kurzanleitung für Anwender (Quelle: Word-Datei im Ordner Dataset Installer)
```
 
Die Auslieferungs-ZIPs erstellt `ZIP erstellen.bat` im Ordner `Dataset Installer` (nicht Teil des Pakets) –
aufgeteilt, damit jede Datei unter dem GitHub-Limit von 100 MB bleibt:
- `ATAMYA-Academy-Installer-Windows-<Datum>.zip` (ca. 11 MB) und `ATAMYA-Academy-Installer-Mac-<Datum>.zip`
  (ca. 43 MB) – jeweils Installer, Laufzeit für das System, `Anleitung Dataset Installer.pdf`, leerer Ordner
  `Academy Master - Basisdaten` (Platzhalter; der Installer überspringt ihn bei der Suche)
- `ATAMYA-Academy-Basisdaten-Assets-<Datum>.zip` – `Academy Master - Basisdaten/Assets`; die Bilder kommen wahlweise
  aus `Assets` (Original) oder `Assets_small` (komprimiert) – `ZIP erstellen.bat` fragt danach, im ZIP heißt der
  Ordner immer `Assets`
- `ATAMYA-Academy-Basisdaten-Daten-<Datum>.zip` – `Academy Master - Basisdaten/Data_Object`, `Domain`, `System`, `Workflow`
 
Alle drei in denselben Ordner entpacken (oder die Basisdaten-ZIPs in den Installer-Ordner). Das Skript setzt die
Ausführungsrechte für die Mac-Startdateien, ersetzt Url und API-Key in `demo-target.txt` durch Platzhalter, prüft
die in `Domain:`-Zeilen genannten Datendateien und warnt bei ZIPs über 100 MB. Nicht ins ZIP kommen `README.md`,
Kopien der `demo-target.txt`, Protokoll- und Ergebnisdateien. Optionen: `--assets original|small` (Bildvariante ohne Rückfrage), `--platform win|mac` (nur ein Installer-ZIP), `--no-data` (nur
Installer-ZIPs), `--data <pfad>`, `--keep-key` (Url und Schlüssel behalten, nur intern).
Ein von Hand (z. B. im Explorer) gepacktes ZIP verliert die Mac-Ausführungsrechte.
 
Beim Weitergeben als ZIP:
- **API-Key:** `demo-target.txt` enthält den API-Key des eingetragenen Systems. Für jedes Zielsystem bzw.
  jeden Kunden die Datei mit dessen URL und Schlüssel versehen – oder den Schlüssel vor dem Packen entfernen.
- Nach einem Lauf entstehen `runtime\python\` und `_work\` (Protokolle, Arbeitskopien). Beide gehören nicht
  ins ZIP; sie werden bei Bedarf neu angelegt.
- `installation_<system>.json` (Installationsprotokoll je Zielsystem) gehört ebenfalls nicht ins ZIP, muss aber
  dort bleiben, wo installiert wurde – ohne diese Datei weiß `Uninstall.bat` nicht, was zu entfernen ist.
 
> **Status 08.12.2026:** Version 1.1 mit Windows-Start ohne Python – Schritte `system`, `service`, `security`, `tools`.
> Nur im Modus `plan` gegen das Demo-System `academy-apc-005` geprüft. Eine echte Installation ist noch nicht gelaufen.
 
## Start unter Windows – ohne Python (empfohlen)
 
1. `demo-target.txt` im selben Ordner wie `Installer.bat` prüfen (siehe unten).
2. **Doppelklick auf `Installer.bat`**.
3. Menü: `1` Plan anzeigen · `2` Plan mit Details · `3` Installieren (mit Rückfrage) · `4` Prüfen · `0` Beenden.
 
Beim **ersten Start** entpackt `Installer.bat` die mitgelieferte portable Python-Laufzeit
(`runtime\python-3.12.8-embed-amd64.zip`, offizielles „embeddable package“ von python.org) nach
`runtime\python\` – ohne Installation und ohne Administratorrechte. Dafür nutzt sie das in Windows
eingebaute PowerShell. Danach startet der Installer sofort.
 
Parameter gehen auch direkt, z. B. `Installer.bat --mode verify` oder `Installer.bat --domains tools`.
 
Mögliche Hürden:
- Blockiert eine Unternehmensrichtlinie (AppLocker/SmartScreen) Programme im OneDrive-Ordner, den Ordner
  Installer-Ordner und den Ordner `Academy Master - Basisdaten` z. B. nach `C:\ATAMYA\` kopieren und
  `Basisdaten:` in `demo-target.txt` anpassen (oder die Zeile entfernen, wenn beide Ordner nebeneinander liegen).
- Der entpackte Ordner `runtime\python\` (ca. 25 MB) kann jederzeit gelöscht werden; er entsteht beim nächsten Start neu.
 
## Start auf dem Mac – ohne Python
 
1. ZIP mit dem Finder (Doppelklick) entpacken.
2. `demo-target.txt` prüfen (siehe unten).
3. **Doppelklick auf `Installer.command`** – es öffnet sich das Terminal mit demselben Menü wie unter Windows
   (`1` Plan · `2` Plan mit Details · `3` Installieren · `4` Prüfen · `0` Beenden).
   Deinstallation entsprechend mit `Uninstall.command`.
 
Beim ersten Start entpackt das Skript die passende portable Python-Laufzeit (Apple Silicon oder Intel, je
ca. 22 MB, python-build-standalone) nach `runtime/mac-<arch>/` und übernimmt die Zertifikate aus dem macOS-
Schlüsselbund (auch Firmen-Zertifikate im System-Schlüsselbund). Keine Installation, keine Administratorrechte.
 
Mögliche Hürden:
- **„… kann nicht geöffnet werden, da Apple … nicht überprüfen konnte“** (Gatekeeper, weil das ZIP aus dem Internet/
  per Mail kam): Systemeinstellungen > Datenschutz & Sicherheit > bei `Installer.command` „Dennoch öffnen“ wählen
  (bis macOS 14 auch: Rechtsklick > Öffnen). Alternativ einmal im Terminal:
  `xattr -dr com.apple.quarantine "<Ordner des Installers>"`
- **„… konnte nicht ausgeführt werden, da Sie nicht über die nötigen Zugriffsrechte verfügen“** (ZIP nicht mit
  `ZIP erstellen.bat` gepackt): einmal im Terminal im Installer-Ordner `chmod +x *.command runtime/start-unix.sh`
  ausführen – oder ohne Doppelklick starten mit `bash Installer.command`.
- Der Ordner `runtime/mac-<arch>/` (ca. 70 MB entpackt) kann jederzeit gelöscht werden; er entsteht beim nächsten Start neu.
 
## demo-target.txt
 
Liegt im selben Ordner wie `Installer.bat` (alternativ als `data-target.txt`):
 
```
Url: https://academy-apc-005.atamya.cloud/de/
API-Key: <schlüssel>
Domain: tools, DataObjects_tools_no_ref_2026-07-23.xlsx
Domain: service
Domain: security
Installer-Rolle: admin
Basisdaten: C:\ATAMYA\Academy Master - Basisdaten
```
 
- `Domain`: je Domain eine Zeile `Domain: <Name>[, <Datendatei>]`, beliebig viele Zeilen. Ohne Angabe gilt `tools`.
  Die Datendatei ist optional: Dateiname aus `Data_Object` (`.xlsx` darf fehlen) oder Pfad. Ohne Angabe nimmt der
  Installer die neueste `DataObjects_<domain>_<Datum>.xlsx` (bzw. die no_ref-Datei, wenn eine verwiesene Domain
  fehlt). Mit `tools=tools_cp` landen die tools-Basisdaten in einer Domain mit anderer ID.
  Die ältere Schreibweise `Domain: tools, service, security` funktioniert weiterhin.
- `Url`: darf den Sprachpfad der Oberfläche (`/de/`) enthalten.
- `Installer-Rolle`: Rolle, die dem API-Key im Zielsystem zugeordnet ist (ATAMYA > API-Schlüssel).
  Die Domain-Dateien können Schreibrechte einschränken (tools: nur Gruppe Admins darf Stammdaten bearbeiten).
  Der Installer gibt dieser Rolle in jeder importierten Domain Lese- und Schreibrechte, damit sein eigener
  Datenimport nicht gesperrt wird. Alle anderen Rechte aus den Domain-Dateien bleiben unverändert.
  Ist eine Domain schon vorhanden und für die Rolle gesperrt, meldet das der Plan, und die Installation
  startet nicht; dann einmalig in ATAMYA (Domain > Berechtigungen) der Rolle „Domain bearbeiten“ und
  „Stammdaten bearbeiten“ erlauben.
- `Basisdaten`: absolut (Windows z. B. `C:\ATAMYA\Academy Master - Basisdaten`, Mac z. B.
  `/Users/<name>/ATAMYA/Academy Master - Basisdaten`) oder relativ zu `demo-target.txt`
  (z. B. `..\Academy Master - Basisdaten`). Ohne Angabe sucht der Installer einen Ordner
  `Academy Master - Basisdaten` im Installer-Ordner und in bis zu 5 übergeordneten Ordnern.
 
## Start mit installiertem Python (Alternative)
 
Python 3.9 oder neuer und `python -m pip install openpyxl`, dann im Ordner `Dataset Installer`:
 
| Befehl | Wirkung |
|---|---|
| `python install.py` | **Plan**: zeigt, was angelegt oder aktualisiert würde. Schreibt nichts. |
| `python install.py --verbose` | Plan inklusive Dateizuordnung je Objekt |
| `python install.py --mode install` | installiert und prüft anschließend |
| `python install.py --mode verify` | prüft nur, ob alles vollständig vorhanden ist |
| `python install.py --domains "service, security"` | andere Domains als in `demo-target.txt` (`"tools, <datei>.xlsx"` = eine Domain mit Datendatei) |
| `python install.py --skip-system` | ohne Schritt `system` (Schritt `assets` läuft immer) |
 
Rückgabewert: `0` = OK, `1` = Fehler, `2` = Prüfung mit Abweichungen.
Jeder Lauf schreibt Protokoll und Arbeitskopien nach `_work\runs\<Datum-Uhrzeit>-<Modus>\`.
 
## Deinstallation – Uninstall.bat
 
Doppelklick auf `Uninstall.bat` (gleicher Ordner wie `Installer.bat`, gleiche `demo-target.txt`):
`1` Plan anzeigen (löscht nichts) · `2` Deinstallieren (Bestätigung durch Eingabe von `LOESCHEN`) · `0` Beenden.
 
Entfernt wird genau, was der Installer im Zielsystem angelegt hat – laut Installationsprotokoll
`installation_<system>.json` neben `Installer.bat`:
 
| Was | Verhalten |
|---|---|
| Domains | werden **mit allen Daten gelöscht**, auch mit manuell ergänzten Objekten und Änderungen |
| Assets (Bilder, PDFs) | **nur** die vom Installer hochgeladenen Dateien; manuell hochgeladene und vorher vorhandene bleiben |
| Kategoriebäume, Kontext-Kategorien, Maßsysteme | nur die vom Installer neu angelegten; Maßsysteme/Einheiten nur, wenn nichts sie mehr verwendet |
| Datensprachen | bleiben erhalten |
 
Reihenfolge: Domains (verweisende zuerst) → Kategorien → Kontexte → Maßsysteme → Assets.
Der Installer schreibt das Protokoll bei jeder Installation fort; für Installationen vor dem 08.12.2026 wird es
einmalig aus den Laufprotokollen in `_work\runs` rekonstruiert (Dateien über Name und Uploadzeit zugeordnet;
nicht eindeutige werden nicht gelöscht und im Plan genannt). Nach vollständiger Deinstallation bleibt die Datei
leer bestehen. Rückgabewert: `0` = OK, `1` = Fehler, `2` = unvollständig.
 
## Ablauf
 
**1. `system`** – aus `System/Systemeinstellungen_<Datum>.xlsx`: fehlende Datensprachen, Maßsysteme mit
Einheiten, Kontext-Kategorien und Kategoriebäume (Blatt „Kategoriebäume“) anlegen. Vorhandenes bleibt unverändert, die Standardsprache wird nie geändert.
 
**2. `assets`** – lädt **alle** Dateien aus `Assets` (Bilder, PDFs) ins DAM, die dort noch nicht unter demselben
Dateinamen liegen – auch solche, die kein Datenobjekt verwendet. Hochgeladene Dateien stehen im
Installationsprotokoll und werden bei der Deinstallation wieder gelöscht.
 
**Dateizuordnung** – kommt bei jedem Lauf aus dem gewählten Datenfile: Die Datei-Spalten (`pictures`,
`doc_manual` …) nennen die Dateien als `uri:/<Dateiname>, uri:/<Dateiname>`; genau diese werden dem Objekt
zugeordnet, in dieser Reihenfolge. Nur wenn ein Datenfile in einer Spalte keine Dateinamen enthält, ordnet der
Installer über die Namen zu (tools: `sellingname`, service: `document_id`).
 
Ergebnisdateien jeder Installation (Installer-Ordner und Laufordner, nicht im ZIP, werden jedes Mal neu erstellt):
- `assets_<system>.csv` – jede Datei aus `Assets` mit ihrer TechId (hochgeladen / vorhanden)
- `image-map.csv` – Domain, Objekt-ID, Asset 1 … Asset n (Zuordnung dieses Laufs)
- `image-map_<system>.csv` – wie oben, zusätzlich TechId 1 … TechId n des Zielsystems
 
**3. Domains** – Domains, auf die andere verweisen, zuerst (derzeit `service` → `security` → `tools`). Je Domain:
1. **Dateien**: Zuordnung wie oben beschrieben; die Dateien liegen nach Schritt `assets` bereits im DAM. In die
   Import-Kopie kommen statt der Dateinamen die TechIds dieses Systems.
2. **Datenmodell**: neueste `Domain/Domain_<domain>_<Datum>.xlsx` → Import.
3. **Daten**: die Datendatei aus der `Domain:`-Zeile, sonst die neueste `Data_Object/DataObjects_<domain>_<Datum>.xlsx` → Import. Fehlt eine Domain, auf die sie
   verweist, nimmt der Installer stattdessen `DataObjects_<domain>_no_ref_<Datum>.xlsx`.
   Bei Domains mit Verweisen in zwei Durchgängen, damit alle Verweise aufgelöst werden.
   Strukturierte Tabellen (z. B. `drill_diameter`) stehen in den Datenpaketen im alten Exportformat. Der Installer
   wandelt sie in seiner Import-Kopie ins aktuelle ATAMYA-Format um (`{"columns":…,"rows":[{"cells":…}]}`,
   Spaltenbeschreibung aus dem Zielsystem). Setzt der Import sie trotzdem nicht, schreibt er sie per Schnittstelle nach.
4. **Prüfung**: Objekttypen, Attribute, Objekte, Gruppen, Dateien, Verweise, Tabellen und Kategoriezuordnungen.
 
Neue Basisdaten einspielen: Datei mit neuerem Datum im Namen in den jeweiligen Ordner legen – der Installer
nimmt automatisch die neueste.
 
### Was der Installer an den Kopien der Excel-Dateien korrigiert
 
Die Originale bleiben unverändert.
- Formeln (z. B. Spalte „Object Type ID“) werden durch ihre Ergebnisse ersetzt.
- Ungültige „Object Type ID“ (z. B. `0.0` in der Security-Datei) wird aus der Spalte „Object Type“ übernommen.
- Berechtigungen für Einzelbenutzer (`atamya`) werden weggelassen.
- Datei-Spalten (`pictures`, `doc_manual`) werden durch die Kennungen der DAM-Dateien ersetzt.
 
### Bekannte Punkte in den Basisdaten (Stand 08.12.2026)
 
- `DataObjects_tools_…`: 9 Meißel/Hämmer und der Seitengriff verweisen auf falsche Bilder – der Installer
  ordnet über den Namen zu und ist davon nicht betroffen.
- `DataObjects_service_…`: `m_HR010G` verweist auf `manual_DHR400.pdf` und umgekehrt – ebenfalls durch die
  Namenszuordnung korrigiert.
- Für `Akku-Kombihammer DHR243` fehlt eine Bilddatei (`DHR243.jpg`) im Ordner `Assets`.
 
## Aufbau
 
```
Installer.bat              Start per Doppelklick (Windows, ohne Python)
runtime\                   portable Python 3.12 (zip) + openpyxl, et_xmlfile (wheel) + python312._pth
install.py                 Aufruf, Reihenfolge, Protokoll
Uninstall.bat, uninstall.py  Deinstallation
Installer.command, Uninstall.command, runtime/start-unix.sh  Mac-Start (gleiche Python-Skripte)
installer\manifest.py      Installationsprotokoll (was wurde angelegt)
installer\config.py        demo-target.txt, Pfade, neueste Basisdatei
installer\client.py        GraphQL + REST (Upload, Vorgangs-Status, Wiederholungen)
installer\xlsx.py          Lesen und Anpassen der Excel-Dateien
installer\assets.py        Dateizuordnung und DAM-Upload
installer\step_system.py   Schritt system
installer\step_assets.py   Schritt assets (alle Dateien aus Assets ins DAM, TechIds -> assets_<system>.csv)
installer\step_domain.py   Schritt je Domain
```
 
Entwicklungsunterlagen (agent.md, schema.graphql, PIM-API.md) liegen im übergeordneten Ordner `Dataset Installer`.
 
