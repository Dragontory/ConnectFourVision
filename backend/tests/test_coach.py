import itertools
import random

import pytest

from connect_four_vision import coach as C
from connect_four_vision.coach import CENTER_ORDER, MATE, Outcome, StopReason, analyze
from connect_four_vision.engine import (
    COLUMNS,
    ROWS,
    ConnectFour,
    GameOverError,
    InvalidBoardError,
    Player,
    Status,
)
from connect_four_vision.examples import COACH_EXAMPLE_MOVES, EXAMPLE_MOVES

from .test_engine import DRAW_MOVES

DEEP = {"time_budget": 60.0}  # tests cap depth with max_depth, not the clock


def board_after(moves):
    return ConnectFour.from_moves(moves).board


def by_column(analysis):
    return {m.column: m for m in analysis.moves}


# --------------------------------------------------------------- required cases


def test_immediate_win_is_ranked_first():
    # Red has three in column 1; Yellow's pieces are spread out.
    analysis = analyze(board_after([0, 1, 0, 2, 0, 4]), max_depth=4, **DEEP)
    best = analysis.best
    assert best.column == 0
    assert best.wins_now
    assert best.outcome is Outcome.WIN and best.proven
    assert best.ends_on_move == analysis.move_number == 7
    assert best.explanation == ("Wins immediately.",)


def test_mandatory_block_is_ranked_first_and_everything_else_loses():
    analysis = analyze(board_after(COACH_EXAMPLE_MOVES), max_depth=6, **DEEP)
    assert analysis.to_move is Player.RED
    best = analysis.best
    assert best.column == 6
    assert best.blocks_win
    assert best.explanation[0] == "Blocks Yellow's immediate win."
    for move in analysis.moves[1:]:
        assert move.outcome is Outcome.LOSS and move.proven
        assert move.opponent_wins_after == (6,)
        assert move.ends_on_move == analysis.move_number + 1
        assert move.explanation == ("Lets Yellow win immediately in column 7.",)


def test_winning_now_beats_blocking():
    # Red can win in column 1; Yellow threatens to win in column 7.
    analysis = analyze(board_after([0, 3, 0, 4, 2, 5, 0, 1]), max_depth=6, **DEEP)
    first, second = analysis.moves[0], analysis.moves[1]
    assert first.column == 0 and first.wins_now
    assert second.column == 6 and second.blocks_win
    assert all(move.outcome is Outcome.LOSS for move in analysis.moves[2:])


def test_full_column_is_not_ranked():
    analysis = analyze(board_after([3] * ROWS), max_depth=3, **DEEP)
    ranked = [move.column for move in analysis.moves]
    assert 3 not in ranked
    assert sorted(ranked) == [0, 1, 2, 4, 5, 6]
    assert [move.rank for move in analysis.moves] == [1, 2, 3, 4, 5, 6]


def test_finished_games_are_refused():
    with pytest.raises(GameOverError):
        analyze(board_after([0, 1, 0, 1, 0, 1, 0]))  # Red has won
    with pytest.raises(GameOverError):
        analyze(board_after(DRAW_MOVES))  # full board


# ------------------------------------------------------------ board validation


def test_impossible_boards_are_rejected():
    floating = [list(row) for row in ConnectFour().board]
    floating[0][0] = Player.RED
    with pytest.raises(InvalidBoardError, match="floating"):
        analyze(floating)

    too_many_yellow = [list(row) for row in ConnectFour().board]
    too_many_yellow[ROWS - 1][0] = too_many_yellow[ROWS - 1][1] = Player.YELLOW
    with pytest.raises(InvalidBoardError, match="counts can differ by at most one"):
        analyze(too_many_yellow)

    with pytest.raises(InvalidBoardError):
        analyze([[None] * COLUMNS] * (ROWS - 1))


def test_yellow_to_move_is_read_from_piece_counts():
    analysis = analyze(board_after([3]), max_depth=2, **DEEP)
    assert analysis.to_move is Player.YELLOW
    assert analysis.move_number == 2


def test_to_move_decides_equal_counts():
    # Same pieces, opposite sides to move: e.g. a photo of a game Yellow started.
    board = board_after([3, 3])
    assert analyze(board, max_depth=2, **DEEP).to_move is Player.RED
    yellow = analyze(board, to_move=Player.YELLOW, max_depth=2, **DEEP)
    assert yellow.to_move is Player.YELLOW
    assert yellow.moves[0].explanation  # it ranks Yellow's options


def test_to_move_that_conflicts_with_the_counts_is_rejected():
    with pytest.raises(InvalidBoardError, match="cannot be Red's turn"):
        analyze(board_after([3]), to_move=Player.RED)


# ---------------------------------------------------------- search behaviour


def test_every_legal_column_gets_a_rank_and_a_searched_score():
    analysis = analyze(board_after(EXAMPLE_MOVES), max_depth=5, **DEEP)
    assert analysis.depth == 5
    assert analysis.stop_reason is StopReason.DEPTH_LIMIT
    assert sorted(m.column for m in analysis.moves) == list(range(COLUMNS))
    assert all(m.score is not None for m in analysis.moves)
    scores = [m.score for m in analysis.moves]
    assert scores == sorted(scores, reverse=True)


def test_heuristic_scores_are_not_called_proven():
    analysis = analyze(ConnectFour().board, max_depth=4, **DEEP)
    assert all(m.outcome is Outcome.ESTIMATE and not m.proven for m in analysis.moves)
    assert all(abs(m.score) < MATE for m in analysis.moves)
    assert analysis.best.explanation[0].startswith("No forced result found. Heuristic estimate")


def test_ties_are_broken_towards_the_centre_then_the_left():
    # The empty board is symmetric, so columns c and 6 - c always tie.
    analysis = analyze(ConnectFour().board, max_depth=3, **DEEP)
    scores = {m.column: m.score for m in analysis.moves}
    for column in range(3):
        assert scores[column] == scores[6 - column]
    ranked = [m.column for m in analysis.moves]
    for left, right in [(0, 6), (1, 5), (2, 4)]:
        assert ranked.index(left) < ranked.index(right)
    # Same result every time.
    assert analyze(ConnectFour().board, max_depth=3, **DEEP).moves == analysis.moves


def test_proven_draw():
    analysis = analyze(board_after(DRAW_MOVES[:-1]), **DEEP)  # one hole left
    assert analysis.stop_reason is StopReason.PROVEN
    (move,) = analysis.moves
    assert move.outcome is Outcome.DRAW and move.proven and move.score == 0
    assert move.explanation == ("Proven draw: neither side can force a win.",)


def test_forced_win_reports_the_move_it_happens_on():
    # Red threatens on both sides of a bottom-row three: a classic forced win.
    analysis = analyze(board_after([2, 2, 3, 3]), max_depth=4, **DEEP)
    best = analysis.best
    assert best.outcome is Outcome.WIN and best.proven
    assert best.column in (1, 4)
    assert best.ends_on_move == 7  # Red plays moves 5 and 7
    assert best.explanation == ("Forced win: Red can win by move 7, whatever Yellow does.",)


# -------------------------------------------------------- time and fallback


def test_zero_budget_still_ranks_every_move_from_quick_checks():
    analysis = analyze(board_after(COACH_EXAMPLE_MOVES), time_budget=0)
    assert analysis.depth == 0
    assert analysis.stop_reason is StopReason.TIME
    assert analysis.best.column == 6 and analysis.best.outcome is Outcome.UNSEARCHED
    assert analysis.best.explanation[-1].startswith("Not searched")
    assert all(m.outcome is Outcome.LOSS for m in analysis.moves[1:])  # proven by the quick checks

    win = analyze(board_after([0, 1, 0, 2, 0, 4]), time_budget=0)
    assert win.best.column == 0 and win.best.outcome is Outcome.WIN


def test_timeout_keeps_the_last_completed_depth():
    # A fake clock that advances one "second" per reading makes the timeout
    # land at the same node every run.
    board = board_after(EXAMPLE_MOVES)
    timed = analyze(board, time_budget=40, clock=itertools.count().__next__)
    assert timed.stop_reason is StopReason.TIME
    assert timed.depth >= 1
    fixed = analyze(board, max_depth=timed.depth, **DEEP)
    assert [(m.column, m.score) for m in timed.moves] == [(m.column, m.score) for m in fixed.moves]


def test_cancellation_stops_the_search():
    analysis = analyze(ConnectFour().board, time_budget=60, cancelled=lambda: True)
    assert analysis.stop_reason is StopReason.CANCELLED
    assert analysis.depth == 0
    assert len(analysis.moves) == COLUMNS


# ------------------------------------------------------ correctness oracles


def plain_negamax(current, mask, moves, depth):
    """The same node rules as the coach, without alpha-beta or the table."""
    empty = C.CELLS - moves
    if empty == 0:
        return 0
    playable = C._playable(mask)
    if C._threats(current, mask) & playable:
        return MATE + empty - 1
    opponent = current ^ mask
    threats = C._threats(opponent, mask)
    forced = playable & threats
    if forced:
        if forced & (forced - 1):
            return -(MATE + empty - 2)
        playable = forced
    safe = playable & ~(threats >> 1)
    if not safe:
        return -(MATE + empty - 2)
    if depth == 0:
        return C._evaluate(current, mask)
    return max(
        -plain_negamax(opponent, mask | (mask + C._BOTTOM[c]), moves + 1, depth - 1)
        for c in range(COLUMNS)
        if safe & C._COLUMN[c]
    )


def is_quiet(game):
    """Neither player could win with their next piece, so the quick checks decide nothing."""
    current, mask, _ = C._encode(game.board, game.current_player)
    playable = C._playable(mask)
    return not (C._threats(current, mask) | C._threats(current ^ mask, mask)) & playable


def random_position(seed, length):
    """A reproducible, unfinished, quiet position reached by random legal play."""
    rng = random.Random(seed)
    while True:
        game = ConnectFour()
        for _ in range(length):
            game.play(rng.choice(game.legal_moves()))
            if game.is_over:
                break
        if not game.is_over and is_quiet(game):
            return game


@pytest.mark.parametrize("seed", range(6))
def test_alpha_beta_matches_plain_negamax(seed):
    game = random_position(seed, length=8 + 3 * seed)
    depth = 5
    analysis = analyze(game.board, max_depth=depth, **DEEP)
    current, mask, moves = C._encode(game.board, game.current_player)
    for move in analysis.moves:
        child = mask | (mask + C._BOTTOM[move.column])
        expected = -plain_negamax(current ^ mask, child, moves + 1, depth - 1)
        assert move.score == expected, f"column {move.column + 1}"


class _NeverStores(dict):
    def __setitem__(self, key, value):
        pass


class _SearcherWithoutTable(C._Searcher):
    def __init__(self, should_stop):
        super().__init__(should_stop)
        self._table = _NeverStores()


@pytest.mark.parametrize("seed", range(12))
def test_transposition_table_does_not_change_scores(seed, monkeypatch):
    # Deep enough for transpositions reached through different alpha-beta
    # windows, which is where a wrong bound flag would show up.
    board = random_position(seed, length=6 + 2 * (seed % 6)).board
    with_table = analyze(board, max_depth=7, **DEEP)
    monkeypatch.setattr(C, "_Searcher", _SearcherWithoutTable)
    without_table = analyze(board, max_depth=7, **DEEP)
    assert [(m.column, m.score) for m in with_table.moves] == [
        (m.column, m.score) for m in without_table.moves
    ]


def exhaustive_value(game):
    """Exact value of the position for the player to move, using only the rules engine."""
    best = None
    for column in game.legal_moves():
        value = move_value(game, column)
        best = value if best is None else max(best, value)
    return best


def move_value(game, column):
    game.play(column)
    if game.winner is not None:
        value = MATE + C.CELLS - len(game.moves)
    elif game.status is Status.DRAW:
        value = 0
    else:
        value = -exhaustive_value(game)
    game.undo()
    return value


@pytest.mark.parametrize("seed", range(8))
def test_complete_search_matches_exhaustive_minimax(seed):
    game = random_position(100 + seed, length=34)  # eight holes left
    analysis = analyze(game.board, **DEEP)
    assert analysis.stop_reason is StopReason.PROVEN
    assert analysis.depth >= 2  # decided by search, not just by the quick checks
    for move in analysis.moves:
        assert move.proven
        assert move.score == move_value(game, move.column), f"column {move.column + 1}"


def test_centre_order():
    assert [c + 1 for c in CENTER_ORDER] == [4, 3, 5, 2, 6, 1, 7]
