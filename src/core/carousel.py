from __future__ import annotations

import random
from dataclasses import dataclass

from src.entities.champion_unit import ChampionTemplate, ChampionUnit
from src.items.item import Item
from src.models.agent import CarouselOfferView


@dataclass(frozen=True, slots=True)
class CarouselOffer:
    template: ChampionTemplate
    item_name: str

    def as_view(self) -> CarouselOfferView:
        stats = self.template.stats
        score = (
            stats.hp * 0.12
            + stats.attack_damage * 1.8
            + stats.attack_speed * 35
            + stats.armor
            + stats.magic_resistance * 0.6
        )
        return CarouselOfferView(
            name=self.template.name,
            cost=self.template.cost,
            item_name=self.item_name,
            traits=self.template.origin_traits,
            classes=self.template.class_traits,
            score=score,
        )

    def build_unit(self, *, team_id: int) -> ChampionUnit:
        return ChampionUnit.from_template(self.template, team_id=team_id)


class CarouselManager:
    def __init__(
        self,
        *,
        champions: dict[str, ChampionTemplate],
        items: dict[str, Item],
        rules: dict[str, object],
        rng: random.Random,
    ) -> None:
        self.champions = champions
        self.items = items
        self.rules = rules
        self.rng = rng

    def generate_offers(
        self,
        *,
        round_label: str,
        shop_pool: dict[str, int],
        by_cost: dict[int, list[ChampionTemplate]],
    ) -> list[CarouselOffer]:
        # Technical meaning:
        # - carousel offers reserve champion copies from the shared pool until the
        #   draft finishes, exactly like shop slots reserve pool copies;
        # - item rolls are separate from champion rolls.
        #
        # TFT meaning:
        # - later carousels skew toward more expensive units;
        # - the attached item is part of the draft value, not a separate reward.
        carousel_index = self._carousel_index(round_label)
        costs = self._champion_cost_pattern(carousel_index)
        held_items = self._held_items(carousel_index)
        offers: list[CarouselOffer] = []
        for index, cost in enumerate(costs):
            template = self._draw_template(cost, shop_pool, by_cost)
            if template is None:
                continue
            offers.append(
                CarouselOffer(
                    template=template,
                    item_name=held_items[index % len(held_items)],
                )
            )
        return offers

    def release_unpicked(self, offers: list[CarouselOffer], shop_pool: dict[str, int]) -> None:
        for offer in offers:
            shop_pool[offer.template.name] = shop_pool.get(offer.template.name, 0) + 1

    def _carousel_index(self, round_label: str) -> int:
        labels = [
            str(label)
            for label in self.rules.get("actual_rules", {}).get("carousel_rounds", [])
        ]
        try:
            return labels.index(round_label)
        except ValueError:
            return max(0, len(labels) - 1)

    def _champion_cost_pattern(self, carousel_index: int) -> list[int]:
        if carousel_index <= 0:
            return [1] * 9
        if carousel_index == 1:
            return [1, *([2] * 4), *([3] * 4)]
        if carousel_index == 2:
            return [1, *([2] * 2), *([3] * 3), *([4] * 3)]
        return [1, *([2] * 2), *([3] * 2), *([4] * 2), *([5] * 2)]

    def _held_items(self, carousel_index: int) -> list[str]:
        roll = self.rng.random()
        if carousel_index <= 0:
            if roll < 0.65:
                return self._all_components()
            if roll < 0.76:
                return self._offense_components()
            if roll < 0.87:
                return self._defense_components()
            if roll < 0.98:
                return self._utility_components()
            if roll < 0.995:
                return self._all_spatulas()
            return self._force_of_natures()
        if carousel_index == 1:
            if roll < 0.80:
                return self._all_components()
            if roll < 0.95:
                return self._all_components_with_spatula()
            return self._three_spatulas_and_components()
        if carousel_index == 2:
            if roll < 0.50:
                return self._random_components()
            if roll < 0.80:
                return self._all_components()
            if roll < 0.95:
                return self._all_components_with_spatula()
            return self._three_spatulas_and_components()
        if carousel_index == 3:
            if roll < 0.80:
                return self._all_components()
            if roll < 0.95:
                return self._all_components_with_spatula()
            return self._three_spatulas_and_components()
        if roll < 0.50:
            return self._items_with_specific_component(self.rng.choice(self._starting_items()))
        if roll < 0.754:
            return self._full_items()
        if roll < 0.994:
            return self._items_with_specific_component(self.rng.choice(self._starting_items()))
        return self._force_of_natures()

    def _draw_template(
        self,
        cost: int,
        shop_pool: dict[str, int],
        by_cost: dict[int, list[ChampionTemplate]],
    ) -> ChampionTemplate | None:
        candidates = [
            template
            for template in by_cost.get(cost, [])
            if shop_pool.get(template.name, 0) > 0
        ]
        if not candidates:
            candidates = [
                template
                for templates in by_cost.values()
                for template in templates
                if shop_pool.get(template.name, 0) > 0
            ]
        if not candidates:
            return None
        weights = [shop_pool.get(template.name, 0) for template in candidates]
        template = self.rng.choices(candidates, weights=weights, k=1)[0]
        shop_pool[template.name] -= 1
        return template

    def _component_pool(self) -> list[str]:
        names = [item.name for item in self.items.values() if item.is_component]
        ordered = [name for name in names if name != "Spatula"]
        return sorted(ordered)

    def _starting_items(self) -> list[str]:
        return self._component_pool()

    def _basic_items(self) -> list[str]:
        basic = self._component_pool()
        if "Spatula" in self.items:
            basic.append("Spatula")
        return basic

    def _full_item_pool(self) -> list[str]:
        return sorted(
            item.name
            for item in self.items.values()
            if len(item.components) == 2
        )

    def _normalize_generated_items(self, names: list[str]) -> list[str]:
        components = self._starting_items()
        normalized: list[str] = []
        for name in names:
            if name in self.items:
                normalized.append(name)
            else:
                normalized.append(self.rng.choice(components))
        return normalized[:9]

    def _all_components(self) -> list[str]:
        components = self._starting_items()
        items = list(components)
        items.append(self.rng.choice(components))
        return self._normalize_generated_items(items)

    def _offense_components(self) -> list[str]:
        preferred = [name for name in self._starting_items() if name in {"B.F. Sword", "Needlessly Large Rod", "Recurve Bow"}]
        if not preferred:
            preferred = self._starting_items()
        return self._normalize_generated_items([preferred[index % len(preferred)] for index in range(9)])

    def _defense_components(self) -> list[str]:
        preferred = [name for name in self._starting_items() if name in {"Chain Vest", "Giant's Belt", "Negatron Cloak"}]
        if not preferred:
            preferred = self._starting_items()
        return self._normalize_generated_items([preferred[index % len(preferred)] for index in range(9)])

    def _utility_components(self) -> list[str]:
        items = ["Tear of the Goddess", "Sparring Gloves"]
        items.extend(self.rng.choice(self._starting_items()) for _ in range(7))
        return self._normalize_generated_items(items)

    def _all_spatulas(self) -> list[str]:
        if "Spatula" not in self.items:
            return self._all_components()
        return ["Spatula"] * 9

    def _force_of_natures(self) -> list[str]:
        if "Force of Nature" not in self.items:
            return self._all_components()
        return ["Force of Nature"] * 9

    def _all_components_with_spatula(self) -> list[str]:
        items = self._basic_items()
        if len(items) < 9:
            items.extend(self.rng.choice(self._starting_items()) for _ in range(9 - len(items)))
        return self._normalize_generated_items(items[:9])

    def _three_spatulas_and_components(self) -> list[str]:
        items = ["Spatula"] * 3 if "Spatula" in self.items else []
        items.extend(self.rng.choice(self._starting_items()) for _ in range(9 - len(items)))
        return self._normalize_generated_items(items)

    def _random_components(self) -> list[str]:
        return self._normalize_generated_items(
            [self.rng.choice(self._starting_items()) for _ in range(9)]
        )

    def _full_items(self) -> list[str]:
        full_items = self._full_item_pool()
        if len(full_items) < 9:
            return self._all_components()
        self.rng.shuffle(full_items)
        return full_items[:9]

    def _items_with_specific_component(self, component_name: str) -> list[str]:
        matching = [
            item.name
            for item in self.items.values()
            if component_name in item.components
        ]
        if len(matching) < 9:
            return self._all_components()
        self.rng.shuffle(matching)
        return matching[:9]
