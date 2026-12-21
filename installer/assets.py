"""Bilder: Zuordnung zu Produkten ueber 'sellingname' und Bereitstellung im DAM.

Zuordnungsregel (Dateiname <-> sellingname[de-DE]):
  1. Normalisieren: Kleinschreibung, ß->ss, ä->ae, ö->oe, ü->ue, Trennzeichen -> Token.
     Ein Bildindex am Ende des Dateinamens (_1, _2, ...) wird entfernt.
  2. Eine Datei passt zu einem Produkt, wenn alle Token des Dateinamens im sellingname vorkommen.
  3. Gibt es fuer ein Produkt eine spezifischere Datei (Token-Obermenge), wird die allgemeinere verworfen
     (z. B. 'Transportkoffer DHR400_1' statt 'DHR400_1' fuer 'Transportkoffer DHR400').
  4. Dateien ohne Kennungs-Token (Token mit Ziffer, >= 3 Zeichen) nur, wenn sie genau ein Produkt treffen.
  5. Fallback, wenn ein Produkt keine Datei hat: Praefix-Vergleich der Kennungen (>= 4 Zeichen),
     z. B. 'DCC500_C2L0' -> 'DCC500', 'HW102jpg' -> 'HW102'.
Im DAM werden Bilder ueber den Dateinamen wiedererkannt; referenziert wird die Asset-'tecId' (z. B. PPD001130).
"""
import csv
import logging
import os
import re
import time
import unicodedata

from .client import ApiError

log = logging.getLogger("installer")
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".tif", ".tiff"}


def _norm(text):
    text = str(text).lower().replace("ß", "ss").replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def tokens(text):
    return [t for t in re.split(r"[^a-z0-9]+", _norm(text)) if t]


def file_tokens(filename):
    stem = os.path.splitext(filename)[0]
    stem = re.sub(r"_\d+$", "", stem)
    return set(tokens(stem))


def _is_id(tok):
    """Kennungs-Token: enthaelt Ziffern und (Buchstaben oder >= 5 Zeichen), z. B. dhr400, 30483, 821552."""
    has_digit = any(ch.isdigit() for ch in tok)
    has_alpha = any(ch.isalpha() for ch in tok)
    return has_digit and ((has_alpha and len(tok) >= 3) or len(tok) >= 5)


def _order(filename):
    m = re.search(r"_(\d+)$", os.path.splitext(filename)[0])
    return (1 if m else 0, int(m.group(1)) if m else 0, filename.lower())


def match_images(products, filenames, strict=()):
    """products: {objekt_id: sellingname}; filenames: Bilddateinamen.

    strict: Dateinamen, die nur mit Kennungs-Token zugeordnet werden duerfen (z. B. Bilder, die nur im DAM
            liegen und aus anderen Datensets stammen koennen – '17.jpg' darf nie zugeordnet werden).
    Liefert ({objekt_id: [dateien]}, [nicht zugeordnete dateien], [mehrdeutige dateien]).
    """
    strict = set(strict)
    pt = {k: set(tokens(v or "")) for k, v in products.items()}
    ft = {f: file_tokens(f) for f in filenames
          if f not in strict or any(_is_id(t) for t in file_tokens(f))}
    cand = {k: [f for f, t in ft.items() if t and t <= s] for k, s in pt.items()}
    hits = {}
    for k, fs in cand.items():
        for f in fs:
            hits.setdefault(f, []).append(k)
    result, ambiguous = {}, set()
    for k, fs in cand.items():
        keep = []
        for f in fs:
            if not any(_is_id(t) for t in ft[f]) and len(hits[f]) > 1:
                ambiguous.add(f)
                continue
            if any(ft[f] < ft[g] for g in fs if g != f):
                continue
            keep.append(f)
        result[k] = keep
    for k, s in pt.items():
        if result[k]:
            continue
        sid = [t for t in s if _is_id(t)]
        for f, t in ft.items():
            fid = [x for x in t if _is_id(x)]
            if any((a.startswith(b) or b.startswith(a)) for a in fid for b in sid if min(len(a), len(b)) >= 4):
                result[k].append(f)
    for k in result:
        result[k] = sorted(set(result[k]), key=_order)
    used = {f for v in result.values() for f in v}
    unmatched = sorted(f for f in filenames if f not in used and f not in ambiguous)
    return result, unmatched, sorted(ambiguous - used)


def local_files(folder):
    """Alle Dateien im Assets-Ordner: {dateiname: pfad} (ohne Unterordner, Sperr- und Systemdateien)."""
    if not os.path.isdir(folder):
        return {}
    return {f: os.path.join(folder, f) for f in os.listdir(folder)
            if os.path.isfile(os.path.join(folder, f)) and not f.startswith(("~$", "."))
            and f.lower() not in ("desktop.ini", "thumbs.db")}


def files_from_value(value, known=()):
    """Dateinamen aus einem Quellwert: 'uri:/a.jpg, uri:/b.jpg' -> ['a.jpg', 'b.jpg'] (Reihenfolge bleibt).

    Asset-Codes eines anderen Systems (AAM000009) liefern nichts. Gross-/Kleinschreibung wird an die Namen in
    'known' (Ordner Assets, DAM) angeglichen.
    """
    from urllib.parse import unquote
    lower = {k.lower(): k for k in known}
    out = []
    for part in str(value or "").split(","):
        part = part.strip()
        if not part.lower().startswith("uri:"):
            continue
        name = unquote(part[4:].strip()).replace("\\", "/").rsplit("/", 1)[-1].strip()
        name = lower.get(name.lower(), name)
        if name and name not in out:
            out.append(name)
    return out


def extensions_for(values):
    """Erlaubte Dateiendungen eines Asset-Attributs, abgeleitet aus den Quellwerten.

    'uri:/datei.pdf' -> {'.pdf'}; Asset-Codes (AAM000009) oder leer -> Bildformate.
    """
    exts = set()
    for v in values:
        for part in str(v or "").split(","):
            part = part.strip()
            if part.lower().startswith("uri:"):
                ext = os.path.splitext(part)[1].lower()
                if ext:
                    exts.add(ext)
    if exts & IMAGE_EXT:
        exts |= IMAGE_EXT
    return exts or set(IMAGE_EXT)


def list_dam(client, page=100):
    """Alle DAM-Assets: {dateiname: {id, tecId, jobStatus, fileSize}} (bei Dubletten die aelteste tecId)."""
    out, offset, total = {}, 0, None
    q = ("query($l:Int,$o:Int){ assets(limit:$l, offset:$o, query:\"\"){ totalItems "
         "items{ id tecId name jobStatus technicalProperties{ fileName fileSize } } } }")
    while total is None or offset < total:
        d = client.gql(q, {"l": page, "o": offset})
        pg = d.get("assets") or {}
        total = pg.get("totalItems") or 0
        items = pg.get("items") or []
        if not items:
            break
        for a in items:
            fn = (a.get("technicalProperties") or {}).get("fileName") or a.get("name")
            if not fn:
                continue
            entry = {"id": a["id"], "tecId": a["tecId"], "jobStatus": a.get("jobStatus"),
                     "fileSize": (a.get("technicalProperties") or {}).get("fileSize")}
            if fn not in out or str(entry["tecId"]) < str(out[fn]["tecId"]):
                out[fn] = entry
        offset += len(items)
    return out


def upload_images(client, paths, timeout=300):
    """Laedt Bilder ins DAM und wartet, bis sie per Dateiname mit tecId auffindbar sind."""
    for p in paths:
        log.info("      Upload %s", os.path.basename(p))
        client.upload("/api/v1/assets/upload", p)
    wanted = {os.path.basename(p) for p in paths}
    start = time.time()
    dam = {}
    while time.time() - start < timeout:
        dam = list_dam(client)
        missing = [f for f in wanted if f not in dam or not dam[f].get("tecId")]
        if not missing:
            return dam
        time.sleep(5)
    raise ApiError(f"Assets nach {timeout}s nicht im DAM: {', '.join(sorted(missing))}")


# ------------------------------------------------------------ Zuordnungsdateien
def write_image_map(path, rows, with_tecids=False):
    """Zuordnung je Objekt schreiben: Domain;Objekt-ID;Asset 1;...  bzw. mit TechIds: ...;Asset 1;TechId 1;...

    rows: {(domain, objekt_id): [(dateiname, tecId oder None), ...]}
    """
    width = max((len(v) for v in rows.values()), default=0)
    cols = (lambda i: (f"Asset {i}", f"TechId {i}")) if with_tecids else (lambda i: (f"Asset {i}",))
    head = ["Domain", "Objekt-ID"] + [x for i in range(1, width + 1) for x in cols(i)]
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(head)
        for (dom, oid), files in rows.items():
            cells = [x for f, tec in files for x in ((f, tec or "FEHLT") if with_tecids else (f,))]
            w.writerow([dom, oid] + cells)


def write_asset_list(path, local, dam, uploaded):
    """Alle Dateien aus dem Ordner Assets mit ihrer TechId in diesem System."""
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["Datei", "TechId", "Status"])
        for f in sorted(local, key=str.lower):
            tec = (dam.get(f) or {}).get("tecId")
            w.writerow([f, tec or "FEHLT", "hochgeladen" if f in uploaded else ("vorhanden" if tec else "fehlt")])
