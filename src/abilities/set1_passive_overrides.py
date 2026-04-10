from __future__ import annotations


# Only passives that materially change combat sequencing belong here.
#
# Technical meaning:
# - the simulator can keep most Set 1 units data-driven while still attaching a
#   small number of engine-backed passives that must react to attack resolution.
#
# TFT meaning:
# - Vayne does not "cast" Silver Bolts; the passive is evaluated on every basic
#   attack and triggers on the third hit on the same target.
SET1_PASSIVE_KEYS: dict[str, str] = {
    "Vayne": "silver_bolts",
}
