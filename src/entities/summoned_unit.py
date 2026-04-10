from __future__ import annotations

from dataclasses import dataclass

from src.entities.champion_unit import ChampionUnit


@dataclass(slots=True)
class SummonedUnit(ChampionUnit):
    owner: ChampionUnit | None = None
    duration: float = 0.0

    def expire(self) -> None:
        self.alive = False
