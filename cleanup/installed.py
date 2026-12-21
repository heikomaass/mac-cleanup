"""Erkennt, welche Software noch installiert ist."""
import os
import plistlib
import re
import subprocess
from pathlib import Path

from .config import (BUNDLE_EXT, GENERIC_VENDORS, GENERIC_WORDS, PROTECTED_WORDS,
                     SHARED_VENDORS, TLDS)
from .util import squash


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
                # os.path.islink wirft bei fehlenden Rechten keinen Fehler, Path.is_symlink schon.
                if d.lower().endswith(BUNDLE_EXT) and os.path.islink(p):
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
