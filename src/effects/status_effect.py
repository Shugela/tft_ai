from __future__ import annotations

from dataclasses import dataclass

from src.entities.combat_entity import CombatEntity


@dataclass(slots=True)
class StatusEffect:
    duration: float
    source: CombatEntity | None = None

    def on_apply(self) -> None:
        return

    def on_expire(self) -> None:
        return

    def on_tick(self) -> None:
        return
