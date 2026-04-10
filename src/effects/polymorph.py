from __future__ import annotations

from dataclasses import dataclass

from src.effects.status_effect import StatusEffect


@dataclass(slots=True)
class Polymorph(StatusEffect):
    pass
