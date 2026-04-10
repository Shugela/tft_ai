from __future__ import annotations

from dataclasses import dataclass

from src.entities.champion_unit import ChampionTemplate, ChampionUnit
from src.entities.unit import BaseStats


BOARD_COLUMNS = 7


def _position(row: int, column: int) -> int:
    return row * BOARD_COLUMNS + column


def _template(name: str, stats: BaseStats) -> ChampionTemplate:
    return ChampionTemplate(
        name=name,
        cost=0,
        origin_traits=(),
        class_traits=(),
        stats=stats,
        ability=None,
    )


NEUTRAL_TEMPLATES: dict[str, ChampionTemplate] = {
    # The monster statistics below are sourced from the TFT monster archive on
    # the League of Legends Wiki. They are stored as normal champion templates so
    # the existing combat resolver can reuse the same battle pipeline.
    "melee_minion": _template(
        "Melee Minion",
        BaseStats(hp=250, attack_damage=20, attack_speed=0.8, armor=0, attack_range=1),
    ),
    "ranged_minion": _template(
        "Ranged Minion",
        BaseStats(hp=150, attack_damage=40, attack_speed=0.8, armor=0, attack_range=3),
    ),
    "ancient_krug": _template(
        "Ancient Krug",
        BaseStats(hp=1200, attack_damage=110, attack_speed=0.8, armor=50, attack_range=1, magic_resistance=25),
    ),
    "greater_murk_wolf": _template(
        "Greater Murk Wolf",
        BaseStats(hp=960, attack_damage=150, attack_speed=1.0, armor=25, attack_range=1),
    ),
    "murk_wolf": _template(
        "Murk Wolf",
        BaseStats(hp=360, attack_damage=120, attack_speed=1.0, armor=25, attack_range=1),
    ),
    "crimson_raptor": _template(
        "Crimson Raptor",
        BaseStats(hp=2400, attack_damage=200, attack_speed=0.8, armor=0, attack_range=1),
    ),
    "raptor": _template(
        "Raptor",
        BaseStats(hp=1450, attack_damage=150, attack_speed=0.8, armor=0, attack_range=1),
    ),
    "dragon": _template(
        "Dragon",
        BaseStats(hp=8000, attack_damage=800, attack_speed=1.0, armor=0, attack_range=2),
    ),
    "rift_herald": _template(
        "Rift Herald",
        BaseStats(hp=10000, attack_damage=600, attack_speed=1.0, armor=50, attack_range=1),
    ),
    "elder_dragon": _template(
        "Elder Dragon",
        BaseStats(hp=10000, attack_damage=900, attack_speed=0.8, armor=0, attack_range=2),
    ),
}


@dataclass(frozen=True, slots=True)
class NeutralEncounter:
    label: str
    description: str
    unit_keys: tuple[str, ...]
    positions: tuple[int, ...]

    def build_units(self) -> list[ChampionUnit]:
        units: list[ChampionUnit] = []
        for index, (unit_key, position) in enumerate(zip(self.unit_keys, self.positions)):
            template = NEUTRAL_TEMPLATES[unit_key]
            units.append(
                ChampionUnit.from_template(template, team_id=100 + index, position=position)
            )
        return units


NEUTRAL_ENCOUNTERS: dict[str, NeutralEncounter] = {
    # Positions are local to the enemy side of a 3x7 board.
    # Technical meaning:
    # - row 0 is enemy backline, row 2 is enemy frontline before mirroring.
    # TFT meaning:
    # - this preserves broad patterns from the real PvE rounds such as "two front
    #   minions and one ranged backliner" or "three Krugs with one isolated".
    "1-2": NeutralEncounter(
        label="1-2",
        description="2 melee minions",
        unit_keys=("melee_minion", "melee_minion"),
        positions=(_position(2, 2), _position(2, 4)),
    ),
    "1-3": NeutralEncounter(
        label="1-3",
        description="2 melee minions and 1 ranged minion",
        unit_keys=("melee_minion", "melee_minion", "ranged_minion"),
        positions=(_position(2, 2), _position(2, 4), _position(0, 3)),
    ),
    "1-4": NeutralEncounter(
        label="1-4",
        description="2 melee minions and 2 ranged minions",
        unit_keys=("melee_minion", "melee_minion", "ranged_minion", "ranged_minion"),
        positions=(_position(2, 2), _position(2, 4), _position(0, 2), _position(0, 4)),
    ),
    "2-7": NeutralEncounter(
        label="2-7",
        description="3 Krugs",
        unit_keys=("ancient_krug", "ancient_krug", "ancient_krug"),
        positions=(_position(2, 1), _position(2, 3), _position(1, 5)),
    ),
    "3-7": NeutralEncounter(
        label="3-7",
        description="1 Greater Murk Wolf and 4 Murk Wolves",
        unit_keys=("greater_murk_wolf", "murk_wolf", "murk_wolf", "murk_wolf", "murk_wolf"),
        positions=(_position(1, 5), _position(0, 4), _position(0, 5), _position(2, 4), _position(2, 5)),
    ),
    "4-7": NeutralEncounter(
        label="4-7",
        description="1 Crimson Raptor and 4 Raptors",
        unit_keys=("crimson_raptor", "raptor", "raptor", "raptor", "raptor"),
        positions=(_position(1, 3), _position(0, 2), _position(0, 4), _position(2, 2), _position(2, 4)),
    ),
    "5-7": NeutralEncounter(
        label="5-7",
        description="1 Dragon",
        unit_keys=("dragon",),
        positions=(_position(1, 3),),
    ),
    "6-7": NeutralEncounter(
        label="6-7",
        description="1 Rift Herald",
        unit_keys=("rift_herald",),
        positions=(_position(2, 3),),
    ),
    "7-7": NeutralEncounter(
        label="7-7",
        description="1 Elder Dragon",
        unit_keys=("elder_dragon",),
        positions=(_position(1, 3),),
    ),
}
