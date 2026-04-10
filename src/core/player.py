from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from src.core.board import Board
from src.core.shop import Shop, ShopManager
from src.entities.champion_unit import ChampionTemplate, ChampionUnit
from src.items.item import Item
from src.items.item_traits import ITEM_TRAIT_BONUS
from src.models.agent import Agent, ItemView, PlayerObservation, ShopOfferView, UnitView
from src.traits.trait import Trait
from src.utils.logger import SimulationLogger


@dataclass(slots=True)
class Bench:
    size: int
    slots: list[ChampionUnit] = field(default_factory=list)

    def add(self, unit: ChampionUnit) -> bool:
        if len(self.slots) >= self.size:
            return False
        self.slots.append(unit)
        return True

    def remove(self, unit: ChampionUnit) -> bool:
        try:
            self.slots.remove(unit)
            return True
        except ValueError:
            return False

    def remove_at(self, index: int) -> ChampionUnit | None:
        if index < 0 or index >= len(self.slots):
            return None
        return self.slots.pop(index)

    def move(self, source_index: int, target_index: int) -> bool:
        if source_index < 0 or source_index >= len(self.slots):
            return False
        if target_index < 0 or target_index >= len(self.slots):
            return False
        if source_index == target_index:
            return True
        unit = self.slots.pop(source_index)
        self.slots.insert(target_index, unit)
        return True


@dataclass(slots=True)
class ItemBench:
    size: int
    slots: list[Item] = field(default_factory=list)

    def add(self, item: Item) -> bool:
        if len(self.slots) >= self.size:
            return False
        self.slots.append(item)
        return True

    def remove(self, item: Item) -> bool:
        try:
            self.slots.remove(item)
            return True
        except ValueError:
            return False

    def pop(self, index: int) -> Item | None:
        if index < 0 or index >= len(self.slots):
            return None
        return self.slots.pop(index)


@dataclass(slots=True)
class PendingCarouselClaim:
    unit: ChampionUnit
    item_name: str


@dataclass(slots=True)
class Player:
    player_id: str
    agent: Agent
    hp: int
    gold: int
    level: int
    xp: int
    board: Board
    bench: Bench
    shop: Shop
    item_bench: ItemBench
    item_catalog: dict[str, Item]
    streak: int = 0
    wins: int = 0
    losses: int = 0
    placement: int | None = None
    eliminated_on_round: int | None = None
    pending_carousel_claim: PendingCarouselClaim | None = None

    def is_alive(self) -> bool:
        return self.hp > 0

    def gain_income(
        self,
        *,
        base_income: int,
        rules: dict[str, Any],
        active_bonus_gold: int,
        include_streak_bonus: bool,
        logger: SimulationLogger,
        emit_log: bool = True,
    ) -> dict[str, int]:
        interest = min(int(rules["interest_cap"]), self.gold // int(rules["interest_divisor"]))
        streak_bonus = self._streak_bonus(rules) if include_streak_bonus else 0
        gold_before = self.gold
        delta = base_income + interest + streak_bonus + active_bonus_gold
        self.gold += delta
        details = {
            "player_id": self.player_id,
            "gold_before": gold_before,
            "gold_after": self.gold,
            "delta": delta,
            "base": base_income,
            "interest": interest,
            "streak_bonus": streak_bonus,
            "trait_gold": active_bonus_gold,
        }
        if emit_log:
            logger.replay(
                "Income received",
                **details,
            )
        return details

    def award_pvp_win_gold(self, logger: SimulationLogger) -> None:
        self.award_gold(1, reason="PvP win gold", logger=logger)

    def award_gold(self, amount: int, *, reason: str, logger: SimulationLogger) -> None:
        self.gold += amount
        logger.analytics(
            reason,
            player_id=self.player_id,
            gold=self.gold,
            delta=amount,
        )

    def gain_passive_xp(
        self,
        rules: dict[str, Any],
        logger: SimulationLogger,
        *,
        emit_log: bool = True,
    ) -> dict[str, int] | None:
        actual_rules = rules.get("actual_rules", {})
        xp_gain = int(actual_rules.get("xp_gain_per_round", 0))
        if xp_gain <= 0:
            return None
        xp_before = self.xp
        level_before = self.level
        self.xp += xp_gain
        self._resolve_level_up(rules, logger)
        details = {
            "player_id": self.player_id,
            "xp_before": xp_before,
            "xp_after": self.xp,
            "level_before": level_before,
            "level_after": self.level,
            "delta": xp_gain,
        }
        if emit_log:
            logger.replay(
                "Passive XP received",
                **details,
            )
        return details

    def prepare_shop(
        self,
        shop_manager: ShopManager,
        logger: SimulationLogger,
        *,
        emit_log: bool = True,
    ) -> list[dict[str, Any] | None]:
        shop_manager.refresh_shop(self.shop, self.level)
        offers = self._shop_trace()
        if emit_log:
            logger.replay(
                "Shop refreshed",
                player_id=self.player_id,
                offers=offers,
            )
        return offers

    def active_units(self, rules: dict[str, Any]) -> list[ChampionUnit]:
        return self.board.active_units(self.board_limit(rules))

    def board_limit(self, rules: dict[str, Any]) -> int:
        board_limits = {int(level): int(size) for level, size in rules["board_size_by_level"].items()}
        extra_slots = sum(1 for unit in self.roster() for item in unit.items if item.name == "Force of Nature")
        return board_limits[self.level] + extra_slots

    def roster(self) -> list[ChampionUnit]:
        return [*self.board.slots, *self.bench.slots]

    def build_observation(
        self,
        *,
        round_number: int,
        round_label: str,
        is_pve_round: bool,
        is_carousel_round: bool,
        rules: dict[str, Any],
    ) -> PlayerObservation:
        def unit_view(unit: ChampionUnit, *, bench_index: int | None = None) -> UnitView:
            origin_traits, class_traits = self._unit_tags(unit, include_origin=True, include_class=True)
            return UnitView(
                name=unit.name,
                cost=unit.get_shop_cost(),
                star_level=unit.star_level,
                traits=tuple(origin_traits),
                classes=tuple(class_traits),
                score=unit.combat_power() + len(unit.items) * 20,
                position=unit.position,
                bench_index=bench_index,
            )

        offers = tuple(
            ShopOfferView(
                name=offer.name,
                cost=offer.cost,
                traits=offer.origin_traits,
                classes=offer.class_traits,
                score=_template_score(offer),
            )
            for offer in self.shop.offers
            if offer is not None
        )
        return PlayerObservation(
            player_id=self.player_id,
            round_number=round_number,
            round_label=round_label,
            is_pve_round=is_pve_round,
            is_carousel_round=is_carousel_round,
            hp=self.hp,
            gold=self.gold,
            level=self.level,
            xp=self.xp,
            board_limit=self.board_limit(rules),
            shop_offers=offers,
            board_units=tuple(unit_view(unit) for unit in self.active_units(rules)),
            bench_units=tuple(
                unit_view(unit, bench_index=index)
                for index, unit in enumerate(self.bench.slots)
            ),
            item_bench=tuple(
                ItemView(
                    name=item.name,
                    is_component=item.is_component,
                    bonuses=tuple(sorted(item.bonuses.items())),
                )
                for item in self.item_bench.slots
            ),
            pending_carousel_unit=(
                unit_view(self.pending_carousel_claim.unit)
                if self.pending_carousel_claim is not None
                else None
            ),
            pending_carousel_item=(
                self.pending_carousel_claim.item_name
                if self.pending_carousel_claim is not None
                else None
            ),
        )

    def execute_agent_round(
        self,
        round_number: int,
        round_label: str,
        is_pve_round: bool,
        is_carousel_round: bool,
        rules: dict[str, Any],
        shop_manager: ShopManager,
        logger: SimulationLogger,
    ) -> None:
        max_actions = int(rules.get("max_shop_actions_per_round", 10))
        logger.snapshot_player_state(
            player_id=self.player_id,
            phase="planning_start",
            state=self.trace_state(rules),
        )
        observation = self.build_observation(
            round_number=round_number,
            round_label=round_label,
            is_pve_round=is_pve_round,
            is_carousel_round=is_carousel_round,
            rules=rules,
        )
        planned_actions = self.agent.plan_round(observation)[:max_actions]
        logger.debug(
            "Agent plan generated",
            player_id=self.player_id,
            strategy=self.agent.strategy_name,
            actions=[self._action_to_text(action) for action in planned_actions],
        )
        for action in planned_actions:
            if action.kind == "buy_offer" and action.value is not None:
                self.buy_offer(action.value, shop_manager, logger)
            elif action.kind == "buy_xp":
                self.buy_xp(rules, logger)
            elif action.kind == "refresh_shop":
                self.refresh_shop(rules, shop_manager, logger)
            elif action.kind == "sell_bench_unit" and isinstance(action.value, int):
                self.sell_bench_unit(action.value, shop_manager=shop_manager, logger=logger)
            elif action.kind == "move_bench_unit" and isinstance(action.value, tuple):
                if len(action.value) == 2:
                    self.move_bench_unit(action.value[0], action.value[1], logger=logger)
            elif action.kind == "discard_pending_carousel":
                self.discard_pending_carousel_claim(
                    shop_manager=shop_manager,
                    logger=logger,
                    reason="agent_choice",
                )
            elif action.kind == "lock_shop":
                self.shop.locked = True
                logger.replay(
                    "Shop locked",
                    player_id=self.player_id,
                    locked=True,
                )
            elif action.kind == "end_phase":
                logger.debug(
                    "Planning phase ended",
                    player_id=self.player_id,
                )
                break
            self._try_claim_pending_carousel(
                logger=logger,
                reason="planning_action",
            )
        self.combine_duplicates(logger)
        self._try_claim_pending_carousel(
            logger=logger,
            reason="post_combine",
        )
        self.deploy_best_board(rules, logger)
        if self._try_claim_pending_carousel(
            logger=logger,
            reason="post_deploy",
        ):
            self.combine_duplicates(logger)
        self.auto_equip_items(logger)
        self.combine_duplicates(logger)
        self._try_claim_pending_carousel(
            logger=logger,
            reason="post_items",
        )
        self.deploy_best_board(rules, logger)
        logger.snapshot_player_state(
            player_id=self.player_id,
            phase="planning_end",
            state=self.trace_state(rules),
        )

    def buy_offer(self, index: int, shop_manager: ShopManager, logger: SimulationLogger) -> bool:
        offer = self.shop.offers[index] if 0 <= index < len(self.shop.offers) else None
        if offer is None:
            logger.debug(
                "Buy offer failed",
                player_id=self.player_id,
                index=index,
                reason="empty_offer",
            )
            return False
        if self.gold < offer.cost:
            logger.debug(
                "Buy offer failed",
                player_id=self.player_id,
                champion=offer.name,
                cost=offer.cost,
                gold=self.gold,
                reason="insufficient_gold",
            )
            return False
        bought = shop_manager.buy(self.shop, index, team_id=0)
        if bought is None:
            logger.debug(
                "Buy offer failed",
                player_id=self.player_id,
                champion=offer.name,
                reason="shop_pool_unavailable",
            )
            return False
        if not self.receive_unit(bought, logger):
            shop_manager.release_units([bought])
            logger.debug(
                "Buy offer failed",
                player_id=self.player_id,
                champion=offer.name,
                reason="bench_full",
            )
            return False
        self.gold -= offer.cost
        logger.replay(
            "Buys shop offer",
            player_id=self.player_id,
            champion=offer.name,
            gold=self.gold,
            cost=offer.cost,
            shop_index=index,
            shop_offers=self._shop_trace(),
        )
        return True

    def buy_xp(self, rules: dict[str, Any], logger: SimulationLogger) -> bool:
        if self.level >= int(rules.get("max_level", 9)):
            logger.debug(
                "Buy XP failed",
                player_id=self.player_id,
                level=self.level,
                reason="max_level",
            )
            return False
        xp_cost = int(rules["xp_cost"])
        xp_gain = int(rules["xp_per_buy"])
        if self.gold < xp_cost:
            logger.debug(
                "Buy XP failed",
                player_id=self.player_id,
                gold=self.gold,
                cost=xp_cost,
                reason="insufficient_gold",
            )
            return False
        self.gold -= xp_cost
        self.xp += xp_gain
        self._resolve_level_up(rules, logger)
        logger.replay(
            "Buys XP",
            player_id=self.player_id,
            gold=self.gold,
            cost=xp_cost,
            xp_gain=xp_gain,
            xp=self.xp,
            level=self.level,
            shop_offers=self._shop_trace(),
        )
        return True

    def refresh_shop(
        self, rules: dict[str, Any], shop_manager: ShopManager, logger: SimulationLogger
    ) -> bool:
        refresh_cost = int(rules["refresh_cost"])
        if self.gold < refresh_cost:
            logger.debug(
                "Reroll failed",
                player_id=self.player_id,
                gold=self.gold,
                cost=refresh_cost,
                reason="insufficient_gold",
            )
            return False
        self.gold -= refresh_cost
        shop_manager.refresh_shop(self.shop, self.level, force=True)
        logger.replay(
            "Rerolls shop",
            player_id=self.player_id,
            gold=self.gold,
            offers=self._shop_trace(),
        )
        return True

    def receive_unit(self, unit: ChampionUnit, logger: SimulationLogger) -> bool:
        if self._consume_for_upgrade(unit, logger):
            return True
        return self.bench.add(unit)

    def claim_carousel_unit(
        self,
        unit: ChampionUnit,
        item_name: str,
        *,
        logger: SimulationLogger,
    ) -> None:
        claimed = self.receive_unit(unit, logger)
        if not claimed:
            self.pending_carousel_claim = PendingCarouselClaim(
                unit=unit,
                item_name=item_name,
            )
            logger.analytics(
                "Carousel unit pending because bench was full",
                player_id=self.player_id,
                unit=unit.name,
                item=item_name,
                bench_used=len(self.bench.slots),
                bench_size=self.bench.size,
            )
            return
        self.give_item_by_name(item_name, logger=logger, reason="Carousel reward")
        logger.analytics(
            "Carousel unit claimed",
            player_id=self.player_id,
            unit=unit.name,
            item=item_name,
        )

    def give_item_by_name(self, item_name: str, *, logger: SimulationLogger, reason: str) -> bool:
        template = self.item_catalog.get(item_name)
        if template is None:
            return False
        item = template.clone()
        if not self.item_bench.add(item):
            logger.analytics(
                "Item bench full, reward lost",
                player_id=self.player_id,
                item=item_name,
                reason=reason,
            )
            return False
        logger.analytics(
            reason,
            player_id=self.player_id,
            item=item_name,
            item_bench=len(self.item_bench.slots),
        )
        return True

    def auto_equip_items(self, logger: SimulationLogger) -> None:
        pending = list(self.item_bench.slots)
        self.item_bench.slots.clear()
        for item in pending:
            target = self._pick_item_target(item)
            if target is None or not self._equip_item_instance(target, item, logger):
                self.item_bench.add(item)

    def equip_item_from_bench(
        self,
        item_index: int,
        target: ChampionUnit,
        logger: SimulationLogger,
    ) -> bool:
        item = self.item_bench.pop(item_index)
        if item is None:
            return False
        if self._equip_item_instance(target, item, logger):
            return True
        self.item_bench.add(item)
        return False

    def sell_unit(
        self,
        unit: ChampionUnit,
        *,
        shop_manager: ShopManager,
        logger: SimulationLogger,
    ) -> bool:
        if unit not in self.roster():
            return False
        self._overflow_items_to_bench(unit.items, logger)
        unit.items.clear()
        self._remove_unit(unit)
        shop_manager.release_units([unit])
        delta = _unit_sale_value(unit)
        self.gold += delta
        logger.analytics(
            "Unit sold",
            player_id=self.player_id,
            unit=unit.name,
            star_level=unit.star_level,
            gold=self.gold,
            delta=delta,
        )
        return True

    def sell_bench_unit(
        self,
        index: int,
        *,
        shop_manager: ShopManager,
        logger: SimulationLogger,
    ) -> bool:
        unit = self.bench.slots[index] if 0 <= index < len(self.bench.slots) else None
        if unit is None:
            logger.debug(
                "Sell bench unit failed",
                player_id=self.player_id,
                bench_index=index,
                reason="invalid_index",
            )
            return False
        return self.sell_unit(
            unit,
            shop_manager=shop_manager,
            logger=logger,
        )

    def move_unit_to_board(self, unit: ChampionUnit, position: int | None = None) -> bool:
        if unit not in self.bench.slots:
            return False
        if not self.board.place_unit(unit, position):
            return False
        self.bench.remove(unit)
        return True

    def move_unit_to_bench(self, unit: ChampionUnit) -> bool:
        if unit not in self.board.slots:
            return False
        if not self.bench.add(unit):
            return False
        self.board.remove_unit(unit)
        return True

    def swap_board_units(self, first: ChampionUnit, second: ChampionUnit) -> bool:
        return self.board.swap_positions(first, second)

    def move_bench_unit(
        self,
        source_index: int,
        target_index: int,
        *,
        logger: SimulationLogger,
    ) -> bool:
        unit = self.bench.slots[source_index] if 0 <= source_index < len(self.bench.slots) else None
        if unit is None or not self.bench.move(source_index, target_index):
            logger.debug(
                "Move bench unit failed",
                player_id=self.player_id,
                source_index=source_index,
                target_index=target_index,
            )
            return False
        logger.replay(
            "Moves bench unit",
            player_id=self.player_id,
            unit=unit.name,
            source_index=source_index,
            target_index=target_index,
            bench=self._bench_summary(include_indices=True),
        )
        return True

    def discard_pending_carousel_claim(
        self,
        *,
        shop_manager: ShopManager,
        logger: SimulationLogger,
        reason: str,
    ) -> bool:
        claim = self.pending_carousel_claim
        if claim is None:
            return False
        self.pending_carousel_claim = None
        shop_manager.release_units([claim.unit])
        logger.analytics(
            "Pending carousel unit discarded",
            player_id=self.player_id,
            unit=claim.unit.name,
            item=claim.item_name,
            reason=reason,
        )
        return True

    def try_claim_pending_carousel_at_round_end(
        self,
        *,
        shop_manager: ShopManager,
        logger: SimulationLogger,
    ) -> bool:
        if self._try_claim_pending_carousel(
            logger=logger,
            reason="round_end",
        ):
            return True
        return self.discard_pending_carousel_claim(
            shop_manager=shop_manager,
            logger=logger,
            reason="round_end_bench_still_full",
        )

    def combine_duplicates(self, logger: SimulationLogger) -> None:
        changed = True
        while changed:
            changed = False
            groups: dict[tuple[str, int], list[ChampionUnit]] = defaultdict(list)
            for unit in self.roster():
                groups[(unit.name, unit.star_level)].append(unit)
            for (name, star_level), units in groups.items():
                if star_level >= 3 or len(units) < 3:
                    continue
                base = units[0]
                to_consume = units[1:3]
                for unit in to_consume:
                    self._merge_items_onto_upgrade(base, unit, logger)
                    self._remove_unit(unit)
                base.star_up()
                logger.replay(
                    "Unit upgraded",
                    player_id=self.player_id,
                    unit=name,
                    new_star_level=base.star_level,
                )
                changed = True
                break

    def deploy_best_board(self, rules: dict[str, Any], logger: SimulationLogger) -> None:
        board_limit = self.board_limit(rules)
        roster = self.roster()
        trait_counts = Counter(
            tag
            for unit in roster
            for tag in (*self._unit_tags(unit, include_origin=True, include_class=False)[0], *self._unit_tags(unit, include_origin=False, include_class=True)[1])
        )

        def score(unit: ChampionUnit) -> float:
            traits, classes = self._unit_tags(unit, include_origin=True, include_class=True)
            synergy = sum(trait_counts[tag] for tag in (*traits, *classes))
            item_value = sum(sum(item.bonuses.values()) for item in unit.items) * 6
            return (
                unit.combat_power()
                + synergy * 12
                + unit.star_level * 70
                + unit.get_shop_cost() * 10
                + item_value
            )

        deployed = sorted(roster, key=score, reverse=True)[:board_limit]
        bench_units = [unit for unit in roster if unit not in deployed]
        self.board.set_units(deployed, board_limit)
        self.bench.slots = bench_units
        board_labels = []
        for unit in self.board.slots:
            cell = self.board.to_cell(unit.position)
            board_labels.append(f"{unit.name}{unit.star_level}@r{cell.row}c{cell.column}")
        logger.debug(
            "Board deployed",
            player_id=self.player_id,
            board=board_labels,
            board_limit=board_limit,
            bench=[unit.name for unit in self.bench.slots],
        )

    def active_trait_bonuses(self, rules: dict[str, Any], traits: dict[str, Trait]) -> dict[str, float]:
        counts = self.active_trait_counts(rules)
        total_bonus: dict[str, float] = {}
        for tag_name, count in counts.items():
            trait = traits.get(tag_name)
            if trait is None:
                continue
            for key, value in trait.apply_bonus(count).items():
                if tag_name == "Pirate" and key == "bonus_gold":
                    continue
                total_bonus[key] = total_bonus.get(key, 0.0) + value
        return total_bonus

    def active_trait_counts(self, rules: dict[str, Any]) -> Counter[str]:
        counts: Counter[str] = Counter()
        for unit in self.active_units(rules):
            traits, classes = self._unit_tags(unit, include_origin=True, include_class=True)
            counts.update(traits)
            counts.update(classes)
        return counts

    def apply_combat_result(
        self,
        *,
        won: bool,
        damage_taken: int,
        round_number: int,
        affect_streak: bool = True,
        logger: SimulationLogger,
    ) -> None:
        if won:
            if affect_streak:
                self.wins += 1
                self.streak = self.streak + 1 if self.streak >= 0 else 1
        else:
            if affect_streak:
                self.losses += 1
                self.streak = self.streak - 1 if self.streak <= 0 else -1
            self.hp -= damage_taken
            if self.hp <= 0 and self.eliminated_on_round is None:
                self.eliminated_on_round = round_number
        logger.analytics(
            "Combat result applied",
            player_id=self.player_id,
            won=won,
            hp=self.hp,
            streak=self.streak,
            damage_taken=damage_taken,
            affect_streak=affect_streak,
        )

    def _resolve_level_up(self, rules: dict[str, Any], logger: SimulationLogger) -> None:
        xp_table = {int(level): int(required) for level, required in rules["level_xp"].items()}
        max_level = int(rules.get("max_level", max(xp_table) + 1))
        while self.level < max_level:
            required = xp_table.get(self.level)
            if required is None or self.xp < required:
                break
            self.xp -= required
            self.level += 1
            logger.replay(
                "Levels up",
                player_id=self.player_id,
                level=self.level,
                xp=self.xp,
            )

    def _pick_item_target(self, item: Item) -> ChampionUnit | None:
        candidates = self.roster()
        if not candidates:
            return None
        prefers_frontline = any(key in item.bonuses for key in ("hp", "armor", "magic_resistance"))
        prefers_spell = any(key in item.bonuses for key in ("spell_power", "mana_start"))
        prefers_attack = any(key in item.bonuses for key in ("attack_damage", "attack_speed", "crit_chance"))

        def score(unit: ChampionUnit) -> tuple[float, float, float]:
            stats = unit.get_stats()
            frontline = 1.0 if stats.attack_range <= 1 else 0.0
            spell = 1.0 if unit.champion_data.ability is not None else 0.0
            attack = stats.attack_damage * stats.attack_speed
            item_slots_left = 3 - len(unit.items)
            return (
                item_slots_left,
                (frontline if prefers_frontline else 0.0)
                + (spell if prefers_spell else 0.0)
                + (attack / 100.0 if prefers_attack else 0.0),
                unit.combat_power(),
            )

        ranked = sorted(candidates, key=score, reverse=True)
        for unit in ranked:
            if self._trait_item_conflicts(unit, item):
                continue
            if len(unit.items) < 3:
                return unit
            if item.is_component and any(existing.is_component for existing in unit.items):
                return unit
        return None

    def _equip_item_instance(self, target: ChampionUnit, item: Item, logger: SimulationLogger) -> bool:
        if self._trait_item_conflicts(target, item):
            return False
        for existing in list(target.items):
            if not existing.is_component or not item.is_component:
                continue
            combined_name = self._combined_item_name(existing.name, item.name)
            if combined_name is None:
                continue
            target.items.remove(existing)
            combined = self.item_catalog[combined_name].clone()
            if self._trait_item_conflicts(target, combined):
                self.item_bench.add(combined)
                logger.analytics(
                    "Trait item dropped because the unit already had the trait",
                    player_id=self.player_id,
                    unit=target.name,
                    item=combined.name,
                )
                return True
            combined.owner = target
            target.items.append(combined)
            logger.replay(
                "Combines items",
                player_id=self.player_id,
                unit=target.name,
                item=combined.name,
                components=[existing.name, item.name],
            )
            return True
        if len(target.items) >= 3:
            return False
        item.owner = target
        target.items.append(item)
        logger.replay(
            "Equips item",
            player_id=self.player_id,
            unit=target.name,
            item=item.name,
        )
        return True

    def _trait_item_conflicts(self, unit: ChampionUnit, item: Item) -> bool:
        bonus = ITEM_TRAIT_BONUS.get(item.name)
        if bonus is None:
            return False
        trait_kind, trait_name = bonus
        traits, classes = self._unit_tags(unit, include_origin=True, include_class=True)
        if trait_kind == "origin":
            return trait_name in traits
        return trait_name in classes

    def _combined_item_name(self, left_name: str, right_name: str) -> str | None:
        wanted = sorted((left_name, right_name))
        for item in self.item_catalog.values():
            if len(item.components) != 2:
                continue
            if sorted(item.components) == wanted:
                return item.name
        return None

    def _consume_for_upgrade(self, incoming: ChampionUnit, logger: SimulationLogger) -> bool:
        groups: dict[tuple[str, int], list[ChampionUnit]] = defaultdict(list)
        for unit in self.roster():
            groups[(unit.name, unit.star_level)].append(unit)
        copies = groups.get((incoming.name, incoming.star_level), [])
        if len(copies) < 2 or incoming.star_level >= 3:
            return False
        base = copies[0]
        consumed = copies[1]
        self._merge_items_onto_upgrade(base, consumed, logger)
        self._merge_items_onto_upgrade(base, incoming, logger)
        self._remove_unit(consumed)
        base.star_up()
        logger.replay(
            "Unit upgraded",
            player_id=self.player_id,
            unit=incoming.name,
            new_star_level=base.star_level,
        )
        return True

    def _merge_items_onto_upgrade(
        self,
        base: ChampionUnit,
        consumed: ChampionUnit,
        logger: SimulationLogger,
    ) -> None:
        for item in list(consumed.items):
            if not self._equip_item_instance(base, item, logger):
                self.item_bench.add(item)
        consumed.items.clear()

    def _overflow_items_to_bench(self, items: list[Item], logger: SimulationLogger) -> None:
        for item in list(items):
            if not self.item_bench.add(item):
                logger.analytics(
                    "Item bench full, item lost",
                    player_id=self.player_id,
                    item=item.name,
                )

    def _try_claim_pending_carousel(
        self,
        *,
        logger: SimulationLogger,
        reason: str,
    ) -> bool:
        claim = self.pending_carousel_claim
        if claim is None:
            return False
        if not self.receive_unit(claim.unit, logger):
            return False
        self.pending_carousel_claim = None
        self.give_item_by_name(
            claim.item_name,
            logger=logger,
            reason="Carousel reward",
        )
        logger.analytics(
            "Pending carousel unit claimed",
            player_id=self.player_id,
            unit=claim.unit.name,
            item=claim.item_name,
            reason=reason,
        )
        return True

    def _unit_tags(
        self,
        unit: ChampionUnit,
        *,
        include_origin: bool,
        include_class: bool,
    ) -> tuple[list[str], list[str]]:
        origin = list(unit.traits) if include_origin else []
        classes = list(unit.classes) if include_class else []
        for item in unit.items:
            bonus = ITEM_TRAIT_BONUS.get(item.name)
            if bonus is None:
                continue
            kind, trait_name = bonus
            if kind == "origin" and include_origin and trait_name not in origin:
                origin.append(trait_name)
            if kind == "class" and include_class and trait_name not in classes:
                classes.append(trait_name)
        return origin, classes

    def _remove_unit(self, unit: ChampionUnit) -> None:
        if not self.board.remove_unit(unit):
            self.bench.remove(unit)

    def _streak_bonus(self, rules: dict[str, Any]) -> int:
        size = abs(self.streak)
        streak_rules = rules.get("actual_rules", {}).get("streak_bonus", {})
        parsed: list[tuple[int, int | None, int]] = []
        for span, gold in streak_rules.items():
            span_text = str(span)
            if span_text.endswith("+"):
                parsed.append((int(span_text[:-1]), None, int(gold)))
                continue
            start_text, end_text = span_text.split("-", maxsplit=1)
            parsed.append((int(start_text), int(end_text), int(gold)))
        for start, end, gold in sorted(parsed, key=lambda item: item[0]):
            if end is None and size >= start:
                return gold
            if end is not None and start <= size <= end:
                return gold
        return 0

    def trace_state(self, rules: dict[str, Any]) -> dict[str, Any]:
        return {
            "player_id": self.player_id,
            "strategy": self.agent.strategy_name,
            "hp": self.hp,
            "gold": self.gold,
            "level": self.level,
            "xp": self.xp,
            "streak": self.streak,
            "shop_locked": self.shop.locked,
            "board_limit": self.board_limit(rules),
            "active_traits": dict(self.active_trait_counts(rules)),
            "board": [self._trace_board_unit(unit) for unit in self.active_units(rules)],
            "bench": [
                self._trace_roster_unit(unit, bench_index=index)
                for index, unit in enumerate(self.bench.slots)
            ],
            "pending_carousel_claim": self._trace_pending_carousel_claim(),
            "item_bench": [item.name for item in self.item_bench.slots],
            "shop": self._shop_trace(),
        }

    def team_recap(self, rules: dict[str, Any]) -> str:
        board_units = self.active_units(rules)
        board_summary = ", ".join(
            self._board_unit_label(unit)
            for unit in board_units
        ) or "-"
        bench_summary = self._bench_summary(include_indices=True)
        trait_counts = self.active_trait_counts(rules)
        trait_summary = ", ".join(
            f"{name}:{count}"
            for name, count in sorted(
                trait_counts.items(),
                key=lambda item: (-item[1], item[0]),
            )
            if count > 0
        ) or "-"
        pending_summary = self._pending_carousel_summary()
        return (
            f"{self.player_id} board=[{board_summary}] "
            f"traits=[{trait_summary}] "
            f"bench=[{bench_summary}] "
            f"pending=[{pending_summary}]"
        )

    def _trace_board_unit(self, unit: ChampionUnit) -> dict[str, Any]:
        cell = self.board.to_cell(unit.position)
        payload = self._trace_roster_unit(unit)
        payload["position"] = unit.position
        payload["row"] = cell.row
        payload["column"] = cell.column
        return payload

    def _trace_roster_unit(self, unit: ChampionUnit, bench_index: int | None = None) -> dict[str, Any]:
        traits, classes = self._unit_tags(unit, include_origin=True, include_class=True)
        payload = {
            "name": unit.name,
            "cost": unit.get_shop_cost(),
            "star_level": unit.star_level,
            "traits": traits,
            "classes": classes,
            "items": [item.name for item in unit.items],
        }
        if bench_index is not None:
            payload["bench_index"] = bench_index
        return payload

    def _trace_pending_carousel_claim(self) -> dict[str, Any] | None:
        claim = self.pending_carousel_claim
        if claim is None:
            return None
        payload = self._trace_roster_unit(claim.unit)
        payload["item"] = claim.item_name
        return payload

    @staticmethod
    def _action_to_text(action: Any) -> str:
        if getattr(action, "value", None) is None:
            return str(getattr(action, "kind", "unknown"))
        return f"{getattr(action, 'kind', 'unknown')}({getattr(action, 'value')})"

    def _shop_trace(self) -> list[dict[str, Any] | None]:
        return [
            {
                "name": offer.name,
                "cost": offer.cost,
                "traits": list(offer.origin_traits),
                "classes": list(offer.class_traits),
            }
            if offer is not None
            else None
            for offer in self.shop.offers
        ]

    def _board_unit_label(self, unit: ChampionUnit) -> str:
        cell = self.board.to_cell(unit.position)
        items = f" items={'+'.join(item.name for item in unit.items)}" if unit.items else ""
        return f"{unit.name}{unit.star_level}@({cell.row},{cell.column}){items}"

    def _bench_summary(self, *, include_indices: bool) -> str:
        labels: list[str] = []
        for index, unit in enumerate(self.bench.slots):
            label = f"{unit.name}{unit.star_level}"
            if include_indices:
                label = f"{index}:{label}"
            labels.append(label)
        return ", ".join(labels) or "-"

    def _pending_carousel_summary(self) -> str:
        claim = self.pending_carousel_claim
        if claim is None:
            return "-"
        return f"{claim.unit.name}{claim.unit.star_level}+{claim.item_name}"


def _template_score(template: ChampionTemplate) -> float:
    stats = template.stats
    return (
        stats.hp * 0.12
        + stats.attack_damage * 1.8
        + stats.attack_speed * 35
        + stats.armor
        + stats.magic_resistance * 0.6
    )


def _unit_sale_value(unit: ChampionUnit) -> int:
    return unit.get_shop_cost() * (3 ** max(0, unit.star_level - 1))
