#!/usr/bin/env python3
"""ATAMYA Cloud Academy – Dataset Uninstaller.

Entfernt aus dem Zielsystem (demo-target.txt) genau das, was der Installer dort angelegt hat
(Installationsprotokoll installation_<host>.json; fuer aeltere Laeufe aus _work/runs rekonstruiert):

    Domains             werden mit ALLEN Daten geloescht – auch mit manuell ergaenzten Objekten
    Assets (DAM)        nur die vom Installer hochgeladenen Dateien
    Kategoriebaeume, Kategorien, Kontext-Kategorien/-Optionen, Maßsysteme/-Einheiten
                        nur die vom Installer neu angelegten; Maßsysteme/Einheiten nur, wenn nicht mehr verwendet
    Datensprachen       bleiben erhalten (Loeschen kann Inhalte anderer Domains entfernen)

Aufruf unter Windows ohne Python: Uninstall.bat (Doppelklick).
    python uninstall.py                    # Plan anzeigen (loescht nichts)
    python uninstall.py --mode uninstall   # deinstallieren
"""
import argparse
import logging
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from installer import __version__  # noqa: E402
from installer.client import ApiError, AtamyaClient  # noqa: E402
from installer.config import INSTALLER_DIR, WORK_DIR, load_target  # noqa: E402
from installer.manifest import Manifest  # noqa: E402
from installer.step_domain import write_blockers  # noqa: E402
from installer.step_system import tree_state  # noqa: E402

log = logging.getLogger("installer")
ERR = "error{ __typename ... on Error{ code message } }"


def _err(res):
    e = (res or {}).get("error")
    return f"{e.get('__typename')}: {e.get('message') or e.get('code')}" if e else None


# ---------------------------------------------------------------- Zielsystem lesen
def list_dam_full(client):
    out, offset, total = [], 0, None
    q = ("query($l:Int,$o:Int){ assets(limit:$l, offset:$o, query:\"\"){ totalItems "
         "items{ id tecId importDate technicalProperties{ fileName } } } }")
    while total is None or offset < total:
        pg = client.gql(q, {"l": 100, "o": offset}).get("assets") or {}
        total = pg.get("totalItems") or 0
        items = pg.get("items") or []
        if not items:
            break
        out += [{"id": a["id"], "tecId": a["tecId"], "importDate": a.get("importDate"),
                 "fileName": (a.get("technicalProperties") or {}).get("fileName")} for a in items]
        offset += len(items)
    return out


def system_state(client, manifest):
    st = {"domains": {d["id"] for d in client.gql("{ domainsOverview{ id } }").get("domainsOverview") or []}}
    st["contexts"] = {c["id"]: {o["id"] for o in c.get("options") or []}
                      for c in client.gql("{ contextCategories{ id options{ id } } }").get("contextCategories") or []}
    ms = client.gql("{ measurementSystems(limit:500, offset:0){ measurementSystems{ id units{ id } } } }")
    st["systems"] = {m["id"]: {u["id"] for u in m["units"]}
                     for m in (ms.get("measurementSystems") or {}).get("measurementSystems") or []}
    trees = set(manifest.items("categoryTrees")) | {c["tree"] for c in manifest.items("categories")}
    st["trees"] = tree_state(client, trees)
    st["locales"] = {d["languageTag"] for d in client.gql("{ dataLocales{ languageTag } }").get("dataLocales") or []}
    st["dam"] = list_dam_full(client)
    st["dam_ids"] = {a["id"] for a in st["dam"]}
    return st


def build_plan(m, st):
    p = {
        "domains": [d["id"] for d in reversed(m.items("domains")) if d["id"] in st["domains"]],
        "categories": [c for c in m.items("categories") if c["category"] in st["trees"].get(c["tree"], set())],
        "trees": [t for t in m.items("categoryTrees") if t in st["trees"]],
        "options": [o for o in m.items("contextOptions") if o["option"] in st["contexts"].get(o["category"], set())],
        "contexts": [c for c in m.items("contextCategories") if c in st["contexts"]],
        "units": [u for u in m.items("measurementUnits") if u["unit"] in st["systems"].get(u["system"], set())],
        "systems": [s for s in m.items("measurementSystems") if s in st["systems"]],
        "assets": [a for a in m.items("assets") if a.get("id") in st["dam_ids"]],
        "locales": [x for x in m.items("dataLocales") if x in st["locales"]],
    }
    p["gone"] = {
        "domains": [d["id"] for d in m.items("domains") if d["id"] not in st["domains"]],
        "assets": [a for a in m.items("assets") if a.get("id") and a["id"] not in st["dam_ids"]],
        "trees": [t for t in m.items("categoryTrees") if t not in st["trees"]],
        "contexts": [c for c in m.items("contextCategories") if c not in st["contexts"]],
        "systems": [s for s in m.items("measurementSystems") if s not in st["systems"]],
    }
    return p


def print_plan(p, unresolved, blockers):
    log.info("== Deinstallation – Plan")
    log.info("   Domains (mit allen Daten)  : %s", ", ".join(p["domains"]) or "–")
    for d, b in blockers.items():
        log.info("   ! RECHTE: Domain '%s' darf nicht gelöscht werden (%s fehlt) – Installer-Rolle in ATAMYA freigeben",
                 d, ", ".join(b))
    log.info("   Assets (nur vom Installer) : %d Dateien", len(p["assets"]))
    if unresolved:
        log.info("   ! Nicht eindeutig zuzuordnen, werden NICHT gelöscht: %s", ", ".join(unresolved))
    log.info("   Kategoriebäume             : %s", ", ".join(p["trees"]) or "–")
    if p["categories"]:
        log.info("   Kategorien (fremde Bäume)  : %s", ", ".join(f"{c['tree']}/{c['category']}" for c in p["categories"]))
    log.info("   Kontext-Kategorien         : %s", ", ".join(p["contexts"]) or "–")
    if p["options"]:
        log.info("   Kontext-Optionen           : %s", ", ".join(f"{o['category']}/{o['option']}" for o in p["options"]))
    log.info("   Maßsysteme                 : %s", ", ".join(p["systems"]) or "–")
    if p["units"]:
        log.info("   Einheiten (fremde Systeme) : %s", ", ".join(f"{u['system']}/{u['unit']}" for u in p["units"]))
    log.info("   Datensprachen              : bleiben erhalten (%s)", ", ".join(p["locales"]) or "–")
    gone = {k: v for k, v in p["gone"].items() if v}
    if gone:
        log.info("   i Bereits entfernt: %s", "; ".join(f"{k} {len(v)}" for k, v in gone.items()))


def wait_until(check, label, timeout=600, interval=3):
    start = time.time()
    while time.time() - start < timeout:
        try:
            if check():
                return True
        except ApiError:
            pass
        time.sleep(interval)
    log.warning("   Zeitüberschreitung: %s", label)
    return False


# ---------------------------------------------------------------- Loeschen
def uninstall(client, m, p):
    issues = []

    def done(kind, item):
        m.remove(kind, item)
        m.save()

    for d in p["domains"]:
        log.info("-- Domain '%s' löschen", d)
        try:
            saga = client.gql("mutation($i:DeleteDomainInput!){ deleteDomain(input:$i) }",
                              {"i": {"id": d, "dataLocale": "de-DE"}})["deleteDomain"]
            log.info("   deleteDomain gestartet (Vorgang %s)", saga)
            ok = wait_until(lambda: d not in {x["id"] for x in client.gql("{ domainsOverview{ id } }")
                                              .get("domainsOverview") or []}, f"Domain {d}")
            if ok:
                log.info("   DELETE Domain %s", d)
                done("domains", {"id": d})
            else:
                issues.append(f"Domain {d} nach 10 Minuten noch vorhanden")
        except ApiError as e:
            issues.append(f"Domain {d}: {e}")
            log.error("   Domain %s: %s", d, e)

    for c in p["categories"]:
        res = client.gql("mutation($i:DeleteCategoryInput!){ deleteCategory(input:$i){ process{ id } " + ERR + " } }",
                         {"i": {"id": c["category"], "categoryTreeId": c["tree"]}})["deleteCategory"]
        if _err(res):
            issues.append(f"Kategorie {c['tree']}/{c['category']}: {_err(res)}")
        else:
            log.info("   DELETE Kategorie %s/%s", c["tree"], c["category"])
            done("categories", c)
    for t in p["trees"]:
        res = client.gql("mutation($i:DeleteCategoryTreeInput!){ deleteCategoryTree(input:$i){ process{ id } "
                         + ERR + " } }", {"i": {"id": t}})["deleteCategoryTree"]
        if _err(res):
            issues.append(f"Kategoriebaum {t}: {_err(res)}")
        elif wait_until(lambda: t not in tree_state(client, {t}), f"Kategoriebaum {t}", timeout=180):
            log.info("   DELETE Kategoriebaum %s", t)
            done("categoryTrees", t)
        else:
            issues.append(f"Kategoriebaum {t} noch vorhanden")

    by_cat = {}
    for o in p["options"]:
        by_cat.setdefault(o["category"], []).append(o)
    for cat, opts in by_cat.items():
        res = client.gql("mutation($i:DeleteContextCategoryOptionsInput!){ deleteContextCategoryOptions(input:$i){ "
                         "process{ id } " + ERR + " } }",
                         {"i": {"contextCategoryId": cat, "contextCategoryOptionIds": [o["option"] for o in opts]}}
                         )["deleteContextCategoryOptions"]
        if _err(res):
            issues.append(f"Kontext-Optionen {cat}: {_err(res)}")
        else:
            log.info("   DELETE Kontext-Optionen %s: %s", cat, ", ".join(o["option"] for o in opts))
            for o in opts:
                done("contextOptions", o)
    for c in p["contexts"]:
        res = client.gql("mutation($i:DeleteContextCategoryInput!){ deleteContextCategory(input:$i){ id process{ id } "
                         + ERR + " } }", {"i": {"id": c}})["deleteContextCategory"]
        if _err(res):
            issues.append(f"Kontext-Kategorie {c}: {_err(res)}")
        else:
            log.info("   DELETE Kontext-Kategorie %s", c)
            done("contextCategories", c)

    for u in p["units"]:
        inp = {"unitId": u["unit"], "measurementSystemId": u["system"]}
        if not client.gql("query($i:RemoveUnitInput!){ canRemoveUnitFromMeasurementSystem(input:$i) }",
                          {"i": inp}).get("canRemoveUnitFromMeasurementSystem"):
            issues.append(f"Einheit {u['system']}/{u['unit']} wird noch verwendet – bleibt erhalten")
            continue
        if client.gql("mutation($i:RemoveUnitInput!){ removeUnitFromMeasurementSystem(input:$i) }",
                      {"i": inp}).get("removeUnitFromMeasurementSystem"):
            log.info("   DELETE Einheit %s/%s", u["system"], u["unit"])
            done("measurementUnits", u)
    if p["systems"]:
        chk = client.gql("query($ids:[String!]!){ canDeleteMeasurementSystems(ids:$ids){ canDelete "
                         "usedMeasurementSystems{ id } } }", {"ids": p["systems"]}).get("canDeleteMeasurementSystems") or {}
        used = {x["id"] for x in chk.get("usedMeasurementSystems") or []}
        free = [s for s in p["systems"] if s not in used]
        for s in sorted(used):
            issues.append(f"Maßsystem {s} wird noch verwendet – bleibt erhalten")
        if free:
            res = client.gql("mutation($i:MeasurementSystemDeleteInput!){ deleteMeasurementSystems(input:$i){ "
                             "canDelete usedMeasurementSystems{ id } } }", {"i": {"ids": free}})["deleteMeasurementSystems"]
            still = {x["id"] for x in res.get("usedMeasurementSystems") or []}
            for s in free:
                if s in still:
                    issues.append(f"Maßsystem {s} konnte nicht gelöscht werden")
                else:
                    log.info("   DELETE Maßsystem %s", s)
                    done("measurementSystems", s)

    ids = [a["id"] for a in p["assets"]]
    for k in range(0, len(ids), 50):
        chunk = ids[k:k + 50]
        try:
            client.gql("mutation($ids:[ID!]!){ deleteAssets(ids:$ids) }", {"ids": chunk})
        except ApiError as e:
            issues.append(f"Assets: {e}")
            log.error("   Assets: %s", e)
    if ids:
        wait_until(lambda: not (set(ids) & {a["id"] for a in list_dam_full(client)}), "Assets", timeout=300, interval=5)
        left = set(ids) & {a["id"] for a in list_dam_full(client)}
        for a in p["assets"]:
            if a["id"] not in left:
                done("assets", a)
        log.info("   DELETE %d Assets%s", len(ids) - len(left), f" ({len(left)} noch vorhanden)" if left else "")
        if left:
            issues.append(f"{len(left)} Assets noch vorhanden")
    return issues


def main(argv=None):
    ap = argparse.ArgumentParser(description="ATAMYA Cloud Academy – Dataset Uninstaller")
    ap.add_argument("--mode", choices=["plan", "uninstall"], default="plan")
    ap.add_argument("--target")
    ap.add_argument("--work-dir", default=WORK_DIR)
    args = ap.parse_args(argv)

    run_dir = os.path.join(args.work_dir, "runs", datetime.now().strftime("%Y%m%d-%H%M%S")
                           + ("-deinstall" if args.mode == "uninstall" else "-deinstall-plan"))
    os.makedirs(run_dir, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-5s %(message)s", "%H:%M:%S")
    log.setLevel(logging.INFO)
    for h in (logging.StreamHandler(sys.stdout), logging.FileHandler(os.path.join(run_dir, "install.log"), encoding="utf-8")):
        h.setFormatter(fmt)
        log.addHandler(h)

    target = load_target(args.target)
    log.info("ATAMYA Dataset Uninstaller %s – Modus %s", __version__, args.mode.upper())
    log.info("Zielsystem : %s (Key %s)", target.url, target.masked_key)
    client = AtamyaClient(target.url, target.api_key)
    try:
        client.gql("{ dataLocales{ languageTag } }")
    except ApiError as exc:
        log.error("Keine Verbindung zum Zielsystem: %s", exc)
        return 1

    m = Manifest.open(INSTALLER_DIR, target.url, os.path.join(args.work_dir, "runs"))
    log.info("Protokoll  : %s%s", os.path.basename(m.path), " (rekonstruiert)" if m.data["source"] else "")
    if m.empty:
        log.info("Nichts zu deinstallieren – für %s liegt kein Installationsprotokoll vor.", m.host)
        return 0
    try:
        st = system_state(client, m)
        unresolved = m.resolve_assets(st["dam"])
        p = build_plan(m, st)
        blockers = {d: b for d in p["domains"] for b in [write_blockers(client, d, target.installer_role)] if b}
        print_plan(p, unresolved, blockers)
        if args.mode == "plan":
            log.info("Es wurde nichts gelöscht. Deinstallieren: Uninstall.bat -> 2 (oder: uninstall.py --mode uninstall)")
            return 0
        if blockers:
            log.error("Abgebrochen: fehlende Rechte auf %s. Es wurde nichts gelöscht.", ", ".join(blockers))
            return 1
        # was im Zielsystem schon fehlt (z. B. nach einem abgebrochenen Lauf), aus dem Protokoll nehmen
        g = p["gone"]
        for d in g["domains"]:
            m.remove("domains", {"id": d})
        for a in g["assets"]:
            m.remove("assets", a)
        for t in g["trees"]:
            m.remove("categoryTrees", t)
        for c in g["contexts"]:
            m.remove("contextCategories", c)
        for x in g["systems"]:
            m.remove("measurementSystems", x)
        m.save()                                   # Zuordnung der Assets festhalten, bevor geloescht wird
        issues = uninstall(client, m, p)
        st2 = system_state(client, m)
        rest = build_plan(m, st2)
        left = {k: v for k, v in rest.items() if k not in ("gone", "locales") and v}
        for i in issues:
            log.warning("   ABWEICHUNG: %s", i)
        if left:
            log.warning("   Noch vorhanden: %s", "; ".join(f"{k} {len(v)}" for k, v in left.items()))
        remaining = any(m.items(k) for k in ("domains", "assets", "measurementSystems", "measurementUnits",
                                              "contextCategories", "contextOptions", "categoryTrees", "categories"))
        m.data["uninstalled"] = datetime.now().isoformat(timespec="seconds") if not remaining else None
        m.save()
        import shutil
        shutil.copy2(m.path, os.path.join(run_dir, os.path.basename(m.path)))
        if not remaining:
            # Datei bleibt (leer) bestehen: sonst wuerde der naechste Lauf sie aus alten Laufprotokollen neu aufbauen
            log.info("Alles entfernt. Installationsprotokoll geleert: %s (Kopie im Laufordner)", os.path.basename(m.path))
        log.info("Fertig – Ergebnis: %s", "OK" if not (issues or left) else "unvollständig")
        return 0 if not (issues or left) else 2
    except (ApiError, SystemExit) as exc:
        log.error("Abgebrochen: %s", exc)
        m.save()
        return 1
    except Exception:                              # unerwartet: Ursache ins Protokoll, nicht nur ins Fenster
        log.exception("Abgebrochen – unerwarteter Fehler:")
        try:
            m.save()
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
