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
