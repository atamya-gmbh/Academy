"""Konfiguration: demo-target.txt lesen, Pfade bestimmen, neueste Basisdateien finden."""
import os
import re
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urlsplit

INSTALLER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_TARGET_FILE = os.path.join(INSTALLER_DIR, "demo-target.txt")
ALT_TARGET_FILES = ("demo-target.txt", "data-target.txt")
BASISDATEN_NAME = "Academy Master - Basisdaten"


def _has_data(folder):
    """Ordner enthaelt Basisdaten (Unterordner Domain oder Data_Object) – ein leerer Platzhalter zaehlt nicht."""
    return any(os.path.isdir(os.path.join(folder, sub)) for sub in ("Domain", "Data_Object"))


def _find_basisdaten(start, levels=5):
    """Sucht 'Academy Master - Basisdaten' im Installer-Ordner und in bis zu 5 uebergeordneten Ordnern.

    Ein leerer Ordner (Platzhalter aus dem Installer-ZIP) wird uebersprungen; gibt es nirgends Daten, gilt der
    erste gefundene Ordner.
    """
    d, first = start, None
    for _ in range(levels + 1):
        candidate = os.path.join(d, BASISDATEN_NAME)
        if os.path.isdir(candidate):
            if _has_data(candidate):
                return candidate
            first = first or candidate
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return first or os.path.join(start, BASISDATEN_NAME)


DEFAULT_BASISDATEN = _find_basisdaten(INSTALLER_DIR)
WORK_DIR = os.path.join(INSTALLER_DIR, "_work")
DEFAULT_DOMAINS = ["tools"]


@dataclass
class Target:
    url: str
    api_key: str
    domains: list = field(default_factory=lambda: list(DEFAULT_DOMAINS))   # Quell-Domains (Dateinamen)
    domain_map: dict = field(default_factory=dict)                         # Quelle -> Ziel-Domain
    domain_names: dict = field(default_factory=dict)                       # Ziel-Domain -> Anzeigename
    basisdaten: str = DEFAULT_BASISDATEN
    source_file: str = ""
    installer_role: str = ""                                               # Rolle des API-Keys
    data_files: dict = field(default_factory=dict)                         # Quelle -> Datendatei (Angabe)

    def target_of(self, source):
        return self.domain_map.get(source, source)

    @property
    def masked_key(self):
        k = self.api_key or ""
        return (k[:4] + "…" + k[-3:]) if len(k) > 8 else "***"


def base_url(url):
    """Reduziert die URL auf Schema und Host: 'https://x.atamya.cloud/de/' -> 'https://x.atamya.cloud/'.

    In demo-target.txt steht oft die Browser-Adresse mit Sprachpfad (/de/); API und Uploads liegen aber
    direkt unter dem Host (/graphql, /api/v1/...).
    """
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}/"


DATA_EXT = (".xlsx", ".xlsm", ".xls")


def _is_file_spec(part):
    """Teil einer Domain-Zeile ist ein Dateiname (Endung .xlsx o. ae., Pfadangabe oder 'DataObjects_...')."""
    p = part.strip().strip('"').lower()
    return p.endswith(DATA_EXT) or "/" in p or "\\" in p or p.startswith("dataobjects")


def parse_domains(entries):
    """Domain-Angaben -> (quellen, {quelle: ziel}, {quelle: datendatei}).

    Format je Zeile:  Domain: <name>[, <datendatei>]
        Domain: tools, DataObjects_tools_no_ref_2026-07-23.xlsx
        Domain: service
        Domain: tools=tools_cp, DataObjects_tools_2026-07-23.xlsx   (Ziel-Domain abweichend)
    Ohne Datendatei nimmt der Installer die neueste passende Datei aus Data_Object.
    Aeltere Schreibweise 'Domain: tools, service, security' (mehrere Domains in einer Zeile) geht weiterhin.
    """
    sources, mapping, files = [], {}, {}
    for entry in entries:
        parts = [x.strip() for x in re.split(r"[,;]", entry) if x.strip()]
        current = None
        for part in parts:
            if current and _is_file_spec(part):
                if current in files and files[current] != part.strip('"'):
                    raise SystemExit(f"Domain '{current}': mehr als eine Datendatei angegeben "
                                     f"({files[current]}, {part}).")
                files[current] = part.strip('"')
                continue
            if _is_file_spec(part):
                raise SystemExit(f"Domain-Zeile '{entry}': zuerst den Domain-Namen, dann die Datendatei angeben.")
            src, _, tgt = part.partition("=")
            src, tgt = src.strip().lower(), (tgt.strip().lower() or src.strip().lower())
            if src not in sources:
                sources.append(src)
            mapping[src] = tgt
            current = src
    return sources, mapping, files


def resolve_data_file(spec, basisdaten, target_file=None):
    """Datendatei aus der Domain-Zeile finden: Name in <Basisdaten>/Data_Object, sonst Pfad (absolut, relativ
    zur demo-target.txt oder zu den Basisdaten); '.xlsx' darf fehlen. None, wenn nichts gefunden wird."""
    p = os.path.expandvars(os.path.expanduser(spec.strip().strip('"')))
    if os.sep == "/":
        p = p.replace("\\", "/")
    if os.path.isabs(p):
        cands = [p]
    else:
        cands = [os.path.join(basisdaten, "Data_Object", p), os.path.join(basisdaten, p)]
        if target_file:
            cands.append(os.path.join(os.path.dirname(os.path.abspath(target_file)), p))
    for c in cands:
        for x in (c, c + ".xlsx"):
            if os.path.isfile(x):
                return os.path.normpath(x)
    return None


def _default_target_file():
    for name in ALT_TARGET_FILES:
        candidate = os.path.join(INSTALLER_DIR, name)
        if os.path.isfile(candidate):
            return candidate
    return DEFAULT_TARGET_FILE


def _parse_target_file(path):
    values, domains = {}, []
    with open(path, encoding="utf-8-sig") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("*") or line.startswith("#") or ":" not in line:
                continue
            key, val = line.split(":", 1)
            key = key.strip().lower().replace(" ", "").replace("_", "-")
            if key in ("domain", "domains", "domänen", "domaene"):
                domains.append(val.strip())
            else:
                values[key] = val.strip()
    return values, domains


def load_target(path=None, domains=None, basisdaten=None, domain_name=None):
    """Liest demo-target.txt. Umgebungsvariablen und Parameter uebersteuern die Datei.

    Schluessel in der Datei (Gross-/Kleinschreibung egal):
        Url, API-Key,
        Domain        – je Domain eine Zeile 'Domain: <name>[, <datendatei>]'; Standard 'tools'.
                        Ohne Datendatei die neueste passende aus Data_Object.
                        'quelle=ziel' installiert z. B. die tools-Basisdaten in die Domain tools_cp
        Domain-Name   – optional, Anzeigename (nur bei genau einer Domain)
        Installer-Rolle – Rolle des API-Keys im Zielsystem (z. B. admin); erhaelt in jeder importierten
                        Domain Lese- und Schreibrechte, damit Rechte aus der Domain-Datei den Import nicht sperren
        Basisdaten    – optional, Pfad zu 'Academy Master - Basisdaten' (absolut oder relativ zur Datei);
                        ohne Angabe wird der Ordner im Installer-Ordner und darueber gesucht
    """
    path = path or os.environ.get("ATAMYA_TARGET") or _default_target_file()
    values, file_domains = _parse_target_file(path) if os.path.isfile(path) else ({}, [])
    url = os.environ.get("ATAMYA_URL") or values.get("url")
    key = os.environ.get("ATAMYA_API_KEY") or values.get("api-key") or values.get("apikey")
    if not url or not key:
        raise SystemExit(f"Zielsystem unvollständig: 'Url' und 'API-Key' werden in {path} benötigt.")
    todo = [n for n, v in (("Url", url), ("API-Key", key)) if v.strip().startswith("<")]
    if todo:   # Platzhalter aus dem Auslieferungs-ZIP
        raise SystemExit(f"Bitte in {os.path.basename(path)} eintragen: {' und '.join(todo)} des Zielsystems.")
    raw = [domains] if domains else ([os.environ["ATAMYA_DOMAIN"]] if os.environ.get("ATAMYA_DOMAIN") else file_domains)
    sources, mapping, files = parse_domains(raw) if raw else (list(DEFAULT_DOMAINS), {}, {})
    base = basisdaten or os.environ.get("ATAMYA_BASISDATEN") or values.get("basisdaten") or DEFAULT_BASISDATEN
    base = os.path.expandvars(os.path.expanduser(base.strip().strip('"')))
    if os.sep == "/":             # Windows-Schreibweise auch ausserhalb von Windows zulassen
        base = base.replace("\\", "/")
    if not os.path.isabs(base):   # relativ zum Ordner der demo-target.txt
        base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(path)), base))
    names = {}
    name = domain_name or values.get("domain-name")
    if name and len(sources) == 1:
        names[mapping.get(sources[0], sources[0])] = name
    role = os.environ.get("ATAMYA_INSTALLER_ROLE") or values.get("installer-rolle") or values.get("installer-role") or ""
    return Target(url=base_url(url), api_key=key, domains=sources, domain_map=mapping, domain_names=names,
                  basisdaten=base, source_file=path, installer_role=role.strip(), data_files=files)


_DATE_RE = r"(\d{4})[-_](\d{2})[-_](\d{2})"


def find_latest(folder, prefix, required=True):
    """Neueste Datei '<prefix>_<JJJJ-MM-TT>.xlsx' (auch JJJJ_MM_TT) im Ordner.

    Bei gleichem Datum gewinnt die zuletzt geaenderte Datei. Excel-Sperrdateien (~$...) werden ignoriert.
    Liefert (pfad, datum) oder (None, None), wenn required=False und nichts gefunden wurde.
    """
    if not os.path.isdir(folder):
        if required:
            raise SystemExit(f"Ordner nicht gefunden: {folder}")
        return None, None
    pattern = re.compile(r"^" + re.escape(prefix) + r"_" + _DATE_RE + r"\.xlsx$", re.IGNORECASE)
    found = []
    for name in os.listdir(folder):
        if name.startswith("~$"):
            continue
        m = pattern.match(name)
        if m:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            full = os.path.join(folder, name)
            found.append((d, os.path.getmtime(full), full))
    if not found:
        if required:
            raise SystemExit(f"Keine Datei '{prefix}_<Datum>.xlsx' in {folder} gefunden.")
        return None, None
    found.sort()
    return found[-1][2], found[-1][0]
