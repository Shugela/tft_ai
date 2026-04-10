from __future__ import annotations

from dataclasses import dataclass

from src.items.item import Item


@dataclass(slots=True)
class StatItem(Item):
    pass
