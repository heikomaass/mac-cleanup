"""Kommandozeile: Optionen lesen, suchen, anzeigen, aufräumen."""
import argparse
import os
import sys
from pathlib import Path

from .cleaner import Cleaner
from .config import TRASH
from .installed import Installed
from .ui import apply, show


def days(text):
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError("muss mindestens 1 sein")
    return n


def main():
    keys = ("app-caches", "dev-caches", "old-caches", "logs", "app-data", "agents")
    ap = argparse.ArgumentParser(
        description="Räumt den Mac auf. Ohne --apply wird nur angezeigt (Dry-Run).")
    ap.add_argument("--dry-run", action="store_true", help="nur anzeigen (Standard)")
    ap.add_argument("--apply", action="store_true", help="nach Rückfrage in den Papierkorb verschieben")
    ap.add_argument("--details", action="store_true", help="alle Einträge auflisten")
    ap.add_argument("--only", nargs="+", choices=keys, metavar="KATEGORIE", help=", ".join(keys))
    ap.add_argument("--skip", nargs="+", choices=keys, default=[], metavar="KATEGORIE")
    ap.add_argument("--exclude", action="append", default=[], metavar="MUSTER",
                    help="Name oder Pfad auslassen, z. B. 'com.splice.*' (mehrfach möglich)")
    ap.add_argument("--orphan-days", type=days, default=30, help="Mindestalter für App-Reste (30)")
    ap.add_argument("--cache-days", type=days, default=90, help="Mindestalter für Caches (90)")
    ap.add_argument("--log-days", type=days, default=30, help="Mindestalter für Protokolle (30)")
    args = ap.parse_args()

    if sys.platform != "darwin":
        ap.error("läuft nur auf macOS")
    if os.geteuid() == 0:
        ap.error("bitte ohne sudo starten")
    if args.apply and args.dry_run:
        ap.error("--apply und --dry-run schließen sich aus")
    if args.apply and not sys.stdin.isatty():
        ap.error("--apply braucht ein Terminal für die Rückfragen")
    if args.apply and not os.access(TRASH, os.X_OK):
        ap.error(f"{TRASH} fehlt (ab macOS 15 vorhanden)")

    print("Suche läuft, das kann etwas dauern ...", file=sys.stderr)
    home = Path.home().resolve()
    cleaner = Cleaner(home, Installed(home), args.orphan_days, args.cache_days,
                      args.log_days, args.exclude)
    cats = [c for c in cleaner.scan()
            if (not args.only or c.key in args.only) and c.key not in args.skip]
    show(cats, home, args.details)
    for note in cleaner.notes:
        print(f"Hinweis: {note}")
    if args.apply:
        return apply(cleaner, cats)
    print("\nDRY-RUN: Es wurde nichts verändert. Zum Aufräumen: ./mac_cleanup.py --apply")
    return 0
