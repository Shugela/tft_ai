from __future__ import annotations

from dataclasses import dataclass

from src.abilities.ability import Ability
from src.entities.unit import BaseStats


@dataclass(frozen=True, slots=True)
class TransformAbility(Ability):
    transformed_stats: BaseStats
    transform_duration: float
    landing_damage: float = 0.0
    landing_radius: float = 0.0
    landing_stun_duration: float = 0.0
    pulse_damage: float = 0.0
    pulse_radius: float = 0.0
    pulse_count: int = 0
    pulse_heal_ratio: float = 0.0
    final_burst_damage: float = 0.0
    final_burst_radius: float = 0.0
    cast_delay: float = 0.25
    pulse_interval: float = 0.0
