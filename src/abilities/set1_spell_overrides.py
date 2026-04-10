from __future__ import annotations


# These overrides sit above the bootstrap JSON payloads so the combat engine can
# use spell geometry/targeting that better matches Set 1 in-game behavior.
#
# The stored numbers are intentionally the 1-star values from the archived spell
# text already preserved in `raw_ability`. The current simulator still does not
# scale spell values by star level, so these overrides focus on:
# - the right target selection;
# - the right area shape;
# - the right broad combat meaning (AoE, line, chain, transform, ally buff).
SET1_SPELL_OVERRIDES: dict[str, dict[str, object]] = {
    "Ahri": {
        "kind": "damage",
        "target_rule": "farthest_enemy",
        "shape": "line",
        "length": 4.0,
        "width": 0.5,
        "amount": 100.0,
        "repeat_count": 2,
        "damage_type": "true",
    },
    "Blitzcrank": {
        "kind": "damage",
        "target_rule": "farthest_enemy",
        "amount": 250.0,
        "stun_duration": 2.5,
    },
    "Darius": {
        "kind": "damage",
        "target_rule": "self",
        "shape": "radius",
        "center_rule": "self",
        "radius": 1.0,
        "amount": 200.0,
        "damage_type": "magic",
        "heal_ratio": 0.5,
    },
    "Elise": {
        "kind": "transform",
        "target_rule": "self",
        "transform_duration": 60.0,
        "transformed_bonus_stats": {
            "attack_range": -1,
            "lifesteal": 0.6
        }
    },
    "Garen": {
        "kind": "damage",
        "target_rule": "self",
        "shape": "radius",
        "center_rule": "self",
        "radius": 1.0,
        "amount": 40.0,
        "repeat_count": 4,
        "damage_type": "magic",
    },
    "Lissandra": {
        "kind": "buff",
        "target_rule": "self_or_lowest_hp_ally",
        "duration": 4.0,
        "shape": "radius",
        "center_rule": "target",
        "radius": 1.0,
        "stat_modifiers": {
            "hp": 175.0
        },
        "amount": 150.0,
        "stun_duration": 1.5,
        "affects_enemies": True,
    },
    "Lulu": {
        "kind": "buff",
        "target_rule": "lowest_hp_ally",
        "duration": 6.0,
        "max_targets": 1,
        "shape": "radius",
        "center_rule": "target",
        "radius": 1.0,
        "stat_modifiers": {
            "hp": 300.0
        },
        "stun_duration": 1.25,
        "affects_enemies": True,
    },
    "Nidalee": {
        "kind": "transform",
        "target_rule": "self",
        "transform_duration": 60.0,
        "transformed_bonus_stats": {
            "attack_range": -1,
            "attack_damage": 20.0
        },
        "landing_damage": 0.0,
        "landing_radius": 0.0
    },
    "Pyke": {
        "kind": "damage",
        "target_rule": "farthest_enemy",
        "shape": "line",
        "length": 8.0,
        "width": 0.5,
        "amount": 150.0,
        "stun_duration": 1.5,
        "damage_type": "magic",
        "cast_delay": 1.0,
    },
    "Varus": {
        "kind": "damage",
        "target_rule": "farthest_enemy",
        "shape": "line",
        "length": 8.0,
        "width": 0.5,
        "amount": 300.0,
        "damage_type": "magic",
    },
    "Aatrox": {
        "kind": "damage",
        "target_rule": "nearest_enemy",
        "shape": "radius",
        "center_rule": "target",
        "radius": 1.0,
        "amount": 300.0,
        "damage_type": "magic",
    },
    "Ashe": {
        "kind": "damage",
        "target_rule": "farthest_enemy",
        "amount": 200.0,
        "damage_type": "magic",
        "stun_duration": 2.0,
    },
    "Katarina": {
        "kind": "damage",
        "target_rule": "self",
        "shape": "radius",
        "center_rule": "self",
        "radius": 2.0,
        "amount": 675.0,
        "damage_type": "magic",
        "max_targets": 4,
    },
    "Kennen": {
        "kind": "damage",
        "target_rule": "self",
        "shape": "radius",
        "center_rule": "self",
        "radius": 2.0,
        "amount": 225.0,
        "damage_type": "magic",
        "stun_duration": 1.5,
    },
    "Morgana": {
        "kind": "damage",
        "target_rule": "self",
        "shape": "radius",
        "center_rule": "self",
        "radius": 2.0,
        "amount": 350.0,
        "damage_type": "magic",
        "stun_duration": 2.0,
    },
    "Shyvana": {
        "kind": "transform",
        "target_rule": "nearest_enemy",
        "transform_duration": 60.0,
        "transformed_bonus_stats": {
            "attack_range": 1,
            "attack_damage": 100.0
        },
        "landing_damage": 100.0,
        "landing_radius": 0.0
    },
    "Aurelion Sol": {
        "kind": "damage",
        "target_rule": "farthest_enemy",
        "shape": "line",
        "length": 8.0,
        "width": 1.0,
        "amount": 250.0,
        "damage_type": "magic",
    },
    "Brand": {
        "kind": "damage",
        "target_rule": "farthest_enemy",
        "shape": "chain",
        "amount": 250.0,
        "damage_type": "magic",
        "bounce_count": 4,
        "bounce_range": 3.0,
    },
    "Cho'Gath": {
        "kind": "damage",
        "target_rule": "nearest_enemy_cluster",
        "shape": "radius",
        "center_rule": "target",
        "radius": 2.0,
        "amount": 200.0,
        "damage_type": "magic",
        "stun_duration": 1.5,
    },
    "Gnar": {
        "kind": "transform",
        "target_rule": "farthest_enemy",
        "transform_duration": 60.0,
        "transformed_bonus_stats": {
            "attack_range": -1,
            "hp": 250.0,
            "attack_damage": 50.0
        },
        "landing_damage": 200.0,
        "landing_radius": 2.0,
        "landing_stun_duration": 2.0
    },
    "Kindred": {
        "kind": "buff",
        "target_rule": "self",
        "duration": 4.0,
        "shape": "radius",
        "center_rule": "self",
        "radius": 2.0,
        "max_targets": 8,
        "shield_amount": 250.0
    },
    "Leona": {
        "kind": "damage",
        "target_rule": "farthest_enemy",
        "amount": 175.0,
        "damage_type": "magic",
        "stun_duration": 5.0,
    },
    "Sejuani": {
        "kind": "damage",
        "target_rule": "nearest_enemy_cluster",
        "shape": "radius",
        "center_rule": "target",
        "radius": 2.0,
        "amount": 100.0,
        "damage_type": "magic",
        "stun_duration": 2.0,
        "cast_delay": 2.0,
    },
    "Anivia": {
        "kind": "damage",
        "target_rule": "farthest_enemy",
        "shape": "radius",
        "center_rule": "target",
        "radius": 2.0,
        "amount": 800.0,
        "damage_type": "magic",
    },
    "Karthus": {
        "kind": "damage",
        "target_rule": "lowest_hp_enemy",
        "shape": "global",
        "amount": 350.0,
        "damage_type": "magic",
        "max_targets": 5,
    },
    "Kayle": {
        "kind": "buff",
        "target_rule": "lowest_hp_ally",
        "duration": 2.0,
        "max_targets": 1,
        "damage_immunity": True,
    },
    "Miss Fortune": {
        "kind": "damage",
        "target_rule": "farthest_enemy",
        "shape": "line",
        "length": 8.0,
        "width": 2.0,
        "amount": 1300.0,
        "damage_type": "magic",
        "repeat_count": 14,
        "tick_interval": 3.0 / 14.0,
        "channel_duration": 3.0,
        "cast_delay": 0.0,
    },
    "Swain": {
        "kind": "transform",
        "target_rule": "self",
        "transform_duration": 6.0,
        "transformed_bonus_stats": {},
        "pulse_damage": 40.0,
        "pulse_radius": 2.0,
        "pulse_count": 12,
        "pulse_heal_ratio": 0.75,
        "final_burst_damage": 300.0,
        "final_burst_radius": 2.0,
        "pulse_interval": 0.5,
    },
}
