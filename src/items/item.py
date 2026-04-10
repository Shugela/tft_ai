from __future__ import annotations

from abc import ABC
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.entities.unit import Unit


@dataclass(slots=True)
class Item(ABC):
    name: str
    type_name: str = "stat"
    bonuses: dict[str, float] = field(default_factory=dict)
    description: str = ""
    components: tuple[str, ...] = ()
    owner: "Unit | None" = None

    def apply_passive(self) -> dict[str, float]:
        return dict(self.bonuses)

    def on_attack(self) -> dict[str, float]:
        return {}

    def on_damage(self) -> dict[str, float]:
        return {}

    def clone(self) -> "Item":
        return type(self)(
            name=self.name,
            type_name=self.type_name,
            bonuses=dict(self.bonuses),
            description=self.description,
            components=tuple(self.components),
        )

    @property
    def is_component(self) -> bool:
        return not self.components
