"""Connect Four rules engine.

This module is deliberately independent of the web API and the UI so that the
coach (search) and vision (board reading) features can reuse it later.

Conventions
-----------
* The board has ``ROWS`` = 6 rows and ``COLUMNS`` = 7 columns.
* Rows are indexed **top-down**: row 0 is the top row and row 5 is the bottom
  row, matching how a front-facing photo of the board is read.
* Columns are indexed 0-6 in code. Anything shown to a person (including the
  messages of the exceptions below) uses the labels 1-7.
* Red always moves first.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import Enum

ROWS = 6
COLUMNS = 7
CONNECT = 4


class Player(str, Enum):
    RED = "red"
    YELLOW = "yellow"

    @property
    def opponent(self) -> Player:
        return Player.YELLOW if self is Player.RED else Player.RED

    @property
    def label(self) -> str:
        return self.value.capitalize()


FIRST_PLAYER = Player.RED


class Status(str, Enum):
    IN_PROGRESS = "in_progress"
    WON = "won"
    DRAW = "draw"


@dataclass(frozen=True)
class Move:
    column: int  # 0-6
    row: int  # 0 = top row, 5 = bottom row
    player: Player


Cell = tuple[int, int]  # (row, column)
Grid = Sequence[Sequence[Player | None]]  # rows top-down, as returned by ConnectFour.board


class ConnectFourError(Exception):
    """Base class for every error raised by the engine."""


class IllegalMoveError(ConnectFourError):
    """A move that the rules do not allow."""


class InvalidColumnError(IllegalMoveError):
    def __init__(self, column: object) -> None:
        super().__init__(
            f"{column!r} is not a column index; expected an integer 0-{COLUMNS - 1} "
            f"(shown as columns 1-{COLUMNS})."
        )
        self.column = column


class ColumnFullError(IllegalMoveError):
    def __init__(self, column: int) -> None:
        super().__init__(f"Column {column + 1} is full.")
        self.column = column


class GameOverError(IllegalMoveError):
    def __init__(self) -> None:
        super().__init__("The game is over. Undo the last move or start a new game.")


class NothingToUndoError(ConnectFourError):
    def __init__(self) -> None:
        super().__init__("There are no moves to undo.")


class InvalidBoardError(ConnectFourError):
    """A board snapshot that cannot occur in a game where Red moves first."""


# Directions as (row step, column step). Each line is scanned both ways.
_DIRECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1),  # horizontal
    (1, 0),  # vertical
    (1, 1),  # diagonal: top-left to bottom-right
    (1, -1),  # diagonal: top-right to bottom-left
)


def side_to_move(board: Grid) -> Player:
    """Check a board snapshot and return the player whose turn it is.

    Checks the shape, the cell values, gravity (no piece above an empty hole)
    and the piece counts (Red moves first, so Red has as many pieces as Yellow
    or one more). It does not check whether a game is already over; use
    :func:`four_in_a_row_cells` for that. Raises :class:`InvalidBoardError`.
    """
    if len(board) != ROWS or any(len(row) != COLUMNS for row in board):
        raise InvalidBoardError(f"A board must have {ROWS} rows of {COLUMNS} cells.")
    counts = {Player.RED: 0, Player.YELLOW: 0}
    for column in range(COLUMNS):
        seen_piece = False
        for row in range(ROWS):  # top-down
            cell = board[row][column]
            if cell is None:
                if seen_piece:
                    raise InvalidBoardError(
                        f"Column {column + 1} has a piece floating above an empty hole."
                    )
            elif isinstance(cell, Player):
                seen_piece = True
                counts[cell] += 1
            else:
                raise InvalidBoardError(f"{cell!r} is not a valid cell; expected red, yellow or empty.")
    red, yellow = counts[Player.RED], counts[Player.YELLOW]
    if red == yellow:
        return Player.RED
    if red == yellow + 1:
        return Player.YELLOW
    raise InvalidBoardError(
        f"Red moves first, so Red must have as many pieces as Yellow or one more "
        f"(found {red} red and {yellow} yellow)."
    )


def four_in_a_row_cells(board: Grid) -> tuple[Cell, ...]:
    """Every cell that is part of a line of four or more of one colour, sorted."""
    cells: set[Cell] = set()
    for row in range(ROWS):
        for column in range(COLUMNS):
            player = board[row][column]
            if player is None:
                continue
            for d_row, d_col in _DIRECTIONS:
                line = [(row + i * d_row, column + i * d_col) for i in range(CONNECT)]
                if all(
                    0 <= r < ROWS and 0 <= c < COLUMNS and board[r][c] is player for r, c in line
                ):
                    cells.update(line)
    return tuple(sorted(cells))


class ConnectFour:
    """A game of Connect Four: board, move history, turn and outcome."""

    def __init__(self) -> None:
        self._grid: list[list[Player | None]] = [[None] * COLUMNS for _ in range(ROWS)]
        self._heights: list[int] = [0] * COLUMNS
        self._moves: list[Move] = []
        self._winner: Player | None = None
        self._winning_cells: tuple[Cell, ...] = ()

    @classmethod
    def from_moves(cls, columns: Iterable[int]) -> ConnectFour:
        """Build a game by playing ``columns`` (0-6) in order from an empty board."""
        game = cls()
        for column in columns:
            game.play(column)
        return game

    # ------------------------------------------------------------------ queries

    @property
    def board(self) -> tuple[tuple[Player | None, ...], ...]:
        """An immutable snapshot of the grid, top row first."""
        return tuple(tuple(row) for row in self._grid)

    @property
    def moves(self) -> tuple[Move, ...]:
        return tuple(self._moves)

    @property
    def winner(self) -> Player | None:
        return self._winner

    @property
    def winning_cells(self) -> tuple[Cell, ...]:
        """Every cell in a line of four or more made by the winning move, sorted."""
        return self._winning_cells

    @property
    def status(self) -> Status:
        if self._winner is not None:
            return Status.WON
        if len(self._moves) == ROWS * COLUMNS:
            return Status.DRAW
        return Status.IN_PROGRESS

    @property
    def is_over(self) -> bool:
        return self.status is not Status.IN_PROGRESS

    @property
    def current_player(self) -> Player | None:
        """The player to move, or ``None`` once the game has ended."""
        if self.is_over:
            return None
        return FIRST_PLAYER if len(self._moves) % 2 == 0 else FIRST_PLAYER.opponent

    def is_column_full(self, column: int) -> bool:
        self._check_column(column)
        return self._heights[column] == ROWS

    def legal_moves(self) -> list[int]:
        """Columns (0-6) that can be played now; empty once the game has ended."""
        if self.is_over:
            return []
        return [column for column in range(COLUMNS) if self._heights[column] < ROWS]

    def render(self) -> str:
        """A plain-text picture of the board, top row first: ``.`` empty, ``R``, ``Y``."""
        symbols = {None: ".", Player.RED: "R", Player.YELLOW: "Y"}
        return "\n".join("".join(symbols[cell] for cell in row) for row in self._grid)

    # ----------------------------------------------------------------- commands

    def play(self, column: int) -> Move:
        """Drop the current player's piece into ``column`` (0-6)."""
        self._check_column(column)
        player = self.current_player
        if player is None:
            raise GameOverError()
        if self._heights[column] == ROWS:
            raise ColumnFullError(column)

        row = ROWS - 1 - self._heights[column]
        self._grid[row][column] = player
        self._heights[column] += 1
        move = Move(column=column, row=row, player=player)
        self._moves.append(move)

        cells = self._winning_cells_through(row, column, player)
        if cells:
            self._winner = player
            self._winning_cells = cells
        return move

    def undo(self) -> Move:
        """Take back the most recent move, including a winning or drawing move."""
        if not self._moves:
            raise NothingToUndoError()
        move = self._moves.pop()
        self._grid[move.row][move.column] = None
        self._heights[move.column] -= 1
        # No move can be played after the game ends, so every earlier position
        # was still in progress: undoing always clears the result.
        self._winner = None
        self._winning_cells = ()
        return move

    def reset(self) -> None:
        self.__init__()

    # ---------------------------------------------------------------- internals

    @staticmethod
    def _check_column(column: object) -> None:
        # bool is a subclass of int, but True/False are never meant as columns.
        if isinstance(column, bool) or not isinstance(column, int):
            raise InvalidColumnError(column)
        if not 0 <= column < COLUMNS:
            raise InvalidColumnError(column)

    def _winning_cells_through(self, row: int, column: int, player: Player) -> tuple[Cell, ...]:
        cells: set[Cell] = set()
        for d_row, d_col in _DIRECTIONS:
            line = [(row, column)]
            for sign in (1, -1):
                r, c = row + sign * d_row, column + sign * d_col
                while 0 <= r < ROWS and 0 <= c < COLUMNS and self._grid[r][c] is player:
                    line.append((r, c))
                    r, c = r + sign * d_row, c + sign * d_col
            if len(line) >= CONNECT:
                cells.update(line)
        return tuple(sorted(cells))
