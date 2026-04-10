from __future__ import annotations

from dataclasses import dataclass

from src.traits.trait import Trait, TraitTier


@dataclass(frozen=True, slots=True)
class OriginTrait(Trait):
    @classmethod
    def from_thresholds(cls, name: str, thresholds: tuple[TraitTier, ...]) -> "OriginTrait":
        return cls(name=name, category="origin", thresholds=thresholds)
