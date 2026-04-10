from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TraitTier:
    count: int
    bonuses: dict[str, float]


@dataclass(frozen=True, slots=True)
class Trait:
    name: str
    category: str
    thresholds: tuple[TraitTier, ...]

    def apply_bonus(self, count: int) -> dict[str, float]:
        active_bonus: dict[str, float] = {}
        for tier in self.thresholds:
            if count >= tier.count:
                active_bonus = dict(tier.bonuses)
        return active_bonus
