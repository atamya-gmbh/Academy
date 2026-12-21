"""Domain-Schritt (generisch): Datenmodell + Dateien (DAM) + Geschaeftsobjekte einer Domain.

Quellen je Domain <d> (Academy Master - Basisdaten):
    Domain/Domain_<d>_<Datum>.xlsx               – Datenmodell (neueste Datei)
    Data_Object/DataObjects_<d>_<Datum>.xlsx     – Daten inkl. Referenzen in andere Domains
    Data_Object/DataObjects_<d>_no_ref_<Datum>.xlsx – Daten ohne Fremd-Domain-Referenzen (Rueckfall)
    Assets/*                                     – Bilder/Dokumente fuer Asset-Attribute

Regeln:
- Datendatei: steht in demo-target.txt hinter der Domain eine Datei ('Domain: tools, <datei>.xlsx'), gilt diese
  (Referenzspalten auf fehlende Domains werden geleert, ausser es ist eine no_ref-Datei). Sonst: mit Referenzen, wenn alle referenzierten Domains im Zielsystem vorhanden sind oder in diesem
  Lauf installiert werden; sonst die no_ref-Datei (falls vorhanden), sonst Referenzspalten leeren.
- Dateizuordnung je Asset-Attribut: Namensregel-Attribut des Objekttyps (z. B. sellingname[de-DE]),
  sonst ID-Attribut (z. B. document_id) <-> Dateiname; Dateitypen aus den Quellwerten (uri:/x.pdf -> .pdf),
  sonst Bilder. Asset-Verweise der Quelldatei werden nie uebernommen, sondern durch tecIds ersetzt.
- Dateizuordnung aus dem Datenfile: nennt die Quellspalte Dateien ('uri:/AKH_36-40_1.jpg, uri:/...'), gelten
  genau diese (Reihenfolge = Bildreihenfolge); nur ohne Dateinamen (leer, Asset-Codes) die Namensregel oben.
  Bei jeder Installation entstehen neu: image-map.csv (Domain;Objekt-ID;Asset n) und image-map_<host>.csv
  (zusaetzlich TechId n dieses Systems) im Installer- und im Laufordner.
- Import in zwei Durchgaengen (A ohne Referenzwerte, B vollstaendig), wenn die Domain Referenzen hat.
"""
import logging
import os

from . import assets as A
from . import xlsx as X
from .client import ApiError
from .config import INSTALLER_DIR, find_latest, resolve_data_file

log = logging.getLogger("installer")


# ------------------------------------------------------------------ Lesen
def domain_state(client, domain):
    d = client.gql("query($id:String!){ domain(id:$id){ id name locked "
                   "objectTypes(limit:500, offset:0){ totalCount objectTypes{ id } } "
                   "attributeDefinitions(limit:1, offset:0){ totalCount } attributeGroups{ id } } }",
                   {"id": domain}, ok_error_types=("NOT_FOUND",))
    return d.get("domain")


def list_objects(client, domain, kind="BUSINESS_OBJECT"):
    out, offset, total = {}, 0, None
    q = ("query($i:BasicSearchMasterDataInput!){ basicSearchMasterDataResults(input:$i){ totalCount "
         "result{ id objectType{ id } } } }")
    while total is None or offset < total:
        d = client.gql(q, {"i": {"masterDataType": kind,
                                  "queryParameters": {"domainId": domain, "locale": "de-DE", "query": ""},
                                  "pagingParameters": {"limit": 100, "offset": offset}}})
        res = d.get("basicSearchMasterDataResults") or {}
        total = res.get("totalCount") or 0
        items = res.get("result") or []
        if not items:
            break
        for it in items:
            out[it["id"]] = (it.get("objectType") or {}).get("id")
        offset += len(items)
    return out


def domains_overview(ctx):
    if "domains" not in ctx.state:
        ov = ctx.client.gql("{ domainsOverview{ id name } }").get("domainsOverview") or []
        ctx.state["domains"] = {d["id"]: d["name"] for d in ov}
    return ctx.state["domains"]


# ------------------------------------------------------------------ Rechte (nur lesen)
ACL_TYPE = "Domain"                       # SecuredObject-Typ einer Domain (verifiziert 08.12.2026)
WRITE_PERMS = ("EditDomain", "EditMasterData")


def write_blockers(client, domain, role):
    """Prueft (lesend), ob der Installer auf einer vorhandenen Domain schreiben darf.

    Schreiben ist moeglich, wenn 'Jeder' oder die Installer-Rolle EditDomain und EditMasterData hat.
    Liefert die fehlenden Rechte (leer = ok) oder None, wenn die ACL nicht lesbar ist.
    """
    try:
        d = client.gql("query($i:SecuredObjectInput){ acl(input:$i){ everyonePermissions{ name localGranted } "
                       "rolesPermissions{ role{ name } permissions{ name localGranted } } } }",
                       {"i": {"id": domain, "type": ACL_TYPE}}, retries=0)
    except ApiError:
        return None
    acl = d.get("acl") or {}
    everyone = {x["name"]: x["localGranted"] for x in acl.get("everyonePermissions") or []}
    roles = {r["role"]["name"]: {x["name"]: x["localGranted"] for x in r.get("permissions") or []}
             for r in acl.get("rolesPermissions") or [] if r.get("role")}
    mine = roles.get(role, {}) if role else {}
    return [k for k in WRITE_PERMS if everyone.get(k) is not True and mine.get(k) is not True]


def _split(v):
    return [x.strip() for x in str(v or "").split(",") if x.strip()]


class DomainStep:
    def __init__(self, source):
        self.source = source
        self.NAME = source
        self.TITLE = f"Domain '{source}' (Datenmodell, Dateien, Geschäftsobjekte)"

    # --------------------------------------------------------------- collect
    def collect(self, ctx):
        client, t = ctx.client, ctx.target
        base = t.basisdaten
        target = t.target_of(self.source)
        domain_file, _ = find_latest(os.path.join(base, "Domain"), f"Domain_{self.source}")
        model = X.read_domain_model(domain_file)
        existing = domains_overview(ctx)
        installing = {t.target_of(d) for d in t.domains}
        available = set(existing) | installing

        # Referenzen in andere Domains
        foreign = {a: r for a, r in model["references"].items()
                   if r["targetDomain"] and r["targetDomain"] != model["domainId"]}
        missing_refs = {a: r["targetDomain"] for a, r in foreign.items()
                        if t.target_of(r["targetDomain"]) not in available}
        depends = sorted({r["targetDomain"] for a, r in foreign.items()
                          if a not in missing_refs and r["targetDomain"] in t.domains})

        # Datendatei waehlen
        folder = os.path.join(base, "Data_Object")
        full, _ = find_latest(folder, f"DataObjects_{self.source}", required=False)
        noref, _ = find_latest(folder, f"DataObjects_{self.source}_no_ref", required=False)
        spec = t.data_files.get(self.source)
        if spec:
            data_file = resolve_data_file(spec, base, t.source_file)
            if not data_file:
                raise SystemExit(f"Domain '{self.source}': Datendatei '{spec}' aus "
                                 f"{os.path.basename(t.source_file) or 'demo-target.txt'} nicht gefunden "
                                 f"(gesucht in {folder}).")
            reason = f"festgelegt in {os.path.basename(t.source_file) or 'demo-target.txt'}"
            if missing_refs and "_no_ref" not in os.path.basename(data_file).lower():
                reason += "; Referenzspalten auf fehlende Domains werden geleert"
        elif full and not missing_refs:
            data_file, reason = full, "mit Referenzen"
        elif noref:
            data_file, reason = noref, "ohne Fremd-Referenzen (no_ref), da Ziel-Domain fehlt" if full else "no_ref"
        else:
            data_file, reason = full, "Referenzspalten auf fehlende Domains werden geleert" if missing_refs else ""
        objects, groups, data_notes, categories = X.read_data_file(data_file, model) if data_file else ([], [], [], [])
        tables = sorted({a for o in objects for a in o.get("tables", {})})
        units = X.data_unit_values(data_file) if data_file else {}

        # Voraussetzungen (Sprachen, Maßeinheiten, Kontexte)
        prereq = self._prerequisites(ctx, model, units, categories)

        # Dateien fuer Asset-Attribute
        local = A.local_files(os.path.join(base, "Assets"))
        dam = A.list_dam(client)
        asset_plan = {}
        for attr, typ in model["attributes"].items():
            if typ != "ASSET":
                continue
            values = [o["values"].get(attr) for o in objects]
            if not any(v not in (None, "") for v in values):
                continue
            exts = A.extensions_for(values)
            loc = [f for f in local if os.path.splitext(f)[1].lower() in exts]
            dam_files = [f for f in dam if os.path.splitext(f)[1].lower() in exts]
            dam_only = [f for f in dam_files if f not in local]
            # Zuordnung aus dem Datenfile: 'uri:/<datei>' je Objekt (Reihenfolge = Bildreihenfolge) –
            # wird bei jedem Lauf neu erzeugt. Nur wenn das Datenfile keine Dateinamen enthaelt: Namensregel.
            known = set(local) | set(dam)
            from_data = {o["id"]: A.files_from_value(o["values"].get(attr), known) for o in objects}
            from_data = {k: v for k, v in from_data.items() if v}
            if from_data:
                mapping, ambiguous = from_data, []
                map_info = {"source": "Datenfile",
                            "missing_files": sorted({f for v in mapping.values() for f in v
                                                     if f not in local and f not in dam})}
            else:
                map_info = None
                mapping, _u, ambiguous = A.match_images({o["id"]: o["key"] for o in objects},
                                                        sorted(set(loc) | set(dam_files)), strict=dam_only)
            used = {x for v in mapping.values() for x in v}
            needed = sorted(used)
            asset_plan[attr] = {
                "from_data": map_info,
                "exts": exts, "mapping": mapping, "needed": needed,
                "to_upload": [f for f in needed if f not in dam and f not in ctx.state.get("assets_upload", ())],
                "ambiguous": [f for f in ambiguous if f in loc],
                "unmatched": sorted(f for f in loc if f not in used and f not in ambiguous),
                "without": [o for o in objects if not mapping.get(o["id"])],
                "source_values": {o["id"]: o["values"].get(attr) for o in objects},
            }

        dstate = domain_state(client, target) if target in existing else None
        blockers = write_blockers(client, target, t.installer_role) if dstate else []
        return {
            "blockers": blockers,
            "source": self.source, "target": target, "domain_file": domain_file, "model": model,
            "data_file": data_file, "data_reason": reason, "data_notes": data_notes,
            "objects": objects, "groups": groups, "tables": tables, "categories": categories, "foreign": foreign, "missing_refs": missing_refs,
            "depends": depends, "prereq": prereq, "local": local, "asset_plan": asset_plan,
            "existing_domains": existing, "available_domains": available, "domain_state": dstate,
            "present_bos": list_objects(client, target) if dstate else {},
            "present_groups": list_objects(client, target, "BUSINESS_OBJECT_GROUP") if dstate else {},
        }

    def _prerequisites(self, ctx, model, data_units, categories=()):
        av = ctx.state.get("available")
        if av is None:   # system-Schritt nicht im Lauf: Zielsystem lesen
            from .step_system import _target_state
            loc, ms, cats = _target_state(ctx.client)
            av = {"locales": loc, "systems": set(ms), "contexts": set(cats),
                  "units": {(s, u["id"]) for s, v in ms.items() for u in v["units"]}}
            ctx.state["available"] = av
        missing = []
        ml = [l for l in model["locales"] if l not in av["locales"]]
        if ml:
            missing.append(f"Datensprachen: {', '.join(ml)}")
        need_units = set(model["measurement"].values())
        for attr, us in data_units.items():
            if attr in model["measurement"]:
                need_units |= {(model["measurement"][attr][0], u) for u in us}
        mu = sorted(f"{s}/{u}" for s, u in need_units if u and (s, u) not in av["units"])
        if mu:
            missing.append(f"Maßeinheiten: {', '.join(mu)}")
        ms = sorted(s for s in model["measurementSystems"] if s not in av["systems"])
        if ms:
            missing.append(f"Maßsysteme (Blatt MeasurementSystems): {', '.join(ms)}")
        mc = sorted({c for cs in model["contexts"].values() for c in cs if c not in av["contexts"]})
        if mc:
            missing.append(f"Kontext-Kategorien: {', '.join(mc)}")
        used = {(c["tree"], c["category"]) for c in categories}
        if used and "categories" not in av:      # system-Schritt nicht im Lauf
            from .step_system import tree_state
            ts = tree_state(ctx.client, {t for t, _ in used})
            av["categories"] = {(t, c) for t, cs in ts.items() for c in cs}
        mk = sorted(f"{t}/{c}" for t, c in used if (t, c) not in av.get("categories", set()))
        if mk:
            missing.append(f"Kategorien (Kategoriebaum/Kategorie): {', '.join(mk)} – in Systemeinstellungen, "
                           f"Blatt 'Kategoriebäume' ergänzen")
        return missing

    # ------------------------------------------------------------- Plan
    def print_plan(self, ctx, p):
        m = p["model"]
        log.info("== Schritt %s: %s", self.source, self.TITLE)
        log.info("   Ziel-Domain      : %s (%s)", p["target"],
                 "vorhanden – wird per Import aktualisiert" if p["domain_state"] else "neu – wird angelegt")
        log.info("   Datenmodell      : %s – %d Attribute, %d Objekttypen, Sprachen %s%s",
                 os.path.basename(p["domain_file"]), len(m["attributes"]), len(m["objectTypes"]),
                 ", ".join(m["locales"]), " (begrenzt)" if m["limitLocales"] else "")
        for a, r in p["foreign"].items():
            if a in p["missing_refs"]:
                log.info("   ! Referenz '%s' -> Domain '%s' fehlt: wird auf '%s' umgestellt", a, r["targetDomain"], p["target"])
            else:
                log.info("   Referenz '%s' -> Domain '%s' (%s)", a, ctx.target.target_of(r["targetDomain"]), r["restriction"] or "alle Objekttypen")
        if p["depends"]:
            log.info("   Abhängig von     : %s (werden vorher installiert)", ", ".join(p["depends"]))
        if p["data_file"]:
            new_bo = [o for o in p["objects"] if o["id"] not in p["present_bos"]]
            log.info("   Daten            : %s%s", os.path.basename(p["data_file"]),
                     f" – {p['data_reason']}" if p["data_reason"] else "")
            log.info("                      %d Geschäftsobjekte (%d neu), %d Gruppen", len(p["objects"]), len(new_bo), len(p["groups"]))
            for n in p["data_notes"]:
                log.info("   ! %s", n)
            if p["tables"]:
                n = sum(1 for o in p["objects"] if o.get("tables"))
                log.info("   Tabellen         : %s bei %d Objekten – im Import ins aktuelle ATAMYA-Format umgewandelt",
                         ", ".join(p["tables"]), n)
            if p["categories"]:
                log.info("   Kategorien       : %d Zuordnungen (%s)", len(p["categories"]),
                         ", ".join(sorted({f"{c['tree']}/{c['category']}" for c in p["categories"]})))
        else:
            log.info("   Daten            : keine Data-Object-Datei gefunden – nur Datenmodell")
        for attr, ap in p["asset_plan"].items():
            log.info("   Dateien '%s'%s: %d zugeordnet, %d im DAM, %d hochzuladen (%s)", attr,
                     " " * max(0, 8 - len(attr)), len(ap["needed"]), len(ap["needed"]) - len(ap["to_upload"]),
                     len(ap["to_upload"]), "Bilder" if A.IMAGE_EXT <= ap["exts"] else ", ".join(sorted(ap["exts"])))
            mi = ap.get("from_data")
            log.info("   Zuordnung       : %s", f"aus dem Datenfile ({len(ap['mapping'])} Objekte)" if mi
                     else "über die Dateinamen (Datenfile nennt keine Dateien)")
            if mi and mi["missing_files"]:
                log.info("   ! Im Datenfile genannt, aber nicht im Ordner Assets/DAM: %s", ", ".join(mi["missing_files"]))
            for o in ap["without"]:
                log.info("   ! Keine Datei für %s '%s'", o["id"], o["key"])
            if ap["ambiguous"]:
                log.info("   i Mehrdeutig, nicht verwendet: %s", ", ".join(ap["ambiguous"]))
            if ctx.verbose:
                for o in p["objects"]:
                    log.info("      %-15s %-45s -> %s", o["id"], o["key"][:45], ", ".join(ap["mapping"].get(o["id"]) or ["–"]))
                    src = ap["source_values"].get(o["id"])
                    if src and str(src).startswith("uri:"):
                        log.info("      %15s (Quelldatei: %s)", "", src)
        for miss in p["prereq"]:
            log.info("   ! FEHLT im Zielsystem: %s", miss)
        role = ctx.target.installer_role
        if p["blockers"]:
            log.info("   ! RECHTE: Auf der vorhandenen Domain '%s' fehlen dem Installer %s – weder 'Jeder' noch die "
                     "Rolle '%s' darf das. Einmalig in ATAMYA (Domain '%s' > Berechtigungen) der Rolle '%s' "
                     "'Domain bearbeiten' und 'Stammdaten bearbeiten' erlauben.", p["target"], ", ".join(p["blockers"]),
                     role or "–", p["target"], role or "<Installer-Rolle>")
        elif p["blockers"] is None:
            log.info("   i Rechte der Domain '%s' nicht lesbar – Prüfung übersprungen", p["target"])
        if not role:
            log.info("   i Keine 'Installer-Rolle' in demo-target.txt – schränkt die Domain-Datei Schreibrechte ein, "
                     "scheitert der Datenimport.")

    # ------------------------------------------------------------ Install
    def install(self, ctx, p):
        client, t, run_dir = ctx.client, ctx.target, ctx.run_dir
        target = p["target"]
        if p["blockers"]:
            raise ApiError(f"Domain '{target}': Installer darf nicht schreiben ({', '.join(p['blockers'])}). "
                           f"Rolle '{t.installer_role or '<Installer-Rolle>'}' in ATAMYA auf der Domain freigeben.")
        if p["prereq"]:
            raise ApiError(f"Voraussetzungen fehlen ({'; '.join(p['prereq'])}) – Schritt 'system' ausführen "
                           f"bzw. Systemeinstellungen ergänzen.")

        log.info("-- %s 1/3 Dateien bereitstellen", self.source)
        asset_values = {}
        for attr, ap in p["asset_plan"].items():
            dam = A.list_dam(client)          # frisch lesen: andere Domains koennen schon hochgeladen haben
            missing = [f for f in ap["needed"] if f not in dam]
            paths = [p["local"][f] for f in missing if f in p["local"]]
            if paths:
                dam = A.upload_images(client, paths)
                log.info("   %s: %d Dateien hochgeladen", attr, len(paths))
                for f in (os.path.basename(x) for x in paths):
                    if f in dam:
                        ctx.manifest.add("assets", {"fileName": f, "id": dam[f]["id"], "tecId": dam[f]["tecId"]})
                ctx.manifest.save()
            else:
                log.info("   SKIP %s: alle Dateien bereits im DAM", attr)
            asset_values[attr] = {oid: [dam[f]["tecId"] for f in files if f in dam]
                                  for oid, files in ap["mapping"].items()}
            # Zuordnung Objekt -> Datei fuer diesen Lauf festhalten: image-map.csv (Dateinamen) und
            # image-map_<host>.csv (mit den TechIds DIESES Systems); alle Domains des Laufs in einer Datei
            rows = ctx.state.setdefault("image_map_rows", {})
            rows.update({(target, oid): [(f, (dam.get(f) or {}).get("tecId")) for f in files]
                         for oid, files in ap["mapping"].items()})
            for folder in (INSTALLER_DIR, run_dir):
                A.write_image_map(os.path.join(folder, "image-map.csv"), rows)
                A.write_image_map(os.path.join(folder, f"image-map_{ctx.manifest.host}.csv"), rows, with_tecids=True)
            n = sum(len(v) for v in asset_values[attr].values())
            log.info("   %s: %d Objekte, %d Zuordnungen mit TechIds -> image-map_%s.csv", attr, len(ap["mapping"]),
                     n, ctx.manifest.host)
            miss = sorted({f for v in ap["mapping"].values() for f in v if f not in dam})
            if miss:
                log.warning("   ! Ohne TechId (nicht im DAM): %s", ", ".join(miss))

        log.info("-- %s 2/3 Datenmodell importieren -> Domain '%s'", self.source, target)
        dom_copy = os.path.join(run_dir, f"Domain_{target}.xlsx")
        _src, notes, redirected = X.prepare_domain_file(p["domain_file"], dom_copy, target,
                                                        p["available_domains"], t.domain_map,
                                                        installer_role=t.installer_role or None)
        for n in notes:
            log.info("   ! %s", n)
        import_id = client.upload_import_file(dom_copy, "domain")
        name = (t.domain_names.get(target) or p["existing_domains"].get(target)
                or (self.source.capitalize() if target == self.source else f"{self.source.capitalize()} ({target})"))
        saga = client.gql("mutation($i:ImportDomainInput!){ importDomain(input:$i) }",
                          {"i": {"domainId": target, "domainName": name, "importId": import_id,
                                 "emptyCellMode": "IGNORE"}})["importDomain"]
        log.info("   importDomain gestartet (Vorgang %s)", saga)
        expected_ot = set(p["model"]["objectTypes"])

        def domain_done():
            s = domain_state(client, target)
            return bool(s) and expected_ot <= {o["id"] for o in s["objectTypes"]["objectTypes"]} \
                and s["attributeDefinitions"]["totalCount"] >= len(p["model"]["attributes"])

        state, _ = client.wait_saga(saga, "importDomain", done_check=domain_done)
        _check_state(client, saga, state, f"Domain-Import {target}")
        if not p["domain_state"]:
            ctx.manifest.add("domains", {"id": target})
            ctx.manifest.save()

        if not p["data_file"]:
            return
        refs = list(p["model"]["references"])
        always_clear = list(redirected) if p["data_file"].lower().find("_no_ref_") < 0 else []
        # Strukturierte Tabellen: Das Datenpaket hat das alte Format; academy-apc-005 erwartet das neue
        # ({"columns":…, "rows":[{"cells":…}]}). Umwandlung direkt in der Import-Kopie (Spalten aus dem Zielsystem).
        table_cols = self._table_columns(client, target, p["tables"]) if p["tables"] else {}
        ctx.state.setdefault("table_cols", {})[self.source] = table_cols
        passes = [("A (ohne Referenzen)", refs + always_clear), ("B (vollständig)", always_clear)] if refs \
            else [("", always_clear)]
        want = {o["id"] for o in p["objects"]}
        for label, clear in passes:
            log.info("-- %s 3/3 Daten importieren%s", self.source, f" – Durchgang {label}" if label else "")
            copy = os.path.join(run_dir, f"DataObjects_{target}_{label[:1] or 'X'}.xlsx")
            X.prepare_data_file(p["data_file"], copy, p["model"], assets=asset_values, clear_columns=clear,
                                tables=table_cols)
            import_id = client.upload_import_file(copy, "data")
            saga = client.gql("mutation($i:ImportDataObjectsInput!){ importDataObjects(input:$i) }",
                              {"i": {"domainId": target, "importId": import_id, "fileType": "EXCEL",
                                     "emptyCellMode": "IGNORE", "importOptions": {"updateAssets": False}}})["importDataObjects"]
            log.info("   importDataObjects gestartet (Vorgang %s)", saga)
            state, _ = client.wait_saga(saga, "importDataObjects",
                                        done_check=lambda: want <= set(list_objects(client, target)))
            _check_state(client, saga, state, f"Datenimport {target}")
        if p["tables"]:
            self._write_tables(ctx, p, table_cols)

    @staticmethod
    def _table_columns(client, domain, attrs):
        """Spaltenbeschreibung je Tabellen-Attribut im neuen Format, gelesen aus dem Zielsystem."""
        d = client.gql("query($d:String!){ domain(id:$d){ attributeDefinitions(limit:500, offset:0){ "
                       "attributeDefinitions{ id ... on StructuredTableAttributeDefinition{ columns{ __typename id type "
                       "position ... on StructuredTableTextColumn{ settings{ isMultilingual } } "
                       "... on StructuredTableNumberColumn{ settings{ measurementSystem{ id } } } } } } } } }",
                       {"d": domain})
        out = {}
        for a in ((d.get("domain") or {}).get("attributeDefinitions") or {}).get("attributeDefinitions") or []:
            if a["id"] not in attrs or "columns" not in a:
                continue
            cols = []
            for c in sorted(a["columns"], key=lambda x: x.get("position") or 0):
                col = {"id": c["id"], "type": c["type"]}
                st = c.get("settings") or {}
                if c["type"] == "NUMBER" and (st.get("measurementSystem") or {}).get("id"):
                    col["measurementSystemId"] = st["measurementSystem"]["id"]
                col["isMultilingual"] = bool(st.get("isMultilingual"))
                cols.append(col)
            out[a["id"]] = cols
        missing = set(attrs) - set(out)
        if missing:
            raise ApiError(f"Tabellen-Attribute ohne Spaltenbeschreibung im Zielsystem: {', '.join(sorted(missing))}")
        return out

    def _write_tables(self, ctx, p, table_cols):
        """Rueckfall: Tabellen, die der Excel-Import nicht gesetzt hat, per updateBusinessObjectsAttributes schreiben."""
        client, target = ctx.client, p["target"]
        present = set(list_objects(client, target))
        have = self._table_values(client, target, [o["id"] for o in p["objects"] if o.get("tables") and o["id"] in present])
        items = []
        for o in p["objects"]:
            if not o.get("tables") or o["id"] not in present:
                continue
            attrs = []
            for a, vals in o["tables"].items():
                todo = {loc: v for loc, v in vals.items() if (a, loc) not in have.get(o["id"], set())}
                if todo:
                    attrs.append({"definitionId": a, "editMode": "REPLACE", "values": [
                        dict({"value": X.convert_table_value(v, table_cols[a])[0]}, **({"locale": loc} if loc else {}))
                        for loc, v in todo.items()]})
            if attrs:
                items.append({"id": o["id"], "attributes": attrs})
        if not items:
            log.info("   OK Tabellen (%s) per Import gesetzt", ", ".join(p["tables"]))
            return
        log.info("-- %s Tabellen nachträglich per API schreiben (%d Objekte)", self.source, len(items))
        q = ("mutation($i:UpdateBusinessObjectsAttributesInput!){ updateBusinessObjectsAttributes(input:$i){ id } }")
        failed = []
        for k in range(0, len(items), 20):
            chunk = items[k:k + 20]
            try:
                client.gql(q, {"i": {"domainId": target, "dataLocale": "de-DE", "businessObjects": chunk}})
                log.info("   UPDATE %d Objekte: %s", len(chunk), ", ".join(x["id"] for x in chunk))
            except ApiError as e:
                failed += [x["id"] for x in chunk]
                log.error("   Tabellen für %s abgelehnt: %s", ", ".join(x["id"] for x in chunk), e)
        if failed:
            ctx.state.setdefault("table_errors", {})[self.source] = failed

    # ------------------------------------------------------------- Verify
    def verify(self, ctx, p):
        client, target = ctx.client, p["target"]
        issues = []
        s = domain_state(client, target)
        if not s:
            return [f"Domain '{target}' existiert nicht"]
        ot = {o["id"] for o in s["objectTypes"]["objectTypes"]}
        miss = [o for o in p["model"]["objectTypes"] if o not in ot]
        if miss:
            issues.append(f"Objekttypen fehlen: {', '.join(miss)}")
        if s["attributeDefinitions"]["totalCount"] < len(p["model"]["attributes"]):
            issues.append(f"Attribute: {s['attributeDefinitions']['totalCount']} statt {len(p['model']['attributes'])}")
        bos = list_objects(client, target)
        miss_bo = [o["id"] for o in p["objects"] if o["id"] not in bos]
        if miss_bo:
            issues.append(f"Geschäftsobjekte fehlen ({len(miss_bo)}): {', '.join(miss_bo[:10])}")
        grs = list_objects(client, target, "BUSINESS_OBJECT_GROUP")
        miss_gr = [g["id"] for g in p["groups"] if g["id"] not in grs]
        if miss_gr:
            issues.append(f"Gruppen fehlen: {', '.join(miss_gr)}")

        # Dateien und Referenzen je Objekt
        dam = A.list_dam(client)
        expected = {attr: {oid: sorted(dam[f]["tecId"] for f in files if f in dam) for oid, files in ap["mapping"].items()}
                    for attr, ap in p["asset_plan"].items()}
        for attr, ap in p["asset_plan"].items():
            if ap.get("from_data"):
                miss = sorted({f for v in ap["mapping"].values() for f in v if f not in dam})
                if miss:
                    issues.append(f"{attr}: im Datenfile genannte Dateien fehlen im DAM: {', '.join(miss)}")
        exp_refs = {a: sum(len(_split(o["values"].get(a))) for o in p["objects"])
                    for a in p["model"]["references"] if a not in p["missing_refs"]}
        got_refs = {a: 0 for a in exp_refs}
        bad = []
        ids = [o["id"] for o in p["objects"] if o["id"] in bos]
        q = ("query($d:String!,$ids:[String!]!){ businessObjects(domainId:$d, dataLocale:\"de-DE\", ids:$ids){ id "
             "attributes{ definitionId values{ ... on AssetAttributeValue{ assets{ id tecId } } "
             "... on ReferenceAttributeValue{ targetDataObjects{ id } } "
             "... on StructuredTableAttributeValue{ locale stValue: value } } } } }")
        exp_tables = {o["id"]: {(a, loc) for a, vals in o.get("tables", {}).items() for loc in vals} for o in p["objects"]}
        bad_tables = []
        for i in range(0, len(ids), 25):
            for bo in client.gql(q, {"d": target, "ids": ids[i:i + 25]}).get("businessObjects") or []:
                got = {}
                for a in bo.get("attributes") or []:
                    for v in a.get("values") or []:
                        if "assets" in v:
                            got.setdefault(a["definitionId"], []).extend(x.get("tecId") or x.get("id") for x in v["assets"] or [])
                        if a["definitionId"] in got_refs:
                            got_refs[a["definitionId"]] += len(v.get("targetDataObjects") or [])
                        if v.get("stValue"):
                            got.setdefault("__tables", set()).add((a["definitionId"], v.get("locale")))
                for attr, exp in expected.items():
                    if sorted(got.get(attr, [])) != (exp.get(bo["id"]) or []):
                        bad.append(f"{bo['id']}.{attr}")
                missing_t = exp_tables.get(bo["id"], set()) - got.get("__tables", set())
                if missing_t:
                    bad_tables.append(f"{bo['id']} ({', '.join(f'{a}[{l}]' for a, l in sorted(missing_t, key=str))})")
        if bad:
            issues.append(f"Dateien abweichend ({len(bad)}): {', '.join(bad[:8])}")
        for a, n in exp_refs.items():
            if got_refs.get(a, 0) < n:
                issues.append(f"Referenz '{a}': {got_refs.get(a, 0)} von {n} Verweisen gesetzt")
        if bad_tables:
            issues.append(f"Tabellen fehlen ({len(bad_tables)}): {'; '.join(bad_tables[:5])}")
        # Kategoriezuordnungen
        cat_bad, cat_n = [], len(p["categories"])
        for tree, cat in sorted({(c["tree"], c["category"]) for c in p["categories"]}):
            try:
                d = client.gql("query($f:CategorizedMasterdataObjectsFilterInput!){ categorizedMasterdataObjects("
                               "first:100, filter:$f){ edges{ node{ __typename ... on BusinessObject{ id } "
                               "... on BusinessObjectGroup{ id } } } } }",
                               {"f": {"categoryId": {"categoryTreeId": tree, "categoryId": cat}}})
                have = {e["node"]["id"] for e in (d.get("categorizedMasterdataObjects") or {}).get("edges") or []}
            except ApiError:
                have = set()
            cat_bad += [f"{c['id']}→{tree}/{cat}" for c in p["categories"]
                        if c["tree"] == tree and c["category"] == cat and c["id"] not in have]
        if cat_bad:
            issues.append(f"Kategoriezuordnungen fehlen ({len(cat_bad)} von {cat_n}): {', '.join(cat_bad[:6])}")
        log.info("-- Verifikation %s: Tabellen %s, Kategorien %d/%d", target,
                 "OK" if not bad_tables else f"{len(bad_tables)} fehlen", cat_n - len(cat_bad), cat_n)
        log.info("-- Verifikation %s: %d/%d Objekte, %d/%d Gruppen, Dateien %s, Referenzen %s", target,
                 len(p["objects"]) - len(miss_bo), len(p["objects"]), len(p["groups"]) - len(miss_gr), len(p["groups"]),
                 "OK" if not bad else f"{len(bad)} abweichend",
                 ", ".join(f"{a} {got_refs.get(a, 0)}/{n}" for a, n in exp_refs.items() if n) or "–")
        return issues


def _table_values_impl(client, domain, ids):
    out = {}
    q = ("query($d:String!,$ids:[String!]!){ businessObjects(domainId:$d, dataLocale:\"de-DE\", ids:$ids){ id "
         "attributes{ definitionId values{ ... on StructuredTableAttributeValue{ locale stValue: value } } } } }")
    for i in range(0, len(ids), 25):
        for bo in client.gql(q, {"d": domain, "ids": ids[i:i + 25]}).get("businessObjects") or []:
            for a in bo.get("attributes") or []:
                for v in a.get("values") or []:
                    if v.get("stValue"):
                        out.setdefault(bo["id"], set()).add((a["definitionId"], v.get("locale")))
    return out


DomainStep._table_values = staticmethod(_table_values_impl)


def _check_state(client, saga, state, label):
    msgs = client.report_messages(saga)
    if state.startswith("FINISHED") or state == "REPORT":
        for m in msgs[:30]:
            log.info("   ! %s", m)
        log.info("   OK %s abgeschlossen (%s)%s", label, state, f", {len(msgs)} Meldungen" if msgs else "")
        return
    for m in msgs[:30]:
        log.error("   %s", m)
    raise ApiError(f"{label}: Vorgang {saga} endete mit Status {state}")
