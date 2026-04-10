from __future__ import annotations

from dataclasses import dataclass

from src.effects.status_effect import StatusEffect


@dataclass(slots=True)
class Shield(StatusEffect):
    shield_amount: float = 0.0
