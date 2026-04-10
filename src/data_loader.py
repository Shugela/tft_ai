from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.abilities.ability import Ability
from src.abilities.buff_ability import BuffAbility
from src.abilities.set1_passive_overrides import SET1_PASSIVE_KEYS
from src.abilities.damage_ability import DamageAbility
from src.abilities.set1_spell_overrides import SET1_SPELL_OVERRIDES
from src.abilities.summon_ability import SummonAbility
from src.abilities.transform_ability import TransformAbility
from src.entities.champion_unit import ChampionTemplate
from src.entities.unit import BaseStats
from src.items.item import Item
from src.items.proc_item import ProcItem
from src.items.stat_item import StatItem
from src.traits.class_trait import ClassTrait
from src.traits.origin_trait import OriginTrait
from src.traits.trait import Trait, TraitTier


@dataclass(frozen=True, slots=True)
class SetData:
    champions: dict[str, ChampionTemplate]
    traits: dict[str, Trait]
    items: dict[str, Item]
    shop_odds: dict[int, dict[int, float]]
    rules: dict[str, Any]


def load_set_data(set_root: str | Path) -> SetData:
    root = Path(set_root)
    champions_payload = _read_json(root / "champions.json")
    traits_payload = _read_json(root / "traits.json")
    items_payload = _read_json(root / "items.json")
    shop_odds_payload = _read_json(root / "shop_odds.json")
    rules_payload = _read_json(root / "rules.json")
    filters = rules_payload.get("data_filters", {})
    champion_exclusions = {str(name) for name in filters.get("exclude_champions", [])}
    item_exclusions = {str(name) for name in filters.get("exclude_items", [])}
    trait_exclusions = {str(name) for name in filters.get("exclude_traits", [])}
    if champion_exclusions:
        champions_payload = [
            payload for payload in champions_payload
            if payload["name"] not in champion_exclusions
        ]
    active_champions = {payload["name"] for payload in champions_payload}
    if trait_exclusions or champion_exclusions:
        filtered_traits: list[dict[str, Any]] = []
        for payload in traits_payload:
            if payload["name"] in trait_exclusions:
                continue
            payload = dict(payload)
            champions = [name for name in payload.get("champions", []) if name in active_champions]
            payload["champions"] = champions
            if champions:
                filtered_traits.append(payload)
        traits_payload = filtered_traits
    if item_exclusions:
        items_payload = [
            payload for payload in items_payload
            if payload["name"] not in item_exclusions
        ]
    champions = {
        payload["name"]: _parse_champion(payload) for payload in champions_payload
    }
    traits = {payload["name"]: _parse_trait(payload) for payload in traits_payload}
    items = {payload["name"]: _parse_item(payload) for payload in items_payload}
    shop_odds = {
        int(level): {int(cost): float(weight) for cost, weight in odds.items()}
        for level, odds in shop_odds_payload.items()
    }
    return SetData(
        champions=champions,
        traits=traits,
        items=items,
        shop_odds=shop_odds,
        rules=rules_payload,
    )


def _read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _parse_champion(payload: dict[str, Any]) -> ChampionTemplate:
    stats_payload = payload["stats"]
    stats = BaseStats(
        hp=float(stats_payload["hp"]),
        attack_damage=float(stats_payload["attack_damage"]),
        attack_speed=float(stats_payload["attack_speed"]),
        armor=float(stats_payload["armor"]),
        attack_range=int(stats_payload.get("attack_range", 1)),
        magic_resistance=float(stats_payload.get("magic_resistance", 20.0)),
        mana_max=float(stats_payload.get("mana_max", 100.0)),
        mana_start=float(stats_payload.get("mana_start", 0.0)),
        mana_on_attack=float(stats_payload.get("mana_on_attack", 10.0)),
        spell_power=float(stats_payload.get("spell_power", 0.0)),
        lifesteal=float(stats_payload.get("lifesteal", 0.0)),
        crit_chance=float(stats_payload.get("crit_chance", 0.0)),
        dodge_chance=float(stats_payload.get("dodge_chance", 0.0)),
        on_hit_bonus_damage=float(stats_payload.get("on_hit_bonus_damage", 0.0)),
    )
    ability_payload = payload.get("ability")
    override = SET1_SPELL_OVERRIDES.get(payload["name"])
    if override:
        merged = dict(ability_payload or {})
        merged.update(override)
        ability_payload = merged
    return ChampionTemplate(
        name=payload["name"],
        cost=int(payload["cost"]),
        origin_traits=tuple(payload.get("origin_traits", [])),
        class_traits=tuple(payload.get("class_traits", [])),
        stats=stats,
        ability=_parse_ability(ability_payload, base_stats=stats),
        passive_key=SET1_PASSIVE_KEYS.get(payload["name"]),
    )


def _parse_ability(payload: dict[str, Any] | None, *, base_stats: BaseStats | None = None) -> Ability | None:
    if not payload:
        return None
    common = {
        "name": payload["name"],
        "mana_cost": int(payload.get("mana_cost", 100)),
        "target_rule": payload.get("target_rule", "lowest_hp"),
        "kind": payload["kind"],
    }
    kind = payload["kind"]
    if kind == "damage":
        return DamageAbility(
            amount=float(payload["amount"]),
            damage_type=str(payload.get("damage_type", "magic")),
            radius=float(payload.get("radius", 0.0)),
            shape=str(payload.get("shape", "single")),
            center_rule=str(payload.get("center_rule", "target")),
            width=float(payload.get("width", 0.0)),
            length=float(payload.get("length", 0.0)),
            max_targets=int(payload.get("max_targets", 0)),
            repeat_count=int(payload.get("repeat_count", 1)),
            bounce_count=int(payload.get("bounce_count", 0)),
            bounce_range=float(payload.get("bounce_range", 0.0)),
            stun_duration=float(payload.get("stun_duration", 0.0)),
            mana_burn=float(payload.get("mana_burn", 0.0)),
            heal_ratio=float(payload.get("heal_ratio", 0.0)),
            cast_delay=float(payload.get("cast_delay", 0.25)),
            tick_interval=float(payload.get("tick_interval", 0.0)),
            channel_duration=float(payload.get("channel_duration", 0.0)),
            **common,
        )
    if kind == "buff":
        return BuffAbility(
            duration=float(payload.get("duration", 5.0)),
            stat_modifiers={k: float(v) for k, v in payload.get("stat_modifiers", {}).items()},
            radius=float(payload.get("radius", 0.0)),
            shape=str(payload.get("shape", "single")),
            center_rule=str(payload.get("center_rule", "target")),
            max_targets=int(payload.get("max_targets", 1)),
            heal_amount=float(payload.get("heal_amount", 0.0)),
            shield_amount=float(payload.get("shield_amount", 0.0)),
            stun_duration=float(payload.get("stun_duration", 0.0)),
            damage_immunity=bool(payload.get("damage_immunity", False)),
            affects_enemies=bool(payload.get("affects_enemies", False)),
            cast_delay=float(payload.get("cast_delay", 0.25)),
            channel_duration=float(payload.get("channel_duration", 0.0)),
            **common,
        )
    if kind == "summon":
        return SummonAbility(
            summon_type=str(payload["summon_type"]),
            max_summons=int(payload.get("max_summons", 1)),
            cast_delay=float(payload.get("cast_delay", 0.25)),
            **common,
        )
    if kind == "transform":
        if "transformed_stats" in payload:
            transformed = payload["transformed_stats"]
        elif base_stats is not None:
            transformed = _build_transformed_stats(base_stats, payload.get("transformed_bonus_stats", {}))
        else:
            raise ValueError("Transform ability requires transformed_stats or base_stats")
        return TransformAbility(
            transformed_stats=BaseStats(
                hp=float(transformed["hp"]),
                attack_damage=float(transformed["attack_damage"]),
                attack_speed=float(transformed["attack_speed"]),
                armor=float(transformed["armor"]),
                attack_range=int(transformed.get("attack_range", 1)),
                magic_resistance=float(transformed.get("magic_resistance", 20.0)),
                mana_max=float(transformed.get("mana_max", base_stats.mana_max if base_stats else 100.0)),
                mana_start=float(transformed.get("mana_start", base_stats.mana_start if base_stats else 0.0)),
                mana_on_attack=float(
                    transformed.get("mana_on_attack", base_stats.mana_on_attack if base_stats else 10.0)
                ),
                spell_power=float(transformed.get("spell_power", base_stats.spell_power if base_stats else 0.0)),
                lifesteal=float(transformed.get("lifesteal", base_stats.lifesteal if base_stats else 0.0)),
                crit_chance=float(transformed.get("crit_chance", base_stats.crit_chance if base_stats else 0.0)),
                dodge_chance=float(transformed.get("dodge_chance", base_stats.dodge_chance if base_stats else 0.0)),
                on_hit_bonus_damage=float(
                    transformed.get("on_hit_bonus_damage", base_stats.on_hit_bonus_damage if base_stats else 0.0)
                ),
            ),
            transform_duration=float(payload.get("transform_duration", 5.0)),
            landing_damage=float(payload.get("landing_damage", 0.0)),
            landing_radius=float(payload.get("landing_radius", 0.0)),
            landing_stun_duration=float(payload.get("landing_stun_duration", 0.0)),
            pulse_damage=float(payload.get("pulse_damage", 0.0)),
            pulse_radius=float(payload.get("pulse_radius", 0.0)),
            pulse_count=int(payload.get("pulse_count", 0)),
            pulse_heal_ratio=float(payload.get("pulse_heal_ratio", 0.0)),
            final_burst_damage=float(payload.get("final_burst_damage", 0.0)),
            final_burst_radius=float(payload.get("final_burst_radius", 0.0)),
            cast_delay=float(payload.get("cast_delay", 0.25)),
            pulse_interval=float(payload.get("pulse_interval", 0.0)),
            **common,
        )
    raise ValueError(f"Unsupported ability kind: {kind}")


def _build_transformed_stats(base_stats: BaseStats, bonus_payload: dict[str, Any]) -> dict[str, float]:
    bonus = {str(key): float(value) for key, value in bonus_payload.items()}
    return {
        "hp": base_stats.hp + bonus.get("hp", 0.0),
        "attack_damage": base_stats.attack_damage + bonus.get("attack_damage", 0.0),
        "attack_speed": base_stats.attack_speed + bonus.get("attack_speed", 0.0),
        "armor": base_stats.armor + bonus.get("armor", 0.0),
        "attack_range": max(1, int(base_stats.attack_range + bonus.get("attack_range", 0.0))),
        "magic_resistance": base_stats.magic_resistance + bonus.get("magic_resistance", 0.0),
        "mana_max": base_stats.mana_max + bonus.get("mana_max", 0.0),
        "mana_start": base_stats.mana_start + bonus.get("mana_start", 0.0),
        "mana_on_attack": base_stats.mana_on_attack + bonus.get("mana_on_attack", 0.0),
        "spell_power": base_stats.spell_power + bonus.get("spell_power", 0.0),
        "lifesteal": base_stats.lifesteal + bonus.get("lifesteal", 0.0),
        "crit_chance": base_stats.crit_chance + bonus.get("crit_chance", 0.0),
        "dodge_chance": base_stats.dodge_chance + bonus.get("dodge_chance", 0.0),
        "on_hit_bonus_damage": base_stats.on_hit_bonus_damage + bonus.get("on_hit_bonus_damage", 0.0),
    }


def _parse_trait(payload: dict[str, Any]) -> Trait:
    thresholds = tuple(
        TraitTier(
            count=int(tier["count"]),
            bonuses={key: float(value) for key, value in tier.get("bonuses", {}).items()},
        )
        for tier in payload.get("thresholds", [])
    )
    category = payload.get("category", "origin")
    if category == "class":
        return ClassTrait.from_thresholds(payload["name"], thresholds)
    return OriginTrait.from_thresholds(payload["name"], thresholds)


def _parse_item(payload: dict[str, Any]) -> Item:
    bonuses = {key: float(value) for key, value in payload.get("bonuses", {}).items()}
    item_type = payload.get("type", "stat")
    if item_type == "proc":
        return ProcItem(
            name=payload["name"],
            type_name=item_type,
            bonuses=bonuses,
            description=str(payload.get("description", "")),
            components=tuple(str(component) for component in payload.get("components", [])),
            proc_effect={key: float(value) for key, value in payload.get("proc_effect", {}).items()},
        )
    return StatItem(
        name=payload["name"],
        type_name=item_type,
        bonuses=bonuses,
        description=str(payload.get("description", "")),
        components=tuple(str(component) for component in payload.get("components", [])),
    )
