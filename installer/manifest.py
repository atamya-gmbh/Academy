"""Installationsprotokoll: was der Installer in einem Zielsystem angelegt hat (Grundlage fuer die Deinstallation).

Datei: <Installer-Ordner>/installation_<host>.json  (je Zielsystem eine Datei; gehoert nicht ins ZIP)

Eintraege (jeweils nur, was der Installer selbst NEU angelegt hat – Vorhandenes wird nie eingetragen):
    domains             [{"id"}]                         Reihenfolge = Anlage-Reihenfolge
    assets              [{"fileName", "id", "tecId"}]    hochgeladene Dateien (DAM)
    dataLocales         ["de-DE", ...]
    measurementSystems  ["length", ...]
    measurementUnits    [{"system", "unit"}]             Einheiten, die in VORHANDENE Maßsysteme ergaenzt wurden
    contextCategories   ["targetgroup", ...]
    contextOptions      [{"category", "option"}]         Optionen in VORHANDENEN Kontext-Kategorien
    categoryTrees       ["cataloges", ...]
    categories          [{"tree", "category"}]           Kategorien in VORHANDENEN Baeumen

Fuer Laeufe vor Einfuehrung des Protokolls (bis 08.12.2026) wird es einmalig aus den Laufprotokollen
_work/runs/*-install/install.log rekonstruiert (Zeilen 'Upload …', 'CREATE …', 'OK Domain-Import …').
"""
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

log = logging.getLogger("installer")

KINDS = ("domains", "assets", "dataLocales", "measurementSystems", "measurementUnits", "contextCategories",
         "contextOptions", "categoryTrees", "categories")
_KEYS = {"domains": ("id",), "assets": ("fileName",), "measurementUnits": ("system", "unit"),
         "contextOptions": ("category", "option"), "categories": ("tree", "category")}


def host_of(url):
    return urlsplit(url).netloc or url


def _key(kind, item):
    if isinstance(item, str):
        return item
    return tuple(item.get(k) for k in _KEYS.get(kind, ("id",)))


class Manifest:
    def __init__(self, path, host):
        self.path, self.host = path, host
        self.data = {"host": host, "updated": None, "source": [], **{k: [] for k in KINDS}}

    # ------------------------------------------------------------------ Datei
    @classmethod
    def open(cls, folder, url, runs_dir=None):
        host = host_of(url)
        path = os.path.join(folder, f"installation_{host}.json")
        m = cls(path, host)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                loaded = json.load(fh)
            m.data.update({k: loaded.get(k, []) for k in KINDS})
            m.data["source"] = loaded.get("source", [])
        elif runs_dir and os.path.isdir(runs_dir):
            n = m.seed_from_logs(runs_dir)
            if n:
                m.data["source"].append(f"aus {n} Laufprotokoll(en) rekonstruiert")
                log.info("Installationsprotokoll aus %d früheren Läufen rekonstruiert: %s", n, os.path.basename(path))
        return m

    def save(self):
        self.data["updated"] = datetime.now().isoformat(timespec="seconds")
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=1)
        # OneDrive/Virenscanner sperren die Datei kurz nach jedem Schreiben (WinError 5/32): mehrfach versuchen
        for attempt in range(20):
            try:
                os.replace(tmp, self.path)
                return
            except PermissionError:
                time.sleep(0.5)
        try:                                       # letzter Versuch: direkt ueberschreiben statt ersetzen
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, ensure_ascii=False, indent=1)
            os.remove(tmp)
        except OSError as exc:
            log.warning("Installationsprotokoll konnte nicht gespeichert werden (%s) – Stand in %s", exc, tmp)

    @property
    def empty(self):
        return not any(self.data[k] for k in KINDS)

    # ------------------------------------------------------------- Eintraege
    def add(self, kind, item):
        keys = {_key(kind, x) for x in self.data[kind]}
        if _key(kind, item) not in keys:
            self.data[kind].append(item)
        elif kind == "assets":   # vorhandenen Eintrag um id/tecId ergaenzen
            for x in self.data[kind]:
                if x["fileName"] == item["fileName"]:
                    x.update({k: v for k, v in item.items() if v})

    def remove(self, kind, item):
        k = _key(kind, item)
        self.data[kind] = [x for x in self.data[kind] if _key(kind, x) != k]

    def items(self, kind):
        return list(self.data[kind])

    # --------------------------------------------------- Rekonstruktion (alt)
    def seed_from_logs(self, runs_dir):
        """Liest alle Installationslaeufe fuer diesen Host (aelteste zuerst). Liefert die Anzahl genutzter Laeufe."""
        used = 0
        for run in sorted(os.listdir(runs_dir)):
            if not run.endswith("-install"):
                continue
            path = os.path.join(runs_dir, run, "install.log")
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
            if not any("Zielsystem :" in l and self.host in l for l in lines[:5]):
                continue
            used += 1
            day = run[:8]                                     # JJJJMMTT
            new_domains = set()
            for l in lines:
                msg = l[15:].strip() if len(l) > 15 else ""
                m = re.match(r"Ziel-Domain\s*:\s*(\S+) \(neu", msg)
                if m:
                    new_domains.add(m.group(1))
                m = re.match(r"OK Domain-Import (\S+) abgeschlossen", msg)
                if m and m.group(1) in new_domains:
                    self.add("domains", {"id": m.group(1)})
                m = re.match(r"Upload (.+)$", msg)
                if m:
                    self.add("assets", {"fileName": m.group(1).strip(), "id": None, "tecId": None,
                                        "uploadedLocal": f"{day} {l[:8]}"})
                m = re.match(r"CREATE Datensprache (\S+)", msg)
                if m:
                    self.add("dataLocales", m.group(1))
                m = re.match(r"CREATE Maßsystem (\S+)", msg)
                if m:
                    self.add("measurementSystems", m.group(1))
                m = re.match(r"UPDATE Maßsystem (\S+): \+ (.+)$", msg)
                if m:
                    for u in m.group(2).split(","):
                        self.add("measurementUnits", {"system": m.group(1), "unit": u.strip()})
                m = re.match(r"CREATE Kontext-Kategorie (\S+)", msg)
                if m:
                    self.add("contextCategories", m.group(1))
                m = re.match(r"UPDATE Kontext-Kategorie (\S+): \+ (.+)$", msg)
                if m:
                    for o in m.group(2).split(","):
                        self.add("contextOptions", {"category": m.group(1), "option": o.strip()})
                m = re.match(r"CREATE Kategoriebaum (\S+)", msg)
                if m:
                    self.add("categoryTrees", m.group(1))
                m = re.match(r"CREATE Kategorie (\S+)/(\S+)", msg)
                if m:
                    self.add("categories", {"tree": m.group(1), "category": m.group(2)})
        # Kategorien in selbst angelegten Baeumen werden mit dem Baum geloescht
        trees = set(self.data["categoryTrees"])
        self.data["categories"] = [c for c in self.data["categories"] if c["tree"] not in trees]
        return used

    def resolve_assets(self, dam_items):
        """Ordnet Eintraege ohne id (aus Laufprotokollen) den DAM-Assets zu.

        dam_items: [{id, tecId, importDate, fileName}]. Bei gleichem Dateinamen entscheidet die Uploadzeit
        (Laufprotokoll: Ortszeit; DAM: UTC – volle Stunden Versatz werden toleriert, +/- 3 Minuten).
        Liefert die Dateinamen, die nicht eindeutig zugeordnet werden konnten.
        """
        by_name = {}
        for a in dam_items:
            by_name.setdefault(a["fileName"], []).append(a)
        unresolved = []
        for x in self.data["assets"]:
            if x.get("id"):
                continue
            cands = by_name.get(x["fileName"], [])
            if len(cands) > 1 and x.get("uploadedLocal"):
                t_local = datetime.strptime(x["uploadedLocal"], "%Y%m%d %H:%M:%S")
                def near(a):
                    try:
                        t = datetime.strptime(a["importDate"][:19], "%Y-%m-%dT%H:%M:%S")
                    except (ValueError, TypeError):
                        return False
                    d = (t_local - t).total_seconds()
                    return any(abs(d - h * 3600) <= 180 for h in range(-14, 15))
                cands = [a for a in cands if near(a)]
            if len(cands) == 1:
                x["id"], x["tecId"] = cands[0]["id"], cands[0]["tecId"]
            else:
                unresolved.append(x["fileName"])
        return unresolved
