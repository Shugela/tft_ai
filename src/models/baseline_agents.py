from __future__ import annotations

import random
from typing import Sequence

from src.models.agent import Agent, AgentAction, PlayerObservation, ShopOfferView, UnitView


class RandomAgent(Agent):
    def __init__(self, seed: int | None = None) -> None:
        super().__init__("random", seed)
        self.rng = random.Random(seed)

    def plan_round(self, observation: PlayerObservation) -> list[AgentAction]:
        actions: list[AgentAction] = []
        pending_action = _pending_carousel_action_random(self.rng, observation)
        if pending_action is not None:
            actions.append(pending_action)
        indices = list(range(len(observation.shop_offers)))
        self.rng.shuffle(indices)
        for index in indices:
            if self.rng.random() < 0.45:
                actions.append(AgentAction("buy_offer", index))
        if len(observation.bench_units) >= 2 and self.rng.random() < 0.10:
            source, target = self.rng.sample(range(len(observation.bench_units)), k=2)
            actions.append(AgentAction("move_bench_unit", (source, target)))
        if observation.gold >= 8 and self.rng.random() < 0.35:
            actions.append(AgentAction("buy_xp"))
        if observation.gold >= 4 and self.rng.random() < 0.20:
            actions.append(AgentAction("refresh_shop"))
        actions.append(AgentAction("end_phase"))
        return actions


class GreedyAgent(Agent):
    def __init__(self, seed: int | None = None) -> None:
        super().__init__("greedy", seed)

    def plan_round(self, observation: PlayerObservation) -> list[AgentAction]:
        pending_action = _pending_carousel_action_greedy(observation)
        ranked_offers = sorted(
            enumerate(observation.shop_offers),
            key=lambda item: item[1].score / max(item[1].cost, 1),
            reverse=True,
        )
        actions: list[AgentAction] = []
        if pending_action is not None:
            actions.append(pending_action)
        for index, offer in ranked_offers:
            if offer.score >= 75:
                actions.append(AgentAction("buy_offer", index))
        if observation.gold >= 12 and observation.level < 8:
            actions.append(AgentAction("buy_xp"))
        actions.append(AgentAction("end_phase"))
        return actions


class SynergyAgent(Agent):
    def __init__(self, seed: int | None = None) -> None:
        super().__init__("synergy", seed)

    def plan_round(self, observation: PlayerObservation) -> list[AgentAction]:
        pending_action = _pending_carousel_action_greedy(observation)
        current_counts = self._trait_counts((*observation.board_units, *observation.bench_units))
        ranked_offers = sorted(
            enumerate(observation.shop_offers),
            key=lambda item: self._synergy_score(item[1], current_counts),
            reverse=True,
        )
        actions: list[AgentAction] = []
        if pending_action is not None:
            actions.append(pending_action)
        for index, offer in ranked_offers:
            if self._synergy_score(offer, current_counts) >= 2:
                actions.append(AgentAction("buy_offer", index))
        if observation.gold >= 16 and observation.level < 9:
            actions.append(AgentAction("buy_xp"))
        actions.append(AgentAction("end_phase"))
        return actions

    @staticmethod
    def _synergy_score(offer: ShopOfferView, current_counts: dict[str, int]) -> float:
        shared = sum(current_counts.get(tag, 0) for tag in (*offer.traits, *offer.classes))
        return shared * 3 + offer.score / max(offer.cost, 1)


class EconomyAgent(Agent):
    def __init__(self, seed: int | None = None) -> None:
        super().__init__("economy", seed)

    def plan_round(self, observation: PlayerObservation) -> list[AgentAction]:
        pending_action = _pending_carousel_action_greedy(observation)
        ranked_offers = sorted(
            enumerate(observation.shop_offers),
            key=lambda item: (item[1].cost <= 2, item[1].score),
            reverse=True,
        )
        actions: list[AgentAction] = []
        if pending_action is not None:
            actions.append(pending_action)
        reserve_gold = 20 if observation.round_number < 8 else 10
        committed_gold = 0
        for index, offer in ranked_offers:
            if offer.cost <= 2 and observation.gold - committed_gold - offer.cost >= reserve_gold:
                actions.append(AgentAction("buy_offer", index))
                committed_gold += offer.cost
        if observation.gold >= 24 and observation.level < 8:
            actions.append(AgentAction("buy_xp"))
        actions.append(AgentAction("end_phase"))
        return actions


def build_agent(strategy_name: str, seed: int | None = None) -> Agent:
    normalized = strategy_name.strip().lower()
    factories = {
        "random": RandomAgent,
        "greedy": GreedyAgent,
        "synergy": SynergyAgent,
        "economy": EconomyAgent,
    }
    try:
        return factories[normalized](seed=seed)
    except KeyError as exc:
        available = ", ".join(sorted(factories))
        raise ValueError(
            f"Unknown agent strategy '{strategy_name}'. Available: {available}"
        ) from exc


def strategies_from_names(names: Sequence[str], base_seed: int) -> list[Agent]:
    return [build_agent(name, seed=base_seed + index) for index, name in enumerate(names)]


def _pending_carousel_action_random(
    rng: random.Random,
    observation: PlayerObservation,
) -> AgentAction | None:
    if observation.pending_carousel_unit is None:
        return None
    weakest = _weakest_bench_unit(observation.bench_units)
    if weakest is None or weakest.bench_index is None:
        return AgentAction("discard_pending_carousel")
    if rng.random() < 0.65:
        return AgentAction("sell_bench_unit", weakest.bench_index)
    return AgentAction("discard_pending_carousel")


def _pending_carousel_action_greedy(observation: PlayerObservation) -> AgentAction | None:
    pending = observation.pending_carousel_unit
    if pending is None:
        return None
    weakest = _weakest_bench_unit(observation.bench_units)
    if weakest is None or weakest.bench_index is None:
        return AgentAction("discard_pending_carousel")
    if pending.score >= weakest.score:
        return AgentAction("sell_bench_unit", weakest.bench_index)
    return AgentAction("discard_pending_carousel")


def _weakest_bench_unit(units: tuple[UnitView, ...]) -> UnitView | None:
    if not units:
        return None
    return min(
        units,
        key=lambda unit: (unit.score, unit.cost, unit.star_level, unit.name),
    )
