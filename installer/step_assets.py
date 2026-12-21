"""Schritt 'assets': alle Dateien aus dem Ordner Assets ins DAM laden.

Laedt jede Datei aus <Basisdaten>/Assets (Bilder, PDFs, ...) hoch, die im DAM noch nicht unter demselben
Dateinamen liegt – unabhaengig davon, ob ein Datenobjekt sie verwendet. Vorhandene DAM-Dateien bleiben
unveraendert. Hochgeladene Dateien kommen ins Installationsprotokoll und werden bei der Deinstallation
wieder entfernt. Die Domain-Schritte ordnen die Dateien danach den Objekten zu.
Nach dem Upload steht jede Datei mit ihrer TechId in assets_<host>.csv (Installer-Ordner und Laufordner).
"""
import logging
import os

from . import assets as A
from .config import INSTALLER_DIR

log = logging.getLogger("installer")

NAME = "assets"
TITLE = "Alle Dateien aus dem Ordner Assets ins DAM laden"
BATCH = 20            # Dateien je Upload-Runde (danach Warten auf die DAM-Verarbeitung)


def collect(ctx):
    folder = os.path.join(ctx.target.basisdaten, "Assets")
    local = A.local_files(folder)
    dam = A.list_dam(ctx.client)
    to_upload = sorted(f for f in local if f not in dam)
    # fuer die Domain-Schritte: diese Dateien liegen nach diesem Schritt im DAM
    ctx.state["assets_upload"] = set(to_upload)
    return {"folder": folder, "local": local, "to_upload": to_upload,
            "bytes": sum(os.path.getsize(local[f]) for f in to_upload)}


def print_plan(ctx, p):
    log.info("== Schritt assets: %s", TITLE)
    log.info("   Quelle           : %s", p["folder"])
    log.info("   Dateien          : %d im Ordner, %d schon im DAM, %d hochzuladen (%.1f MB)",
             len(p["local"]), len(p["local"]) - len(p["to_upload"]), len(p["to_upload"]), p["bytes"] / 1024 / 1024)
    if ctx.verbose:
        for f in p["to_upload"]:
            log.info("      + %s", f)


def install(ctx, p):
    log.info("-- assets: Dateien hochladen")
    if not p["to_upload"]:
        log.info("   SKIP: alle Dateien bereits im DAM")
    done = 0
    for i in range(0, len(p["to_upload"]), BATCH):
        batch = p["to_upload"][i:i + BATCH]
        dam = A.upload_images(ctx.client, [p["local"][f] for f in batch], timeout=600)
        for f in batch:
            if f in dam:
                ctx.manifest.add("assets", {"fileName": f, "id": dam[f]["id"], "tecId": dam[f]["tecId"]})
        ctx.manifest.save()
        done += len(batch)
        log.info("   %d/%d Dateien hochgeladen", done, len(p["to_upload"]))
    # TechIds dieses Systems festhalten
    dam = A.list_dam(ctx.client)
    res = os.path.join(INSTALLER_DIR, f"assets_{ctx.manifest.host}.csv")
    for path in (res, os.path.join(ctx.run_dir, os.path.basename(res))):
        A.write_asset_list(path, p["local"], dam, set(p["to_upload"]))
    log.info("   TechIds: %d Dateien -> %s", sum(1 for f in p["local"] if f in dam), os.path.basename(res))


def verify(ctx, p):
    dam = A.list_dam(ctx.client)
    missing = sorted(f for f in p["local"] if f not in dam)
    issues = [f"Dateien fehlen im DAM: {', '.join(missing)}"] if missing else []
    log.info("-- Verifikation assets: %s", "OK" if not issues else f"{len(missing)} Dateien fehlen")
    return issues
