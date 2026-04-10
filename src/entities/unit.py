from __future__ import annotations

from abc import ABC
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from src.entities.combat_entity import CombatEntity

if TYPE_CHECKING:
    from src.items.item import Item
    from src.effects.status_effect import StatusEffect


@dataclass(frozen=True, slots=True)
class BaseStats:
    hp: float
    attack_damage: float
    attack_speed: float
    armor: float
    attack_range: int = 1
    magic_resistance: float = 20.0
    mana_max: float = 100.0
    mana_start: float = 0.0
    mana_on_attack: float = 10.0
    spell_power: float = 0.0
    lifesteal: float = 0.0
    crit_chance: float = 0.0
    dodge_chance: float = 0.0
    on_hit_bonus_damage: float = 0.0

    def scaled(self, multiplier: float) -> "BaseStats":
        return BaseStats(
            hp=self.hp * multiplier,
            attack_damage=self.attack_damage * multiplier,
            attack_speed=self.attack_speed,
            armor=self.armor,
            attack_range=self.attack_range,
            magic_resistance=self.magic_resistance,
            mana_max=self.mana_max,
            mana_start=self.mana_start,
            mana_on_attack=self.mana_on_attack,
            spell_power=self.spell_power,
            lifesteal=self.lifesteal,
            crit_chance=self.crit_chance,
            dodge_chance=self.dodge_chance,
            on_hit_bonus_damage=self.on_hit_bonus_damage,
        )

    def with_bonus(self, bonus: dict[str, float]) -> "BaseStats":
        return BaseStats(
            hp=self.hp + bonus.get("hp", 0.0),
            attack_damage=self.attack_damage + bonus.get("attack_damage", 0.0),
            attack_speed=self.attack_speed + bonus.get("attack_speed", 0.0),
            armor=self.armor + bonus.get("armor", 0.0),
            attack_range=self.attack_range,
            magic_resistance=self.magic_resistance + bonus.get("magic_resistance", 0.0),
            mana_max=max(1.0, self.mana_max - bonus.get("mana_reduction", 0.0)),
            mana_start=self.mana_start + bonus.get("mana_start", 0.0),
            mana_on_attack=self.mana_on_attack + bonus.get("mana_on_attack", 0.0),
            spell_power=self.spell_power + bonus.get("spell_power", 0.0),
            lifesteal=self.lifesteal + bonus.get("lifesteal", 0.0),
            crit_chance=self.crit_chance + bonus.get("crit_chance", 0.0),
            dodge_chance=self.dodge_chance + bonus.get("dodge_chance", 0.0),
            on_hit_bonus_damage=self.on_hit_bonus_damage + bonus.get("on_hit_bonus_damage", 0.0),
        )


@dataclass(slots=True)
class ManaState:
    current: float = 0.0
    maximum: float = 100.0
    on_attack: float = 10.0


@dataclass(slots=True)
class Unit(CombatEntity, ABC):
    current_hp: float = 0.0
    mana: ManaState = field(default_factory=ManaState)
    status_effects: list["StatusEffect"] = field(default_factory=list)
    items: list["Item"] = field(default_factory=list)
    attack_cooldown: float = 0.0

    def basic_attack(self) -> None:
        return

    def cast_if_ready(self) -> bool:
        return self.mana.current >= self.mana.maximum

    def get_stats(self) -> BaseStats:
        raise NotImplementedError
