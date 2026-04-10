from __future__ import annotations

import argparse
import secrets
from statistics import mean

from src.config import load_config
from src.core.game import TFTGame
from src.utils.logger import SimulationLogger


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run TFT Set 1 simulations.")
    parser.add_argument("--config", default="config.yml", help="Path to config.yml")
    parser.add_argument("--games", type=int, default=None, help="Override number of games")
    parser.add_argument("--seed", type=int, default=None, help="Override base seed")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config = load_config(args.config)
    if args.games is not None:
        config.setdefault("simulation", {})["games"] = args.games

    logger = SimulationLogger.from_config(config)
    games = int(config["simulation"].get("games", 1))
    configured_seed = config["simulation"].get("seed")
    if args.seed is not None:
        base_seed = args.seed
    elif configured_seed is not None:
        base_seed = int(configured_seed)
    else:
        # No explicit seed means "fresh random run". A cryptographically strong
        # source is unnecessary for gameplay itself, but it guarantees we do not
        # accidentally reuse a predictable fixed seed between launches.
        base_seed = secrets.randbelow(2**31 - 1) + 1
    results = []
    for game_index in range(games):
        game = TFTGame.from_config(
            config,
            logger=logger,
            seed=base_seed + game_index,
            game_index=game_index,
        )
        results.append(game.run())
    placement_stats = aggregate_placements(results)
    logger.summary("Series complete", games=games)
    for player_id, average_place in placement_stats.items():
        print(f"{player_id}: average_place={average_place:.2f}")


def aggregate_placements(results: list[object]) -> dict[str, float]:
    placements: dict[str, list[int]] = {}
    for result in results:
        for position, player_id in enumerate(result.placements, start=1):
            placements.setdefault(player_id, []).append(position)
    return {
        player_id: mean(player_positions)
        for player_id, player_positions in sorted(placements.items())
    }


if __name__ == "__main__":
    main()
