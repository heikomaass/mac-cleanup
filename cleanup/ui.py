"""Übersicht und Rückfragen im Terminal."""
import time

from .util import clean, human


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
