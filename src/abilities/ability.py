from __future__ import annotations

from abc import ABC
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Ability(ABC):
    name: str
    mana_cost: int
    target_rule: str
    kind: str

    def cast(self, caster: Any, ctx: dict[str, Any]) -> dict[str, Any]:
        return {"caster": getattr(caster, "name", "unknown"), "context": ctx}

    def select_targets(self) -> str:
        return self.target_rule
