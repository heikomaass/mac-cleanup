#!/usr/bin/env python3
"""mac_cleanup - findet überflüssige Dateien auf dem Mac.

Ohne Optionen ist alles ein DRY-RUN: es wird nur angezeigt, nichts verändert.
Mit --apply wird nach Rückfrage in den PAPIERKORB verschoben, nie direkt gelöscht.

Sicherheitsregeln:
  * kein sudo, kein rm; nur /usr/bin/trash
  * nur Pfade unterhalb weniger fester Ordner (siehe Cleaner.allowed_roots)
  * Downloads, Dokumente, Schreibtisch usw. werden nie angefasst
  * Apple-Daten und Audio-Plugins (VST/AU/AAX) samt Einstellungen sind geschützt
  * was nicht vollständig lesbar ist oder kürzlich benutzt wurde, bleibt liegen
"""
import argparse
import fnmatch
import os
import plistlib
import re
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

DAY = 86400
TRASH = "/usr/bin/trash"

# Nie anfassen, auch wenn keine passende App/kein Plugin gefunden wird.
PROTECTED_WORDS = (
    "apple", "ableton", "cycling74", "fabfilter", "soundtoys", "cableguys",
    "waldorf", "valhalla", "u-he", "d16", "sonicacademy", "focusrite",
    "paceap", "ilok", "keepass", "1password", "bitwarden", "keychain",
)
# Gemeinsam genutzte Frameworks: lassen sich keiner einzelnen App zuordnen.
SHARED_VENDORS = {"com.qtproject", "com.juce", "org.cups", "com.breakpad", "org.python", "com.android"}
# Sammel-Präfixe, unter denen viele verschiedene Hersteller Apps anbieten.
GENERIC_VENDORS = {"com.electron", "com.todesktop", "com.github", "io.github"}
TLDS = {"com", "org", "net", "de", "io", "us", "ai", "app", "dev", "co", "me",
        "eu", "uk", "ch", "at", "fr", "nl", "se", "tv", "info"}
GENERIC_WORDS = {"desktop", "helper", "update", "updater", "installer", "agent",
                 "client", "launcher", "electron", "macos", "app"}
# Systemordner in ~/Library/Caches, die nicht mit com.apple. beginnen.
SYSTEM_CACHES = {
    "amsdatamigratortool", "animoji", "arfilecache", "askpermissiond",
    "cleanup at startup", "cloudkit", "energykit", "familycircle",
    "familycircled", "features_config", "gamekit", "geoservices",
    "icloudmailagent", "jetpackcache", "passkit", "siritts",
}
BUNDLE_EXT = (".app", ".xpc", ".appex", ".framework", ".plugin", ".bundle",
              ".vst", ".vst3", ".component", ".aaxplugin", ".prefpane")


@dataclass
class Item:
    path: Path
    size: int
    newest: float
    why: str
    inode: int


@dataclass
class Category:
    key: str
    title: str
    note: str
    review: bool      # True = jeder Eintrag wird einzeln abgefragt
    items: list


def human(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def squash(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def clean(text):
    """Steuerzeichen in Dateinamen dürfen die Übersicht nicht verfälschen."""
    return "".join(c if c.isprintable() else "?" for c in str(text))


def measure(path):
    """(Bytes, neueste Änderung) oder None, wenn etwas nicht lesbar ist."""
    errors, seen = [], set()
    try:
        st = os.lstat(path)
        size, newest = st.st_blocks * 512, st.st_mtime
        if stat.S_ISDIR(st.st_mode):
            for base, dirs, files in os.walk(path, onerror=errors.append):
                for name in dirs + files:
                    s = os.lstat(os.path.join(base, name))
                    if name != ".DS_Store":
                        newest = max(newest, s.st_mtime)
                    if (s.st_dev, s.st_ino) not in seen:
                        seen.add((s.st_dev, s.st_ino))
                        size += s.st_blocks * 512
    except OSError:
        return None
    return None if errors else (size, newest)


def running(pattern):
    """Läuft ein passender Prozess? Im Zweifel: ja."""
    try:
        return subprocess.run(["/usr/bin/pgrep", "-f", pattern],
                              stdout=subprocess.DEVNULL).returncode != 1
    except OSError:
        return True


class Installed:
    """Alles, was noch installiert ist: Apps, Helfer, Audio-Plugins, Homebrew."""

    def __init__(self, home):
        self.ids, self.names, self.app_count = set(), set(), 0
        self.reliable = True
        roots = [Path("/Applications"), home / "Applications", Path("/System/Applications"),
                 Path("/Library/Audio/Plug-Ins"), home / "Library/Audio/Plug-Ins",
                 Path("/Library/PrivilegedHelperTools"), Path("/Library/PreferencePanes"),
                 home / "Library/PreferencePanes", Path("/Library/Application Support")]
        # Spotlight findet Apps auch an ungewöhnlichen Orten.
        try:
            out = subprocess.run(
                ["/usr/bin/mdfind", "kMDItemContentType == 'com.apple.application-bundle'"],
                capture_output=True, text=True, timeout=60)
            apps = [Path(p) for p in out.stdout.splitlines()]
            if out.returncode or not apps:
                self.reliable = False
            roots += apps
        except (OSError, subprocess.TimeoutExpired):
            self.reliable = False
        done = set()
        for root in roots:
            if any(str(p) in done for p in [root, *root.parents]):
                continue
            done.add(str(root))
            self._scan(root)
        for folder in ("/Library/LaunchAgents", "/Library/LaunchDaemons"):
            for p in Path(folder).glob("*.plist"):
                self.ids.add(p.stem.lower())
        for prefix in ("/opt/homebrew", "/usr/local"):
            for sub in ("Caskroom", "Cellar"):
                for p in Path(prefix, sub).glob("*"):
                    self.names.add(squash(p.name))
                    self.names.update(squash(w) for w in p.name.split("-"))
        self.names = {n for n in self.names if len(n) >= 4 and n not in GENERIC_WORDS}
        self.vendors = {".".join(i.split(".")[:2]) for i in self.ids if i.count(".") >= 1}
        if self.app_count < 10:
            self.reliable = False

    def _scan(self, root):
        def failed(err):
            # Nicht lesbar heißt: wir wissen nicht sicher, was installiert ist.
            if isinstance(err, PermissionError) and str(root).endswith(("Applications", "Plug-Ins")):
                self.reliable = False
        for base, dirs, _ in os.walk(root, onerror=failed):
            if base.lower().endswith(BUNDLE_EXT):
                self._add_bundle(Path(base))
            # Verlinkte Bundles (z. B. Steam-Spiele) direkt auswerten.
            for d in dirs:
                p = Path(base, d)
                if p.is_symlink() and d.lower().endswith(BUNDLE_EXT):
                    self._add_bundle(p)

    def _add_bundle(self, path):
        if path.suffix.lower() == ".app":
            self.app_count += 1
        if path.suffix.lower() != ".framework":
            self.names.add(squash(path.stem))
        for rel in ("Contents/Info.plist", "Resources/Info.plist", "Info.plist"):
            try:
                with open(path / rel, "rb") as fh:
                    info = plistlib.load(fh)
                ident = info.get("CFBundleIdentifier")
                if isinstance(ident, str):
                    self.ids.add(ident.lower())
                return
            except Exception:  # fehlende oder defekte Info.plist
                continue

    def orphan_id(self, name):
        """Bundle-ID, falls `name` sicher zu keiner installierten Software gehört."""
        ident = re.sub(r"\.(plist|savedState|binarycookies)$", "", name)
        ident = re.sub(r"\.ShipIt$", "", ident)
        parts = ident.lower().split(".")
        if len(parts) < 3 or parts[0] not in TLDS or not all(parts):
            return None
        if any(squash(w) in squash(ident) for w in PROTECTED_WORDS):
            return None
        vendor = ".".join(parts[:2])
        if vendor in SHARED_VENDORS:
            return None
        if vendor in GENERIC_VENDORS:
            prefix = ".".join(parts[:3])
            if any(i == prefix or i.startswith(prefix + ".") for i in self.ids):
                return None
        elif vendor in self.vendors:
            return None
        if any(squash(p) in self.names for p in parts[1:]):
            return None
        return ident


class Cleaner:
    def __init__(self, home, installed, orphan_days=30, stale_days=90, log_days=30, exclude=()):
        self.home = Path(home).resolve()
        self.lib = self.home / "Library"
        self.installed = installed
        self.orphan_days, self.stale_days, self.log_days = orphan_days, stale_days, log_days
        self.exclude = exclude
        self.now = time.time()
        self.notes = []
        self.claimed = set()
        lib = self.lib
        self.allowed_roots = [lib / n for n in (
            "Caches", "Logs", "HTTPStorages", "WebKit", "Saved Application State",
            "Preferences", "Application Support", "LaunchAgents")]
        # Einzelne Cache-Ordner außerhalb von ~/Library.
        self.allowed_exact = {self.home / ".npm/_cacache", self.home / ".cache/uv",
                              self.home / ".gradle/caches"}

    def safe(self, path):
        """Letzte Schranke: gilt beim Suchen und direkt vor dem Verschieben."""
        path = Path(path)
        if ".." in path.parts or path.is_symlink():
            return False
        if Path(os.path.realpath(path.parent)) != path.parent:
            return False  # ein Symlink im Pfad führt woanders hin
        if path not in self.allowed_exact and not any(r in path.parents for r in self.allowed_roots):
            return False
        if path.name.lower().startswith(("com.apple.", "group.com.apple.")):
            return False
        return not any(fnmatch.fnmatch(str(path), g) or fnmatch.fnmatch(path.name, g)
                       for g in self.exclude)

    def make(self, path, why, min_days=0, min_size=0):
        if not self.safe(path) or any(p in self.claimed for p in [path, *path.parents]):
            return None
        result = measure(path)
        if result is None:
            return None
        size, newest = result
        if size < min_size or self.now - newest < min_days * DAY:
            return None
        self.claimed.add(path)
        return Item(path, size, newest, why, os.lstat(path).st_ino)

    @staticmethod
    def entries(folder):
        try:
            return sorted(folder.iterdir())
        except OSError:
            return []

    def orphans(self, folders):
        found = []
        if not self.installed.reliable:
            return found
        for folder in folders:
            for p in self.entries(self.lib / folder):
                ident = self.installed.orphan_id(p.name)
                if ident:
                    found.append(self.make(p, f"keine App zu {ident}", self.orphan_days))
        return found

    def dev_caches(self):
        found = []
        for path, why, proc in (
            (self.lib / "Caches/pip", "Python-Pakete (pip)", r"(^|/|-m )pip[0-9. ]"),
            (self.lib / "Caches/Homebrew", "Homebrew-Downloads", r"Homebrew/brew"),
            (self.home / ".npm/_cacache", "npm-Pakete", r"(^|/)npm( |$)"),
            (self.home / ".cache/uv", "Python-Pakete (uv)", r"(^|/)uvx?( |$)"),
            (self.home / ".gradle/caches", "Gradle-Abhängigkeiten", r"[Gg]radle"),
        ):
            if not path.is_dir():
                continue
            if running(proc):
                self.notes.append(f"{why}: übersprungen, das Programm läuft gerade.")
                self.claimed.add(path)
            else:
                found.append(self.make(path, why, min_size=1 << 20))
        return found

    def stale_caches(self):
        found = []
        for p in self.entries(self.lib / "Caches"):
            low = p.name.lower()
            if low in SYSTEM_CACHES or any(squash(w) in squash(low) for w in PROTECTED_WORDS):
                continue
            if low == "jetbrains":
                # LocalHistory ist kein Cache, sondern der lokale Änderungsverlauf.
                parts = [q for ide in self.entries(p) if ide.is_dir() and not ide.is_symlink()
                         for q in self.entries(ide) if q.name != "LocalHistory"]
            else:
                parts = [p]
            for q in parts:
                found.append(self.make(q, "Cache lange unbenutzt", self.stale_days, 1 << 20))
        return found

    def old_logs(self, folder=None):
        """Ganz alte Ordner als Ganzes, sonst nur die alten Dateien darin."""
        found = []
        for p in self.entries(folder or self.lib / "Logs"):
            if p.name == ".DS_Store":
                continue
            item = self.make(p, "altes Protokoll", self.log_days)
            if item:
                found.append(item)
            elif p.is_dir() and self.safe(p) and p not in self.claimed:
                found += self.old_logs(p)
        return found

    def broken_agents(self):
        found = []
        for p in self.entries(self.lib / "LaunchAgents"):
            if p.suffix != ".plist":
                continue
            try:
                with open(p, "rb") as fh:
                    info = plistlib.load(fh)
                prog = info.get("Program") or (info.get("ProgramArguments") or [""])[0]
            except Exception:
                continue
            if not isinstance(prog, str) or not prog.startswith("/") or prog.startswith("/Volumes/"):
                continue
            try:
                os.stat(prog)
            except FileNotFoundError:
                found.append(self.make(p, f"Programm fehlt: {prog}"))
            except OSError:
                pass
        return found

    def scan(self):
        # Reihenfolge zählt: jeder Pfad landet nur in der ersten passenden Kategorie.
        cats = [
            Category("app-caches", "Caches deinstallierter Apps", "Reine Zwischenspeicher.", False,
                     self.orphans(["Caches", "HTTPStorages", "Saved Application State"])),
            Category("dev-caches", "Entwickler-Caches",
                     "Werden bei Bedarf neu geladen; der nächste Build dauert länger.", False,
                     self.dev_caches()),
            Category("old-caches", f"Caches, seit {self.stale_days} Tagen unbenutzt",
                     "Apps legen sie bei Bedarf neu an.", False, self.stale_caches()),
            Category("logs", f"Protokolle älter als {self.log_days} Tage", "", False, self.old_logs()),
            Category("app-data", "Daten deinstallierter Apps",
                     "Kann Einstellungen, Logins oder Lizenzen enthalten.", True,
                     self.orphans(["Application Support", "Preferences", "WebKit", "Logs"])),
            Category("agents", "Autostart-Einträge ohne Programm", "", True, self.broken_agents()),
        ]
        for c in cats:
            c.items = sorted((i for i in c.items if i), key=lambda i: -i.size)
        if not self.installed.reliable:
            self.notes.append("Installierte Apps nicht sicher erkennbar (Spotlight aus oder "
                              "Zugriff fehlt): Suche nach App-Resten wurde ausgelassen.")
        return cats

    def trash(self, item):
        """Prüft den Eintrag erneut und verschiebt ihn. Gibt None oder Fehlertext zurück."""
        if not self.safe(item.path):
            return "Sicherheitsprüfung nicht bestanden"
        try:
            if os.lstat(item.path).st_ino != item.inode:
                return "seit dem Scan ersetzt"
        except OSError:
            return "nicht mehr vorhanden"
        result = measure(item.path)
        if result is None or result[1] > item.newest:
            return "seit dem Scan verändert"
        r = subprocess.run([TRASH, str(item.path)], capture_output=True, text=True)
        if r.returncode or os.path.lexists(item.path):
            return r.stderr.strip() or "Verschieben fehlgeschlagen"
        return None


def show(cats, home, details):
    total = 0
    for c in cats:
        if not c.items:
            continue
        size = sum(i.size for i in c.items)
        total += size
        mark = "  [einzeln prüfen]" if c.review else ""
        print(f"\n■ {c.title} ({c.key}) - {len(c.items)} Einträge, {human(size)}{mark}")
        if c.note:
            print(f"  {c.note}")
        limit = len(c.items) if details or c.review else 12
        for i in c.items[:limit]:
            path = clean(i.path).replace(str(home), "~", 1)
            date = time.strftime("%d.%m.%Y", time.localtime(i.newest))
            print(f"  {human(i.size):>9}  {date}  {path}\n{'':24}{clean(i.why)}")
        if len(c.items) > limit:
            print(f"  ... und {len(c.items) - limit} weitere (alle mit --details)")
    print(f"\nSumme: {human(total)}")


def ask(question, quit_ok=False):
    answer = input(f"{question} [j/N{'/q' if quit_ok else ''}] ").strip().lower()
    if quit_ok and answer == "q":
        raise KeyboardInterrupt
    return answer in ("j", "ja")


def apply(cleaner, cats):
    moved = failed = freed = 0
    try:
        for c in cats:
            if not c.items:
                continue
            size = human(sum(i.size for i in c.items))
            print(f"\n■ {c.title}: {len(c.items)} Einträge, {size}")
            if not c.review and not ask("  In den Papierkorb verschieben?", True):
                continue
            for i in c.items:
                if c.review and not ask(f"  {clean(i.path)} ({human(i.size)}) verschieben?", True):
                    continue
                error = cleaner.trash(i)
                if error:
                    failed += 1
                    print(f"  übersprungen: {clean(i.path)} ({clean(error)})")
                else:
                    moved += 1
                    freed += i.size
    except (KeyboardInterrupt, EOFError):
        print("\nAbgebrochen.")
    print(f"\n{moved} Einträge ({human(freed)}) im Papierkorb, {failed} übersprungen.")
    if moved:
        print("Der Platz wird erst frei, wenn du den Papierkorb leerst. Prüfe vorher ein paar "
              "Tage, ob alles läuft.")
    return 1 if failed else 0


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


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("\nAbgebrochen.")
