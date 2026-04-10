from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, UTC
from enum import Enum
from pathlib import Path
from typing import Any


class LogMode(str, Enum):
    DEBUG = "DEBUG"
    ANALYTICS = "ANALYTICS"
    REPLAY = "REPLAY"


@dataclass(slots=True)
class LogEvent:
    category: str
    message: str
    payload: dict[str, Any]
    speaker: str
    speaker_scope: str
    player_ids: tuple[str, ...]
    game_index: int | None
    round_number: int | None
    round_label: str | None
    created_at: str = field(
        default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds")
    )


class SimulationLogger:
    PLAYER_ID_RE = re.compile(r"\bP\d+\b")
    RESET = "\033[0m"
    MASTER_SPEAKER = "MASTER"
    SPEAKER_COLORS = {
        MASTER_SPEAKER: "\033[97m",
        "P1": "\033[91m",
        "P2": "\033[92m",
        "P3": "\033[93m",
        "P4": "\033[94m",
        "P5": "\033[95m",
        "P6": "\033[96m",
        "P7": "\033[31m",
        "P8": "\033[32m",
    }

    def __init__(
        self,
        mode: LogMode = LogMode.ANALYTICS,
        *,
        output_dir: str | Path = "logs",
        enable_colors: bool = True,
        export_json: bool = True,
    ) -> None:
        self.mode = mode
        self.output_dir = Path(output_dir)
        self.enable_colors = enable_colors
        self.export_json = export_json
        self.events: list[LogEvent] = []
        self.trace_files: list[Path] = []
        self.current_game: dict[str, Any] | None = None
        self.current_round: dict[str, Any] | None = None

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> "SimulationLogger":
        logger_config = config.get("logger", {})
        mode_name = str(logger_config.get("mode", LogMode.ANALYTICS.value)).upper()
        return cls(
            LogMode(mode_name),
            output_dir=logger_config.get("output_dir", "logs"),
            enable_colors=bool(logger_config.get("colors", True)),
            export_json=bool(logger_config.get("export_json", True)),
        )

    def start_game(
        self,
        *,
        game_index: int,
        seed: int,
        patch_snapshot: str | None,
        players: list[dict[str, str]],
    ) -> None:
        self.current_round = None
        self.current_game = {
            "game_index": game_index,
            "seed": seed,
            "patch_snapshot": patch_snapshot,
            "logger_mode": self.mode.value,
            "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "players": players,
            "game_events": [],
            "rounds": [],
            "summary": {},
        }

    def start_round(
        self,
        *,
        round_number: int,
        round_label: str,
        round_type: str,
        alive_players: list[str],
    ) -> None:
        if self.current_game is None:
            return
        self.current_round = {
            "round_number": round_number,
            "label": round_label,
            "round_type": round_type,
            "alive_players": alive_players,
            "master_events": [],
            "players": {},
        }
        self.current_game["rounds"].append(self.current_round)

    def snapshot_player_state(
        self,
        *,
        player_id: str,
        phase: str,
        state: dict[str, Any],
    ) -> None:
        if self.current_round is None:
            return
        bucket = self._ensure_player_round_bucket(player_id)
        bucket["snapshots"].append(
            {
                "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "phase": phase,
                "state": self._json_ready(state),
            }
        )

    def end_game(
        self,
        *,
        placements: list[str],
        rounds_played: int,
    ) -> Path | None:
        if self.current_game is None:
            return None
        self.current_game["summary"] = {
            "placements": placements,
            "rounds_played": rounds_played,
            "ended_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        output_path: Path | None = None
        if self.export_json:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            output_path = self.output_dir / (
                f"game_{int(self.current_game['game_index']):03d}_seed_{int(self.current_game['seed'])}.json"
            )
            output_path.write_text(
                json.dumps(self.current_game, indent=2, ensure_ascii=True),
                encoding="utf-8",
            )
            self.trace_files.append(output_path)
        self.current_game = None
        self.current_round = None
        return output_path

    def debug(self, message: str, **payload: Any) -> None:
        self._record("DEBUG", message, payload)

    def analytics(self, message: str, **payload: Any) -> None:
        self._record("ANALYTICS", message, payload)

    def replay(self, message: str, **payload: Any) -> None:
        self._record("REPLAY", message, payload)

    def summary(self, message: str, **payload: Any) -> None:
        self._record("SUMMARY", message, payload)

    def _record(self, category: str, message: str, payload: dict[str, Any]) -> None:
        normalized_payload = self._json_ready(payload)
        player_ids = self._extract_player_ids(message, normalized_payload)
        speaker, speaker_scope = self._speaker_for_event(message, normalized_payload, player_ids)
        event = LogEvent(
            category=category,
            message=message,
            payload=normalized_payload,
            speaker=speaker,
            speaker_scope=speaker_scope,
            player_ids=player_ids,
            game_index=int(self.current_game["game_index"]) if self.current_game is not None else None,
            round_number=(
                int(self.current_round["round_number"])
                if self.current_round is not None
                else None
            ),
            round_label=(
                str(self.current_round["label"])
                if self.current_round is not None
                else None
            ),
        )
        self.events.append(event)
        self._append_to_trace(event)
        if self._should_print(category):
            print(self._format_event(event))

    def _should_print(self, category: str) -> bool:
        if category == "SUMMARY":
            return True
        if self.mode is LogMode.DEBUG:
            return True
        if self.mode is LogMode.ANALYTICS:
            return category in {"ANALYTICS"}
        return category in {"REPLAY"}

    def _append_to_trace(self, event: LogEvent) -> None:
        if self.current_game is None:
            return
        trace_event = {
            "created_at": event.created_at,
            "category": event.category,
            "speaker": event.speaker,
            "speaker_scope": event.speaker_scope,
            "message": event.message,
            "payload": event.payload,
        }
        if self.current_round is None:
            self.current_game["game_events"].append(trace_event)
            return
        if event.player_ids:
            for player_id in event.player_ids:
                bucket = self._ensure_player_round_bucket(player_id)
                bucket["actions"].append(trace_event)
            if len(event.player_ids) > 1 or event.speaker_scope == "master":
                self.current_round["master_events"].append(trace_event)
            return
        self.current_round["master_events"].append(trace_event)

    def _ensure_player_round_bucket(self, player_id: str) -> dict[str, Any]:
        if self.current_round is None:
            raise RuntimeError("No active round to attach player events to")
        players = self.current_round["players"]
        if player_id not in players:
            players[player_id] = {
                "actions": [],
                "snapshots": [],
            }
        return players[player_id]

    def _extract_player_ids(self, message: str, payload: dict[str, Any]) -> tuple[str, ...]:
        found: set[str] = set(self.PLAYER_ID_RE.findall(message))
        for key in ("player_id", "left", "right", "ghost_source"):
            value = payload.get(key)
            if isinstance(value, str):
                found.update(self.PLAYER_ID_RE.findall(value))
        return tuple(sorted(found, key=self._player_sort_key))

    def _speaker_for_event(
        self,
        message: str,
        payload: dict[str, Any],
        player_ids: tuple[str, ...],
    ) -> tuple[str, str]:
        explicit_player = payload.get("player_id")
        if isinstance(explicit_player, str):
            return explicit_player, "player"
        if len(player_ids) == 1 and message.startswith(f"{player_ids[0]}:"):
            return player_ids[0], "player"
        return self.MASTER_SPEAKER, "master"

    @classmethod
    def _player_sort_key(cls, player_id: str) -> tuple[int, str]:
        try:
            return (int(player_id[1:]), player_id)
        except ValueError:
            return (999, player_id)

    def _format_event(self, event: LogEvent) -> str:
        message = self._display_message(event)
        round_prefix = f"[{event.round_label}] " if event.round_label else ""
        suffix = ""
        if event.payload:
            pairs = ", ".join(f"{key}={value}" for key, value in event.payload.items())
            suffix = f" | {pairs}"
        line = f"{round_prefix}[{event.category}] [{event.speaker}] {message}{suffix}"
        return self._colorize(line, event.speaker)

    def _display_message(self, event: LogEvent) -> str:
        prefix = f"{event.speaker}:"
        if event.message.startswith(prefix):
            return event.message[len(prefix) :].lstrip()
        return event.message

    def _colorize(self, text: str, speaker: str) -> str:
        if not self.enable_colors:
            return text
        color = self.SPEAKER_COLORS.get(speaker, self.SPEAKER_COLORS[self.MASTER_SPEAKER])
        return f"{color}{text}{self.RESET}"

    def _json_ready(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {str(key): self._json_ready(nested) for key, nested in value.items()}
        if isinstance(value, tuple):
            return [self._json_ready(item) for item in value]
        if isinstance(value, list):
            return [self._json_ready(item) for item in value]
        if isinstance(value, set):
            return [self._json_ready(item) for item in sorted(value, key=str)]
        return value
