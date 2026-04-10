from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4

from src.abilities.ability import Ability
from src.entities.unit import BaseStats, ManaState, Unit


@dataclass(frozen=True, slots=True)
class ChampionTemplate:
    name: str
    cost: int
    origin_traits: tuple[str, ...]
    class_traits: tuple[str, ...]
    stats: BaseStats
    ability: Ability | None = None
    passive_key: str | None = None


@dataclass(slots=True)
class ChampionUnit(Unit):
    champion_data: ChampionTemplate = field(default_factory=lambda: ChampionTemplate("", 1, (), (), BaseStats(1, 1, 1, 0)))
    star_level: int = 1

    @classmethod
    def from_template(cls, template: ChampionTemplate, team_id: int = 0, position: int = 0) -> "ChampionUnit":
        return cls(
            entity_id=str(uuid4()),
            team_id=team_id,
            position=position,
            current_hp=template.stats.hp,
            mana=ManaState(
                current=template.stats.mana_start,
                maximum=template.stats.mana_max,
                on_attack=template.stats.mana_on_attack,
            ),
            champion_data=template,
        )

    @property
    def name(self) -> str:
        return self.champion_data.name

    @property
    def traits(self) -> tuple[str, ...]:
        return self.champion_data.origin_traits

    @property
    def classes(self) -> tuple[str, ...]:
        return self.champion_data.class_traits

    def get_stats(self) -> BaseStats:
        # Archived Set 1 stat tables show HP and AD scaling from 1-star to
        # 2-star at x1.8, then to 3-star at x3.24 (for example Camille 550 ->
        # 990 -> 1782 and Darius 600 -> 1080 -> 1944).
        multipliers = {1: 1.0, 2: 1.8, 3: 3.24}
        return self.champion_data.stats.scaled(multipliers[self.star_level])

    def star_up(self) -> None:
        if self.star_level < 3:
            self.star_level += 1
            self.current_hp = self.get_stats().hp

    def get_shop_cost(self) -> int:
        return self.champion_data.cost

    def combat_power(self) -> float:
        stats = self.get_stats()
        return (
            stats.hp * 0.12
            + stats.attack_damage * 1.8
            + stats.attack_speed * 35
            + stats.armor * 0.9
            + stats.magic_resistance * 0.6
        )
