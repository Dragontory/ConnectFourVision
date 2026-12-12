"""Post-game review: find moves that handed the opponent an immediate win.

A move is flagged when, right after it, the opponent could win with their next
piece, although the player had a **safe alternative**: a move after which the
opponent had no immediate win (a move that wins at once is safe too). When
every move would have lost at once, as against two threats, nothing is
flagged: the real mistake came earlier, and only immediate wins are checked
here.

Only one move ahead is checked, so this finds clear blunders, not every
mistake. Each segment of a record is reviewed on its own, because the moves
between segments are unknown.
"""

from __future__ import annotations

from dataclasses import dataclass

from .coach import CENTER_ORDER
from .engine import ROWS, ConnectFour, Player, four_in_a_row_cells
from .record import GameRecord


@dataclass(frozen=True)
class Mistake:
    number: int  # the flagged move's number in the game
    segment: int  # 0-based
    index_before: int  # timeline index of the position the move was played from
    player: Player
    played: int  # column (0-6)
    time: float | None
    winning_replies: tuple[int, ...]  # the opponent's columns that win immediately after it
    safe_alternatives: tuple[int, ...]  # columns that would not have allowed an immediate win, best first
    wins_available: tuple[int, ...]  # columns where the player could have won at once
    threats_before: tuple[int, ...]  # columns where the opponent already threatened to win
    punished: bool  # the opponent did win with the very next move

    @property
    def suggestion(self) -> int:
        return self.safe_alternatives[0]


@dataclass(frozen=True)
class Review:
    mistakes: tuple[Mistake, ...]
    moves_checked: int
    complete: bool  # the game is over, so this is a post-game review

    @property
    def first(self) -> Mistake | None:
        return self.mistakes[0] if self.mistakes else None


def winning_columns(game: ConnectFour) -> tuple[int, ...]:
    """Columns where the player to move wins with this piece."""
    wins = []
    for column in game.legal_moves():
        game.play(column)
        if game.winner is not None:
            wins.append(column)
        game.undo()
    return tuple(wins)


def threats(game: ConnectFour, player: Player) -> tuple[int, ...]:
    """Columns where ``player`` would win with their next piece, whoever is to move."""
    found = []
    for column in game.legal_moves():
        board = [list(row) for row in game.board]
        row = max(r for r in range(ROWS) if board[r][column] is None)
        board[row][column] = player
        if (row, column) in four_in_a_row_cells(board, player):
            found.append(column)
    return tuple(found)


def _replies_after(game: ConnectFour, column: int) -> tuple[int, ...]:
    """The opponent's immediate wins after ``column`` (none if the move ends the game)."""
    game.play(column)
    try:
        return () if game.is_over else winning_columns(game)
    finally:
        game.undo()


def review(record: GameRecord) -> Review:
    mistakes: list[Mistake] = []
    checked = 0
    for s, segment in enumerate(record.segments):
        game = ConnectFour(segment.start)
        first_number = segment.start.pieces + 1
        for k, move in enumerate(segment.moves):
            checked += 1
            player = game.current_player
            assert player is not None  # a recorded move is always legal
            replies = _replies_after(game, move.column)
            if replies:
                wins = winning_columns(game)
                safe = [
                    column
                    for column in sorted(game.legal_moves(), key=CENTER_ORDER.index)
                    if column != move.column and not _replies_after(game, column)
                ]
                safe.sort(key=lambda column: column not in wins)  # a winning move first, then centre-first
                if safe:
                    next_move = segment.moves[k + 1].column if k + 1 < len(segment.moves) else None
                    mistakes.append(
                        Mistake(
                            number=first_number + k,
                            segment=s,
                            index_before=record.index_of(s, k),
                            player=player,
                            played=move.column,
                            time=move.time,
                            winning_replies=replies,
                            safe_alternatives=tuple(safe),
                            wins_available=wins,
                            threats_before=threats(game, player.opponent),
                            punished=next_move in replies,
                        )
                    )
            game.play(move.column)
    return Review(tuple(mistakes), checked, record.final_game().is_over)
