import pytest

from connect_four_vision.engine import (
    COLUMNS,
    ROWS,
    ColumnFullError,
    ConnectFour,
    GameOverError,
    InvalidBoardError,
    InvalidColumnError,
    Move,
    NothingToUndoError,
    Player,
    Status,
    four_in_a_row_cells,
    side_to_move,
)
from connect_four_vision.examples import EXAMPLE_MOVES

RED, YELLOW = Player.RED, Player.YELLOW
BOTTOM = ROWS - 1

# A legal 42-move game that fills the board without anyone connecting four.
# Final board (top row first):
#   YYRRYYR / RRYYRRY / YYRRYYR / RRYYRRY / YYRRYYR / RRYYRRY
DRAW_MOVES = [0] * 6 + [1] * 6 + [4] + [2] * 6 + [3] * 6 + [4] * 5 + [5] * 5 + [6] * 6 + [5]


def test_new_game_is_empty_with_red_to_move():
    game = ConnectFour()
    assert game.board == tuple((None,) * COLUMNS for _ in range(ROWS))
    assert game.current_player is RED
    assert game.status is Status.IN_PROGRESS
    assert game.legal_moves() == list(range(COLUMNS))
    assert game.moves == ()
    assert game.winner is None
    assert game.winning_cells == ()


def test_pieces_fall_to_the_lowest_empty_row_and_turns_alternate():
    game = ConnectFour()
    assert game.play(3) == Move(column=3, row=BOTTOM, player=RED)
    assert game.current_player is YELLOW
    assert game.play(3) == Move(column=3, row=BOTTOM - 1, player=YELLOW)
    assert game.current_player is RED
    assert game.play(0) == Move(column=0, row=BOTTOM, player=RED)
    assert game.render() == "\n".join(
        [
            ".......",
            ".......",
            ".......",
            ".......",
            "...Y...",
            "R..R...",
        ]
    )


def test_horizontal_win():
    game = ConnectFour.from_moves([0, 0, 1, 1, 2, 2, 3])
    assert game.status is Status.WON
    assert game.winner is RED
    assert game.winning_cells == ((BOTTOM, 0), (BOTTOM, 1), (BOTTOM, 2), (BOTTOM, 3))
    assert game.current_player is None


def test_vertical_win():
    game = ConnectFour.from_moves([0, 1, 0, 1, 0, 1, 0])
    assert game.winner is RED
    assert game.winning_cells == ((2, 0), (3, 0), (4, 0), (5, 0))


def test_rising_diagonal_win():
    # Red: bottom of column 1 up to the fourth row of column 4 (labels 1-7).
    game = ConnectFour.from_moves([0, 1, 1, 2, 2, 3, 2, 3, 3, 6, 3])
    assert game.winner is RED
    assert game.winning_cells == ((2, 3), (3, 2), (4, 1), (5, 0))


def test_falling_diagonal_win():
    # Mirror image of the rising diagonal: column c becomes 6 - c.
    game = ConnectFour.from_moves([6 - c for c in [0, 1, 1, 2, 2, 3, 2, 3, 3, 6, 3]])
    assert game.winner is RED
    assert game.winning_cells == ((2, 3), (3, 4), (4, 5), (5, 6))


def test_yellow_can_win():
    game = ConnectFour.from_moves([0, 1, 0, 1, 0, 1, 2, 1])
    assert game.winner is YELLOW
    assert game.winning_cells == ((2, 1), (3, 1), (4, 1), (5, 1))


def test_every_cell_of_a_line_longer_than_four_is_reported():
    # Red fills the gap in R R R _ R along the bottom, making five in a row.
    game = ConnectFour.from_moves([0, 0, 1, 1, 2, 2, 4, 6, 3])
    assert game.winner is RED
    assert game.winning_cells == tuple((BOTTOM, c) for c in range(5))


def test_three_in_a_row_does_not_win():
    game = ConnectFour.from_moves([0, 0, 1, 1, 2, 2])
    assert game.status is Status.IN_PROGRESS
    assert game.winner is None


def test_full_column_is_rejected_and_state_is_unchanged():
    game = ConnectFour.from_moves([0] * ROWS)  # alternating colours, no win
    before = game.board
    assert game.is_column_full(0)
    assert 0 not in game.legal_moves()
    with pytest.raises(ColumnFullError, match="Column 1 is full"):
        game.play(0)
    assert game.board == before
    assert len(game.moves) == ROWS
    assert game.current_player is RED


@pytest.mark.parametrize("column", [-1, COLUMNS, 3.0, "3", None, True])
def test_invalid_columns_are_rejected(column):
    game = ConnectFour()
    with pytest.raises(InvalidColumnError):
        game.play(column)
    assert game.moves == ()


def test_draw_when_the_board_fills_without_a_winner():
    game = ConnectFour.from_moves(DRAW_MOVES)
    assert len(game.moves) == ROWS * COLUMNS
    assert game.status is Status.DRAW
    assert game.winner is None
    assert game.winning_cells == ()
    assert game.current_player is None
    assert game.legal_moves() == []


def test_cannot_play_after_a_win():
    game = ConnectFour.from_moves([0, 1, 0, 1, 0, 1, 0])
    before = game.board
    with pytest.raises(GameOverError):
        game.play(4)
    assert game.board == before
    assert game.legal_moves() == []


def test_cannot_play_after_a_draw():
    game = ConnectFour.from_moves(DRAW_MOVES)
    with pytest.raises(GameOverError):
        game.play(0)


def test_undo_restores_board_history_and_turn():
    game = ConnectFour.from_moves([3, 3, 2])
    board_before, moves_before = game.board, game.moves
    game.play(4)
    assert game.undo() == Move(column=4, row=BOTTOM, player=YELLOW)
    assert game.board == board_before
    assert game.moves == moves_before
    assert game.current_player is YELLOW


def test_undo_everything_returns_to_an_empty_board():
    game = ConnectFour.from_moves([3, 3, 2])
    for _ in range(3):
        game.undo()
    assert game.board == ConnectFour().board
    assert game.current_player is RED


def test_undo_with_no_moves_raises():
    with pytest.raises(NothingToUndoError):
        ConnectFour().undo()


def test_undo_a_vertical_win_then_continue():
    """The Iteration 1 acceptance check, at engine level."""
    game = ConnectFour.from_moves([0, 1, 0, 1, 0, 1])
    position_before_win = game.board
    game.play(0)
    assert game.winner is RED

    game.undo()
    assert game.status is Status.IN_PROGRESS
    assert game.winner is None
    assert game.winning_cells == ()
    assert game.board == position_before_win
    assert game.current_player is RED

    game.play(4)  # Red declines the win
    game.play(0)  # Yellow blocks it
    assert game.status is Status.IN_PROGRESS
    assert game.board[2][0] is YELLOW
    assert game.current_player is RED


def test_undo_a_draw_reopens_the_last_column():
    game = ConnectFour.from_moves(DRAW_MOVES)
    game.undo()
    assert game.status is Status.IN_PROGRESS
    assert game.legal_moves() == [DRAW_MOVES[-1]]


def test_reset_starts_a_new_game():
    game = ConnectFour.from_moves([0, 1, 0, 1, 0, 1, 0])
    game.reset()
    assert game.board == ConnectFour().board
    assert game.moves == ()
    assert game.status is Status.IN_PROGRESS
    assert game.current_player is RED


def test_board_snapshot_is_immutable():
    game = ConnectFour()
    snapshot = game.board
    game.play(0)
    assert snapshot[BOTTOM][0] is None
    with pytest.raises(TypeError):
        snapshot[BOTTOM][0] = RED  # type: ignore[index]


def test_example_is_legal_and_still_in_progress():
    game = ConnectFour.from_moves(EXAMPLE_MOVES)
    assert game.status is Status.IN_PROGRESS
    assert len(game.moves) == len(EXAMPLE_MOVES)
    assert game.current_player is RED


# ------------------------------------------------------------ board snapshots


def test_side_to_move_follows_piece_counts():
    assert side_to_move(ConnectFour().board) is RED
    assert side_to_move(ConnectFour.from_moves([3]).board) is YELLOW
    assert side_to_move(ConnectFour.from_moves([3, 3]).board) is RED


def test_side_to_move_rejects_impossible_boards():
    floating = [list(row) for row in ConnectFour().board]
    floating[BOTTOM - 1][2] = RED
    with pytest.raises(InvalidBoardError, match="Column 3 has a piece floating"):
        side_to_move(floating)

    yellow_first = [list(row) for row in ConnectFour().board]
    yellow_first[BOTTOM][0] = YELLOW
    with pytest.raises(InvalidBoardError, match="found 0 red and 1 yellow"):
        side_to_move(yellow_first)

    two_extra_red = [list(row) for row in ConnectFour().board]
    two_extra_red[BOTTOM][0] = two_extra_red[BOTTOM][1] = RED
    with pytest.raises(InvalidBoardError, match="found 2 red and 0 yellow"):
        side_to_move(two_extra_red)

    with pytest.raises(InvalidBoardError, match="6 rows of 7 cells"):
        side_to_move([[None] * COLUMNS] * ROWS + [[None] * COLUMNS])

    bad_value = [list(row) for row in ConnectFour().board]
    bad_value[BOTTOM][0] = "red"  # a plain string, not a Player
    with pytest.raises(InvalidBoardError, match="not a valid cell"):
        side_to_move(bad_value)


def test_four_in_a_row_cells_matches_the_game_result():
    game = ConnectFour.from_moves([0, 1, 1, 2, 2, 3, 2, 3, 3, 6, 3])  # rising diagonal
    assert four_in_a_row_cells(game.board) == game.winning_cells
    assert four_in_a_row_cells(ConnectFour.from_moves(EXAMPLE_MOVES).board) == ()
    assert four_in_a_row_cells(ConnectFour.from_moves(DRAW_MOVES).board) == ()
