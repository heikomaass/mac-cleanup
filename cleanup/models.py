"""Datentypen für Fundstücke."""
from dataclasses import dataclass
from pathlib import Path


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
