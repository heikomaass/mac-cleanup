"""Kleine Helfer für Text, Dateien und Prozesse."""
import os
import re
import stat
import subprocess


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
