"""Tests in einem temporären Home-Ordner: python3 -m unittest"""
import os
import plistlib
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cleanup import cleaner as cleaner_module
from cleanup.cleaner import Cleaner
from cleanup.config import DAY
from cleanup.installed import Installed


def fake_installed(reliable=True):
    i = Installed.__new__(Installed)
    i.ids = {"com.google.chrome", "com.electron.dockerdesktop"}
    i.vendors = {"com.google", "com.electron"}
    i.names = {"signal"}
    i.reliable = reliable
    return i


class CleanupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.lib = self.home / "Library"
        p = mock.patch.object(cleaner_module, "running", return_value=False)
        p.start()
        self.addCleanup(p.stop)

    def put(self, rel, age=400, data=b"x"):
        p = self.home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        t = time.time() - age * DAY
        for q in [p, *p.parents]:
            if q == self.home:
                break
            os.utime(q, (t, t))
        return p

    def cleaner(self, **kw):
        return Cleaner(self.home, kw.pop("installed", fake_installed()), **kw)

    def found(self, **kw):
        return {str(i.path.relative_to(self.home))
                for c in self.cleaner(**kw).scan() for i in c.items}

    def test_orphans(self):
        self.put("Library/Caches/us.zoom.xos/a")
        self.put("Library/Preferences/com.electron.ollama.plist")
        for keep in ("com.google.Other", "com.apple.foo", "com.soundtoys.x", "com.fabfilter.Pro-L.2",
                     "com.electron.dockerdesktop", "org.whispersystems.signal", "Irgendwas"):
            self.put(f"Library/Preferences/{keep}.plist")
        self.put("Library/Application Support/net.recent.app/a", age=1)
        self.assertEqual(self.found(), {"Library/Caches/us.zoom.xos",
                                        "Library/Preferences/com.electron.ollama.plist"})

    def test_unreliable_detection_finds_no_orphans(self):
        self.put("Library/Preferences/us.zoom.xos.plist")
        self.assertEqual(self.found(installed=fake_installed(False)), set())

    def test_downloads_never_touched(self):
        p = self.put("Downloads/x.dmg")
        self.assertEqual(self.found(), set())
        self.assertFalse(self.cleaner().safe(p))

    def test_symlinks_are_refused(self):
        doc = self.put("Documents/wichtig/a")
        (self.lib / "Caches").mkdir(parents=True)
        link = self.lib / "Caches/us.zoom.xos"
        link.symlink_to(doc.parent)
        self.assertFalse(self.cleaner().safe(link))
        self.assertFalse(self.cleaner().safe(link / "a"))

    def test_roots_and_traversal_are_refused(self):
        c = self.cleaner()
        for p in (self.home, self.lib, self.lib / "Caches", self.lib / "Caches/../Keychains/x",
                  Path("/"), self.lib / "Keychains/x"):
            self.assertFalse(c.safe(p), p)

    def test_exclude(self):
        self.put("Library/Caches/us.zoom.xos/a")
        self.assertEqual(self.found(exclude=["us.zoom.*"]), set())

    def test_broken_agent(self):
        for name, prog in (("a", "/gibt/es/nicht"), ("b", "/bin/ls"), ("c", "/Volumes/weg/x")):
            self.put(f"Library/LaunchAgents/{name}.plist", data=plistlib.dumps({"Program": prog}))
        self.assertEqual(self.found(), {"Library/LaunchAgents/a.plist"})

    def test_jetbrains_local_history_is_kept(self):
        big = b"x" * (2 << 20)
        for sub in ("LocalHistory", "index"):
            self.put(f"Library/Caches/JetBrains/Idea1/{sub}/a", data=big)
        self.assertEqual(self.found(), {"Library/Caches/JetBrains/Idea1/index"})

    def test_logs_keep_recent_files(self):
        self.put("Library/Logs/Alt/a")
        self.put("Library/Logs/Mix/alt.log")
        self.put("Library/Logs/Mix/neu.log", age=1)
        self.assertEqual(self.found(), {"Library/Logs/Alt", "Library/Logs/Mix/alt.log"})

    def test_changed_item_is_not_trashed(self):
        self.put("Library/Caches/us.zoom.xos/a")
        c = self.cleaner()
        item = c.scan()[0].items[0]
        self.put("Library/Caches/us.zoom.xos/neu", age=0)
        with mock.patch.object(cleaner_module.subprocess, "run") as run:
            self.assertIn("verändert", c.trash(item))
            run.assert_not_called()

    def lock(self, folder):
        """Ordner lässt sich auflisten, sein Inhalt aber nicht abfragen (r ohne x)."""
        folder.chmod(0o444)
        self.addCleanup(folder.chmod, 0o755)

    @unittest.skipIf(os.geteuid() == 0, "root darf alles lesen")
    def test_installed_scan_survives_permission_errors(self):
        for name, reliable in (("Application Support", True), ("Applications", False)):
            root = self.home / name
            self.put(f"{name}/Gesperrt/Version1/a")
            self.put(f"{name}/Offen/Foo.app/Contents/Info.plist",
                     data=plistlib.dumps({"CFBundleIdentifier": "com.foo.Bar"}))
            self.lock(root / "Gesperrt")
            i = Installed.__new__(Installed)
            i.ids, i.names, i.app_count, i.reliable = set(), set(), 0, True
            i._scan(root)
            self.assertEqual(i.ids, {"com.foo.bar"})
            self.assertEqual(i.reliable, reliable, name)

    @unittest.skipIf(os.geteuid() == 0, "root darf alles lesen")
    def test_cleaner_survives_permission_errors(self):
        for rel in ("Library/Caches/JetBrains/Idea1/a", "Library/Logs/Zu/Sub/a",
                    "Library/LaunchAgents/a.plist", ".npm/_cacache/a"):
            self.put(rel)
        self.put("Library/Preferences/us.zoom.xos.plist")
        for rel in ("Library/Caches/JetBrains", "Library/Logs/Zu", "Library/LaunchAgents", ".npm"):
            self.lock(self.home / rel)
        self.assertEqual(self.found(), {"Library/Preferences/us.zoom.xos.plist"})
        self.assertFalse(self.cleaner().safe(self.lib / "Logs/Zu/Sub"))


if __name__ == "__main__":
    unittest.main()
