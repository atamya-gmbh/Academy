#!/usr/bin/env python3
"""ATAMYA Cloud Academy – Dataset Installer.

Aufruf unter Windows ohne Python: Installer.bat (Doppelklick, nutzt die portable Laufzeit im Ordner runtime).
Aufruf mit installiertem Python (im Ordner 'Dataset Installer'):
    python install.py                      # Plan anzeigen (schreibt nichts)
    python install.py --mode install       # installieren
    python install.py --mode verify        # Soll/Ist-Vergleich

Optionen:
    --target PFAD       demo-target.txt (Standard: neben install.py)
    --domains LISTE     Domains, z. B. "tools, service, security" oder "tools, DataObjects_tools_x.xlsx"
                        (Standard: die 'Domain:'-Zeilen aus demo-target.txt)
    --basisdaten PFAD   Ordner 'Academy Master - Basisdaten' (Standard: ../../Academy Master - Basisdaten)
    --skip-system       Schritt 'system' (Sprachen, Maßsysteme, Kontexte) auslassen
    --verbose           Dateizuordnung je Objekt ausgeben

Ablauf: system -> assets (alle Dateien aus Assets ins DAM) -> Domains in Abhaengigkeitsreihenfolge
(referenzierte Domains zuerst).
Voraussetzungen (nur ohne Installer.bat): Python 3.9+, Paket openpyxl (python -m pip install openpyxl)
"""
import argparse
import logging
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from installer import __version__  # noqa: E402
from installer import step_assets, step_system  # noqa: E402
from installer.client import ApiError, AtamyaClient  # noqa: E402
from installer.config import INSTALLER_DIR, WORK_DIR, load_target  # noqa: E402
from installer.manifest import Manifest  # noqa: E402
from installer.step_domain import DomainStep  # noqa: E402

log = logging.getLogger("installer")


class Ctx:
    def __init__(self, target, client, run_dir, verbose):
        self.target, self.client, self.run_dir, self.verbose = target, client, run_dir, verbose
        self.state = {}


def order_domains(plans):
    """Topologische Reihenfolge: Domains, auf die referenziert wird, zuerst."""
    done, out = set(), []
    pending = dict(plans)
    while pending:
        ready = [n for n, p in pending.items() if set(p["depends"]) - {n} <= done]
        if not ready:   # Zyklus: in Eingabereihenfolge weiter
            ready = [next(iter(pending))]
            log.warning("Zyklische Domain-Referenzen – Reihenfolge nach demo-target.txt")
        for n in ready:
            out.append(n)
            done.add(n)
            pending.pop(n)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="ATAMYA Cloud Academy – Dataset Installer")
    ap.add_argument("--mode", choices=["plan", "install", "verify"], default="plan")
    ap.add_argument("--target")
    ap.add_argument("--domains", "--domain", dest="domains")
    ap.add_argument("--domain-name")
    ap.add_argument("--basisdaten")
    ap.add_argument("--skip-system", action="store_true")
    ap.add_argument("--work-dir", default=WORK_DIR)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)

    run_dir = os.path.join(args.work_dir, "runs", datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{args.mode}")
    os.makedirs(run_dir, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-5s %(message)s", "%H:%M:%S")
    log.setLevel(logging.INFO)
    for h in (logging.StreamHandler(sys.stdout), logging.FileHandler(os.path.join(run_dir, "install.log"), encoding="utf-8")):
        h.setFormatter(fmt)
        log.addHandler(h)

    target = load_target(args.target, args.domains, args.basisdaten, args.domain_name)
    log.info("ATAMYA Dataset Installer %s – Modus %s", __version__, args.mode.upper())
    log.info("Zielsystem : %s (Key %s)", target.url, target.masked_key)
    log.info("Domains    : %s", ", ".join(d if target.target_of(d) == d else f"{d} -> {target.target_of(d)}"
                                         for d in target.domains))
    log.info("Basisdaten : %s", target.basisdaten)
    log.info("Laufordner : %s", run_dir)

    client = AtamyaClient(target.url, target.api_key)
    try:
        client.gql("{ dataLocales{ languageTag } }")
    except ApiError as exc:
        log.error("Keine Verbindung zum Zielsystem: %s", exc)
        return 1

    ctx = Ctx(target, client, run_dir, args.verbose)
    ctx.manifest = Manifest.open(INSTALLER_DIR, target.url, os.path.join(args.work_dir, "runs"))
    started, rc = time.time(), 0
    try:
        steps = []
        if not args.skip_system:
            steps.append((step_system, step_system.collect(ctx)))
        steps.append((step_assets, step_assets.collect(ctx)))
        dsteps = {d: DomainStep(d) for d in target.domains}
        dplans = {d: s.collect(ctx) for d, s in dsteps.items()}
        steps += [(dsteps[d], dplans[d]) for d in order_domains(dplans)]
        log.info("Reihenfolge: %s", " -> ".join(s.NAME for s, _ in steps))
        for step, plan in steps:
            step.print_plan(ctx, plan)
        blocked = [f"{s.NAME}: {m}" for s, p in steps if isinstance(s, DomainStep) and args.skip_system
                   for m in p["prereq"]]
        blocked += [f"{s.NAME}: Rechte fehlen ({', '.join(p['blockers'])}) – Rolle "
                    f"'{target.installer_role or '<Installer-Rolle>'}' auf Domain '{p['target']}' freigeben"
                    for s, p in steps if isinstance(s, DomainStep) and p.get("blockers")]
        if args.mode == "install":
            if blocked:
                for b in blocked:
                    log.error("Voraussetzung fehlt – %s", b)
                log.error("Es wurde nichts geschrieben.")
                return 1
            try:
                for step, plan in steps:
                    step.install(ctx, plan)
                    ctx.manifest.save()
            finally:
                if not ctx.manifest.empty:
                    ctx.manifest.save()
                    log.info("Installationsprotokoll: %s", os.path.basename(ctx.manifest.path))
        if args.mode in ("install", "verify"):
            ctx.state.pop("domains", None)
            ctx.state.pop("available", None)
            for step, _ in steps:
                issues = step.verify(ctx, step.collect(ctx))
                for i in issues:
                    rc = 2
                    log.warning("   ABWEICHUNG %s: %s", step.NAME, i)
    except (ApiError, SystemExit) as exc:
        log.error("Abgebrochen: %s", exc)
        return 1
    except Exception:                              # unerwartet: Ursache ins Protokoll, nicht nur ins Fenster
        log.exception("Abgebrochen – unerwarteter Fehler:")
        return 1
    log.info("Fertig in %.0f s – Ergebnis: %s", time.time() - started, {0: "OK", 2: "unvollständig"}.get(rc, "Fehler"))
    if args.mode == "plan":
        log.info("Es wurde nichts geschrieben. Installieren: Installer.bat -> 3 (oder: install.py --mode install)")
    return rc


if __name__ == "__main__":
    sys.exit(main())
