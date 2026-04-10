from __future__ import annotations

from dataclasses import dataclass, field

from src.items.item import Item


@dataclass(slots=True)
class ProcItem(Item):
    proc_effect: dict[str, float] = field(default_factory=dict)

    def on_attack(self) -> dict[str, float]:
        return dict(self.proc_effect)

    def clone(self) -> "ProcItem":
        return ProcItem(
            name=self.name,
            type_name=self.type_name,
            bonuses=dict(self.bonuses),
            description=self.description,
            components=tuple(self.components),
            proc_effect=dict(self.proc_effect),
        )
