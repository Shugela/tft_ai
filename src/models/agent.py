from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True, slots=True)
class ShopOfferView:
    name: str
    cost: int
    traits: tuple[str, ...]
    classes: tuple[str, ...]
    score: float


@dataclass(frozen=True, slots=True)
class UnitView:
    name: str
    cost: int
    star_level: int
    traits: tuple[str, ...]
    classes: tuple[str, ...]
    score: float
    position: int
    bench_index: int | None = None


@dataclass(frozen=True, slots=True)
class ItemView:
    name: str
    is_component: bool
    bonuses: tuple[tuple[str, float], ...]


@dataclass(frozen=True, slots=True)
class CarouselOfferView:
    name: str
    cost: int
    item_name: str
    traits: tuple[str, ...]
    classes: tuple[str, ...]
    score: float


@dataclass(frozen=True, slots=True)
class PlayerObservation:
    player_id: str
    round_number: int
    round_label: str
    is_pve_round: bool
    is_carousel_round: bool
    hp: int
    gold: int
    level: int
    xp: int
    board_limit: int
    shop_offers: tuple[ShopOfferView, ...]
    board_units: tuple[UnitView, ...]
    bench_units: tuple[UnitView, ...]
    item_bench: tuple[ItemView, ...]
    pending_carousel_unit: UnitView | None = None
    pending_carousel_item: str | None = None


@dataclass(frozen=True, slots=True)
class AgentAction:
    kind: str
    value: int | tuple[int, int] | None = None


class Agent(ABC):
    def __init__(self, strategy_name: str, seed: int | None = None) -> None:
        self.strategy_name = strategy_name
        self.seed = seed

    @abstractmethod
    def plan_round(self, observation: PlayerObservation) -> list[AgentAction]:
        raise NotImplementedError

    def choose_carousel_offer(
        self,
        observation: PlayerObservation,
        offers: tuple[CarouselOfferView, ...],
    ) -> int:
        if not offers:
            return -1
        ranked = sorted(
            enumerate(offers),
            key=lambda item: (
                item[1].cost,
                item[1].score,
                item[1].item_name != "Spatula",
            ),
            reverse=True,
        )
        return ranked[0][0]

    def _trait_counts(self, units: Iterable[UnitView]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for unit in units:
            for trait_name in (*unit.traits, *unit.classes):
                counts[trait_name] = counts.get(trait_name, 0) + 1
        return counts
