from __future__ import annotations

from dataclasses import dataclass, field

from src.entities.champion_unit import ChampionUnit


@dataclass(frozen=True, slots=True)
class HexCell:
    row: int
    column: int


@dataclass(slots=True)
class Board:
    # Set 1 boards use 3 rows of 7 hexes per player.
    #
    # Technical meaning:
    # - `rows * columns` is the number of legal positions where a unit can stand.
    # - `slots` stores only the units currently deployed on the battlefield.
    #
    # TFT meaning:
    # - this is the combat board, not the bench;
    # - you can own more units than you can field, but only units on these hexes
    #   participate in combat.
    max_slots: int = 9
    rows: int = 3
    columns: int = 7
    slots: list[ChampionUnit] = field(default_factory=list)

    def active_units(self, board_limit: int) -> list[ChampionUnit]:
        self._normalize_positions()
        return sorted(self.slots, key=lambda unit: unit.position)[:board_limit]

    def capacity(self) -> int:
        return self.rows * self.columns

    def place_unit(self, unit: ChampionUnit, position: int | None = None) -> bool:
        self._normalize_positions()
        if unit in self.slots or len(self.slots) >= self.max_slots:
            return False
        chosen_position = position if position is not None else self.first_open_position()
        if chosen_position is None or not self.is_valid_position(chosen_position):
            return False
        if any(existing.position == chosen_position for existing in self.slots):
            return False
        unit.position = chosen_position
        self.slots.append(unit)
        self.slots.sort(key=lambda existing: existing.position)
        return True

    def move_unit(self, unit: ChampionUnit, position: int) -> bool:
        self._normalize_positions()
        if unit not in self.slots or not self.is_valid_position(position):
            return False
        blocker = self.unit_at(position)
        if blocker is not None and blocker is not unit:
            return False
        unit.position = position
        self.slots.sort(key=lambda existing: existing.position)
        return True

    def swap_positions(self, first: ChampionUnit, second: ChampionUnit) -> bool:
        self._normalize_positions()
        if first not in self.slots or second not in self.slots:
            return False
        first.position, second.position = second.position, first.position
        self.slots.sort(key=lambda existing: existing.position)
        return True

    def unit_at(self, position: int) -> ChampionUnit | None:
        for unit in self.slots:
            if unit.position == position:
                return unit
        return None

    def remove_unit(self, unit: ChampionUnit) -> bool:
        try:
            self.slots.remove(unit)
            return True
        except ValueError:
            return False

    def clear(self) -> None:
        self.slots.clear()

    def set_units(self, units: list[ChampionUnit], board_limit: int) -> None:
        # TFT lets the player place units on specific hexes. The simulator still
        # auto-deploys units, so we keep a deterministic placement policy here.
        #
        # Technical meaning:
        # - `Player.deploy_best_board` decides which units are worth fielding;
        # - `Board.set_units` decides where they stand on the 3x7 arena.
        #
        # TFT meaning:
        # - melee / tank pieces should naturally gravitate toward the frontline;
        # - ranged carries should default to the backline;
        # - Assassins are kept back so their opening jump still behaves like TFT.
        deployed = list(units[: min(board_limit, self.max_slots)])
        ordered_units = self._formation_order(deployed)
        preferred_positions = self.preferred_positions(len(ordered_units))
        for unit, position in zip(ordered_units, preferred_positions):
            unit.position = position
        self.slots = sorted(ordered_units, key=lambda unit: unit.position)

    def first_open_position(self) -> int | None:
        occupied = {unit.position for unit in self.slots}
        for position in self.preferred_positions(self.max_slots):
            if position not in occupied:
                return position
        return None

    def open_positions(self) -> list[int]:
        occupied = {unit.position for unit in self.slots}
        return [position for position in range(self.capacity()) if position not in occupied]

    def preferred_positions(self, unit_count: int) -> list[int]:
        columns = self._center_first_columns()
        order: list[int] = []
        for row in self._preferred_row_order():
            for column in columns:
                order.append(self.to_index(row, column))
        return order[: min(unit_count, self.capacity(), self.max_slots)]

    def to_index(self, row: int, column: int) -> int:
        return row * self.columns + column

    def to_cell(self, position: int) -> HexCell:
        if not self.is_valid_position(position):
            raise ValueError(f"Invalid board position: {position}")
        return HexCell(row=position // self.columns, column=position % self.columns)

    def is_valid_position(self, position: int) -> bool:
        return 0 <= position < self.capacity()

    def neighbors(self, position: int) -> list[int]:
        cell = self.to_cell(position)
        if cell.row % 2 == 0:
            offsets = [(-1, -1), (-1, 0), (0, -1), (0, 1), (1, -1), (1, 0)]
        else:
            offsets = [(-1, 0), (-1, 1), (0, -1), (0, 1), (1, 0), (1, 1)]
        neighbors: list[int] = []
        for delta_row, delta_column in offsets:
            next_row = cell.row + delta_row
            next_column = cell.column + delta_column
            if 0 <= next_row < self.rows and 0 <= next_column < self.columns:
                neighbors.append(self.to_index(next_row, next_column))
        return neighbors

    def _center_first_columns(self) -> list[int]:
        middle = self.columns // 2
        order = [middle]
        for offset in range(1, self.columns):
            left = middle - offset
            right = middle + offset
            if left >= 0:
                order.append(left)
            if right < self.columns:
                order.append(right)
        return order

    def _normalize_positions(self) -> None:
        # Older save states may carry the same default position (`0`) on every
        # unit because the board used to be a plain list. Reassigning positions
        # keeps the state compatible while moving the board toward a true hex grid.
        occupied: set[int] = set()
        needs_reset = False
        for unit in self.slots:
            if not self.is_valid_position(unit.position) or unit.position in occupied:
                needs_reset = True
                break
            occupied.add(unit.position)
        if not needs_reset:
            return
        for unit, position in zip(self.slots, self.preferred_positions(len(self.slots))):
            unit.position = position
        self.slots.sort(key=lambda unit: unit.position)

    def _preferred_row_order(self) -> list[int]:
        # Set 1 uses three player rows:
        # - `rows - 1` is the frontline;
        # - `0` is the backline.
        if self.rows <= 1:
            return [0]
        if self.rows == 2:
            return [1, 0]
        return [self.rows - 1, 0, *range(self.rows - 2, 0, -1)]

    def _formation_order(self, units: list[ChampionUnit]) -> list[ChampionUnit]:
        frontliners: list[ChampionUnit] = []
        backliners: list[ChampionUnit] = []
        flex_units: list[ChampionUnit] = []
        for unit in units:
            stats = unit.get_stats()
            if "Assassin" in unit.classes:
                backliners.append(unit)
            elif stats.attack_range <= 1:
                frontliners.append(unit)
            elif stats.attack_range >= 3:
                backliners.append(unit)
            else:
                flex_units.append(unit)
        sort_key = lambda unit: (-unit.combat_power(), unit.name)
        ordered: list[ChampionUnit] = []
        ordered.extend(sorted(frontliners, key=sort_key))
        ordered.extend(sorted(backliners, key=sort_key))
        ordered.extend(sorted(flex_units, key=sort_key))
        return ordered
