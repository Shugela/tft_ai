from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.core.board import Board
from src.core.carousel import CarouselManager
from src.core.combat import CombatResolver, CombatResult
from src.core.neutrals import NEUTRAL_ENCOUNTERS
from src.core.player import Bench, ItemBench, Player
from src.core.shop import Shop, ShopManager
from src.data_loader import SetData, load_set_data
from src.models.baseline_agents import strategies_from_names
from src.utils.logger import SimulationLogger


@dataclass(frozen=True, slots=True)
class GameResult:
    placements: list[str]
    rounds_played: int


@dataclass(frozen=True, slots=True)
class RoundContext:
    round_number: int
    label: str
    is_pve: bool
    is_carousel: bool
    base_income: int


@dataclass(frozen=True, slots=True)
class Pairing:
    left: Player
    right: Player
    is_ghost: bool = False


class TFTGame:
    def __init__(
        self,
        *,
        data: SetData,
        config: dict[str, Any],
        logger: SimulationLogger,
        seed: int,
        game_index: int = 0,
    ) -> None:
        self.data = data
        self.config = config
        self.logger = logger
        self.seed = seed
        self.game_index = game_index
        self.rng = random.Random(seed)
        self.players: list[Player] = []
        self.round_number = 0
        self.shop_manager = ShopManager(data.champions, data.shop_odds, data.rules, self.rng)
        self.carousel_manager = CarouselManager(
            champions=data.champions,
            items=data.items,
            rules=data.rules,
            rng=self.rng,
        )
        self.combat_resolver = CombatResolver(data.traits, data.rules, self.rng)

    @classmethod
    def from_config(
        cls, config: dict[str, Any], logger: SimulationLogger, seed: int, game_index: int = 0
    ) -> "TFTGame":
        set_root = Path(config["paths"]["set_root"])
        data = load_set_data(set_root)
        return cls(data=data, config=config, logger=logger, seed=seed, game_index=game_index)

    def setup_game(self) -> None:
        rules = self.data.rules
        simulation_config = self.config["simulation"]
        num_players = int(simulation_config.get("num_players", 8))
        raw_agent_types = simulation_config.get("agent_types", ["random"])
        if isinstance(raw_agent_types, str):
            agent_types = [raw_agent_types] * num_players
        else:
            agent_types = list(raw_agent_types)
            if len(agent_types) == 1:
                agent_types = agent_types * num_players
        if len(agent_types) != num_players:
            raise ValueError("simulation.agent_types must contain one strategy per player")
        agents = strategies_from_names(agent_types, self.seed + self.game_index * 100)
        board_capacity = max(int(size) for size in rules["board_size_by_level"].values())
        board_rows = int(rules.get("board_rows", 3))
        board_columns = int(rules.get("board_columns", 7))
        for index, agent in enumerate(agents, start=1):
            player_id = f"P{index}"
            self.players.append(
                Player(
                    player_id=player_id,
                    agent=agent,
                    hp=int(rules["starting_hp"]),
                    gold=int(rules["starting_gold"]),
                    level=int(rules["starting_level"]),
                    xp=int(rules.get("starting_xp", 0)),
                    board=Board(
                        max_slots=board_capacity,
                        rows=board_rows,
                        columns=board_columns,
                    ),
                    bench=Bench(size=int(rules["bench_size"])),
                    shop=Shop(size=int(rules["shop_size"])),
                    item_bench=ItemBench(size=int(rules.get("item_bench_size", 10))),
                    item_catalog=self.data.items,
                )
            )
        self.logger.start_game(
            game_index=self.game_index + 1,
            seed=self.seed,
            patch_snapshot=str(self.data.rules.get("patch_snapshot")),
            players=[
                {
                    "player_id": player.player_id,
                    "strategy": player.agent.strategy_name,
                }
                for player in self.players
            ],
        )
        self.logger.summary(
            f"Game {self.game_index + 1} setup complete",
            players=len(self.players),
            seed=self.seed,
            patch_snapshot=self.data.rules.get("patch_snapshot"),
        )

    def run(self) -> GameResult:
        self.setup_game()
        max_rounds = int(self.config["simulation"].get("max_rounds", self.data.rules["max_rounds"]))
        while len(self.alive_players()) > 1 and self.round_number < max_rounds:
            self.round_number += 1
            self.run_round()
        placements = self._final_placements()
        self.logger.summary(
            f"Game {self.game_index + 1} finished",
            rounds=self.round_number,
            winner=placements[0],
        )
        trace_path = self.logger.end_game(
            placements=placements,
            rounds_played=self.round_number,
        )
        if trace_path is not None:
            self.logger.summary(
                "Game trace exported",
                path=str(trace_path),
            )
        return GameResult(placements=placements, rounds_played=self.round_number)

    def run_round(self) -> None:
        context = self._round_context(self.round_number)
        round_type = "pve" if context.is_pve else "carousel+pvp" if context.is_carousel else "pvp"
        self.logger.start_round(
            round_number=context.round_number,
            round_label=context.label,
            round_type=round_type,
            alive_players=[player.player_id for player in self.alive_players()],
        )
        self.logger.analytics(
            f"Passes to round {context.label}",
            alive=len(self.alive_players()),
            label=context.label,
            round_type=round_type,
        )

        if context.is_carousel:
            self._resolve_carousel(context)

        # Technical meaning:
        # - every live player gets a planning phase before combat;
        # - the agent only mutates state through the public player API.
        #
        # TFT meaning:
        # - income is paid at the start of the round;
        # - the shop refreshes;
        # - the bot buys units / XP / rerolls / deploys before the fight.
        planning_players = self.alive_players()
        round_income_lines: list[str] = []
        round_shop_lines: list[str] = []
        for player in planning_players:
            active_bonus_gold = int(
                player.active_trait_bonuses(self.data.rules, self.data.traits).get("bonus_gold", 0.0)
            )
            income = player.gain_income(
                base_income=context.base_income,
                rules=self.data.rules,
                active_bonus_gold=active_bonus_gold,
                include_streak_bonus=not context.is_pve,
                logger=self.logger,
                emit_log=True,
            )
            offers = player.prepare_shop(
                self.shop_manager,
                self.logger,
                emit_log=True,
            )
            round_income_lines.append(
                self._round_income_summary(player.player_id, income)
            )
            round_shop_lines.append(
                f"{player.player_id} shop={self._offers_summary(offers)}"
            )
        self.logger.analytics(
            "Distributes round resources",
            summary=" ; ".join(round_income_lines),
        )
        self.logger.analytics(
            "Refreshes planning shops",
            summary=" ; ".join(round_shop_lines),
        )
        for player in planning_players:
            player.execute_agent_round(
                round_number=self.round_number,
                round_label=context.label,
                is_pve_round=context.is_pve,
                is_carousel_round=context.is_carousel,
                rules=self.data.rules,
                shop_manager=self.shop_manager,
                logger=self.logger,
            )
        team_recaps = "\n".join(
            player.team_recap(self.data.rules)
            for player in planning_players
        )
        self.logger.analytics(
            "Recaps team state before combat",
            summary=team_recaps,
        )
        pirate_players = self._pirate_players()

        if context.is_pve:
            self._resolve_pve_round(context)
            self._finalize_pending_carousel_claims()
            self._mark_eliminations()
            self._grant_passive_xp()
            self._capture_round_end_snapshots()
            return

        for pairing in self._pairings():
            result = self.combat_resolver.resolve_combat(
                left_player_id=pairing.left.player_id,
                left_units=pairing.left.active_units(self.data.rules),
                right_player_id=pairing.right.player_id,
                right_units=pairing.right.active_units(self.data.rules),
                round_number=self.round_number,
                round_label=context.label,
                logger=self.logger,
            )
            if pairing.is_ghost:
                self._apply_ghost_result(pairing.left, pairing.right, result)
            else:
                self._apply_duel_result(pairing.left, pairing.right, result)

        self._apply_pirate_gold(pirate_players, context)
        self._finalize_pending_carousel_claims()
        self._mark_eliminations()
        self._grant_passive_xp()
        self._capture_round_end_snapshots()

    def alive_players(self) -> list[Player]:
        return [player for player in self.players if player.is_alive()]

    def _pairings(self) -> list[Pairing]:
        alive = self.alive_players()
        self.rng.shuffle(alive)
        pairings: list[Pairing] = []
        if len(alive) % 2 == 1 and len(alive) >= 3:
            ghost_player = alive.pop()
            ghost_source = self.rng.choice(alive)
            pairings.append(Pairing(left=ghost_player, right=ghost_source, is_ghost=True))
            self.logger.analytics(
                "Ghost board assigned",
                player_id=ghost_player.player_id,
                ghost_source=ghost_source.player_id,
                round=self.round_number,
            )
        pairings.extend(
            Pairing(left=left, right=right)
            for left, right in zip(alive[::2], alive[1::2])
        )
        return pairings

    def _resolve_pve_round(self, context: RoundContext) -> None:
        encounter = NEUTRAL_ENCOUNTERS.get(context.label)
        if encounter is None:
            self.logger.analytics("Missing PvE encounter definition", label=context.label)
            return
        for player in self.alive_players():
            result = self.combat_resolver.resolve_combat(
                left_player_id=player.player_id,
                left_units=player.active_units(self.data.rules),
                right_player_id=encounter.description,
                right_units=encounter.build_units(),
                round_number=self.round_number,
                round_label=context.label,
                logger=self.logger,
            )
            if result.winner_id == player.player_id:
                player.apply_combat_result(
                    won=True,
                    damage_taken=0,
                    round_number=self.round_number,
                    affect_streak=False,
                    logger=self.logger,
                )
                self.logger.analytics(
                    "PvE encounter cleared",
                    player_id=player.player_id,
                    encounter=encounter.description,
                    duration=round(result.duration, 2),
                )
                self._grant_pve_loot(player, context)
                continue
            player.apply_combat_result(
                won=False,
                damage_taken=result.damage_to_left,
                round_number=self.round_number,
                affect_streak=False,
                logger=self.logger,
            )
            self.logger.analytics(
                "PvE encounter lost",
                player_id=player.player_id,
                encounter=encounter.description,
                damage=result.damage_to_left,
                duration=round(result.duration, 2),
            )

    def _apply_duel_result(self, left: Player, right: Player, result: CombatResult) -> None:
        if result.winner_id is None:
            left.apply_combat_result(
                won=False,
                damage_taken=result.damage_to_left,
                round_number=self.round_number,
                logger=self.logger,
            )
            right.apply_combat_result(
                won=False,
                damage_taken=result.damage_to_right,
                round_number=self.round_number,
                logger=self.logger,
            )
            self.logger.analytics(
                "Combat resolved: draw",
                left=left.player_id,
                right=right.player_id,
                left_survivors=result.left_survivors,
                right_survivors=result.right_survivors,
                left_damage=result.damage_to_left,
                right_damage=result.damage_to_right,
                duration=round(result.duration, 2),
            )
            return

        winner = left if left.player_id == result.winner_id else right
        loser = right if winner is left else left
        winner.apply_combat_result(
            won=True,
            damage_taken=0,
            round_number=self.round_number,
            logger=self.logger,
        )
        winner.award_pvp_win_gold(self.logger)
        loser.apply_combat_result(
            won=False,
            damage_taken=result.damage_to_right if loser is right else result.damage_to_left,
            round_number=self.round_number,
            logger=self.logger,
        )
        self.logger.analytics(
            f"Combat resolved: {winner.player_id} beats {loser.player_id}",
            left_survivors=result.left_survivors,
            right_survivors=result.right_survivors,
            damage=result.damage_to_right if loser is right else result.damage_to_left,
            duration=round(result.duration, 2),
        )

    def _apply_ghost_result(self, player: Player, ghost_source: Player, result: CombatResult) -> None:
        # Technical meaning:
        # - only the real player fighting the ghost can gain/lose HP and streak;
        # - the copied board is read-only and never damages the source player.
        #
        # TFT meaning:
        # - when the lobby has an odd number of live players, one board can fight
        #   a "ghost" version of someone else;
        # - beating the ghost still counts as a normal PvP win for the real player.
        if result.winner_id == player.player_id:
            player.apply_combat_result(
                won=True,
                damage_taken=0,
                round_number=self.round_number,
                logger=self.logger,
            )
            player.award_pvp_win_gold(self.logger)
            self.logger.analytics(
                "Ghost combat won",
                player_id=player.player_id,
                ghost_source=ghost_source.player_id,
                duration=round(result.duration, 2),
            )
            return
        player.apply_combat_result(
            won=False,
            damage_taken=result.damage_to_left,
            round_number=self.round_number,
            logger=self.logger,
        )
        self.logger.analytics(
            "Ghost combat lost",
            player_id=player.player_id,
            ghost_source=ghost_source.player_id,
            damage=result.damage_to_left,
            duration=round(result.duration, 2),
        )

    def _mark_eliminations(self) -> None:
        eliminated = [
            player
            for player in self.players
            if player.hp <= 0 and player.placement is None
        ]
        if not eliminated:
            return
        eliminated.sort(key=lambda player: (player.eliminated_on_round or self.round_number, player.hp))
        remaining_places = list(
            range(len(self.alive_players()) + len(eliminated), len(self.alive_players()), -1)
        )
        for place, player in zip(remaining_places, eliminated):
            self.shop_manager.release_shop(player.shop)
            self.shop_manager.release_units(player.roster())
            if player.pending_carousel_claim is not None:
                self.shop_manager.release_units([player.pending_carousel_claim.unit])
                player.pending_carousel_claim = None
            player.board.clear()
            player.bench.slots.clear()
            player.item_bench.slots.clear()
            player.placement = place
            self.logger.summary(
                f"{player.player_id} eliminated",
                place=place,
                round=self.round_number,
            )

    def _pirate_players(self) -> list[Player]:
        pirate_players: list[Player] = []
        for player in self.alive_players():
            pirate_count = player.active_trait_counts(self.data.rules).get("Pirate", 0)
            if pirate_count >= 3:
                pirate_players.append(player)
        return pirate_players

    def _apply_pirate_gold(self, pirate_players: list[Player], context: RoundContext) -> None:
        if context.is_pve:
            return
        expected_value = int(
            self.data.rules.get("actual_rules", {}).get("pirate_bonus_gold_expected_value", 0)
        )
        if expected_value <= 0:
            return
        for player in pirate_players:
            if not player.is_alive():
                continue
            # The archived Pirate trait documents a 0-4 gold chest with average 2
            # on the Set 1 launch patch. The exact per-roll distribution is not
            # encoded here, so the simulator uses the sourced expected value
            # instead of inventing a chest RNG table.
            player.award_gold(
                expected_value,
                reason="Pirate chest expected value",
                logger=self.logger,
            )

    def _final_placements(self) -> list[str]:
        alive = [player for player in self.players if player.placement is None]
        alive.sort(key=lambda player: (player.hp, player.wins), reverse=True)
        for place, player in enumerate(alive, start=1):
            player.placement = place
        ordered = sorted(self.players, key=lambda player: player.placement or 99)
        return [player.player_id for player in ordered]

    def _round_context(self, round_number: int) -> RoundContext:
        label = self._round_label(round_number)
        return RoundContext(
            round_number=round_number,
            label=label,
            is_pve=label in self._pve_rounds(),
            is_carousel=label in self._carousel_rounds(),
            base_income=self._base_income_for_round(label),
        )

    def _round_label(self, round_number: int) -> str:
        # The simulator starts after the opening carousel, so simulated round 1
        # maps to real round 1-2.
        if round_number <= 3:
            return f"1-{round_number + 1}"
        stage_offset = round_number - 4
        stage = 2 + stage_offset // 7
        stage_round = 1 + stage_offset % 7
        return f"{stage}-{stage_round}"

    def _base_income_for_round(self, round_label: str) -> int:
        actual_rules = self.data.rules.get("actual_rules", {})
        passive_income = actual_rules.get("passive_income_by_round", {})
        if round_label in passive_income:
            return int(passive_income[round_label])
        if self._stage_round_number(round_label) >= 2:
            trailing = passive_income.get("2-2+")
            if trailing is not None:
                return int(trailing)
        return int(self.data.rules["base_income"])

    def _carousel_rounds(self) -> set[str]:
        actual_rules = self.data.rules.get("actual_rules", {})
        return {str(label) for label in actual_rules.get("carousel_rounds", [])}

    def _pve_rounds(self) -> dict[str, str]:
        actual_rules = self.data.rules.get("actual_rules", {})
        return {
            str(label): str(encounter)
            for label, encounter in actual_rules.get("pve_rounds", {}).items()
        }

    @staticmethod
    def _stage_round_number(round_label: str) -> int:
        return int(round_label.split("-", maxsplit=1)[1])

    def _grant_passive_xp(self) -> None:
        xp_lines: list[str] = []
        for player in self.alive_players():
            xp_result = player.gain_passive_xp(
                self.data.rules,
                self.logger,
                emit_log=True,
            )
            if xp_result is None:
                continue
            xp_lines.append(
                (
                    f"{player.player_id} xp {xp_result['xp_before']}->{xp_result['xp_after']} "
                    f"(delta={xp_result['delta']}, level {xp_result['level_before']}->{xp_result['level_after']})"
                )
            )
        if xp_lines:
            self.logger.analytics(
                "Grants passive XP",
                summary=" ; ".join(xp_lines),
            )

    def _capture_round_end_snapshots(self) -> None:
        for player in self.players:
            self.logger.snapshot_player_state(
                player_id=player.player_id,
                phase="round_end",
                state=player.trace_state(self.data.rules),
            )

    def _finalize_pending_carousel_claims(self) -> None:
        for player in self.players:
            player.try_claim_pending_carousel_at_round_end(
                shop_manager=self.shop_manager,
                logger=self.logger,
            )

    def _grant_pve_loot(self, player: Player, context: RoundContext) -> None:
        # Technical meaning:
        # - the archived wiki documents guaranteed orb drops by PvE win and the
        #   extra rare-box behavior of epic monsters, but not a complete public
        #   internal loot table for Set 1;
        # - this simulator therefore maps orb rarities to deterministic rewards
        #   instead of inventing unsourced hidden probabilities.
        #
        # TFT meaning:
        # - early monster rounds inject economy;
        # - Krugs/Wolves/Raptors are the main source of components;
        # - epic monsters add a combined item on top of their normal orb drops.
        label = context.label
        if label in {"1-2", "1-3", "1-4"}:
            self._grant_common_orb(player)
            return
        if label in {"2-7", "3-7", "4-7"}:
            self._grant_uncommon_orb(player)
            return
        if label == "5-7":
            self._grant_rare_orb(player)
            self._grant_common_orb(player)
            self._grant_common_orb(player)
            return
        if label in {"6-7", "7-7"}:
            self._grant_rare_orb(player)
            self._grant_common_orb(player)
            self._grant_uncommon_orb(player)

    def _grant_common_orb(self, player: Player) -> None:
        player.award_gold(3, reason="Common PvE orb", logger=self.logger)

    def _grant_uncommon_orb(self, player: Player) -> None:
        components = sorted(
            item.name
            for item in self.data.items.values()
            if item.is_component and item.name != "Spatula"
        )
        if not components:
            self._grant_common_orb(player)
            return
        player.give_item_by_name(
            self.rng.choice(components),
            logger=self.logger,
            reason="Uncommon PvE orb",
        )

    def _grant_rare_orb(self, player: Player) -> None:
        advanced_items = sorted(
            item.name
            for item in self.data.items.values()
            if len(item.components) == 2
        )
        if not advanced_items:
            self._grant_uncommon_orb(player)
            return
        player.give_item_by_name(
            self.rng.choice(advanced_items),
            logger=self.logger,
            reason="Rare PvE orb",
        )

    def _resolve_carousel(self, context: RoundContext) -> None:
        alive = self.alive_players()
        if not alive:
            return
        offers = self.carousel_manager.generate_offers(
            round_label=context.label,
            shop_pool=self.shop_manager.pool,
            by_cost=self.shop_manager.by_cost,
        )
        if not offers:
            return

        # Technical meaning:
        # - the real game lets players walk and collide with units;
        # - this simulator resolves that movement-free version by ordering picks
        #   from lowest HP to highest HP, then asking the bot to choose an offer.
        #
        # TFT meaning:
        # - carousel is a comeback mechanic;
        # - weaker players draft first and can secure stronger champions/items.
        ordered_players = sorted(
            alive,
            key=lambda player: (player.hp, self.rng.random()),
        )
        remaining = list(offers)
        for player in ordered_players:
            if not remaining:
                break
            observation = player.build_observation(
                round_number=context.round_number,
                round_label=context.label,
                is_pve_round=context.is_pve,
                is_carousel_round=True,
                rules=self.data.rules,
            )
            offer_views = tuple(offer.as_view() for offer in remaining)
            choice = player.agent.choose_carousel_offer(observation, offer_views)
            if choice < 0 or choice >= len(remaining):
                choice = 0
            picked = remaining.pop(choice)
            player.claim_carousel_unit(
                picked.build_unit(team_id=0),
                picked.item_name,
                logger=self.logger,
            )
            self.logger.analytics(
                "Carousel pick resolved",
                player_id=player.player_id,
                champion=picked.template.name,
                cost=picked.template.cost,
                item=picked.item_name,
                round=context.label,
            )
        self.carousel_manager.release_unpicked(remaining, self.shop_manager.pool)

    @staticmethod
    def _round_income_summary(player_id: str, income: dict[str, int]) -> str:
        return (
            f"{player_id} gold {income['gold_before']}->{income['gold_after']} "
            f"(delta={income['delta']}, base={income['base']}, interest={income['interest']}, "
            f"streak={income['streak_bonus']}, trait={income['trait_gold']})"
        )

    @staticmethod
    def _offers_summary(offers: list[dict[str, Any] | None]) -> str:
        labels: list[str] = []
        for offer in offers:
            if offer is None:
                labels.append("-")
                continue
            labels.append(f"{offer['name']}({offer['cost']})")
        return " / ".join(labels)
