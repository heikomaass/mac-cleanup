"""Sucht überflüssige Dateien und verschiebt sie geprüft in den Papierkorb."""
import fnmatch
import os
import plistlib
import subprocess
import time
from pathlib import Path

from .config import DAY, PROTECTED_WORDS, SYSTEM_CACHES, TRASH
from .models import Category, Item
from .util import measure, running, squash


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
        try:
            if ".." in path.parts or path.is_symlink():
                return False
        except OSError:
            return False  # nicht prüfbar, z. B. fehlende Rechte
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
            if not os.path.isdir(path):  # wirft anders als Path.is_dir nie PermissionError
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
                parts = [q for ide in self.entries(p) if os.path.isdir(ide) and not os.path.islink(ide)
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
            elif os.path.isdir(p) and self.safe(p) and p not in self.claimed:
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
