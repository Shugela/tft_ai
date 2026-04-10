from __future__ import annotations

import random
from dataclasses import dataclass, field

from src.entities.champion_unit import ChampionTemplate, ChampionUnit


@dataclass(slots=True)
class Shop:
    size: int
    offers: list[ChampionTemplate | None] = field(default_factory=list)
    locked: bool = False

    def __post_init__(self) -> None:
        if not self.offers:
            self.offers = [None] * self.size


class ShopManager:
    def __init__(
        self,
        champions: dict[str, ChampionTemplate],
        shop_odds: dict[int, dict[int, float]],
        rules: dict[str, object],
        rng: random.Random,
    ) -> None:
        self.champions = champions
        self.shop_odds = shop_odds
        self.rules = rules
        self.rng = rng
        copies_by_cost = {
            int(cost): int(count)
            for cost, count in rules.get("shared_pool_by_cost", {}).items()
        }
        self.pool: dict[str, int] = {
            champion.name: copies_by_cost.get(champion.cost, 10)
            for champion in champions.values()
        }
        self.by_cost: dict[int, list[ChampionTemplate]] = {}
        for champion in champions.values():
            self.by_cost.setdefault(champion.cost, []).append(champion)

    def refresh_shop(self, shop: Shop, level: int, *, force: bool = False) -> None:
        if shop.locked and not force:
            shop.locked = False
            return
        # Technical meaning:
        # - the shop "reserves" copies while the offers are visible;
        # - when the shop is rerolled or naturally refreshed, unseen copies are
        #   returned to the shared pool before drawing the next 5 cards.
        #
        # TFT meaning:
        # - a locked shop keeps those units out of the common pool until the next
        #   refresh or purchase;
        # - other players should be less likely to see a unit that is currently
        #   sitting in your shop.
        self.release_shop(shop)
        shop.offers = [self._draw_champion(level) for _ in range(shop.size)]

    def release_shop(self, shop: Shop) -> None:
        for offer in shop.offers:
            if offer is not None:
                self.pool[offer.name] += 1
        shop.offers = [None] * shop.size

    def release_units(self, units: list[ChampionUnit]) -> None:
        # Technical meaning:
        # - the shared pool must be replenished when units leave the game state;
        # - starred units return multiple base copies because they were created
        #   by consuming 3 or 9 copies earlier.
        #
        # TFT meaning:
        # - when a player dies, their whole board and bench go back into the
        #   global champion bag, which changes everyone else's future shop odds.
        for unit in units:
            copies = 3 ** max(0, unit.star_level - 1)
            self.pool[unit.name] = self.pool.get(unit.name, 0) + copies

    def buy(self, shop: Shop, index: int, team_id: int) -> ChampionUnit | None:
        if index < 0 or index >= len(shop.offers):
            return None
        offer = shop.offers[index]
        if offer is None:
            return None
        shop.offers[index] = None
        return ChampionUnit.from_template(offer, team_id=team_id)

    def take_specific_champion(self, champion_name: str, *, team_id: int) -> ChampionUnit | None:
        template = self.champions.get(champion_name)
        if template is None:
            return None
        if self.pool.get(champion_name, 0) <= 0:
            return None
        self.pool[champion_name] -= 1
        return ChampionUnit.from_template(template, team_id=team_id)

    def _draw_champion(self, level: int) -> ChampionTemplate | None:
        available_costs = [
            cost for cost, pool in self.by_cost.items() if any(self.pool[champ.name] > 0 for champ in pool)
        ]
        if not available_costs:
            return None
        # TFT shop rolls happen in two steps:
        # 1. choose the cost bucket from the level table;
        # 2. choose a concrete champion inside that bucket from the remaining
        #    shared pool.
        weights = self.shop_odds.get(level, self.shop_odds[max(self.shop_odds)])
        chosen_cost = self._weighted_cost(weights, available_costs)
        candidates = [champ for champ in self.by_cost.get(chosen_cost, []) if self.pool[champ.name] > 0]
        if not candidates:
            fallback = [
                champ
                for cost in available_costs
                for champ in self.by_cost.get(cost, [])
                if self.pool[champ.name] > 0
            ]
            if not fallback:
                return None
            pick = self._weighted_champion_choice(fallback)
            self.pool[pick.name] -= 1
            return pick
        pick = self._weighted_champion_choice(candidates)
        self.pool[pick.name] -= 1
        return pick

    def _weighted_cost(self, weights: dict[int, float], available_costs: list[int]) -> int:
        filtered_costs = [cost for cost in sorted(weights) if cost in available_costs]
        if not filtered_costs:
            return self.rng.choice(available_costs)
        filtered_weights = [weights[cost] for cost in filtered_costs]
        return self.rng.choices(filtered_costs, weights=filtered_weights, k=1)[0]

    def _weighted_champion_choice(self, candidates: list[ChampionTemplate]) -> ChampionTemplate:
        # Technical meaning:
        # - every remaining copy of a champion is a ticket in the draw;
        # - `random.choices(..., weights=remaining_copies)` matches that model.
        #
        # TFT meaning:
        # - after the shop decides "this slot is a 1-cost", the game is not
        #   choosing uniformly between all 1-cost champions;
        # - it is drawing from the shared pool, so a unit with 30 copies left is
        #   much more likely to appear than one with only 2 copies left.
        weights = [self.pool[champion.name] for champion in candidates]
        return self.rng.choices(candidates, weights=weights, k=1)[0]
