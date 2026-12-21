"""Schritt 'system': globale Voraussetzungen aus System/Systemeinstellungen_<Datum>.xlsx.

Legt im Zielsystem fehlende Datensprachen, Maßsysteme/Einheiten, Kontext-Kategorien/Optionen und
Kategoriebaeume/Kategorien an.
Vorhandenes wird nicht veraendert oder geloescht; die Standardsprache bleibt unangetastet.
"""
import logging
import os

from . import xlsx as X
from .client import ApiError
from .config import find_latest

log = logging.getLogger("installer")

NAME = "system"
TITLE = "Systemeinstellungen (Datensprachen, Maßsysteme, Kontexte, Kategoriebäume)"


def _target_state(client):
    loc = {d["languageTag"] for d in client.gql("{ dataLocales{ languageTag } }").get("dataLocales") or []}
    ms = {}
    d = client.gql("{ measurementSystems(limit:500, offset:0){ measurementSystems{ id units{ id symbol baseUnit "
                   "names{ locale name } conversionOperation{ operations{ arithmeticOperation value } } } } } }")
    for m in (d.get("measurementSystems") or {}).get("measurementSystems") or []:
        ms[m["id"]] = m
    ctx = {}
    for c in client.gql("{ contextCategories{ id name options{ id name } } }").get("contextCategories") or []:
        ctx[c["id"]] = {o["id"] for o in c.get("options") or []}
    return loc, ms, ctx


def tree_state(client, tree_ids):
    """{baum_id: {kategorie_id, ...}} fuer vorhandene Baeume (nur die angefragten IDs)."""
    out = {}
    if not tree_ids:
        return out
    d = client.gql("query($f:CategoryTreesFilterInput){ categoryTrees(first:100, filter:$f){ edges{ node{ id } } } }",
                   {"f": {"ids": sorted(tree_ids)}})
    for e in (d.get("categoryTrees") or {}).get("edges") or []:
        tid = e["node"]["id"]
        cats, after = set(), None
        while True:
            c = client.gql("query($id:ID!,$a:String){ categoryTree(id:$id){ categories(first:100, after:$a){ "
                           "edges{ node{ id } } pageInfo{ hasNextPage endCursor } } } }", {"id": tid, "a": after})
            conn = ((c.get("categoryTree") or {}).get("categories") or {})
            cats |= {x["node"]["id"] for x in conn.get("edges") or []}
            pi = conn.get("pageInfo") or {}
            if not pi.get("hasNextPage"):
                break
            after = pi.get("endCursor")
        out[tid] = cats
    return out


def collect(ctx):
    path, day = find_latest(os.path.join(ctx.target.basisdaten, "System"), "Systemeinstellungen")
    settings = X.read_system_settings(path)
    loc, ms, cats = _target_state(ctx.client)
    plan = {
        "file": path, "settings": settings,
        "locales_new": [l for l in settings["locales"] if l not in loc],
        "systems_new": [s for s in settings["systems"] if s not in ms],
        "units_new": {s: [u for u in v["units"] if u["id"] not in {x["id"] for x in ms[s]["units"]}]
                      for s, v in settings["systems"].items() if s in ms},
        "contexts_new": [c for c in settings["contexts"] if c not in cats],
        "options_new": {c: [o for o in v["options"] if o["id"] not in cats[c]]
                        for c, v in settings["contexts"].items() if c in cats},
        "target_ms": ms,
    }
    trees = tree_state(ctx.client, set(settings["trees"]))
    plan["trees_new"] = [t for t in settings["trees"] if t not in trees]
    plan["categories_new"] = {t: [c for c in v["categories"] if c["id"] not in trees.get(t, set())]
                              for t, v in settings["trees"].items()}
    plan["categories_new"] = {k: v for k, v in plan["categories_new"].items() if v}
    plan["units_new"] = {k: v for k, v in plan["units_new"].items() if v}
    plan["options_new"] = {k: v for k, v in plan["options_new"].items() if v}
    # fuer die Domain-Schritte: was nach diesem Schritt vorhanden ist
    ctx.state["available"] = {
        "locales": loc | set(settings["locales"]),
        "units": {(s, u["id"]) for s, v in ms.items() for u in v["units"]}
                 | {(s, u["id"]) for s, v in settings["systems"].items() for u in v["units"]},
        "systems": set(ms) | set(settings["systems"]),
        "contexts": set(cats) | set(settings["contexts"]),
        "trees": set(trees) | set(settings["trees"]),
        "categories": {(t, c) for t, cs in trees.items() for c in cs}
                      | {(t, c["id"]) for t, v in settings["trees"].items() for c in v["categories"]},
    }
    return plan


def print_plan(ctx, p):
    s = p["settings"]
    log.info("== Schritt system: %s", TITLE)
    log.info("   Quelle           : %s", os.path.basename(p["file"]))
    log.info("   Datensprachen    : %d definiert, neu: %s", len(s["locales"]), ", ".join(p["locales_new"]) or "–")
    log.info("   Maßsysteme       : %d definiert, neu: %s", len(s["systems"]),
             ", ".join(f"{m} ({len(s['systems'][m]['units'])} Einheiten)" for m in p["systems_new"]) or "–")
    for m, units in p["units_new"].items():
        log.info("                      + Einheiten in vorhandenem '%s': %s", m, ", ".join(u["id"] for u in units))
    log.info("   Kontext-Kategorien: %d definiert, neu: %s", len(s["contexts"]),
             ", ".join(f"{c} ({', '.join(o['id'] for o in s['contexts'][c]['options'])})" for c in p["contexts_new"]) or "–")
    for c, opts in p["options_new"].items():
        log.info("                      + Optionen in vorhandenem '%s': %s", c, ", ".join(o["id"] for o in opts))
    log.info("   Kategoriebäume   : %d definiert, neu: %s", len(s.get("trees", {})), ", ".join(p["trees_new"]) or "–")
    for t, cats in p["categories_new"].items():
        log.info("                      + Kategorien in '%s': %s", t, ", ".join(c["id"] for c in cats))


def install(ctx, p):
    client, s = ctx.client, p["settings"]
    log.info("-- system: Datensprachen")
    for tag in p["locales_new"]:
        client.gql("mutation($i:CreateDataLocaleInput){ createDataLocale(input:$i){ languageTag } }",
                   {"i": {"languageTag": tag}})
        log.info("   CREATE Datensprache %s", tag)
        ctx.manifest.add("dataLocales", tag)
    log.info("-- system: Maßsysteme")
    for sid in p["systems_new"]:
        client.gql("mutation($i:MeasurementSystemInput!){ createMeasurementSystem(input:$i){ id } }",
                   {"i": s["systems"][sid]})
        log.info("   CREATE Maßsystem %s (%d Einheiten)", sid, len(s["systems"][sid]["units"]))
        ctx.manifest.add("measurementSystems", sid)
    for sid, new_units in p["units_new"].items():
        # vollstaendige Einheitenliste senden: vorhandene unveraendert + neue
        existing = []
        for u in p["target_ms"][sid]["units"]:
            e = {"id": u["id"], "symbol": u["symbol"], "baseUnit": bool(u["baseUnit"]),
                 "names": [n for n in u.get("names") or [] if n.get("name")]}
            ops = (u.get("conversionOperation") or {}).get("operations") or []
            if ops:
                e["conversionOperation"] = {"operations": ops}
            existing.append(e)
        client.gql("mutation($i:MeasurementSystemInputUnits!){ updateMeasurementSystemUnits(input:$i){ id } }",
                   {"i": {"id": sid, "units": existing + new_units}})
        log.info("   UPDATE Maßsystem %s: + %s", sid, ", ".join(u["id"] for u in new_units))
        for u in new_units:
            ctx.manifest.add("measurementUnits", {"system": sid, "unit": u["id"]})
    log.info("-- system: Kontext-Kategorien")
    for cid in p["contexts_new"]:
        c = s["contexts"][cid]
        res = client.gql("mutation($i:CreateContextCategoryInput!){ createContextCategory(input:$i){ "
                         "contextCategory{ id } error{ __typename ... on Error{ code message } } } }",
                         {"i": {"id": c["id"], "name": c["name"], "options": c["options"]}})["createContextCategory"]
        _raise_on_error(res, f"Kontext-Kategorie {cid}")
        log.info("   CREATE Kontext-Kategorie %s (%s)", cid, ", ".join(o["id"] for o in c["options"]))
        ctx.manifest.add("contextCategories", cid)
    for cid, opts in p["options_new"].items():
        res = client.gql("mutation($i:CreateContextCategoryOptionsInput!){ createContextCategoryOptions(input:$i){ "
                         "contextCategory{ id } error{ __typename ... on Error{ code message } } } }",
                         {"i": {"contextCategoryId": cid, "options": opts}})["createContextCategoryOptions"]
        _raise_on_error(res, f"Optionen für Kontext-Kategorie {cid}")
        log.info("   UPDATE Kontext-Kategorie %s: + %s", cid, ", ".join(o["id"] for o in opts))
        for o in opts:
            ctx.manifest.add("contextOptions", {"category": cid, "option": o["id"]})
    _install_trees(client, p, ctx.manifest)


def _install_trees(client, p, manifest):
    s = p["settings"]
    if not s.get("trees"):
        return
    log.info("-- system: Kategoriebäume")
    q_err = "error{ __typename ... on Error{ code message } }"
    for tid in p["trees_new"]:
        res = client.gql("mutation($i:CreateCategoryTreeInput!){ createCategoryTree(input:$i){ categoryTree{ id } "
                         + q_err + " } }", {"i": {"id": tid, "name": s["trees"][tid]["name"]}})["createCategoryTree"]
        _raise_on_error(res, f"Kategoriebaum {tid}")
        log.info("   CREATE Kategoriebaum %s (%s)", tid, s["trees"][tid]["name"])
        manifest.add("categoryTrees", tid)
    for tid, cats in p["categories_new"].items():
        for c in cats:   # Reihenfolge der Datei: Eltern vor Kindern
            inp = {"id": c["id"], "names": c["names"], "categoryTreeId": tid}
            if c["parent"]:
                inp["parentCategoryId"] = c["parent"]
            res = client.gql("mutation($i:CreateCategoryInput!){ createCategory(input:$i){ category{ id } "
                             + q_err + " } }", {"i": inp})["createCategory"]
            _raise_on_error(res, f"Kategorie {tid}/{c['id']}")
            log.info("   CREATE Kategorie %s/%s", tid, c["id"])
            if tid not in p["trees_new"]:          # Kategorien in eigenen Baeumen gehen mit dem Baum
                manifest.add("categories", {"tree": tid, "category": c["id"]})


def _raise_on_error(res, label):
    """Ergebnis-Typen mit 'error'-Feld (z. B. CreateContextCategoryResult) auswerten."""
    err = (res or {}).get("error")
    if err:
        if err.get("__typename", "").endswith("AlreadyExistsError"):
            log.info("   SKIP %s: bereits vorhanden", label)
            return
        raise ApiError(f"{label}: {err.get('__typename')} – {err.get('message') or err.get('code')}")


def verify(ctx, p):
    loc, ms, cats = _target_state(ctx.client)
    s, issues = p["settings"], []
    miss = [l for l in s["locales"] if l not in loc]
    if miss:
        issues.append(f"Datensprachen fehlen: {', '.join(miss)}")
    for sid, m in s["systems"].items():
        if sid not in ms:
            issues.append(f"Maßsystem fehlt: {sid}")
            continue
        have = {u["id"] for u in ms[sid]["units"]}
        mu = [u["id"] for u in m["units"] if u["id"] not in have]
        if mu:
            issues.append(f"Maßsystem {sid}: Einheiten fehlen: {', '.join(mu)}")
    for cid, c in s["contexts"].items():
        if cid not in cats:
            issues.append(f"Kontext-Kategorie fehlt: {cid}")
        else:
            mo = [o["id"] for o in c["options"] if o["id"] not in cats[cid]]
            if mo:
                issues.append(f"Kontext-Kategorie {cid}: Optionen fehlen: {', '.join(mo)}")
    trees = tree_state(ctx.client, set(s.get("trees", {})))
    for tid, t in s.get("trees", {}).items():
        if tid not in trees:
            issues.append(f"Kategoriebaum fehlt: {tid}")
            continue
        mc = [c["id"] for c in t["categories"] if c["id"] not in trees[tid]]
        if mc:
            issues.append(f"Kategoriebaum {tid}: Kategorien fehlen: {', '.join(mc)}")
    log.info("-- Verifikation system: %s", "OK" if not issues else f"{len(issues)} Abweichungen")
    return issues
