#!/usr/bin/env python3
"""Startet mac_cleanup. Ohne --apply wird nur angezeigt (Dry-Run)."""
import sys

from cleanup.cli import main

if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("\nAbgebrochen.")
