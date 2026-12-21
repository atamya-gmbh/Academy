"""ATAMYA Cloud Academy – Dataset Installer.

Pakete:
    config   – Zielsystem (demo-target.txt), Pfade, Auswahl der neuesten Basisdateien
    client   – GraphQL- und REST-Client (Upload, Prozess-Polling)
    xlsx     – Aufbereitung der Import-Excel-Dateien fuer die Ziel-Domain
    assets   – Zuordnung Bild <-> Produkt (sellingname) und DAM-Upload
    step_system – globale Voraussetzungen (Datensprachen, Maßsysteme, Kontexte)
    step_assets – alle Dateien aus dem Ordner Assets ins DAM
    step_domain – je Domain: Datenmodell + Dateien (DAM) + Geschaeftsobjekte
"""

__version__ = "1.5.0"
