"""Lesen und Aufbereiten der ATAMYA-Excel-Dateien (Export-Format) fuer den Import in eine Ziel-Domain.

Benoetigt openpyxl (python -m pip install openpyxl). Die Originaldateien werden nie veraendert;
es werden Kopien im Laufverzeichnis unter _work/ geschrieben.
"""
import logging
import re
import warnings

log = logging.getLogger("installer")

try:
    import openpyxl
except ImportError:  # pragma: no cover
    raise SystemExit("Python-Paket 'openpyxl' fehlt. Installation: python -m pip install openpyxl")

warnings.filterwarnings("ignore", module="openpyxl")

BO_SHEET = "Business Objects"
BOG_SHEET = "Business Object Groups"
_ID_RE = re.compile(r"^[a-z0-9_-]+$")


def cell_str(v):
    """Zellwert als String; ganzzahlige Floats ohne '.0' (z. B. textkey 74555829)."""
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _header_map(ws, row):
    return {str(c.value).strip(): c.column for c in ws[row] if c.value not in (None, "")}


def _rows(ws, header_row=1):
    rows = list(ws.iter_rows(values_only=True))
    hdr = [cell_str(h) for h in rows[header_row - 1]]
    out = []
    for r in rows[header_row:]:
        if r and any(v not in (None, "") for v in r):
            out.append({h: r[i] for i, h in enumerate(hdr) if h and i < len(r)})
    return out


def load_frozen(path):
    """Arbeitsmappe laden und alle Formeln durch ihre in der Datei gespeicherten Ergebnisse ersetzen.

    Die ATAMYA-Exportdateien enthalten Formeln (z. B. 'Object Type ID' = VLOOKUP auf das Blatt ObjectTypes).
    openpyxl speichert Formeln ohne Ergebnis; der Import liest aber Werte. Darum werden Formeln vor dem
    Speichern der Kopie 'eingefroren'. Liefert (workbook, anzahl_formeln).
    """
    wb = openpyxl.load_workbook(path)
    values = openpyxl.load_workbook(path, data_only=True)
    n = 0
    for ws in wb.worksheets:
        wv = values[ws.title]
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    c.value = wv[c.coordinate].value
                    n += 1
    values.close()
    return wb, n


# ------------------------------------------------------------------ Domain-Datei
def read_domain_model(path):
    """Datenmodell aus einer Domain-Exportdatei.

    Liefert dict mit domainId, attributes {id: typ}, multilingual {id: bool}, references {id: {targetDomain,
    restriction}}, objectTypes {id: {parent, idAttr, nameRule}}, groups, locales, limitLocales,
    measurement {attr: (system, unit)}, measurementSystems (Blatt), contexts {attr: [kategorien]}.
    """
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    m = {"domainId": None, "attributes": {}, "multilingual": {}, "references": {}, "objectTypes": {},
         "groups": [], "locales": [], "limitLocales": False, "measurement": {}, "measurementSystems": [],
         "contexts": {}}
    for row in wb["domainInfo"].iter_rows(values_only=True):
        if row and row[0] == "domainId":
            m["domainId"] = cell_str(row[1])
    for r in _rows(wb["Attribute Definitions"]):
        aid = cell_str(r.get("ID"))
        if not aid:
            continue
        typ = r.get("Type")
        m["attributes"][aid] = typ
        m["multilingual"][aid] = bool(r.get("Multilingual value?"))
        if typ == "REFERENCE":
            m["references"][aid] = {"targetDomain": cell_str(r.get("Target Domain ID")) or None,
                                    "restriction": cell_str(r.get("Object Type restriction")) or None}
        if r.get("Measurement System ID"):
            m["measurement"][aid] = (cell_str(r["Measurement System ID"]), cell_str(r.get("Unit ID")))
        if r.get("Context categories"):
            m["contexts"][aid] = [c.strip() for c in cell_str(r["Context categories"]).split(",") if c.strip()]
    for r in _rows(wb["Object Types"]):
        oid = cell_str(r.get("ID"))
        if oid:
            m["objectTypes"][oid] = {"parent": cell_str(r.get("Parent ID")) or None,
                                     "idAttr": cell_str(r.get("ID for Business Objects")) or None,
                                     "nameRule": cell_str(r.get("Rule for naming Business Objects")) or None}
    m["groups"] = [cell_str(r.get("ID")) for r in _rows(wb["Attribute Groups"]) if r.get("ID")]
    if "Data Languages" in wb.sheetnames:
        rows = list(wb["Data Languages"].iter_rows(values_only=True))
        if len(rows) > 1 and rows[1]:
            m["limitLocales"] = bool(rows[1][0])
            m["locales"] = [x.strip() for x in cell_str(rows[1][1]).split(",") if x.strip()]
    if "MeasurementSystems" in wb.sheetnames:
        m["measurementSystems"] = [cell_str(r[0]) for r in list(wb["MeasurementSystems"].iter_rows(values_only=True))[1:]
                                   if r and r[0]]
    wb.close()
    return m


def resolve_ot(model, ot, key):
    """Wert eines Objekttyp-Merkmals ('idAttr', 'nameRule') inkl. Vererbung ('<inherit>' oder leer)."""
    seen = set()
    while ot and ot not in seen:
        seen.add(ot)
        info = model["objectTypes"].get(ot) or {}
        val = info.get(key)
        if val and val != "<inherit>":
            return val
        ot = info.get("parent")
    return None


def prepare_domain_file(src, dst, target_domain, available_domains, domain_map=None, drop_user_permissions=True,
                        installer_role=None):
    """Kopie der Domain-Datei, angepasst auf die Ziel-Domain.

    - domainInfo.domainId und Domain-Berechtigungen -> Ziel-Domain
    - Referenz-Attribute: Ziel-Domain ueber domain_map (Quelle -> Ziel) abbilden; fehlt die Ziel-Domain im
      Zielsystem und in dieser Installation -> eigene Domain, Einschraenkung leeren (Warnung)
    - Berechtigungen fuer einzelne Benutzer (Type 'User') werden entfernt
    - installer_role: Zeile 'Role' auf DOMAIN mit Read/Edit Domain/Edit master data = ALLOW (Rolle des API-Keys),
      damit Rechte der Datei (z. B. 'Jeder: Edit master data = DENY') den Datenimport nicht sperren
    Liefert (quell_domain, hinweise, umgeleitete_referenz_attribute).
    """
    domain_map = domain_map or {}
    notes, redirected = [], []
    wb, _n = load_frozen(src)
    source_domain = None
    for row in wb["domainInfo"].iter_rows():
        if row[0].value == "domainId":
            source_domain = cell_str(row[1].value)
            row[1].value = target_domain
    if not source_domain:
        raise SystemExit(f"{src}: Blatt 'domainInfo' ohne domainId.")

    ws = wb["Attribute Definitions"]
    h = _header_map(ws, 1)
    c_type, c_tgt, c_res = h["Type"], h["Target Domain ID"], h["Object Type restriction"]
    for r in range(2, ws.max_row + 1):
        if ws.cell(r, c_type).value != "REFERENCE":
            continue
        attr = ws.cell(r, 1).value
        tgt = cell_str(ws.cell(r, c_tgt).value)
        if tgt in ("", source_domain):
            ws.cell(r, c_tgt).value = target_domain
            continue
        mapped = domain_map.get(tgt, tgt)
        if mapped in available_domains:
            ws.cell(r, c_tgt).value = mapped
        else:
            res = ws.cell(r, c_res).value
            ws.cell(r, c_tgt).value = target_domain
            ws.cell(r, c_res).value = None
            redirected.append(attr)
            notes.append(f"Referenz-Attribut '{attr}': Ziel-Domain '{tgt}' fehlt -> auf '{target_domain}' "
                         f"umgestellt, Einschränkung '{res}' entfernt.")

    ws = wb["Permissions"]
    h = _header_map(ws, 1)
    c_typ, c_oid, c_oty = h["Type"], h["Object ID"], h["Type of Object"]
    for r in range(ws.max_row, 1, -1):
        if ws.cell(r, c_oty).value == "DOMAIN" and cell_str(ws.cell(r, c_oid).value) == source_domain:
            ws.cell(r, c_oid).value = target_domain
        if drop_user_permissions and ws.cell(r, c_typ).value == "User":
            notes.append(f"Benutzer-Berechtigung entfernt: '{ws.cell(r, 1).value}' auf "
                         f"{ws.cell(r, c_oty).value} '{ws.cell(r, c_oid).value}'.")
            ws.delete_rows(r)
    if installer_role:
        cols = {k: h[k] for k in ("Read", "Edit Domain", "Edit master data") if k in h}
        row = None
        for r in range(2, ws.max_row + 1):
            if (ws.cell(r, c_typ).value == "Role" and cell_str(ws.cell(r, 1).value) == installer_role
                    and ws.cell(r, c_oty).value == "DOMAIN"):
                row = r
        if row is None:
            row = ws.max_row + 1
            ws.cell(row, 1).value = installer_role
            ws.cell(row, c_typ).value = "Role"
            ws.cell(row, c_oid).value = target_domain
            ws.cell(row, c_oty).value = "DOMAIN"
        for c in cols.values():
            ws.cell(row, c).value = "ALLOW"
        notes.append(f"Rolle '{installer_role}' (Installer) erhält auf Domain '{target_domain}': "
                     f"{', '.join(cols)} = ALLOW.")
    wb.save(dst)
    return source_domain, notes, redirected


# ------------------------------------------------------------ Data-Object-Datei
_OT_BRACKET = re.compile(r"\[([a-z0-9_-]+)\]\s*$")
_LOC_COL = re.compile(r"^([A-Za-z0-9_-]+)\[([a-z]{2}-[A-Z]{2})\]$")      # attr[de-DE] (ohne Kontext)
CAT_SHEETS = {"Business Object Categories": ("BUSINESS_OBJECT", "Business Object Id"),
              "Business Object Group Categorie": ("BUSINESS_OBJECT_GROUP", "Business Object Group Id")}


def _fix_object_type(ot_id, ot_path, valid):
    """Objekttyp-ID der Zeile; ist die Spalte 'Object Type ID' ungueltig (z. B. 0.0), wird die ID aus
    'Object Type' ('Pfad → Name [id]') genommen."""
    oid = cell_str(ot_id)
    if oid in valid:
        return oid, False
    m = _OT_BRACKET.search(cell_str(ot_path))
    if m and m.group(1) in valid:
        return m.group(1), True
    return oid, False


def _column_value(row, hdr, attr, prefer_locale="de-DE"):
    if attr in hdr:
        return row[hdr[attr]]
    for key in (f"{attr}[{prefer_locale}]", f"{attr}[en-US]"):
        if key in hdr:
            return row[hdr[key]]
    for k, i in hdr.items():
        if k.startswith(attr + "["):
            return row[i]
    return None


def read_data_file(path, model):
    """Business Objects und Gruppen einer Data-Object-Datei.

    Objekt-ID: Wert des ID-Attributs des Objekttyps (z. B. ean, document_id, textkey).
    Zuordnungsschluessel fuer Dateien: Namensregel-Attribut des Objekttyps (de-DE), sonst die ID.
    Liefert (objects, groups, hinweise, kategorien).
    objects: [{id, objectType, key, values{attr: rohwert}, tables{attr: {locale|None: json}}}]
    kategorien: [{kind, id, tree, category}] aus den Blaettern 'Business Object (Group) Categorie(s)'
    """
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = list(wb[BO_SHEET].iter_rows(values_only=True))
    hdr = {cell_str(h): i for i, h in enumerate(rows[1]) if h not in (None, "")}
    valid = set(model["objectTypes"])
    objs, notes, fixed = [], [], 0
    for r in rows[2:]:
        if not r or all(v in (None, "", 0, 0.0, "0.0") for v in r):
            continue
        ot, was_fixed = _fix_object_type(r[hdr["Object Type ID"]], r[hdr.get("Object Type", 1)], valid)
        if ot not in valid:
            continue
        fixed += was_fixed
        id_attr = resolve_ot(model, ot, "idAttr")
        oid = cell_str(_column_value(r, hdr, id_attr)) if id_attr else ""
        if not oid:
            notes.append(f"Zeile ohne ID ({ot}) übersprungen")
            continue
        name_attr = resolve_ot(model, ot, "nameRule")
        key = cell_str(_column_value(r, hdr, name_attr)) if name_attr and name_attr in model["attributes"] else ""
        values = {a: _column_value(r, hdr, a) for a, t in model["attributes"].items() if t in ("ASSET", "REFERENCE")}
        tables = {}
        for a, t in model["attributes"].items():
            if t != "STRUCTURED_TABLE":
                continue
            for h, i in hdr.items():
                m = _LOC_COL.match(h)
                if (h == a or (m and m.group(1) == a)) and i < len(r) and r[i] not in (None, ""):
                    tables.setdefault(a, {})[m.group(2) if m else None] = cell_str(r[i])
        objs.append({"id": oid, "objectType": ot, "key": key or oid, "values": values, "tables": tables})
    if fixed:
        notes.append(f"{fixed} Zeilen: 'Object Type ID' ungültig, ID aus Spalte 'Object Type' übernommen")
    groups = []
    if BOG_SHEET in wb.sheetnames:
        grows = list(wb[BOG_SHEET].iter_rows(values_only=True))
        if len(grows) > 2:
            ghdr = {cell_str(h): i for i, h in enumerate(grows[1]) if h not in (None, "")}
            for r in grows[2:]:
                if r and "ID" in ghdr and r[ghdr["ID"]]:
                    groups.append({"id": cell_str(r[ghdr["ID"]]),
                                   "members": [m.strip() for m in cell_str(r[ghdr.get("Business Object Group Member IDs", 0)]).split(",") if m.strip()]})
    categories = []
    for sheet, (kind, idcol) in CAT_SHEETS.items():
        if sheet not in wb.sheetnames:
            continue
        crows = list(wb[sheet].iter_rows(values_only=True))
        if len(crows) < 2:
            continue
        chdr = {cell_str(h): i for i, h in enumerate(crows[0]) if h not in (None, "")}
        for r in crows[1:]:
            if not r or idcol not in chdr or not r[chdr[idcol]]:
                continue
            categories.append({"kind": kind, "id": cell_str(r[chdr[idcol]]),
                               "tree": cell_str(r[chdr.get("Category Tree Id", 2)]),
                               "category": cell_str(r[chdr.get("Category Id", 3)])})
    wb.close()
    return objs, groups, notes, categories


def prepare_data_file(src, dst, model, assets=None, clear_columns=(), tables=None):
    """Kopie der Data-Object-Datei.

    assets:        {attr: {objekt_id: [tecId, ...]}} -> Spalte attr wird damit ersetzt
                   (Objekte ohne Eintrag: Spalte geleert, damit keine fremden Asset-Verweise importiert werden)
    clear_columns: Attribut-IDs, deren Werte (inkl. Sprach-/Einheiten-Spalten) geleert werden
    tables:        {attr: spaltenbeschreibung} -> Tabellenwerte ins aktuelle ATAMYA-Format umwandeln
    Zusaetzlich: Formeln durch Werte ersetzen, ungueltige 'Object Type ID' aus 'Object Type' reparieren,
    ganz leere Zeilen entfernen.
    """
    assets = assets or {}
    valid = set(model["objectTypes"])
    wb, _n = load_frozen(src)
    for sheet in (BO_SHEET, BOG_SHEET):
        if sheet not in wb.sheetnames:
            continue
        ws = wb[sheet]
        h = _header_map(ws, 2)
        # leere Restzeilen (nur 0.0 in 'Object Type ID') entfernen
        for r in range(ws.max_row, 2, -1):
            vals = [ws.cell(r, c).value for c in range(1, ws.max_column + 1)]
            if all(v in (None, "", 0, 0.0, "0.0") for v in vals):
                ws.delete_rows(r)
        cols = [c for name, c in h.items()
                if any(name == a or name.startswith(a + "[") or name.startswith(a + "(") for a in clear_columns)]
        for r in range(3, ws.max_row + 1):
            if sheet == BO_SHEET and "Object Type ID" in h:
                ot, was_fixed = _fix_object_type(ws.cell(r, h["Object Type ID"]).value,
                                                 ws.cell(r, h.get("Object Type", 2)).value, valid)
                if was_fixed:
                    ws.cell(r, h["Object Type ID"]).value = ot
            for c in cols:
                ws.cell(r, c).value = None
        if sheet == BO_SHEET and tables:
            tcols = [(c, a) for name, c in h.items() for a in tables
                     if name == a or (_LOC_COL.match(name) and _LOC_COL.match(name).group(1) == a)]
            for r in range(3, ws.max_row + 1):
                for c, a in tcols:
                    v = ws.cell(r, c).value
                    if v not in (None, ""):
                        ws.cell(r, c).value, _notes = convert_table_value(cell_str(v), tables[a])
        if sheet == BO_SHEET:
            for attr, mapping in assets.items():
                if attr not in h:
                    continue
                for r in range(3, ws.max_row + 1):
                    ot = cell_str(ws.cell(r, h["Object Type ID"]).value)
                    id_attr = resolve_ot(model, ot, "idAttr")
                    if not id_attr or id_attr not in h:
                        continue
                    oid = cell_str(ws.cell(r, h[id_attr]).value)
                    ids = mapping.get(oid) or []
                    ws.cell(r, h[attr]).value = ", ".join(ids) if ids else None
    wb.save(dst)


# ------------------------------------------------------- Strukturierte Tabellen
def _num(v):
    if isinstance(v, (int, float)):
        return int(v) if float(v).is_integer() else v
    f = float(str(v).strip().replace(",", "."))
    return int(f) if f.is_integer() else f


def convert_table_value(raw, columns):
    """Wandelt einen Tabellenwert vom alten Exportformat ins aktuelle ATAMYA-Format um.

    alt (Datenpaket, Doku in schema.graphql):
        [{"material":[{"value":"Beton"}], "diameter":[{"value":"26","measurementSystem":"length","unit":"millimeter"}]}]
    neu (so speichert academy-apc-005, verifiziert 08.12.2026 an einem manuell gepflegten Wert):
        {"columns":[{"id":"material","type":"TEXT","isMultilingual":false},
                    {"id":"diameter","type":"NUMBER","measurementSystemId":"length","isMultilingual":false}],
         "rows":[{"cells":[{"columnId":"material","values":[{"value":"Beton"}]},
                           {"columnId":"diameter","value":26,"unit":"millimeter"}]}]}
    columns: Spaltenbeschreibung im neuen Format (aus dem Zielsystem gelesen).
    Werte, die schon im neuen Format sind, bleiben unveraendert. Liefert (json_text, hinweise).
    """
    import json
    notes = []
    data = json.loads(raw) if isinstance(raw, str) else raw
    if isinstance(data, dict) and "rows" in data:
        return json.dumps(data, ensure_ascii=False, separators=(",", ":")), notes
    rows = []
    for row in data or []:
        cells = []
        for col in columns:
            cid = col["id"]
            vals = row.get(cid) or []
            if not vals:
                continue
            if col["type"] == "NUMBER":
                first = vals[0]
                if first.get("value") in (None, ""):
                    continue
                cell = {"columnId": cid, "value": _num(first["value"])}
                if first.get("unit"):
                    cell["unit"] = first["unit"]
                cells.append(cell)
            else:
                if col["type"] not in ("TEXT",):
                    notes.append(f"Spaltentyp {col['type']} ({cid}) ungeprüft übernommen")
                cells.append({"columnId": cid, "values": [{k: v for k, v in x.items() if k in ("value", "dataLocale")}
                                                          for x in vals]})
        unknown = set(row) - {c["id"] for c in columns}
        if unknown:
            notes.append(f"unbekannte Spalten ignoriert: {', '.join(sorted(unknown))}")
        rows.append({"cells": cells})
    return json.dumps({"columns": columns, "rows": rows}, ensure_ascii=False, separators=(",", ":")), notes


# ------------------------------------------------------------ Systemeinstellungen
def read_system_settings(path):
    """Liest Systemeinstellungen_<Datum>.xlsx (Eingabespalten, Formelspalten werden ignoriert)."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    s = {"locales": [], "systems": {}, "contexts": {}}
    for r in _rows(wb["Datensprachen"]):
        if r.get("Sprachcode"):
            s["locales"].append(cell_str(r["Sprachcode"]))
    for r in _rows(wb["Maßsysteme"]):
        sid = cell_str(r.get("ID"))
        if sid:
            names = [{"locale": k[5:-1], "name": cell_str(v)} for k, v in r.items()
                     if k.startswith("Name[") and v not in (None, "")]
            s["systems"][sid] = {"id": sid, "names": names, "units": []}
    for r in _rows(wb["Einheiten"]):
        sid, uid = cell_str(r.get("Maßsystem ID")), cell_str(r.get("Einheit ID"))
        if not sid or not uid:
            continue
        if sid not in s["systems"]:
            raise SystemExit(f"Systemeinstellungen: Einheit '{uid}' verweist auf unbekanntes Maßsystem '{sid}'.")
        unit = {"id": uid, "symbol": cell_str(r.get("Symbol")),
                "baseUnit": cell_str(r.get("Basiseinheit")).lower() == "ja",
                "names": [{"locale": k[5:-1], "name": cell_str(v)} for k, v in r.items()
                          if k.startswith("Name[") and v not in (None, "")]}
        op, val = cell_str(r.get("Umrechnung")).upper(), r.get("Wert")
        if not unit["baseUnit"]:
            if op not in ("MUL", "DIV", "ADD", "SUB") or val in (None, ""):
                raise SystemExit(f"Systemeinstellungen: Einheit '{sid}/{uid}' ohne gültige Umrechnung.")
            unit["conversionOperation"] = {"operations": [{"arithmeticOperation": op, "value": float(val)}]}
        s["systems"][sid]["units"].append(unit)
    for sid, ms in s["systems"].items():
        if sum(u["baseUnit"] for u in ms["units"]) != 1:
            raise SystemExit(f"Systemeinstellungen: Maßsystem '{sid}' braucht genau eine Basiseinheit.")
    for r in _rows(wb["Kontext-Kategorien"]):
        cid = cell_str(r.get("Kategorie ID"))
        if not cid:
            continue
        cat = s["contexts"].setdefault(cid, {"id": cid, "name": cell_str(r.get("Kategorie Name")) or cid, "options": []})
        if r.get("Option ID"):
            cat["options"].append({"id": cell_str(r["Option ID"]), "name": cell_str(r.get("Option Name")) or cell_str(r["Option ID"])})
    s["trees"] = {}
    if "Kategoriebäume" in wb.sheetnames:
        for r in _rows(wb["Kategoriebäume"]):
            tid = cell_str(r.get("Baum ID"))
            if not tid:
                continue
            tree = s["trees"].setdefault(tid, {"id": tid, "name": cell_str(r.get("Baum Name")) or tid, "categories": []})
            cid = cell_str(r.get("Kategorie ID"))
            if not cid:
                continue
            parent = cell_str(r.get("Übergeordnete Kategorie ID")) or None
            if parent and parent not in {c["id"] for c in tree["categories"]}:
                raise SystemExit(f"Systemeinstellungen/Kategoriebäume: '{cid}' – übergeordnete Kategorie '{parent}' "
                                 f"muss weiter oben im Baum '{tid}' stehen.")
            names = [{"locale": k[5:-1], "name": cell_str(v)} for k, v in r.items()
                     if k.startswith("Name[") and v not in (None, "")]
            if not names:
                raise SystemExit(f"Systemeinstellungen/Kategoriebäume: Kategorie '{cid}' ohne Namen.")
            tree["categories"].append({"id": cid, "parent": parent, "names": names})
    wb.close()
    return s


def data_unit_values(path):
    """Alle in '(unit)'-Spalten verwendeten Einheiten-IDs: {attr: {unit, ...}}."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = {}
    for sheet in (BO_SHEET, BOG_SHEET):
        if sheet not in wb.sheetnames:
            continue
        rows = list(wb[sheet].iter_rows(values_only=True))
        if len(rows) < 3:
            continue
        for i, h in enumerate(rows[1]):
            h = cell_str(h)
            if h.endswith("(unit)"):
                vals = {cell_str(r[i]) for r in rows[2:] if r and i < len(r) and r[i] not in (None, "")}
                if vals:
                    out.setdefault(h[:-6], set()).update(vals)
    wb.close()
    return out
