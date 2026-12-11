"""Connect Four rules engine.

This module is deliberately independent of the web API and the UI, so the
coach (search) and vision (board reading) features reuse it.

Conventions
-----------
* The board has ``ROWS`` = 6 rows and ``COLUMNS`` = 7 columns.
* Rows are indexed **top-down**: row 0 is the top row and row 5 is the bottom
  row, matching how a front-facing photo of the board is read.
* Columns are indexed 0-6 in code. Anything shown to a person (including the
  messages of the exceptions below) uses the labels 1-7.
* A new game starts empty with Red to move. A game can also start from a
  position, such as one read from a photo; its earlier moves are unknown.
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


FIRST_PLAYER = Player.RED  # who moves first in a new game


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
Board = tuple[tuple[Player | None, ...], ...]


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
    def __init__(self, from_position: bool = False) -> None:
        if from_position:
            super().__init__(
                "Nothing to undo: the game started from this position, and the order of "
                "its earlier moves is unknown."
            )
        else:
            super().__init__("There are no moves to undo.")


class InvalidBoardError(ConnectFourError):
    """A board that cannot occur in a game. ``problems`` lists every reason found."""

    def __init__(self, problems: str | Sequence[str]) -> None:
        self.problems = (problems,) if isinstance(problems, str) else tuple(problems)
        super().__init__(" ".join(self.problems))


# Directions as (row step, column step). Each line is scanned both ways.
_DIRECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1),  # horizontal
    (1, 0),  # vertical
    (1, 1),  # diagonal: top-left to bottom-right
    (1, -1),  # diagonal: top-right to bottom-left
)


def four_in_a_row_cells(board: Grid, player: Player | None = None) -> tuple[Cell, ...]:
    """Every cell that is part of a line of four or more, sorted.

    With ``player``, only that player's lines count.
    """
    cells: set[Cell] = set()
    for row in range(ROWS):
        for column in range(COLUMNS):
            owner = board[row][column]
            if owner is None or (player is not None and owner is not player):
                continue
            for d_row, d_col in _DIRECTIONS:
                line = [(row + i * d_row, column + i * d_col) for i in range(CONNECT)]
                if all(
                    0 <= r < ROWS and 0 <= c < COLUMNS and board[r][c] is owner for r, c in line
                ):
                    cells.update(line)
    return tuple(sorted(cells))


# ------------------------------------------------------------------ positions


@dataclass(frozen=True)
class Position:
    """A board plus whose turn it is, checked against the rules.

    Build one with :func:`check_position`. When ``problems`` is not empty the
    board cannot occur in a real game, and the other fields are best guesses.
    """

    board: Board
    to_move: Player  # for a finished position: the player who would move next
    turn_from_counts: bool  # False when the counts are equal and either player could be next
    status: Status
    winner: Player | None
    winning_cells: tuple[Cell, ...]
    red: int  # number of red pieces
    yellow: int
    problems: tuple[str, ...]

    @property
    def pieces(self) -> int:
        return self.red + self.yellow


def _check_shape(board: Grid) -> Board:
    if len(board) != ROWS or any(len(row) != COLUMNS for row in board):
        raise InvalidBoardError(f"A board must have {ROWS} rows of {COLUMNS} cells.")
    for row in board:
        for cell in row:
            if cell is not None and not isinstance(cell, Player):
                raise InvalidBoardError(
                    f"{cell!r} is not a valid cell; expected red, yellow or empty."
                )
    return tuple(tuple(row) for row in board)


def _could_be_last_move(board: Board, winner: Player) -> bool:
    """Is there a top piece whose removal leaves ``winner`` without four in a row?

    The game ends at the first line of four, so all of the winner's lines must
    pass through the piece played last, which sits on top of its column.
    """
    for column in range(COLUMNS):
        for row in range(ROWS):
            if board[row][column] is None:
                continue
            if board[row][column] is winner:
                before = [list(r) for r in board]
                before[row][column] = None
                if not four_in_a_row_cells(before, winner):
                    return True
            break  # only the top piece of each column can be the last move
    return False


def check_position(board: Grid, to_move: Player | None = None) -> Position:
    """Check a board against the rules and work out whose turn it is.

    ``to_move`` is only needed when Red and Yellow have the same number of
    pieces and nobody has won; then either player could be next. Otherwise the
    counts decide it, and a conflicting ``to_move`` is reported as a problem.
    Without it, Red is assumed, since Red moves first in a new game.

    Raises :class:`InvalidBoardError` only for a malformed grid (wrong size or
    unknown cell values). Rule violations are listed in ``Position.problems``.
    """
    grid = _check_shape(board)
    problems: list[str] = []

    for column in range(COLUMNS):
        seen_piece = False
        for row in range(ROWS):  # top-down
            if grid[row][column] is not None:
                seen_piece = True
            elif seen_piece:
                problems.append(f"Column {column + 1} has a piece floating above an empty hole.")
                break

    red = sum(cell is Player.RED for row in grid for cell in row)
    yellow = sum(cell is Player.YELLOW for row in grid for cell in row)
    counts_ok = abs(red - yellow) <= 1
    if not counts_ok:
        problems.append(
            f"Red has {red} pieces and Yellow has {yellow}. Players take turns, so the "
            "counts can differ by at most one."
        )

    red_lines = four_in_a_row_cells(grid, Player.RED)
    yellow_lines = four_in_a_row_cells(grid, Player.YELLOW)
    winner: Player | None = None
    if red_lines and yellow_lines:
        problems.append("Red and Yellow both have four in a row, but the game ends at the first one.")
    elif red_lines or yellow_lines:
        winner = Player.RED if red_lines else Player.YELLOW
        if not _could_be_last_move(grid, winner):
            problems.append(
                f"{winner.label} has lines of four that no single last move could have made, "
                "so the game would have ended earlier."
            )

    # Whose turn is it?
    if red > yellow:
        from_counts: Player | None = Player.YELLOW
    elif yellow > red:
        from_counts = Player.RED
    else:
        from_counts = None
    if winner is not None and counts_ok:
        # The winner played the last piece, so the other player would move next.
        if from_counts is winner:
            problems.append(
                f"{winner.label} has four in a row, so {winner.label} moved last, yet "
                f"{winner.label} has fewer pieces than {winner.opponent.label}."
            )
        else:
            from_counts = winner.opponent
    if to_move is not None and from_counts is not None and to_move is not from_counts and counts_ok:
        reason = (
            f"{winner.label} has four in a row" if winner is not None else "the piece counts say otherwise"
        )
        problems.append(f"It cannot be {to_move.label}'s turn: {reason}.")

    full = red + yellow == ROWS * COLUMNS
    if winner is not None:
        status = Status.WON
    elif full:
        status = Status.DRAW
    else:
        status = Status.IN_PROGRESS

    return Position(
        board=grid,
        to_move=from_counts or to_move or FIRST_PLAYER,
        turn_from_counts=from_counts is not None,
        status=status,
        winner=winner,
        winning_cells=red_lines or yellow_lines,
        red=red,
        yellow=yellow,
        problems=tuple(problems),
    )


def valid_position(board: Grid, to_move: Player | None = None) -> Position:
    """Like :func:`check_position`, but raises :class:`InvalidBoardError` on any problem."""
    position = check_position(board, to_move)
    if position.problems:
        raise InvalidBoardError(position.problems)
    return position


EMPTY_POSITION = valid_position([[None] * COLUMNS for _ in range(ROWS)])


# ----------------------------------------------------------------------- game


class ConnectFour:
    """A game of Connect Four: board, move history, turn and outcome."""

    def __init__(self, start: Position = EMPTY_POSITION) -> None:
        if start.problems:
            raise InvalidBoardError(start.problems)
        self._start = start
        self._grid: list[list[Player | None]] = [list(row) for row in start.board]
        self._heights: list[int] = [
            sum(start.board[row][column] is not None for row in range(ROWS))
            for column in range(COLUMNS)
        ]
        self._moves: list[Move] = []
        self._winner: Player | None = start.winner
        self._winning_cells: tuple[Cell, ...] = start.winning_cells

    @classmethod
    def from_moves(cls, columns: Iterable[int]) -> ConnectFour:
        """Build a game by playing ``columns`` (0-6) in order from an empty board."""
        game = cls()
        for column in columns:
            game.play(column)
        return game

    @classmethod
    def from_position(cls, board: Grid, to_move: Player | None = None) -> ConnectFour:
        """Start a game from ``board`` (see :func:`check_position` for ``to_move``)."""
        return cls(valid_position(board, to_move))

    # ------------------------------------------------------------------ queries

    @property
    def start(self) -> Position:
        """The position the game started from: empty, or e.g. read from a photo."""
        return self._start

    @property
    def board(self) -> Board:
        """An immutable snapshot of the grid, top row first."""
        return tuple(tuple(row) for row in self._grid)

    @property
    def moves(self) -> tuple[Move, ...]:
        """Moves played since the start position."""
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
        if all(height == ROWS for height in self._heights):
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
        first = self._start.to_move
        return first if len(self._moves) % 2 == 0 else first.opponent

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
        """Take back the most recent move, including a winning or drawing move.

        Moves before the start position are unknown and cannot be undone.
        """
        if not self._moves:
            raise NothingToUndoError(from_position=self._start.pieces > 0)
        move = self._moves.pop()
        self._grid[move.row][move.column] = None
        self._heights[move.column] -= 1
        # No move can be played after the game ends, so every earlier position
        # was still in progress: undoing always clears the result.
        self._winner = None
        self._winning_cells = ()
        return move

    def reset(self) -> None:
        """Start a new, empty game."""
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
