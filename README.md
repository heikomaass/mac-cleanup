# mac_cleanup

Findet überflüssige Dateien auf dem Mac: Reste deinstallierter Apps, alte Caches,
alte Protokolle und kaputte Autostart-Einträge.

**Ohne Optionen wird nur angezeigt (Dry-Run).** Erst mit `--apply` wird aufgeräumt,
nach Rückfrage und nur in den Papierkorb.

## Voraussetzungen

- macOS 15 oder neuer (wegen `/usr/bin/trash`)
- Python 3.9 oder neuer, keine weiteren Pakete

## Benutzung

```sh
./mac_cleanup.py                          # Dry-Run: Übersicht, was weg käme
./mac_cleanup.py --details                # Dry-Run mit allen Einträgen
./mac_cleanup.py --apply                  # aufräumen, mit Rückfragen
./mac_cleanup.py --only agents --apply    # nur eine Kategorie
./mac_cleanup.py --skip dev-caches        # Kategorie auslassen
./mac_cleanup.py --exclude 'us.zoom.*'    # Namen oder Pfade auslassen
```

Rückfragen: `j` = ja, Enter = nein, `q` = abbrechen.

Platz wird erst frei, wenn du den Papierkorb leerst. Warte damit am besten ein paar
Tage und prüfe, ob alles noch läuft.

## Kategorien

| Name | Inhalt | Rückfrage |
|---|---|---|
| `app-caches` | Caches deinstallierter Apps | pro Kategorie |
| `dev-caches` | pip, uv, npm, Homebrew, Gradle; werden bei Bedarf neu geladen | pro Kategorie |
| `old-caches` | Caches, die 90 Tage unbenutzt sind | pro Kategorie |
| `logs` | Protokolle, die älter als 30 Tage sind | pro Kategorie |
| `app-data` | Daten deinstallierter Apps, evtl. mit Einstellungen, Logins oder Lizenzen | pro Eintrag |
| `agents` | Einträge in `~/Library/LaunchAgents`, deren Programm fehlt | pro Eintrag |

## Optionen

| Option | Bedeutung | Standard |
|---|---|---|
| `--dry-run` | nur anzeigen | ja |
| `--apply` | nach Rückfrage in den Papierkorb verschieben | |
| `--details` | alle Einträge auflisten | |
| `--only KATEGORIE ...` | nur diese Kategorien | alle |
| `--skip KATEGORIE ...` | diese Kategorien auslassen | |
| `--exclude MUSTER` | Name oder Pfad auslassen, mehrfach möglich | |
| `--orphan-days N` | Mindestalter für App-Reste in Tagen | 30 |
| `--cache-days N` | Mindestalter für `old-caches` in Tagen | 90 |
| `--log-days N` | Mindestalter für Protokolle in Tagen | 30 |

## Sicherheit

- Kein `sudo` und kein endgültiges Löschen.
- Gesucht wird nur in festgelegten Ordnern unter `~/Library` sowie in den Caches von
  npm, uv und Gradle. `Downloads`, Dokumente und Schreibtisch bleiben unberührt.
- Apple-Daten sind geschützt, ebenso Ableton und Audio-Plugins (z. B. FabFilter, Soundtoys).
- Als App-Rest gilt nur, was zu keiner gefundenen App, keinem Plugin und keinem
  Homebrew-Paket passt. Ist die Erkennung unsicher, entfällt diese Suche.
- Symlinks und nicht vollständig lesbare Ordner werden übersprungen.
- Vor dem Verschieben wird jeder Eintrag erneut geprüft. Hat er sich seit der Suche
  geändert, bleibt er liegen.
- Die *Local History* von JetBrains bleibt erhalten.

Weitere Namen lassen sich in `cleanup/config.py` unter `PROTECTED_WORDS` für App-Reste und
alte Caches dauerhaft schützen. Für Protokolle und Autostart-Einträge dient `--exclude`.

## Grenzen

- Apps auf nicht angeschlossenen Laufwerken gelten als nicht installiert. Dafür `--exclude` nutzen.
- App-Daten in Ordnern ohne App-Kennung (z. B. `Application Support/Ollama`) werden
  nicht gemeldet.
- Systemweite Dateien in `/Library` und App-Container (`~/Library/Containers`) werden
  nicht aufgeräumt.
- Entwickler-Caches werden übersprungen, solange das zugehörige Programm läuft.

## Aufbau

| Datei | Aufgabe |
|---|---|
| `mac_cleanup.py` | Startdatei |
| `cleanup/cli.py` | Optionen und Ablauf |
| `cleanup/ui.py` | Übersicht und Rückfragen |
| `cleanup/cleaner.py` | Suche, Sicherheitsprüfung, Verschieben in den Papierkorb |
| `cleanup/installed.py` | erkennt installierte Apps und Plugins |
| `cleanup/config.py` | Schutzlisten und feste Werte |
| `cleanup/models.py` | Datentypen |
| `cleanup/util.py` | kleine Helfer |

`mac_cleanup.py` und der Ordner `cleanup` müssen zusammenbleiben.

## Tests

```sh
python3 -m unittest
```

Die Tests laufen in einem temporären Ordner und verändern keine echten Daten.
