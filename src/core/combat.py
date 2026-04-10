from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field

from src.abilities.buff_ability import BuffAbility
from src.abilities.damage_ability import DamageAbility
from src.abilities.summon_ability import SummonAbility
from src.abilities.transform_ability import TransformAbility
from src.entities.champion_unit import ChampionUnit
from src.entities.unit import BaseStats
from src.items.item_traits import ITEM_TRAIT_BONUS
from src.traits.trait import Trait
from src.utils.logger import SimulationLogger

EPSILON = 1e-6

MECHANICAL_TRAITS = {
    "Assassin",
    "Blademaster",
    "Demon",
    "Dragon",
    "Elementalist",
    "Exile",
    "Glacial",
    "Guardian",
    "Gunslinger",
    "Imperial",
    "Knight",
    "Noble",
    "Phantom",
    "Pirate",
    "Ranger",
    "Robot",
    "Shapeshifter",
    "Sorcerer",
    "Void",
    "Wild",
}

SUMMON_STATS: dict[str, BaseStats] = {
    # Elementalist text on the archived Set 1 wiki documents the launch-window
    # Golem as a giant frontline summon. The only missing fields are filled with
    # conservative defaults already used elsewhere in the simulator.
    "Elemental Golem": BaseStats(
        hp=2200,
        attack_damage=100,
        attack_speed=0.8,
        armor=40,
        attack_range=1,
        magic_resistance=20,
        mana_max=100,
        mana_start=0,
        mana_on_attack=10,
    ),
    "Spiderling": BaseStats(
        hp=500,
        attack_damage=60,
        attack_speed=0.7,
        armor=0,
        attack_range=1,
        magic_resistance=20,
        mana_max=100,
        mana_start=0,
        mana_on_attack=10,
    ),
}


@dataclass(slots=True)
class CombatResult:
    winner_id: str | None
    loser_id: str | None
    left_survivors: int
    right_survivors: int
    damage_to_left: int
    damage_to_right: int
    duration: float


@dataclass(slots=True)
class QueuedAction:
    execute_at: float
    kind: str
    payload: dict[str, object] = field(default_factory=dict)


@dataclass(slots=True)
class BattleUnit:
    unit_id: str
    owner_id: str
    source_unit: ChampionUnit
    passive_key: str | None
    name: str
    current_hp: float
    default_base_stats: BaseStats
    base_stats: BaseStats
    stats: BaseStats
    mana: float
    next_attack_at: float
    busy_until: float
    next_move_at: float
    traits: tuple[str, ...]
    classes: tuple[str, ...]
    row: int
    column: int
    item_names: tuple[str, ...] = ()
    shield: float = 0.0
    stunned_until: float = 0.0
    disarmed_until: float = 0.0
    banished_until: float = 0.0
    immune_until: float = 0.0
    mana_lock_until: float = 0.0
    healing_disabled_until: float = 0.0
    bonuses: dict[str, float] = field(default_factory=dict)
    queued_actions: list[QueuedAction] = field(default_factory=list)
    transformed_until: float = 0.0
    crit_damage_bonus: float = 0.0
    damage_multiplier: float = 1.0
    magic_damage_taken_multiplier: float = 1.0
    flat_damage_reduction: float = 0.0
    on_hit_heal: float = 0.0
    cannot_be_dodged: bool = False
    glacial_stun_chance: float = 0.0
    demon_mana_restore: float = 0.0
    demon_mana_burn_chance: float = 0.0
    void_true_damage: bool = False
    spell_vamp: float = 0.0
    attack_mana_bonus_after_cast: float = 0.0
    mana_refund_on_cast: float = 0.0
    revive_hp: float = 0.0
    revived_once: bool = False
    warmog_heal_ratio_per_second: float = 0.0
    burn_attack_ratio: float = 0.0
    burn_spell_ratio: float = 0.0
    statikk_counter: int = 0
    statikk_targets: int = 0
    statikk_damage: float = 0.0
    guinsoo_attack_speed_gain: float = 0.0
    hush_chance: float = 0.0
    sword_breaker_chance: float = 0.0
    runaans_ratio: float = 0.0
    redemption_heal_amount: float = 0.0
    redemption_used: bool = False
    spell_can_crit: bool = False
    wild_fury_stacks: int = 0
    wild_fury_enabled: bool = False
    wild_fury_cap: int = 0
    gunslinger_extra_targets: int = 0
    blademaster_extra_attacks: int = 0
    ranger_proc_chance: float = 0.0
    ranger_active_until: float = 0.0
    shapeshifter_bonus_ratio: float = 0.0
    shapeshift_triggered: bool = False
    is_summon: bool = False
    silver_bolts_target_id: str | None = None
    silver_bolts_stacks: int = 0

    @property
    def is_alive(self) -> bool:
        return self.current_hp > 0


class CombatResolver:
    def __init__(
        self,
        traits: dict[str, Trait],
        rules: dict[str, object],
        rng: random.Random,
    ) -> None:
        self.traits = traits
        self.rules = rules
        self.rng = rng
        self.board_rows = int(rules.get("board_rows", 3))
        self.board_columns = int(rules.get("board_columns", 7))
        self.arena_rows = self.board_rows * 2
        # `TFTMuZeroAgent` advances combat in 25 ms steps. We keep the same
        # cadence because it is small enough to model cast delays / interrupts
        # without turning the simulator into a frame-perfect renderer.
        self.tick_seconds = float(rules.get("combat_tick_seconds", 0.025))
        # Movement speed is a simulator parameter, not an archived Riot number.
        # It controls how often a unit may step to a neighboring hex when
        # walking into range.
        self.move_step_seconds = float(rules.get("movement_step_seconds", 0.25))
        self.attack_windup_ratio = float(rules.get("attack_windup_ratio", 0.35))

    def resolve_combat(
        self,
        left_player_id: str,
        left_units: list[ChampionUnit],
        right_player_id: str,
        right_units: list[ChampionUnit],
        round_number: int,
        round_label: str,
        logger: SimulationLogger,
    ) -> CombatResult:
        left_team = self._build_team(left_player_id, left_units, mirror=False)
        right_team = self._build_team(right_player_id, right_units, mirror=True)
        self._apply_opening_state(left_team, right_team, logger)
        self._apply_opening_state(right_team, left_team, logger)
        self._apply_opening_positioning(left_team, right_team, logger)
        logger.analytics(
            f"Combat started: {left_player_id} vs {right_player_id}",
            round=round_number,
            label=round_label,
            left=len(left_team),
            right=len(right_team),
            tick_seconds=self.tick_seconds,
        )

        current_time = 0.0
        timeout = float(self.rules.get("combat_timeout_seconds", 60.0))
        while self._living(left_team) and self._living(right_team) and current_time < timeout:
            # Technical meaning:
            # - queued actions resolve first, then units are allowed to make a
            #   fresh decision on the current tick.
            #
            # TFT meaning:
            # - a stun / death that happens "during" the timeline can cancel the
            #   attack or spell that was started earlier but had not resolved yet.
            self._process_due_actions(left_team, right_team, current_time, logger)
            if not self._living(left_team) or not self._living(right_team):
                break
            self._tick_units(left_team, right_team, current_time, logger)
            current_time = round(current_time + self.tick_seconds, 6)

        left_alive = self._living(left_team)
        right_alive = self._living(right_team)
        if left_alive and not right_alive:
            return CombatResult(
                winner_id=left_player_id,
                loser_id=right_player_id,
                left_survivors=len(left_alive),
                right_survivors=0,
                damage_to_left=0,
                damage_to_right=self._loss_damage(round_label, len(left_alive)),
                duration=current_time,
            )
        if right_alive and not left_alive:
            return CombatResult(
                winner_id=right_player_id,
                loser_id=left_player_id,
                left_survivors=0,
                right_survivors=len(right_alive),
                damage_to_left=self._loss_damage(round_label, len(right_alive)),
                damage_to_right=0,
                duration=current_time,
            )
        return CombatResult(
            winner_id=None,
            loser_id=None,
            left_survivors=len(left_alive),
            right_survivors=len(right_alive),
            damage_to_left=self._loss_damage(round_label, len(right_alive)),
            damage_to_right=self._loss_damage(round_label, len(left_alive)),
            duration=current_time,
        )

    def _build_team(
        self,
        owner_id: str,
        units: list[ChampionUnit],
        *,
        mirror: bool,
    ) -> list[BattleUnit]:
        counts = Counter(
            tag
            for unit in units
            for tag in self._unit_trait_names(unit)
        )
        team_bonus_by_tag = {
            tag: self.traits[tag].apply_bonus(count)
            for tag, count in counts.items()
            if tag in self.traits and tag not in MECHANICAL_TRAITS and self.traits[tag].apply_bonus(count)
        }
        team: list[BattleUnit] = []
        for unit in units:
            base_stats = unit.get_stats()
            bonus: dict[str, float] = {}
            item_bonus = self._item_stat_bonus(unit)
            for key, value in item_bonus.items():
                bonus[key] = bonus.get(key, 0.0) + value
            for tag in self._unit_trait_names(unit):
                for key, value in team_bonus_by_tag.get(tag, {}).items():
                    bonus[key] = bonus.get(key, 0.0) + value
            stats = base_stats.with_bonus(bonus)
            local_row = max(0, min(self.board_rows - 1, unit.position // self.board_columns))
            local_column = max(0, min(self.board_columns - 1, unit.position % self.board_columns))
            arena_row = self.arena_rows - 1 - local_row if mirror else local_row
            item_names = tuple(item.name for item in unit.items)
            if "Rapid Firecannon" in item_names:
                stats = BaseStats(
                    hp=stats.hp,
                    attack_damage=stats.attack_damage,
                    attack_speed=stats.attack_speed,
                    armor=stats.armor,
                    attack_range=max(stats.attack_range, stats.attack_range * 2),
                    magic_resistance=stats.magic_resistance,
                    mana_max=stats.mana_max,
                    mana_start=stats.mana_start,
                    mana_on_attack=stats.mana_on_attack,
                    spell_power=stats.spell_power,
                    lifesteal=stats.lifesteal,
                    crit_chance=stats.crit_chance,
                    dodge_chance=stats.dodge_chance,
                    on_hit_bonus_damage=stats.on_hit_bonus_damage,
                )
            team.append(
                BattleUnit(
                    unit_id=unit.entity_id,
                    owner_id=owner_id,
                    source_unit=unit,
                    passive_key=unit.champion_data.passive_key,
                    name=unit.name,
                    current_hp=stats.hp,
                    default_base_stats=base_stats,
                    base_stats=base_stats,
                    stats=stats,
                    mana=stats.mana_start,
                    next_attack_at=0.0,
                    busy_until=0.0,
                    next_move_at=0.0,
                    traits=tuple(self._unit_trait_names(unit, origins_only=True)),
                    classes=tuple(self._unit_trait_names(unit, classes_only=True)),
                    row=arena_row,
                    column=local_column,
                    item_names=item_names,
                    bonuses=bonus,
                )
            )
        self._apply_teamwide_setup(team, counts)
        return team

    def _unit_trait_names(
        self,
        unit: ChampionUnit,
        *,
        origins_only: bool = False,
        classes_only: bool = False,
    ) -> tuple[str, ...]:
        origins = list(unit.traits)
        classes = list(unit.classes)
        for item in unit.items:
            bonus = ITEM_TRAIT_BONUS.get(item.name)
            if bonus is None:
                continue
            kind, trait_name = bonus
            if kind == "origin" and trait_name not in origins:
                origins.append(trait_name)
            if kind == "class" and trait_name not in classes:
                classes.append(trait_name)
        if origins_only:
            return tuple(origins)
        if classes_only:
            return tuple(classes)
        return tuple([*origins, *classes])

    @staticmethod
    def _item_stat_bonus(unit: ChampionUnit) -> dict[str, float]:
        total: dict[str, float] = {}
        for item in unit.items:
            for key, value in item.bonuses.items():
                total[key] = total.get(key, 0.0) + value
        return total

    def _apply_teamwide_setup(self, team: list[BattleUnit], counts: Counter[str]) -> None:
        assassin_count = counts.get("Assassin", 0)
        ranger_count = counts.get("Ranger", 0)
        sorcerer_count = counts.get("Sorcerer", 0)
        wild_count = counts.get("Wild", 0)
        glacial_count = counts.get("Glacial", 0)
        blademaster_count = counts.get("Blademaster", 0)
        gunslinger_count = counts.get("Gunslinger", 0)
        demon_count = counts.get("Demon", 0)
        shapeshifter_count = counts.get("Shapeshifter", 0)
        knight_count = counts.get("Knight", 0)
        dragon_count = counts.get("Dragon", 0)

        sorcerer_bonus = 0.0
        if sorcerer_count >= 9:
            sorcerer_bonus = 2.0
        elif sorcerer_count >= 6:
            sorcerer_bonus = 1.2
        elif sorcerer_count >= 3:
            sorcerer_bonus = 0.4

        ranger_chance = 0.7 if ranger_count >= 4 else 0.4 if ranger_count >= 2 else 0.0
        glacial_chance = 0.5 if glacial_count >= 6 else 0.33 if glacial_count >= 4 else 0.2 if glacial_count >= 2 else 0.0
        blademaster_attacks = 4 if blademaster_count >= 9 else 2 if blademaster_count >= 6 else 1 if blademaster_count >= 3 else 0
        gunslinger_targets = 4 if gunslinger_count >= 6 else 2 if gunslinger_count >= 4 else 1 if gunslinger_count >= 2 else 0
        knight_reduction = 60 if knight_count >= 6 else 30 if knight_count >= 4 else 15 if knight_count >= 2 else 0
        demon_restore = 45 if demon_count >= 6 else 30 if demon_count >= 4 else 15 if demon_count >= 2 else 0
        wild_applies_to_all = wild_count >= 4
        wild_enabled = wild_count >= 2
        assassin_crit_bonus = 2.25 if assassin_count >= 9 else 1.5 if assassin_count >= 6 else 0.75 if assassin_count >= 3 else 0.0
        shapeshifter_ratio = 1.0 if shapeshifter_count >= 6 else 0.6 if shapeshifter_count >= 3 else 0.0

        for unit in team:
            if sorcerer_bonus > 0:
                unit.bonuses["spell_power"] = unit.bonuses.get("spell_power", 0.0) + sorcerer_bonus
                self._refresh_stats(unit)
            if "Sorcerer" in unit.classes:
                unit.bonuses["mana_on_attack"] = unit.bonuses.get("mana_on_attack", 0.0) + unit.base_stats.mana_on_attack
                self._refresh_stats(unit)
            if "Elementalist" in unit.classes:
                unit.bonuses["mana_on_attack"] = unit.bonuses.get("mana_on_attack", 0.0) + unit.base_stats.mana_on_attack
                self._refresh_stats(unit)
            if knight_reduction > 0:
                unit.flat_damage_reduction = knight_reduction
            if dragon_count >= 2 and "Dragon" in unit.traits:
                unit.magic_damage_taken_multiplier = 0.25
            if ranger_chance > 0 and "Ranger" in unit.classes:
                unit.ranger_proc_chance = ranger_chance
            if glacial_chance > 0 and "Glacial" in unit.traits:
                unit.glacial_stun_chance = glacial_chance
            if blademaster_attacks > 0 and "Blademaster" in unit.classes:
                unit.blademaster_extra_attacks = blademaster_attacks
            if gunslinger_targets > 0 and "Gunslinger" in unit.classes:
                unit.gunslinger_extra_targets = gunslinger_targets
            if demon_restore > 0 and "Demon" in unit.traits:
                unit.demon_mana_restore = demon_restore
                unit.demon_mana_burn_chance = 0.4
            if wild_enabled and (wild_applies_to_all or "Wild" in unit.traits):
                unit.wild_fury_enabled = True
                unit.wild_fury_cap = 5
            if wild_applies_to_all:
                unit.cannot_be_dodged = True
            if assassin_crit_bonus > 0 and "Assassin" in unit.classes:
                unit.crit_damage_bonus = assassin_crit_bonus
            if shapeshifter_ratio > 0 and "Shapeshifter" in unit.classes:
                unit.shapeshifter_bonus_ratio = shapeshifter_ratio
            self._apply_item_flags(unit)

    def _apply_item_flags(self, unit: BattleUnit) -> None:
        item_names = set(unit.item_names)
        if "Bloodthirster" in item_names:
            unit.bonuses["lifesteal"] = unit.bonuses.get("lifesteal", 0.0) + 0.4
        if "Hextech Gunblade" in item_names:
            unit.spell_vamp += 0.25
        if "Spear of Shojin" in item_names:
            unit.attack_mana_bonus_after_cast += unit.stats.mana_max * 0.18
        if "Seraph's Embrace" in item_names:
            unit.mana_refund_on_cast += 20.0
        if "Guardian Angel" in item_names:
            unit.revive_hp = max(unit.revive_hp, 500.0)
        if "Warmog's Armor" in item_names:
            unit.warmog_heal_ratio_per_second += 0.06
        if "Statikk Shiv" in item_names:
            unit.statikk_targets = max(unit.statikk_targets, 3)
            unit.statikk_damage = max(unit.statikk_damage, 100.0)
        if "Guinsoo's Rageblade" in item_names:
            unit.guinsoo_attack_speed_gain += 0.05
        if "Hush" in item_names:
            unit.hush_chance = max(unit.hush_chance, 0.33)
        if "Sword Breaker" in item_names:
            unit.sword_breaker_chance = max(unit.sword_breaker_chance, 0.33)
        if "Runaan's Hurricane" in item_names:
            unit.runaans_ratio = max(unit.runaans_ratio, 0.75)
        if "Redemption" in item_names:
            unit.redemption_heal_amount = max(unit.redemption_heal_amount, 1200.0)
        if "Jeweled Gauntlet" in item_names:
            unit.spell_can_crit = True
        if "Dragon's Claw" in item_names:
            unit.magic_damage_taken_multiplier *= 0.25
        if "Morellonomicon" in item_names:
            unit.burn_spell_ratio = max(unit.burn_spell_ratio, 0.2)
        if "Red Buff" in item_names:
            unit.burn_attack_ratio = max(unit.burn_attack_ratio, 0.2)
        if "Rabadon's Deathcap" in item_names:
            unit.bonuses["spell_power"] = unit.bonuses.get("spell_power", 0.0) + unit.stats.spell_power * 0.5
        self._refresh_stats(unit)

    def _apply_opening_positioning(
        self,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        logger: SimulationLogger,
    ) -> None:
        self._jump_backline_divers(left_team, right_team, logger)
        self._jump_backline_divers(right_team, left_team, logger)

    def _jump_backline_divers(
        self,
        team: list[BattleUnit],
        enemies: list[BattleUnit],
        logger: SimulationLogger,
    ) -> None:
        for unit in self._living(team):
            if not self._is_backline_diver(unit):
                continue
            target = self._farthest_enemy(unit, self._living(enemies))
            if target is None:
                continue
            destination = self._best_backline_drop_cell(unit, target, team, enemies)
            if destination is None:
                continue
            unit.row, unit.column = destination
            logger.replay(
                f"{unit.owner_id}:{unit.name} jumps",
                target=target.name,
                to=f"r{unit.row}c{unit.column}",
            )

    def _apply_opening_state(
        self,
        team: list[BattleUnit],
        enemies: list[BattleUnit],
        logger: SimulationLogger,
    ) -> None:
        counts = Counter(tag for unit in team for tag in (*unit.traits, *unit.classes))
        self._apply_exile_shields(team, logger)
        self._apply_robot_mana(team)
        self._apply_noble_buff(team, counts, logger)
        self._apply_imperial_buff(team, counts, logger)
        self._apply_void_buff(team, counts, logger)
        self._apply_phantom_curse(team, enemies, counts, logger)
        self._apply_guardian_armor(team, counts, logger)
        self._apply_elementalist_golem(team, enemies, counts, logger)
        self._apply_start_of_combat_items(team, enemies, logger)
        self._queue_ranger_checks(team, logger)

    def _apply_exile_shields(self, team: list[BattleUnit], logger: SimulationLogger) -> None:
        for unit in team:
            if "Exile" not in unit.traits:
                continue
            adjacent_allies = [
                ally
                for ally in team
                if ally is not unit and self._hex_distance(unit.row, unit.column, ally.row, ally.column) == 1
            ]
            if adjacent_allies:
                continue
            unit.shield += unit.stats.hp
            logger.replay(
                f"{unit.owner_id}:{unit.name} gains Exile shield",
                shield=round(unit.shield, 1),
            )

    @staticmethod
    def _apply_robot_mana(team: list[BattleUnit]) -> None:
        for unit in team:
            if "Robot" in unit.traits:
                unit.mana = unit.stats.mana_max

    def _apply_noble_buff(
        self,
        team: list[BattleUnit],
        counts: Counter[str],
        logger: SimulationLogger,
    ) -> None:
        noble_count = counts.get("Noble", 0)
        if noble_count < 3:
            return
        targets = list(team) if noble_count >= 6 else [self.rng.choice(team)]
        for target in targets:
            target.bonuses["armor"] = target.bonuses.get("armor", 0.0) + 50.0
            target.bonuses["magic_resistance"] = target.bonuses.get("magic_resistance", 0.0) + 50.0
            self._refresh_stats(target)
            target.on_hit_heal += 30.0
            logger.replay(
                f"{target.owner_id}:{target.name} gains Noble blessing",
                effect="noble",
            )

    def _apply_imperial_buff(
        self,
        team: list[BattleUnit],
        counts: Counter[str],
        logger: SimulationLogger,
    ) -> None:
        imperials = [unit for unit in team if "Imperial" in unit.traits]
        if counts.get("Imperial", 0) < 2 or not imperials:
            return
        targets = imperials if counts.get("Imperial", 0) >= 4 else [self.rng.choice(imperials)]
        for target in targets:
            target.damage_multiplier *= 2.0
            logger.replay(
                f"{target.owner_id}:{target.name} is Imperial-buffed",
                effect="imperial",
            )

    def _apply_void_buff(
        self,
        team: list[BattleUnit],
        counts: Counter[str],
        logger: SimulationLogger,
    ) -> None:
        voids = [unit for unit in team if "Void" in unit.traits]
        void_count = counts.get("Void", 0)
        if void_count < 2 or not voids:
            return
        targets = voids if void_count >= 4 else [self.rng.choice(voids)]
        for target in targets:
            target.void_true_damage = True
            logger.replay(
                f"{target.owner_id}:{target.name} gains Void damage",
                effect="void",
            )

    def _apply_phantom_curse(
        self,
        team: list[BattleUnit],
        enemies: list[BattleUnit],
        counts: Counter[str],
        logger: SimulationLogger,
    ) -> None:
        if counts.get("Phantom", 0) < 2:
            return
        candidates = self._living(enemies)
        if not candidates:
            return
        victim = self.rng.choice(candidates)
        epic_monster = victim.source_unit.get_shop_cost() == 0 and victim.stats.hp >= 2000
        victim.current_hp = max(100.0, victim.stats.hp * (2.0 / 3.0)) if epic_monster else min(victim.current_hp, 100.0)
        logger.replay(
            f"{victim.owner_id}:{victim.name} is Phantom-cursed",
            current_hp=round(victim.current_hp, 1),
        )

    def _apply_guardian_armor(
        self,
        team: list[BattleUnit],
        counts: Counter[str],
        logger: SimulationLogger,
    ) -> None:
        if counts.get("Guardian", 0) < 2:
            return
        guardians = [unit for unit in team if "Guardian" in unit.classes]
        for guardian in guardians:
            for ally in team:
                if ally is guardian:
                    continue
                if self._hex_distance(guardian.row, guardian.column, ally.row, ally.column) != 1:
                    continue
                ally.bonuses["armor"] = ally.bonuses.get("armor", 0.0) + 40.0
                self._refresh_stats(ally)
                logger.replay(
                    f"{guardian.owner_id}:{guardian.name} buffs adjacent ally",
                    target=ally.name,
                    effect="guardian",
                )

    def _apply_elementalist_golem(
        self,
        team: list[BattleUnit],
        enemies: list[BattleUnit],
        counts: Counter[str],
        logger: SimulationLogger,
    ) -> None:
        if counts.get("Elementalist", 0) < 3:
            return
        elementalists = [unit for unit in team if "Elementalist" in unit.classes]
        if not elementalists:
            return
        summoner = elementalists[0]
        destination = self._first_free_neighbor(summoner.row, summoner.column, team, enemies)
        if destination is None:
            return
        team.append(
            BattleUnit(
                unit_id=f"{summoner.unit_id}:golem",
                owner_id=summoner.owner_id,
                source_unit=summoner.source_unit,
                passive_key=None,
                name="Elemental Golem",
                current_hp=SUMMON_STATS["Elemental Golem"].hp,
                default_base_stats=SUMMON_STATS["Elemental Golem"],
                base_stats=SUMMON_STATS["Elemental Golem"],
                stats=SUMMON_STATS["Elemental Golem"],
                mana=0.0,
                next_attack_at=0.0,
                busy_until=0.0,
                next_move_at=0.0,
                traits=(),
                classes=(),
                row=destination[0],
                column=destination[1],
                is_summon=True,
            )
        )
        logger.replay(
            f"{summoner.owner_id}:{summoner.name} summons Elemental Golem",
            to=f"r{destination[0]}c{destination[1]}",
        )

    def _apply_start_of_combat_items(
        self,
        team: list[BattleUnit],
        enemies: list[BattleUnit],
        logger: SimulationLogger,
    ) -> None:
        for unit in team:
            if "Zeke's Herald" in unit.item_names:
                for ally in team:
                    if ally.row == unit.row:
                        ally.bonuses["attack_speed"] = ally.bonuses.get("attack_speed", 0.0) + 0.15
                        self._refresh_stats(ally)
            if "Locket of the Iron Solari" in unit.item_names:
                for ally in team:
                    if ally.row == unit.row and abs(ally.column - unit.column) <= 2:
                        ally.shield += 300.0
                        self._queue_action(
                            ally,
                            execute_at=8.0,
                            kind="expire_shield",
                            payload={"shield_amount": 300.0},
                        )
            if "Zephyr" in unit.item_names:
                target = self._farthest_enemy(unit, self._living(enemies))
                if target is None:
                    continue
                target.banished_until = max(target.banished_until, 6.0)
                target.immune_until = max(target.immune_until, 6.0)
                logger.replay(
                    f"{unit.owner_id}:{unit.name} banishes enemy",
                    target=target.name,
                    effect="zephyr",
                )

    def _queue_ranger_checks(self, team: list[BattleUnit], logger: SimulationLogger) -> None:
        for unit in team:
            if unit.ranger_proc_chance <= 0:
                continue
            self._queue_action(
                unit,
                execute_at=3.0,
                kind="ranger_check",
                payload={"next_check": 3.0},
            )
            logger.debug(
                f"{unit.owner_id}:{unit.name} queues Ranger cadence",
                chance=unit.ranger_proc_chance,
            )

    def _tick_units(
        self,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        for unit in sorted(
            self._living([*left_team, *right_team]),
            key=lambda candidate: (
                candidate.busy_until,
                candidate.next_attack_at,
                -candidate.stats.attack_speed,
                candidate.row,
                candidate.column,
            ),
        ):
            self._tick_unit(unit, left_team, right_team, now, logger)

    def _tick_unit(
        self,
        unit: BattleUnit,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        if not unit.is_alive:
            return
        if (
            unit.banished_until > now + EPSILON
            or unit.stunned_until > now + EPSILON
            or unit.busy_until > now + EPSILON
        ):
            return
        self._apply_tick_regeneration(unit, now)
        allies, enemies = self._team_context(unit, left_team, right_team)
        living_enemies = self._targetable(enemies, now)
        if not living_enemies:
            return

        default_target = self._nearest_enemy(unit, living_enemies)
        if default_target is None:
            return

        ability = unit.source_unit.champion_data.ability
        if ability is not None and unit.mana >= unit.stats.mana_max - EPSILON:
            self._start_cast(unit, allies, enemies, default_target, now, logger)
            return

        if self._hex_distance(unit.row, unit.column, default_target.row, default_target.column) <= unit.stats.attack_range:
            if unit.next_attack_at <= now + EPSILON and unit.disarmed_until <= now + EPSILON:
                self._start_basic_attack(unit, default_target, now, logger)
            return

        if unit.next_move_at <= now + EPSILON:
            self._move_toward(unit, default_target, left_team, right_team, now, logger)

    def _process_due_actions(
        self,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        for unit in [*left_team, *right_team]:
            if not unit.queued_actions:
                continue
            due = [
                action
                for action in unit.queued_actions
                if action.execute_at <= now + EPSILON
            ]
            if not due:
                continue
            unit.queued_actions = [
                action
                for action in unit.queued_actions
                if action.execute_at > now + EPSILON
            ]
            for action in sorted(due, key=lambda item: (item.execute_at, item.kind)):
                self._execute_action(unit, action, left_team, right_team, now, logger)

    def _execute_action(
        self,
        unit: BattleUnit,
        action: QueuedAction,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        if action.kind == "attack_hit":
            self._resolve_basic_attack(unit, action, left_team, right_team, now, logger)
            return
        if action.kind == "damage_cast":
            self._resolve_damage_cast(unit, action, left_team, right_team, now, logger)
            return
        if action.kind == "buff_cast":
            self._resolve_buff_cast(unit, action, left_team, right_team, now, logger)
            return
        if action.kind == "transform_cast":
            self._resolve_transform_cast(unit, action, left_team, right_team, now, logger)
            return
        if action.kind == "transform_pulse":
            self._resolve_transform_pulse(unit, action, left_team, right_team, now, logger)
            return
        if action.kind == "transform_end":
            self._resolve_transform_end(unit, action, left_team, right_team, now, logger)
            return
        if action.kind == "expire_buff":
            self._expire_buff(unit, action, now)
            return
        if action.kind == "expire_shield":
            self._expire_shield(unit, action)
            return
        if action.kind == "ranger_check":
            self._resolve_ranger_check(unit, action, now)
            return
        if action.kind == "burn_tick":
            self._resolve_burn_tick(unit, action, now, logger)

    def _start_basic_attack(
        self,
        attacker: BattleUnit,
        target: BattleUnit,
        now: float,
        logger: SimulationLogger,
    ) -> None:
        attack_period = self._attack_period(attacker)
        windup = self._attack_windup(attacker)
        attacker.next_attack_at = now + attack_period
        attacker.busy_until = max(attacker.busy_until, now + windup)
        self._queue_action(
            attacker,
            execute_at=now + windup,
            kind="attack_hit",
            payload={"target_id": target.unit_id},
        )
        logger.debug(
            f"{attacker.owner_id}:{attacker.name} starts attack",
            target=target.name,
            impact_at=round(now + windup, 3),
            next_attack_at=round(attacker.next_attack_at, 3),
        )

    def _resolve_basic_attack(
        self,
        attacker: BattleUnit,
        action: QueuedAction,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        if not attacker.is_alive or attacker.stunned_until > now + EPSILON:
            logger.debug(
                f"{attacker.owner_id}:{attacker.name} attack cancelled",
                reason="dead_or_stunned",
            )
            return
        target = self._find_unit(left_team, right_team, str(action.payload.get("target_id")))
        if target is None or not target.is_alive or target.banished_until > now + EPSILON:
            return

        if (
            not attacker.cannot_be_dodged
            and "Rapid Firecannon" not in attacker.item_names
            and self.rng.random() < max(0.0, min(0.75, target.stats.dodge_chance))
        ):
            logger.replay(
                f"{attacker.owner_id}:{attacker.name} misses",
                target=target.name,
            )
            if attacker.mana_lock_until <= now + EPSILON:
                attacker.mana = min(attacker.stats.mana_max, attacker.mana + attacker.stats.mana_on_attack / 2)
            return

        crit_multiplier = 1.0
        if self.rng.random() < attacker.stats.crit_chance:
            crit_multiplier = 1.5 + attacker.crit_damage_bonus
            if "Phantom Dancer" in target.item_names:
                crit_multiplier = 1.0
        raw_damage = attacker.stats.attack_damage * crit_multiplier + attacker.stats.on_hit_bonus_damage
        damage = self._apply_damage(
            attacker,
            target,
            raw_damage,
            "true" if attacker.void_true_damage else "physical",
            now=now,
            logger=logger,
            event_name=f"{attacker.owner_id}:{attacker.name} attacks",
        )
        if attacker.mana_lock_until <= now + EPSILON:
            attacker.mana = min(
                attacker.stats.mana_max,
                attacker.mana + attacker.stats.mana_on_attack + attacker.attack_mana_bonus_after_cast,
            )
        if attacker.stats.lifesteal > 0 and damage > 0:
            self._heal(attacker, damage * attacker.stats.lifesteal)
        if attacker.on_hit_heal > 0 and damage > 0:
            self._heal(attacker, attacker.on_hit_heal)
        self._apply_attack_item_effects(attacker, target, left_team, right_team, damage, now, logger)
        self._apply_attack_passives(attacker, target, damage, now, logger)

    def _start_cast(
        self,
        attacker: BattleUnit,
        allies: list[BattleUnit],
        enemies: list[BattleUnit],
        default_target: BattleUnit,
        now: float,
        logger: SimulationLogger,
    ) -> None:
        ability = attacker.source_unit.champion_data.ability
        if ability is None:
            return

        # Technical meaning:
        # - casting snapshots the intended target and schedules one or more
        #   future actions on the caster queue;
        # - the actual damage / buff is applied later when those queued actions
        #   fire, not at cast start.
        #
        # TFT meaning:
        # - the unit has started the spell animation/channel, but the spell can
        #   still fizzle if the champion dies or gets CC'd before the impact.
        payload = self._cast_payload(attacker, allies, enemies, default_target, ability)
        attacker.mana = 0.0
        if "Ionic Spark" in {item for enemy in enemies for item in enemy.item_names}:
            self._apply_ionic_spark(attacker, left_team=allies, right_team=enemies, now=now, logger=logger)

        if isinstance(ability, DamageAbility):
            self._queue_damage_casts(attacker, ability, payload, now)
            lock_duration = ability.cast_delay + ability.channel_duration
        elif isinstance(ability, BuffAbility):
            self._queue_action(
                attacker,
                execute_at=now + ability.cast_delay,
                kind="buff_cast",
                payload={"ability": ability, **payload},
            )
            lock_duration = ability.cast_delay + ability.channel_duration
        elif isinstance(ability, TransformAbility):
            self._queue_action(
                attacker,
                execute_at=now + ability.cast_delay,
                kind="transform_cast",
                payload={"ability": ability, **payload},
            )
            lock_duration = ability.cast_delay
        else:
            return

        if attacker.mana_refund_on_cast > 0:
            attacker.mana = min(attacker.stats.mana_max, attacker.mana + attacker.mana_refund_on_cast)
        attacker.mana_lock_until = max(attacker.mana_lock_until, now + lock_duration)
        attack_period = self._attack_period(attacker)
        attacker.busy_until = max(attacker.busy_until, now + max(lock_duration, attack_period / 2))
        logger.replay(
            f"{attacker.owner_id}:{attacker.name} starts {ability.name}",
            resolve_at=round(now + getattr(ability, "cast_delay", 0.25), 3),
        )

    def _queue_damage_casts(
        self,
        attacker: BattleUnit,
        ability: DamageAbility,
        payload: dict[str, object],
        now: float,
    ) -> None:
        if ability.tick_interval > 0 and ability.repeat_count > 1:
            per_tick = ability.amount / ability.repeat_count
            for wave_index in range(ability.repeat_count):
                self._queue_action(
                    attacker,
                    execute_at=now + ability.cast_delay + wave_index * ability.tick_interval,
                    kind="damage_cast",
                    payload={
                        "ability": ability,
                        "amount_override": per_tick,
                        "tick_index": wave_index,
                        **payload,
                    },
                )
            return
        self._queue_action(
            attacker,
            execute_at=now + ability.cast_delay,
            kind="damage_cast",
            payload={"ability": ability, **payload},
        )

    def _cast_payload(
        self,
        attacker: BattleUnit,
        allies: list[BattleUnit],
        enemies: list[BattleUnit],
        default_target: BattleUnit,
        ability: DamageAbility | BuffAbility | TransformAbility,
    ) -> dict[str, object]:
        primary = self._select_primary_target(attacker, allies, enemies, default_target, ability.target_rule)
        payload: dict[str, object] = {}
        if primary is not None:
            payload["target_id"] = primary.unit_id
            payload["target_row"] = primary.row
            payload["target_column"] = primary.column
        if isinstance(ability, DamageAbility) and ability.name == "Phantom Undertow" and primary is not None:
            start_row, start_column = attacker.row, attacker.column
            self._move_behind_target(attacker, primary, allies, enemies)
            payload["line_origin_row"] = start_row
            payload["line_origin_column"] = start_column
            payload["line_end_row"] = attacker.row
            payload["line_end_column"] = attacker.column
        return payload

    def _resolve_damage_cast(
        self,
        attacker: BattleUnit,
        action: QueuedAction,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        ability = action.payload.get("ability")
        if not isinstance(ability, DamageAbility):
            return
        if not attacker.is_alive or attacker.stunned_until > now + EPSILON:
            logger.debug(
                f"{attacker.owner_id}:{attacker.name} cast cancelled",
                ability=ability.name,
            )
            return

        _, enemies = self._team_context(attacker, left_team, right_team)
        primary = self._resolve_primary_from_payload(left_team, right_team, action.payload)
        victims = self._select_damage_targets(
            attacker,
            enemies,
            primary,
            ability,
            center_row=self._payload_int(action.payload, "target_row"),
            center_column=self._payload_int(action.payload, "target_column"),
            line_origin=self._payload_cell(action.payload, "line_origin_row", "line_origin_column"),
            line_end=self._payload_cell(action.payload, "line_end_row", "line_end_column"),
        )
        if ability.max_targets > 0:
            victims = victims[: ability.max_targets]
        if not victims:
            return

        amount = float(action.payload.get("amount_override", ability.amount))
        repeat_count = 1 if "amount_override" in action.payload else max(1, ability.repeat_count)
        total_heal = 0.0
        total_spell_damage = 0.0
        for _ in range(repeat_count):
            for victim in victims:
                if not victim.is_alive:
                    continue
                spell_amount = amount
                if ability.damage_type != "true":
                    spell_amount *= 1.0 + attacker.stats.spell_power
                if attacker.spell_can_crit and self.rng.random() < attacker.stats.crit_chance:
                    spell_amount *= 1.5 + attacker.crit_damage_bonus
                damage = self._apply_damage(
                    attacker,
                    victim,
                    spell_amount,
                    "true" if attacker.void_true_damage else ability.damage_type,
                    now=now,
                    logger=logger,
                    event_name=f"{attacker.owner_id}:{attacker.name} casts {ability.name}",
                )
                if damage > 0 and ability.stun_duration > 0:
                    victim.stunned_until = max(victim.stunned_until, now + ability.stun_duration)
                if damage > 0 and ability.mana_burn > 0:
                    victim.mana = max(0.0, victim.mana - ability.mana_burn)
                total_heal += damage * ability.heal_ratio
                total_spell_damage += damage
                if damage > 0 and attacker.burn_spell_ratio > 0:
                    self._apply_burn(
                        attacker,
                        victim,
                        ratio=attacker.burn_spell_ratio,
                        duration=10.0,
                        tick_count=5,
                        now=now,
                    )
                if damage > 0 and "Luden's Echo" in attacker.item_names:
                    self._apply_ludens_echo(attacker, victim, enemies, now, logger)
        if total_heal > 0:
            self._heal(attacker, total_heal)
        if attacker.spell_vamp > 0:
            self._heal(attacker, total_spell_damage * attacker.spell_vamp)

    def _resolve_buff_cast(
        self,
        attacker: BattleUnit,
        action: QueuedAction,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        ability = action.payload.get("ability")
        if not isinstance(ability, BuffAbility):
            return
        if not attacker.is_alive or attacker.stunned_until > now + EPSILON:
            logger.debug(
                f"{attacker.owner_id}:{attacker.name} buff cancelled",
                ability=ability.name,
            )
            return

        allies, enemies = self._team_context(attacker, left_team, right_team)
        default_target = self._resolve_primary_from_payload(left_team, right_team, action.payload)
        targets = self._select_buff_targets(attacker, allies, default_target, ability)
        if ability.max_targets > 0:
            targets = targets[: ability.max_targets]
        for target in targets:
            self._apply_buff(target, ability, now)
            if ability.heal_amount > 0:
                self._heal(target, ability.heal_amount)
            if ability.shield_amount > 0:
                target.shield += ability.shield_amount
                if ability.duration > 0:
                    self._queue_action(
                        target,
                        execute_at=now + ability.duration,
                        kind="expire_shield",
                        payload={"shield_amount": ability.shield_amount},
                    )
            if ability.damage_immunity:
                target.immune_until = max(target.immune_until, now + ability.duration)
            logger.replay(
                f"{attacker.owner_id}:{attacker.name} casts {ability.name}",
                target=target.name,
                effect="buff",
            )
            if ability.affects_enemies and ability.radius > 0:
                for enemy in self._units_in_radius(enemies, target.row, target.column, ability.radius):
                    enemy.stunned_until = max(enemy.stunned_until, now + ability.stun_duration)
                    logger.replay(
                        f"{attacker.owner_id}:{attacker.name} affects nearby enemies",
                        target=enemy.name,
                        effect=ability.name,
                    )

    def _resolve_transform_cast(
        self,
        attacker: BattleUnit,
        action: QueuedAction,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        ability = action.payload.get("ability")
        if not isinstance(ability, TransformAbility):
            return
        if not attacker.is_alive or attacker.stunned_until > now + EPSILON:
            logger.debug(
                f"{attacker.owner_id}:{attacker.name} transform cancelled",
                ability=ability.name,
            )
            return

        allies, enemies = self._team_context(attacker, left_team, right_team)
        primary = self._resolve_primary_from_payload(left_team, right_team, action.payload)
        if primary is not None and primary is not attacker:
            self._move_adjacent_to_target(attacker, primary, allies, enemies)

        previous_max_hp = attacker.stats.hp
        attacker.base_stats = ability.transformed_stats
        attacker.transformed_until = now + ability.transform_duration
        self._refresh_stats(attacker)
        if attacker.stats.hp > previous_max_hp:
            attacker.current_hp += attacker.stats.hp - previous_max_hp
        if attacker.shapeshifter_bonus_ratio > 0 and not attacker.shapeshift_triggered:
            bonus_hp = previous_max_hp * attacker.shapeshifter_bonus_ratio
            attacker.bonuses["hp"] = attacker.bonuses.get("hp", 0.0) + bonus_hp
            attacker.shapeshift_triggered = True
            self._refresh_stats(attacker)
            attacker.current_hp = min(attacker.stats.hp, attacker.current_hp + bonus_hp)
        logger.replay(
            f"{attacker.owner_id}:{attacker.name} transforms with {ability.name}",
            to=f"r{attacker.row}c{attacker.column}",
        )
        if attacker.name == "Elise":
            self._summon_spiderlings(attacker, left_team, right_team, logger)

        if ability.landing_damage > 0:
            landing_targets = self._units_in_radius(enemies, attacker.row, attacker.column, ability.landing_radius)
            for victim in landing_targets:
                damage = self._apply_damage(
                    attacker,
                    victim,
                    ability.landing_damage,
                    "magic",
                    now=now,
                    logger=logger,
                    event_name=f"{attacker.owner_id}:{attacker.name} lands with {ability.name}",
                )
                if damage > 0 and ability.landing_stun_duration > 0:
                    victim.stunned_until = max(victim.stunned_until, now + ability.landing_stun_duration)

        if ability.pulse_damage > 0 and ability.pulse_radius > 0 and ability.pulse_count > 0:
            pulse_interval = ability.pulse_interval or (ability.transform_duration / ability.pulse_count)
            for pulse_index in range(ability.pulse_count):
                self._queue_action(
                    attacker,
                    execute_at=now + pulse_interval * (pulse_index + 1),
                    kind="transform_pulse",
                    payload={"ability": ability},
                )

        self._queue_action(
            attacker,
            execute_at=attacker.transformed_until,
            kind="transform_end",
            payload={"ability": ability, "expected_end": attacker.transformed_until},
        )

    def _resolve_transform_pulse(
        self,
        attacker: BattleUnit,
        action: QueuedAction,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        ability = action.payload.get("ability")
        if not isinstance(ability, TransformAbility):
            return
        if not attacker.is_alive or attacker.stunned_until > now + EPSILON:
            return
        if attacker.transformed_until < now - EPSILON:
            return

        _, enemies = self._team_context(attacker, left_team, right_team)
        pulse_targets = self._units_in_radius(enemies, attacker.row, attacker.column, ability.pulse_radius)
        for victim in pulse_targets:
            damage = self._apply_damage(
                attacker,
                victim,
                ability.pulse_damage,
                "magic",
                now=now,
                logger=logger,
                event_name=f"{attacker.owner_id}:{attacker.name} drains with {ability.name}",
            )
            if damage > 0 and ability.pulse_heal_ratio > 0:
                self._heal(attacker, damage * ability.pulse_heal_ratio)

    def _resolve_transform_end(
        self,
        attacker: BattleUnit,
        action: QueuedAction,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        ability = action.payload.get("ability")
        expected_end = float(action.payload.get("expected_end", 0.0))
        if not isinstance(ability, TransformAbility):
            return
        if abs(attacker.transformed_until - expected_end) > EPSILON:
            return
        if attacker.is_alive and ability.final_burst_damage > 0 and ability.final_burst_radius > 0:
            _, enemies = self._team_context(attacker, left_team, right_team)
            burst_targets = self._units_in_radius(enemies, attacker.row, attacker.column, ability.final_burst_radius)
            for victim in burst_targets:
                self._apply_damage(
                    attacker,
                    victim,
                    ability.final_burst_damage,
                    "magic",
                    now=now,
                    logger=logger,
                    event_name=f"{attacker.owner_id}:{attacker.name} bursts with {ability.name}",
                )
        attacker.transformed_until = 0.0
        attacker.base_stats = attacker.default_base_stats
        self._refresh_stats(attacker)
        logger.debug(
            f"{attacker.owner_id}:{attacker.name} returns to base form",
            current_hp=round(attacker.current_hp, 1),
        )

    def _resolve_ranger_check(self, unit: BattleUnit, action: QueuedAction, now: float) -> None:
        if not unit.is_alive or unit.ranger_proc_chance <= 0:
            return
        if self.rng.random() <= unit.ranger_proc_chance:
            attack_speed_bonus = unit.base_stats.attack_speed
            unit.bonuses["attack_speed"] = unit.bonuses.get("attack_speed", 0.0) + attack_speed_bonus
            unit.ranger_active_until = now + 3.0
            self._refresh_stats(unit)
            self._queue_action(
                unit,
                execute_at=unit.ranger_active_until,
                kind="expire_buff",
                payload={"modifiers": {"attack_speed": attack_speed_bonus}, "expected_at": unit.ranger_active_until},
            )
        next_check = float(action.payload.get("next_check", now)) + 3.0
        self._queue_action(
            unit,
            execute_at=next_check,
            kind="ranger_check",
            payload={"next_check": next_check},
        )

    def _resolve_burn_tick(
        self,
        target: BattleUnit,
        action: QueuedAction,
        now: float,
        logger: SimulationLogger,
    ) -> None:
        attacker = action.payload.get("attacker")
        amount = float(action.payload.get("amount", 0.0))
        if not isinstance(attacker, BattleUnit) or amount <= 0:
            return
        if not target.is_alive:
            return
        self._apply_damage(
            attacker,
            target,
            amount,
            "true",
            now=now,
            logger=logger,
            event_name=f"{attacker.owner_id}:{attacker.name} burn ticks",
        )

    def _expire_buff(self, target: BattleUnit, action: QueuedAction, now: float) -> None:
        modifiers = action.payload.get("modifiers")
        if not isinstance(modifiers, dict):
            return
        if action.payload.get("expected_at") != now:
            # No-op: timestamps are only used for debugging today, but keeping the
            # payload allows later replay systems to inspect which buff expired.
            pass
        hp_before = target.stats.hp
        for key, value in modifiers.items():
            target.bonuses[key] = target.bonuses.get(key, 0.0) - float(value)
            if abs(target.bonuses[key]) <= EPSILON:
                target.bonuses.pop(key, None)
        self._refresh_stats(target)
        if target.stats.hp < hp_before:
            target.current_hp = min(target.current_hp, target.stats.hp)

    def _expire_shield(self, target: BattleUnit, action: QueuedAction) -> None:
        shield_amount = float(action.payload.get("shield_amount", 0.0))
        if shield_amount <= 0:
            return
        target.shield = max(0.0, target.shield - shield_amount)

    def _apply_attack_passives(
        self,
        attacker: BattleUnit,
        target: BattleUnit,
        damage: float,
        now: float,
        logger: SimulationLogger,
    ) -> None:
        if damage <= 0:
            return
        if attacker.passive_key != "silver_bolts":
            return
        # Technical meaning:
        # - the passive is tied to attack resolution, not to the cast system;
        # - stacks are stored on the attacker because they track "who was my last
        #   attacked target" and how many consecutive hits landed.
        #
        # TFT meaning:
        # - Vayne only procs Silver Bolts after three consecutive autos on the
        #   same enemy; swapping target resets the stack.
        if attacker.silver_bolts_target_id != target.unit_id:
            attacker.silver_bolts_target_id = target.unit_id
            attacker.silver_bolts_stacks = 0
        attacker.silver_bolts_stacks += 1
        if attacker.silver_bolts_stacks < 3:
            return
        attacker.silver_bolts_stacks = 0
        bonus_true_damage = target.stats.hp * 0.08
        self._apply_damage(
            attacker,
            target,
            bonus_true_damage,
            "true",
            now=now,
            logger=logger,
            event_name=f"{attacker.owner_id}:{attacker.name} triggers Silver Bolts",
        )

    def _apply_attack_item_effects(
        self,
        attacker: BattleUnit,
        target: BattleUnit,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        damage: float,
        now: float,
        logger: SimulationLogger,
    ) -> None:
        if damage <= 0:
            return
        attacker.statikk_counter += 1
        if attacker.guinsoo_attack_speed_gain > 0:
            attacker.bonuses["attack_speed"] = attacker.bonuses.get("attack_speed", 0.0) + attacker.guinsoo_attack_speed_gain
            self._refresh_stats(attacker)
        if attacker.wild_fury_enabled and attacker.wild_fury_stacks < attacker.wild_fury_cap:
            attacker.wild_fury_stacks += 1
            attacker.bonuses["attack_speed"] = attacker.bonuses.get("attack_speed", 0.0) + 0.10
            self._refresh_stats(attacker)
        if attacker.glacial_stun_chance > 0 and self.rng.random() <= attacker.glacial_stun_chance:
            target.stunned_until = max(target.stunned_until, now + 1.5)
        if attacker.demon_mana_burn_chance > 0 and self.rng.random() <= attacker.demon_mana_burn_chance:
            target.mana = max(0.0, target.mana - 20.0)
            attacker.mana = min(attacker.stats.mana_max, attacker.mana + attacker.demon_mana_restore)
        if attacker.hush_chance > 0 and self.rng.random() <= attacker.hush_chance:
            target.mana_lock_until = max(target.mana_lock_until, now + 4.0)
        if attacker.sword_breaker_chance > 0 and self.rng.random() <= attacker.sword_breaker_chance:
            target.disarmed_until = max(target.disarmed_until, now + 3.0)
        if attacker.burn_attack_ratio > 0:
            self._apply_burn(attacker, target, ratio=attacker.burn_attack_ratio, duration=10.0, tick_count=5, now=now)
        if "Giant Slayer" in attacker.item_names:
            self._apply_damage(
                attacker,
                target,
                target.stats.hp * 0.05,
                "true",
                now=now,
                logger=logger,
                event_name=f"{attacker.owner_id}:{attacker.name} triggers Giant Slayer",
            )
        if "Titanic Hydra" in attacker.item_names:
            _, enemies = self._team_context(attacker, left_team, right_team)
            for victim in self._units_in_radius(enemies, target.row, target.column, 1.0):
                if victim is target:
                    continue
                self._apply_damage(
                    attacker,
                    victim,
                    attacker.stats.hp * 0.03,
                    "physical",
                    now=now,
                    logger=logger,
                    event_name=f"{attacker.owner_id}:{attacker.name} splashes Titanic Hydra",
                )
        if attacker.statikk_targets > 0 and attacker.statikk_counter % 3 == 0:
            _, enemies = self._team_context(attacker, left_team, right_team)
            victims = [unit for unit in self._living(enemies) if unit is not target][: attacker.statikk_targets]
            for victim in victims:
                self._apply_damage(
                    attacker,
                    victim,
                    attacker.statikk_damage,
                    "magic",
                    now=now,
                    logger=logger,
                    event_name=f"{attacker.owner_id}:{attacker.name} triggers Statikk Shiv",
                )
        if attacker.runaans_ratio > 0:
            _, enemies = self._team_context(attacker, left_team, right_team)
            bonus_target = next((unit for unit in self._living(enemies) if unit is not target), None)
            if bonus_target is not None:
                self._apply_damage(
                    attacker,
                    bonus_target,
                    attacker.stats.attack_damage * attacker.runaans_ratio,
                    "physical",
                    now=now,
                    logger=logger,
                    event_name=f"{attacker.owner_id}:{attacker.name} fires Runaan's bolt",
                )
        if attacker.blademaster_extra_attacks > 0 and self.rng.random() <= 0.45:
            for _ in range(attacker.blademaster_extra_attacks):
                self._perform_bonus_attack(attacker, target, now, logger)
        if attacker.gunslinger_extra_targets > 0 and self.rng.random() <= 0.50:
            _, enemies = self._team_context(attacker, left_team, right_team)
            extra_targets = [
                enemy
                for enemy in self._living(enemies)
                if enemy is not target and self._hex_distance(attacker.row, attacker.column, enemy.row, enemy.column) <= attacker.stats.attack_range
            ][: attacker.gunslinger_extra_targets]
            for bonus_target in extra_targets:
                self._perform_bonus_attack(attacker, bonus_target, now, logger)
        if attacker.redemption_heal_amount > 0 and not attacker.redemption_used and attacker.current_hp / max(1.0, attacker.stats.hp) <= 0.30:
            attacker.redemption_used = True
            allies, _ = self._team_context(attacker, left_team, right_team)
            for ally in self._units_in_radius(allies, attacker.row, attacker.column, 2.0):
                self._heal(ally, attacker.redemption_heal_amount)

    def _perform_bonus_attack(
        self,
        attacker: BattleUnit,
        target: BattleUnit,
        now: float,
        logger: SimulationLogger,
    ) -> None:
        if not attacker.is_alive or not target.is_alive:
            return
        raw_damage = attacker.stats.attack_damage + attacker.stats.on_hit_bonus_damage
        damage = self._apply_damage(
            attacker,
            target,
            raw_damage,
            "true" if attacker.void_true_damage else "physical",
            now=now,
            logger=logger,
            event_name=f"{attacker.owner_id}:{attacker.name} bonus-attacks",
        )
        if attacker.mana_lock_until <= now + EPSILON:
            attacker.mana = min(
                attacker.stats.mana_max,
                attacker.mana + attacker.stats.mana_on_attack + attacker.attack_mana_bonus_after_cast,
            )
        if attacker.stats.lifesteal > 0 and damage > 0:
            self._heal(attacker, damage * attacker.stats.lifesteal)

    def _apply_damage(
        self,
        attacker: BattleUnit,
        target: BattleUnit,
        raw_amount: float,
        damage_type: str,
        *,
        now: float,
        logger: SimulationLogger,
        event_name: str,
    ) -> float:
        if not target.is_alive or target.immune_until > now or target.banished_until > now:
            return 0.0
        if damage_type == "physical":
            amount = max(5.0, raw_amount * 100.0 / (100.0 + max(-50.0, target.stats.armor)))
        elif damage_type == "true":
            amount = raw_amount
        else:
            amount = max(
                5.0,
                raw_amount * 100.0 / (100.0 + max(-50.0, target.stats.magic_resistance)),
            )
            amount *= target.magic_damage_taken_multiplier
        amount *= attacker.damage_multiplier
        amount = max(0.0, amount - target.flat_damage_reduction)

        if target.shield > 0:
            absorbed = min(target.shield, amount)
            target.shield -= absorbed
            amount -= absorbed
        if amount <= 0:
            return 0.0

        target_was_alive = target.current_hp > 0
        target.current_hp -= amount
        logger.replay(
            event_name,
            target=target.name,
            damage=round(amount, 1),
            time=round(now, 3),
        )
        if target_was_alive and target.current_hp <= 0:
            if target.revive_hp > 0 and not target.revived_once:
                target.revived_once = True
                target.current_hp = min(target.stats.hp, target.revive_hp)
                target.stunned_until = max(target.stunned_until, now + 2.0)
                logger.replay(
                    f"{target.owner_id}:{target.name} revives",
                    health=round(target.current_hp, 1),
                    time=round(now, 3),
                )
                return amount
            logger.replay(
                f"{target.owner_id}:{target.name} dies",
                killer=attacker.name,
                time=round(now, 3),
            )
        if damage_type == "physical" and "Thornmail" in target.item_names and attacker.is_alive:
            reflected = max(0.0, raw_amount - amount)
            if reflected > 0:
                self._apply_damage(
                    target,
                    attacker,
                    reflected,
                    "true",
                    now=now,
                    logger=logger,
                    event_name=f"{target.owner_id}:{target.name} reflects Thornmail",
                )
        return amount

    def _apply_buff(self, target: BattleUnit, ability: BuffAbility, now: float) -> None:
        hp_before = target.stats.hp
        for key, value in ability.stat_modifiers.items():
            target.bonuses[key] = target.bonuses.get(key, 0.0) + value
        self._refresh_stats(target)
        if target.stats.hp > hp_before:
            target.current_hp += target.stats.hp - hp_before
        if ability.duration > 0 and ability.stat_modifiers:
            self._queue_action(
                target,
                execute_at=now + ability.duration,
                kind="expire_buff",
                payload={
                    "modifiers": dict(ability.stat_modifiers),
                    "expected_at": now + ability.duration,
                },
            )

    def _refresh_stats(self, target: BattleUnit) -> None:
        target.stats = target.base_stats.with_bonus(target.bonuses)
        target.current_hp = min(target.current_hp, target.stats.hp)

    def _heal(self, target: BattleUnit, amount: float) -> None:
        if amount <= 0:
            return
        target.current_hp = min(target.stats.hp, target.current_hp + amount)

    def _apply_tick_regeneration(self, unit: BattleUnit, now: float) -> None:
        if unit.warmog_heal_ratio_per_second <= 0:
            return
        self._heal(unit, unit.stats.hp * unit.warmog_heal_ratio_per_second * self.tick_seconds)

    def _apply_ionic_spark(
        self,
        caster: BattleUnit,
        *,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        spark_holders = [enemy for enemy in self._living(right_team) if "Ionic Spark" in enemy.item_names]
        for holder in spark_holders:
            self._apply_damage(
                holder,
                caster,
                125.0,
                "magic",
                now=now,
                logger=logger,
                event_name=f"{holder.owner_id}:{holder.name} triggers Ionic Spark",
            )

    def _apply_ludens_echo(
        self,
        attacker: BattleUnit,
        primary: BattleUnit,
        enemies: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        splash_targets = [
            unit
            for unit in self._units_in_radius(enemies, primary.row, primary.column, 2.0)
            if unit is not primary
        ][:3]
        for victim in splash_targets:
            self._apply_damage(
                attacker,
                victim,
                180.0,
                "magic",
                now=now,
                logger=logger,
                event_name=f"{attacker.owner_id}:{attacker.name} splashes Luden's Echo",
            )

    def _apply_burn(
        self,
        attacker: BattleUnit,
        target: BattleUnit,
        *,
        ratio: float,
        duration: float,
        tick_count: int,
        now: float,
    ) -> None:
        if ratio <= 0 or tick_count <= 0:
            return
        per_tick = target.stats.hp * ratio / tick_count
        target.healing_disabled_until = max(target.healing_disabled_until, now + duration)
        tick_interval = duration / tick_count
        for tick_index in range(tick_count):
            self._queue_action(
                target,
                execute_at=now + tick_interval * (tick_index + 1),
                kind="burn_tick",
                payload={"attacker": attacker, "amount": per_tick},
            )

    def _summon_spiderlings(
        self,
        attacker: BattleUnit,
        allies: list[BattleUnit],
        enemies: list[BattleUnit],
        logger: SimulationLogger,
    ) -> None:
        summon_count = {1: 1, 2: 2, 3: 4}.get(attacker.source_unit.star_level, 1)
        occupied = self._occupied_positions(allies, enemies)
        spawned = 0
        for neighbor in self._neighbors(attacker.row, attacker.column):
            if neighbor in occupied:
                continue
            allies.append(
                BattleUnit(
                    unit_id=f"{attacker.unit_id}:spider:{spawned}",
                    owner_id=attacker.owner_id,
                    source_unit=attacker.source_unit,
                    passive_key=None,
                    name="Spiderling",
                    current_hp=SUMMON_STATS["Spiderling"].hp,
                    default_base_stats=SUMMON_STATS["Spiderling"],
                    base_stats=SUMMON_STATS["Spiderling"],
                    stats=SUMMON_STATS["Spiderling"],
                    mana=0.0,
                    next_attack_at=0.0,
                    busy_until=0.0,
                    next_move_at=0.0,
                    traits=("Demon",) if "Demon" in attacker.traits else (),
                    classes=(),
                    row=neighbor[0],
                    column=neighbor[1],
                    is_summon=True,
                )
            )
            spawned += 1
            if spawned >= summon_count:
                break
        if spawned > 0:
            logger.replay(
                f"{attacker.owner_id}:{attacker.name} summons Spiderlings",
                count=spawned,
            )

    def _select_damage_targets(
        self,
        attacker: BattleUnit,
        enemies: list[BattleUnit],
        primary: BattleUnit | None,
        ability: DamageAbility,
        *,
        center_row: int | None = None,
        center_column: int | None = None,
        line_origin: tuple[int, int] | None = None,
        line_end: tuple[int, int] | None = None,
    ) -> list[BattleUnit]:
        living_enemies = self._living(enemies)
        if not living_enemies:
            return []
        if ability.shape == "radius":
            if ability.center_rule == "self" or (center_row is None or center_column is None):
                center = attacker
                return self._units_in_radius(living_enemies, center.row, center.column, ability.radius)
            return self._units_in_radius(living_enemies, center_row, center_column, ability.radius)
        if ability.shape == "line":
            if line_origin is not None and line_end is not None:
                return [
                    unit
                    for unit in living_enemies
                    if self._line_hits_between(
                        line_origin[0],
                        line_origin[1],
                        line_end[0],
                        line_end[1],
                        unit,
                        ability.length,
                        ability.width,
                    )
                ]
            if center_row is None or center_column is None:
                return []
            return [
                unit
                for unit in living_enemies
                if self._line_hits_between(
                    attacker.row,
                    attacker.column,
                    center_row,
                    center_column,
                    unit,
                    ability.length,
                    ability.width,
                )
            ]
        if ability.shape == "chain" and primary is not None:
            return self._chain_targets(primary, living_enemies, ability.bounce_count, ability.bounce_range)
        if ability.shape == "global":
            ordered = sorted(living_enemies, key=lambda unit: (unit.current_hp, unit.row, unit.column))
            if ability.max_targets > 0:
                return ordered[: ability.max_targets]
            return ordered
        return [primary] if primary is not None else []

    def _select_buff_targets(
        self,
        attacker: BattleUnit,
        allies: list[BattleUnit],
        default_target: BattleUnit | None,
        ability: BuffAbility,
    ) -> list[BattleUnit]:
        living_allies = self._living(allies)
        primary = self._select_primary_target(attacker, living_allies, [], default_target, ability.target_rule)
        if ability.shape == "radius":
            center = attacker if ability.center_rule == "self" or primary is None else primary
            targets = self._units_in_radius(living_allies, center.row, center.column, ability.radius)
            return targets or ([primary] if primary is not None else [attacker])
        return [primary] if primary is not None else [attacker]

    def _select_primary_target(
        self,
        attacker: BattleUnit,
        allies: list[BattleUnit],
        enemies: list[BattleUnit],
        default_target: BattleUnit | None,
        target_rule: str,
    ) -> BattleUnit | None:
        living_allies = self._living(allies)
        living_enemies = self._living(enemies)
        if target_rule == "self":
            return attacker
        if target_rule == "nearest_enemy":
            return default_target or self._nearest_enemy(attacker, living_enemies)
        if target_rule == "farthest_enemy":
            return self._farthest_enemy(attacker, living_enemies)
        if target_rule in {"lowest_hp", "lowest_hp_enemy"}:
            return min(living_enemies, key=lambda unit: unit.current_hp, default=None)
        if target_rule == "lowest_hp_ally":
            return min(living_allies, key=lambda unit: unit.current_hp / max(1.0, unit.stats.hp), default=None)
        if target_rule == "self_or_lowest_hp_ally":
            if attacker.current_hp / max(1.0, attacker.stats.hp) <= 0.5:
                return attacker
            return min(living_allies, key=lambda unit: unit.current_hp / max(1.0, unit.stats.hp), default=attacker)
        if target_rule == "nearest_enemy_cluster":
            return self._largest_enemy_cluster(living_enemies, radius=2.0)
        return default_target

    def _largest_enemy_cluster(
        self,
        enemies: list[BattleUnit],
        *,
        radius: float,
    ) -> BattleUnit | None:
        if not enemies:
            return None
        return max(
            enemies,
            key=lambda unit: (
                len(self._units_in_radius(enemies, unit.row, unit.column, radius)),
                -unit.current_hp,
            ),
        )

    def _move_adjacent_to_target(
        self,
        attacker: BattleUnit,
        target: BattleUnit,
        allies: list[BattleUnit],
        enemies: list[BattleUnit],
    ) -> None:
        occupied = self._occupied_positions(allies, enemies, exclude=attacker)
        candidates = [
            cell
            for cell in self._neighbors(target.row, target.column)
            if cell not in occupied
        ]
        if not candidates:
            return
        best = min(
            candidates,
            key=lambda cell: self._hex_distance(attacker.row, attacker.column, cell[0], cell[1]),
        )
        attacker.row, attacker.column = best

    def _move_behind_target(
        self,
        attacker: BattleUnit,
        target: BattleUnit,
        allies: list[BattleUnit],
        enemies: list[BattleUnit],
    ) -> None:
        occupied = self._occupied_positions(allies, enemies, exclude=attacker)
        row_direction = 1 if attacker.row < target.row else -1
        preferred = (max(0, min(self.arena_rows - 1, target.row + row_direction)), target.column)
        if preferred not in occupied:
            attacker.row, attacker.column = preferred
            return
        self._move_adjacent_to_target(attacker, target, allies, enemies)

    def _move_toward(
        self,
        attacker: BattleUnit,
        target: BattleUnit,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        now: float,
        logger: SimulationLogger,
    ) -> None:
        occupied = self._occupied_positions(left_team, right_team, exclude=attacker)
        attacker.next_move_at = now + self.move_step_seconds
        path = self._shortest_path_toward(attacker, target, occupied)
        if not path:
            return
        best_cell = path[0]
        attacker.row, attacker.column = best_cell
        logger.replay(
            f"{attacker.owner_id}:{attacker.name} moves",
            to=f"r{attacker.row}c{attacker.column}",
            time=round(now, 3),
        )

    @staticmethod
    def _living(team: list[BattleUnit]) -> list[BattleUnit]:
        return [unit for unit in team if unit.is_alive]

    @staticmethod
    def _targetable(team: list[BattleUnit], now: float) -> list[BattleUnit]:
        return [
            unit
            for unit in team
            if unit.is_alive and unit.banished_until <= now + EPSILON
        ]

    def _shortest_path_toward(
        self,
        attacker: BattleUnit,
        target: BattleUnit,
        occupied: set[tuple[int, int]],
    ) -> list[tuple[int, int]]:
        start = (attacker.row, attacker.column)
        frontier = [start]
        parents: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
        goal: tuple[int, int] | None = None
        while frontier:
            current = frontier.pop(0)
            if self._hex_distance(current[0], current[1], target.row, target.column) <= attacker.stats.attack_range:
                goal = current
                break
            for neighbor in self._neighbors(current[0], current[1]):
                if neighbor in parents or neighbor in occupied:
                    continue
                parents[neighbor] = current
                frontier.append(neighbor)
        if goal is None:
            return []
        path: list[tuple[int, int]] = []
        cursor = goal
        while cursor is not None and cursor != start:
            path.append(cursor)
            cursor = parents[cursor]
        path.reverse()
        return path

    def _first_free_neighbor(
        self,
        row: int,
        column: int,
        team: list[BattleUnit],
        enemies: list[BattleUnit],
    ) -> tuple[int, int] | None:
        occupied = self._occupied_positions(team, enemies)
        for cell in self._neighbors(row, column):
            if cell not in occupied:
                return cell
        return None

    def _nearest_enemy(
        self,
        attacker: BattleUnit,
        enemies: list[BattleUnit],
    ) -> BattleUnit | None:
        if not enemies:
            return None
        return min(
            enemies,
            key=lambda unit: (
                self._hex_distance(attacker.row, attacker.column, unit.row, unit.column),
                unit.current_hp,
                unit.next_attack_at,
            ),
        )

    def _farthest_enemy(
        self,
        attacker: BattleUnit,
        enemies: list[BattleUnit],
    ) -> BattleUnit | None:
        if not enemies:
            return None
        return max(
            enemies,
            key=lambda unit: (
                self._hex_distance(attacker.row, attacker.column, unit.row, unit.column),
                unit.row,
            ),
        )

    def _occupied_positions(
        self,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        *,
        exclude: BattleUnit | None = None,
    ) -> set[tuple[int, int]]:
        occupied: set[tuple[int, int]] = set()
        for unit in [*self._living(left_team), *self._living(right_team)]:
            if exclude is not None and unit is exclude:
                continue
            occupied.add((unit.row, unit.column))
        return occupied

    def _neighbors(self, row: int, column: int) -> list[tuple[int, int]]:
        # Technical meaning:
        # - the arena is represented as a mirrored odd-r hex grid;
        # - pathing moves one hex at a time to a free neighbor.
        #
        # TFT meaning:
        # - melee pieces walk into range instead of hitting through units;
        # - zone spells can be measured in "hexes" directly on the same board.
        if row % 2 == 0:
            offsets = [(-1, -1), (-1, 0), (0, -1), (0, 1), (1, -1), (1, 0)]
        else:
            offsets = [(-1, 0), (-1, 1), (0, -1), (0, 1), (1, 0), (1, 1)]
        neighbors: list[tuple[int, int]] = []
        for delta_row, delta_column in offsets:
            next_row = row + delta_row
            next_column = column + delta_column
            if 0 <= next_row < self.arena_rows and 0 <= next_column < self.board_columns:
                neighbors.append((next_row, next_column))
        return neighbors

    def _units_in_radius(
        self,
        units: list[BattleUnit],
        row: int,
        column: int,
        radius: float,
    ) -> list[BattleUnit]:
        return [
            unit
            for unit in self._living(units)
            if self._hex_distance(row, column, unit.row, unit.column) <= radius
        ]

    def _chain_targets(
        self,
        first_target: BattleUnit,
        enemies: list[BattleUnit],
        bounce_count: int,
        bounce_range: float,
    ) -> list[BattleUnit]:
        ordered = [first_target]
        remaining = [unit for unit in enemies if unit is not first_target]
        current = first_target
        for _ in range(max(0, bounce_count - 1)):
            in_range = [
                unit
                for unit in remaining
                if self._hex_distance(current.row, current.column, unit.row, unit.column) <= bounce_range
            ]
            if not in_range:
                break
            current = min(
                in_range,
                key=lambda unit: self._hex_distance(current.row, current.column, unit.row, unit.column),
            )
            ordered.append(current)
            remaining.remove(current)
        return ordered

    def _line_hits_between(
        self,
        start_row: int,
        start_column: int,
        end_row: int,
        end_column: int,
        candidate: BattleUnit,
        length: float,
        width: float,
    ) -> bool:
        path_length = self._hex_distance(start_row, start_column, end_row, end_column)
        max_length = length if length > 0 else path_length
        candidate_distance = self._hex_distance(start_row, start_column, candidate.row, candidate.column)
        if candidate_distance > max_length:
            return False
        detour = (
            candidate_distance
            + self._hex_distance(candidate.row, candidate.column, end_row, end_column)
            - path_length
        )
        return detour <= max(1.0, width * 2)

    def _best_backline_drop_cell(
        self,
        unit: BattleUnit,
        target: BattleUnit,
        team: list[BattleUnit],
        enemies: list[BattleUnit],
    ) -> tuple[int, int] | None:
        occupied = self._occupied_positions(team, enemies, exclude=unit)
        if target.row >= self.board_rows:
            preferred_rows = (self.arena_rows - 1, self.arena_rows - 2)
        else:
            preferred_rows = (0, 1)
        candidates = [
            (row, column)
            for row in preferred_rows
            for column in range(self.board_columns)
            if (row, column) not in occupied
        ]
        if not candidates:
            enemy_half = range(self.board_rows, self.arena_rows) if target.row >= self.board_rows else range(0, self.board_rows)
            candidates = [
                (row, column)
                for row in enemy_half
                for column in range(self.board_columns)
                if (row, column) not in occupied
            ]
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda cell: (
                self._hex_distance(cell[0], cell[1], target.row, target.column),
                abs(cell[1] - target.column),
            ),
        )

    def _hex_distance(
        self,
        left_row: int,
        left_column: int,
        right_row: int,
        right_column: int,
    ) -> int:
        left_q, left_r = self._to_axial(left_row, left_column)
        right_q, right_r = self._to_axial(right_row, right_column)
        delta_q = left_q - right_q
        delta_r = left_r - right_r
        return (abs(delta_q) + abs(delta_r) + abs(delta_q + delta_r)) // 2

    @staticmethod
    def _to_axial(row: int, column: int) -> tuple[int, int]:
        axial_q = column - (row - (row & 1)) // 2
        axial_r = row
        return axial_q, axial_r

    @staticmethod
    def _is_backline_diver(unit: BattleUnit) -> bool:
        return "Assassin" in unit.classes or "Wolf" in unit.name

    def _loss_damage(self, round_label: str, surviving_units: int) -> int:
        actual_rules = self.rules.get("actual_rules", {})
        player_damage = actual_rules.get("player_damage", {})
        base_by_stage = {
            int(stage): int(amount)
            for stage, amount in player_damage.get("base_by_stage", {}).items()
        }
        survivor_damage = int(player_damage.get("surviving_unit_damage", 1))
        stage = int(str(round_label).split("-", maxsplit=1)[0])
        if stage in base_by_stage:
            return base_by_stage[stage] + surviving_units * survivor_damage
        base = int(self.rules.get("round_damage_base", 2))
        every = int(self.rules.get("round_damage_increase_every", 4))
        return base + stage // every + surviving_units

    def _queue_action(
        self,
        unit: BattleUnit,
        *,
        execute_at: float,
        kind: str,
        payload: dict[str, object] | None = None,
    ) -> None:
        unit.queued_actions.append(
            QueuedAction(
                execute_at=round(execute_at, 6),
                kind=kind,
                payload=payload or {},
            )
        )

    def _team_context(
        self,
        unit: BattleUnit,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
    ) -> tuple[list[BattleUnit], list[BattleUnit]]:
        if left_team and unit.owner_id == left_team[0].owner_id:
            return left_team, right_team
        return right_team, left_team

    def _find_unit(
        self,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        unit_id: str | None,
    ) -> BattleUnit | None:
        if unit_id is None:
            return None
        for unit in [*left_team, *right_team]:
            if unit.unit_id == unit_id:
                return unit
        return None

    def _resolve_primary_from_payload(
        self,
        left_team: list[BattleUnit],
        right_team: list[BattleUnit],
        payload: dict[str, object],
    ) -> BattleUnit | None:
        target_id = payload.get("target_id")
        if not isinstance(target_id, str):
            return None
        target = self._find_unit(left_team, right_team, target_id)
        if target is None or not target.is_alive:
            return None
        return target

    @staticmethod
    def _payload_int(payload: dict[str, object], key: str) -> int | None:
        value = payload.get(key)
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
        return None

    def _payload_cell(
        self,
        payload: dict[str, object],
        row_key: str,
        column_key: str,
    ) -> tuple[int, int] | None:
        row = self._payload_int(payload, row_key)
        column = self._payload_int(payload, column_key)
        if row is None or column is None:
            return None
        return row, column

    def _attack_period(self, attacker: BattleUnit) -> float:
        return 1.0 / max(0.35, attacker.stats.attack_speed)

    def _attack_windup(self, attacker: BattleUnit) -> float:
        return max(0.1, self._attack_period(attacker) * self.attack_windup_ratio)
