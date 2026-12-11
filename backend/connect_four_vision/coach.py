"""Coach: rank every legal column for the player to move.

How it works
------------
1. **Quick checks** run first, with no time limit. Does a column win
   immediately, block the opponent's immediate win, or hand the opponent an
   immediate win? These are facts, so even if the search below never finishes
   a single depth there is still a sensible ranking (the fallback).
2. **Search**: negamax with alpha-beta pruning, a transposition table and
   center-first move ordering, deepened one move at a time (iterative
   deepening) until the time budget runs out. Each column is searched with a
   full window, so every column gets an exact score at that depth, not just the
   best one. The ranking comes from the deepest search that finished; a depth
   interrupted by the clock is thrown away.

Scores (always from the point of view of the player to move)
------------------------------------------------------------
* ``score >= MATE``: a proven win. ``score <= -MATE``: a proven loss. The
  search found the result holds whatever the other side does. Faster wins and
  slower losses score higher.
* Once the search reaches the end of the board on every line, ``0`` is a
  proven draw.
* Any other score is a heuristic estimate (open threats, plus how many
  potential lines of four the pieces sit on). It only orders moves; it is not a
  probability.

Ties are broken towards the centre column, then towards the left.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from .engine import (
    COLUMNS,
    CONNECT,
    ROWS,
    GameOverError,
    Grid,
    Player,
    Status,
    valid_position,
)

CELLS = ROWS * COLUMNS
MATE = 10_000
_INFINITY = 1_000_000

# Centre column first, then outwards, left before right: 4, 3, 5, 2, 6, 1, 7 as
# people number them. Used for move ordering and for breaking ties.
CENTER_ORDER: tuple[int, ...] = tuple(
    sorted(range(COLUMNS), key=lambda column: (abs(column - COLUMNS // 2), column))
)
_ORDER_INDEX = {column: index for index, column in enumerate(CENTER_ORDER)}
# Search order when a transposition-table entry suggests trying `first` first.
_ORDERS = {-1: CENTER_ORDER} | {
    first: (first, *(c for c in CENTER_ORDER if c != first)) for first in range(COLUMNS)
}


class Outcome(str, Enum):
    WIN = "win"  # proven win for the player to move
    LOSS = "loss"  # proven loss
    DRAW = "draw"  # proven draw
    ESTIMATE = "estimate"  # heuristic score; nothing proven
    UNSEARCHED = "unsearched"  # only the quick checks ran


class StopReason(str, Enum):
    PROVEN = "proven"  # every column's result is proven; searching deeper changes nothing
    TIME = "time"  # the time budget ran out
    DEPTH_LIMIT = "depth_limit"  # max_depth was reached
    CANCELLED = "cancelled"  # a newer analysis replaced this one


@dataclass(frozen=True)
class MoveEvaluation:
    column: int  # 0-6
    rank: int  # 1 = recommended
    outcome: Outcome
    proven: bool
    score: int | None  # None when unsearched
    ends_on_move: int | None  # proven win/loss: the move number on which the game is won
    wins_now: bool
    blocks_win: bool  # stops one of the opponent's immediate wins
    opponent_wins_after: tuple[int, ...]  # columns where the opponent could then win at once
    explanation: tuple[str, ...]


@dataclass(frozen=True)
class Analysis:
    to_move: Player
    move_number: int  # the number of the move about to be played
    depth: int  # moves ahead (counting both players) of the last completed search; 0 = quick checks only
    stop_reason: StopReason
    nodes: int  # positions visited
    elapsed: float  # seconds
    moves: tuple[MoveEvaluation, ...]  # best first

    @property
    def best(self) -> MoveEvaluation:
        return self.moves[0]


# ----------------------------------------------------------------- bitboards
# Each column uses ROWS + 1 bits, bottom cell first. The spare bit on top of
# every column always stays empty, so shifted lines never wrap into the next
# column. A position is (current, mask): the stones of the player to move, and
# all stones.

_STRIDE = ROWS + 1
_BOTTOM = tuple(1 << (c * _STRIDE) for c in range(COLUMNS))
_TOP = tuple(1 << (ROWS - 1 + c * _STRIDE) for c in range(COLUMNS))
_COLUMN = tuple(((1 << ROWS) - 1) << (c * _STRIDE) for c in range(COLUMNS))
_BOTTOM_ROW = sum(_BOTTOM)
_BOARD = _BOTTOM_ROW * ((1 << ROWS) - 1)


def _bit(row: int, column: int) -> int:
    """The bit of a cell given in engine coordinates (row 0 is the top row)."""
    return 1 << (column * _STRIDE + ROWS - 1 - row)


def _playable(mask: int) -> int:
    """The lowest empty cell of every column that is not full."""
    return (mask + _BOTTOM_ROW) & _BOARD


def _threats(stones: int, mask: int) -> int:
    """Empty cells that would complete a line of four for ``stones``."""
    found = (stones << 1) & (stones << 2) & (stones << 3)  # vertical: three below
    # Horizontal, then the two diagonals. The empty cell can sit at any of the
    # four places in the line.
    for shift in (_STRIDE, _STRIDE - 1, _STRIDE + 1):
        pair = (stones << shift) & (stones << 2 * shift)
        found |= pair & (stones << 3 * shift)
        found |= pair & (stones >> shift)
        pair = (stones >> shift) & (stones >> 2 * shift)
        found |= pair & (stones << shift)
        found |= pair & (stones >> 3 * shift)
    return found & (_BOARD ^ mask)


def _line_counts() -> Counter[int]:
    """For every cell bit, the number of possible lines of four through it."""
    counts: Counter[int] = Counter()
    for row in range(ROWS):
        for column in range(COLUMNS):
            for d_row, d_col in ((0, 1), (1, 0), (1, 1), (1, -1)):
                line = [(row + i * d_row, column + i * d_col) for i in range(CONNECT)]
                if all(0 <= r < ROWS and 0 <= c < COLUMNS for r, c in line):
                    for r, c in line:
                        counts[_bit(r, c)] += 1
    return counts


def _weight_masks() -> tuple[tuple[int, int], ...]:
    """Cells grouped by line count, as (weight, bitmask) pairs."""
    groups: dict[int, int] = {}
    for bit, weight in _line_counts().items():
        groups[weight] = groups.get(weight, 0) | bit
    return tuple(sorted(groups.items()))


_WEIGHT_MASKS = _weight_masks()  # a centre cell lies on 13 lines, a corner on 3
_THREAT_WEIGHT = 8


def _evaluate(current: int, mask: int) -> int:
    """Heuristic score for the player to move. Its size always stays well below MATE."""
    opponent = current ^ mask
    score = _THREAT_WEIGHT * (
        _threats(current, mask).bit_count() - _threats(opponent, mask).bit_count()
    )
    for weight, cells in _WEIGHT_MASKS:
        score += weight * ((current & cells).bit_count() - (opponent & cells).bit_count())
    return score


# -------------------------------------------------------------------- search

_EXACT, _LOWER, _UPPER = 0, 1, 2
_TABLE_LIMIT = 250_000  # entries; keeps memory bounded on long budgets
_CHECK_EVERY = 1024  # nodes between clock checks


class _Stop(Exception):
    """Raised inside the search when time is up or the analysis was cancelled."""


class _Searcher:
    def __init__(self, should_stop: Callable[[], bool]) -> None:
        self._should_stop = should_stop
        self.nodes = 0
        # position key -> (depth, bound flag, value, best column)
        self._table: dict[int, tuple[int, int, int, int]] = {}

    def negamax(self, current: int, mask: int, moves: int, depth: int, alpha: int, beta: int) -> int:
        """Exact value of the position searched ``depth`` moves deep, within (alpha, beta)."""
        self.nodes += 1
        if self.nodes % _CHECK_EVERY == 0 and self._should_stop():
            raise _Stop
        empty = CELLS - moves
        if empty == 0:
            return 0  # full board, nobody won: draw

        # Tactical shortcuts. Each returns the position's exact value, so they
        # never change the result, only the time it takes to find it.
        playable = _playable(mask)
        if _threats(current, mask) & playable:
            return MATE + empty - 1  # win with this move
        opponent = current ^ mask
        opponent_threats = _threats(opponent, mask)
        forced = playable & opponent_threats
        if forced:
            if forced & (forced - 1):
                return -(MATE + empty - 2)  # two immediate threats: only one can be blocked
            playable = forced  # anything except the block loses at once
        safe = playable & ~(opponent_threats >> 1)  # never play just below an opponent threat
        if not safe:
            return -(MATE + empty - 2)

        if depth == 0:
            return _evaluate(current, mask)

        key = current + mask  # unique for every position
        first = -1
        entry = self._table.get(key)
        if entry is not None:
            entry_depth, flag, value, first = entry
            if entry_depth >= depth:
                if flag == _EXACT:
                    return value
                if flag == _LOWER:
                    alpha = max(alpha, value)
                else:
                    beta = min(beta, value)
                if alpha >= beta:
                    return value

        original_alpha = alpha
        best_value, best_column = -_INFINITY, -1
        for column in _ORDERS[first]:
            if not safe & _COLUMN[column]:
                continue
            value = -self.negamax(
                opponent, mask | (mask + _BOTTOM[column]), moves + 1, depth - 1, -beta, -alpha
            )
            if value > best_value:
                best_value, best_column = value, column
                if value > alpha:
                    alpha = value
                    if alpha >= beta:
                        break

        if best_value <= original_alpha:
            flag = _UPPER
        elif best_value >= beta:
            flag = _LOWER
        else:
            flag = _EXACT
        if len(self._table) >= _TABLE_LIMIT:
            self._table.clear()
        self._table[key] = (depth, flag, best_value, best_column)
        return best_value


# ------------------------------------------------------------------ analysis


@dataclass(frozen=True)
class _QuickFacts:
    wins_now: bool
    blocks_win: bool
    opponent_wins_after: tuple[int, ...]


def _quick_facts(current: int, mask: int, column: int) -> _QuickFacts:
    landing = (mask + _BOTTOM[column]) & _COLUMN[column]
    opponent = current ^ mask
    wins_now = bool(_threats(current, mask) & landing)
    blocks_win = bool(_threats(opponent, mask) & landing)
    replies: tuple[int, ...] = ()
    if not wins_now:
        after = mask | landing
        winning = _threats(opponent, after) & _playable(after)
        replies = tuple(c for c in range(COLUMNS) if winning & _COLUMN[c])
    return _QuickFacts(wins_now, blocks_win, replies)


def _encode(board: Grid, to_move: Player) -> tuple[int, int, int]:
    current = mask = moves = 0
    for row in range(ROWS):
        for column in range(COLUMNS):
            cell = board[row][column]
            if cell is not None:
                bit = _bit(row, column)
                mask |= bit
                moves += 1
                if cell is to_move:
                    current |= bit
    return current, mask, moves


def _is_proven(score: int, depth: int, empty: int) -> bool:
    return abs(score) >= MATE or depth >= empty


def _columns_text(columns: tuple[int, ...]) -> str:
    labels = [str(c + 1) for c in columns]
    if len(labels) == 1:
        return f"column {labels[0]}"
    return f"columns {', '.join(labels[:-1])} and {labels[-1]}"


def _explain(
    facts: _QuickFacts,
    outcome: Outcome,
    score: int | None,
    ends_on_move: int | None,
    to_move: Player,
    opponent_wins_now: int,
) -> tuple[str, ...]:
    me, them = to_move.label, to_move.opponent.label
    if facts.wins_now:
        return ("Wins immediately.",)
    lines = []
    if facts.blocks_win:
        if opponent_wins_now > 1:
            lines.append(f"Blocks one of {them}'s {opponent_wins_now} immediate wins.")
        else:
            lines.append(f"Blocks {them}'s immediate win.")
    if facts.opponent_wins_after:
        lines.append(f"Lets {them} win immediately in {_columns_text(facts.opponent_wins_after)}.")
    elif outcome is Outcome.WIN:
        lines.append(f"Forced win: {me} can win by move {ends_on_move}, whatever {them} does.")
    elif outcome is Outcome.LOSS:
        lines.append(f"Loses by force: {them} can win by move {ends_on_move}, whatever {me} does.")
    elif outcome is Outcome.DRAW:
        lines.append("Proven draw: neither side can force a win.")
    elif outcome is Outcome.ESTIMATE:
        lines.append(f"No forced result found. Heuristic estimate {score:+d}.")
    else:
        lines.append("Not searched: time ran out before the first search depth finished.")
    return tuple(lines)


def analyze(
    board: Grid,
    *,
    to_move: Player | None = None,
    time_budget: float = 1.0,
    max_depth: int | None = None,
    cancelled: Callable[[], bool] = lambda: False,
    clock: Callable[[], float] = time.perf_counter,
) -> Analysis:
    """Rank every legal column of ``board`` (rows top-down) for the player to move.

    ``to_move`` is only needed when both colours have the same number of pieces
    and the side to move is not Red (see :func:`engine.check_position`).
    ``time_budget`` is in seconds. ``max_depth`` caps the search depth (useful
    for reproducible tests). ``cancelled`` is polled during the search; when it
    returns True the analysis stops and reports its last completed depth.

    Raises :class:`~connect_four_vision.engine.InvalidBoardError` for boards
    that cannot occur and :class:`~connect_four_vision.engine.GameOverError`
    when someone has already won or the board is full.
    """
    position = valid_position(board, to_move)
    if position.status is not Status.IN_PROGRESS:
        raise GameOverError()
    to_move = position.to_move
    current, mask, moves = _encode(board, to_move)
    empty = CELLS - moves

    start = clock()
    deadline = start + time_budget

    def stop_reason() -> StopReason | None:
        if cancelled():
            return StopReason.CANCELLED
        if clock() >= deadline:
            return StopReason.TIME
        return None

    columns = [c for c in CENTER_ORDER if not mask & _TOP[c]]
    facts = {c: _quick_facts(current, mask, c) for c in columns}
    opponent_wins_now = sum(f.blocks_win for f in facts.values())

    # Scores the quick checks already prove.
    scores: dict[int, int] = {}
    for column, fact in facts.items():
        if fact.wins_now:
            scores[column] = MATE + empty - 1
        elif fact.opponent_wins_after:
            scores[column] = -(MATE + empty - 2)

    searcher = _Searcher(lambda: stop_reason() is not None)
    depth_done = 0
    while True:
        if all(c in scores and _is_proven(scores[c], depth_done, empty) for c in columns):
            reason = StopReason.PROVEN
            break
        if max_depth is not None and depth_done >= max_depth:
            reason = StopReason.DEPTH_LIMIT
            break
        stopped = stop_reason()
        if stopped is not None:
            reason = stopped
            break
        depth = depth_done + 1
        try:
            scores = {
                c: scores[c]
                if c in scores and _is_proven(scores[c], depth_done, empty)
                else -searcher.negamax(
                    current ^ mask,
                    mask | (mask + _BOTTOM[c]),
                    moves + 1,
                    depth - 1,
                    -_INFINITY,
                    _INFINITY,
                )
                for c in columns
            }
        except _Stop:
            reason = stop_reason() or StopReason.TIME
            break  # keep the scores of the last completed depth
        depth_done = depth

    if depth_done == 0:
        # Fallback: rank by the quick checks alone.
        def quick_class(c: int) -> int:
            f = facts[c]
            if f.wins_now:
                return 0
            if f.opponent_wins_after:
                return 3
            return 1 if f.blocks_win else 2

        ranked = sorted(columns, key=lambda c: (quick_class(c), _ORDER_INDEX[c]))
    else:
        ranked = sorted(columns, key=lambda c: (-scores[c], _ORDER_INDEX[c]))

    evaluations = []
    for rank, column in enumerate(ranked, start=1):
        score = scores.get(column)
        ends_on_move = None
        if score is None:
            outcome, proven = Outcome.UNSEARCHED, False
        elif abs(score) >= MATE:
            outcome = Outcome.WIN if score > 0 else Outcome.LOSS
            proven = True
            ends_on_move = CELLS - (abs(score) - MATE)
        elif depth_done >= empty:
            outcome, proven = Outcome.DRAW, True
        else:
            outcome, proven = Outcome.ESTIMATE, False
        fact = facts[column]
        evaluations.append(
            MoveEvaluation(
                column=column,
                rank=rank,
                outcome=outcome,
                proven=proven,
                score=score,
                ends_on_move=ends_on_move,
                wins_now=fact.wins_now,
                blocks_win=fact.blocks_win,
                opponent_wins_after=fact.opponent_wins_after,
                explanation=_explain(
                    fact, outcome, score, ends_on_move, to_move, opponent_wins_now
                ),
            )
        )

    return Analysis(
        to_move=to_move,
        move_number=moves + 1,
        depth=depth_done,
        stop_reason=reason,
        nodes=searcher.nodes,
        elapsed=clock() - start,
        moves=tuple(evaluations),
    )
