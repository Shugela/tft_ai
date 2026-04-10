from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class CombatEntity:
    entity_id: str
    team_id: int
    position: int = 0
    alive: bool = True

    def update(self) -> None:
        return

    def receive_damage(self, amount: float) -> float:
        return amount

    def can_act(self) -> bool:
        return self.alive
