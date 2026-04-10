from __future__ import annotations

from dataclasses import dataclass

from src.abilities.ability import Ability


@dataclass(frozen=True, slots=True)
class SummonAbility(Ability):
    summon_type: str
    max_summons: int
    cast_delay: float = 0.25
