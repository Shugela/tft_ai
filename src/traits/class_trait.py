from __future__ import annotations

from dataclasses import dataclass

from src.traits.trait import Trait, TraitTier


@dataclass(frozen=True, slots=True)
class ClassTrait(Trait):
    @classmethod
    def from_thresholds(cls, name: str, thresholds: tuple[TraitTier, ...]) -> "ClassTrait":
        return cls(name=name, category="class", thresholds=thresholds)
