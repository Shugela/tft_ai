from __future__ import annotations

from dataclasses import dataclass

from src.abilities.ability import Ability


@dataclass(frozen=True, slots=True)
class BuffAbility(Ability):
    duration: float
    stat_modifiers: dict[str, float]
    radius: float = 0.0
    shape: str = "single"
    center_rule: str = "target"
    max_targets: int = 1
    heal_amount: float = 0.0
    shield_amount: float = 0.0
    stun_duration: float = 0.0
    damage_immunity: bool = False
    affects_enemies: bool = False
    cast_delay: float = 0.25
    channel_duration: float = 0.0
