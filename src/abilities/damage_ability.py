from __future__ import annotations

from dataclasses import dataclass

from src.abilities.ability import Ability


@dataclass(frozen=True, slots=True)
class DamageAbility(Ability):
    amount: float
    damage_type: str = "magic"
    radius: float = 0.0
    shape: str = "single"
    center_rule: str = "target"
    width: float = 0.0
    length: float = 0.0
    max_targets: int = 0
    repeat_count: int = 1
    bounce_count: int = 0
    bounce_range: float = 0.0
    stun_duration: float = 0.0
    mana_burn: float = 0.0
    heal_ratio: float = 0.0
    cast_delay: float = 0.25
    tick_interval: float = 0.0
    channel_duration: float = 0.0
