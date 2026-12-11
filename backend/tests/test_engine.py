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
    check_position,
    four_in_a_row_cells,
    valid_position,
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


# ------------------------------------------------------------------ positions


def grid(*rows):
    """A board from text rows, top row first: '.' empty, 'R' red, 'Y' yellow.

    Missing rows at the top are empty, so only the bottom rows need writing.
    """
    symbols = {".": None, "R": RED, "Y": YELLOW}
    text = ["......."] * (ROWS - len(rows)) + list(rows)
    return [[symbols[ch] for ch in row] for row in text]


def test_position_turn_comes_from_piece_counts():
    assert check_position(ConnectFour().board).to_move is RED
    one_red = check_position(grid("...R..."))
    assert one_red.to_move is YELLOW and one_red.turn_from_counts and not one_red.problems
    # Yellow may have moved first in a real game: Red is then to move.
    one_yellow = check_position(grid("...Y..."))
    assert one_yellow.to_move is RED and one_yellow.turn_from_counts and not one_yellow.problems


def test_equal_counts_let_either_player_move():
    board = grid("...RY..")
    assert check_position(board).to_move is RED  # the default
    assert not check_position(board).turn_from_counts
    yellow_next = check_position(board, YELLOW)
    assert yellow_next.to_move is YELLOW and not yellow_next.problems


def test_a_turn_that_conflicts_with_the_counts_is_a_problem():
    position = check_position(grid("...R..."), RED)
    assert position.problems == ("It cannot be Red's turn: the piece counts say otherwise.",)


def test_floating_pieces_and_bad_counts_are_all_reported():
    board = grid(
        "..R....",
        ".......",
        "R.R...R",
    )
    position = check_position(board)
    assert position.problems == (
        "Column 3 has a piece floating above an empty hole.",
        "Red has 4 pieces and Yellow has 0. Players take turns, so the counts can differ by at most one.",
    )


def test_malformed_grids_raise():
    with pytest.raises(InvalidBoardError, match="6 rows of 7 cells"):
        check_position([[None] * COLUMNS] * (ROWS + 1))
    bad_value = grid(".......")
    bad_value[BOTTOM][0] = "red"  # a plain string, not a Player
    with pytest.raises(InvalidBoardError, match="not a valid cell"):
        check_position(bad_value)


def test_a_won_position_is_valid_when_the_winner_moved_last():
    position = check_position(grid("R......", "R......", "RYY....", "RYY...."))
    assert not position.problems
    assert position.status is Status.WON and position.winner is RED
    assert position.to_move is YELLOW
    assert position.winning_cells == ((2, 0), (3, 0), (4, 0), (5, 0))


def test_both_players_with_four_is_a_contradiction():
    position = check_position(grid("RY.....", "RY.....", "RY.....", "RY....."))
    assert "Red and Yellow both have four in a row" in position.problems[0]


def test_the_winner_cannot_have_fewer_pieces():
    position = check_position(grid(".RRR...", "RYYYYR."))
    # Yellow has four along the bottom, but Red has more pieces, so Yellow did not move last.
    assert position.winner is YELLOW
    assert position.problems == (
        "Yellow has four in a row, so Yellow moved last, yet Yellow has fewer pieces than Red.",
    )


def test_two_separate_lines_of_four_are_a_contradiction():
    # Red has a vertical four in column 1 and another in column 7. No single
    # last move could have made both.
    board = grid(
        "R.....R",
        "RYY.YYR",
        "RYY.YYR",
        "RYYRYYR",
    )
    position = check_position(board)
    assert any("no single last move" in problem for problem in position.problems)


def test_one_move_can_complete_two_lines():
    # Red's last piece, alone in column 4, completes the bottom row and a diagonal.
    board = grid(
        "......R",
        ".....RY",
        "....RYY",
        "RRRRYYY",
    )
    position = check_position(board)
    assert not position.problems, position.problems
    assert position.winner is RED
    assert position.to_move is YELLOW
    assert len(position.winning_cells) == 7


def test_full_board_without_a_winner_is_a_draw():
    position = check_position(ConnectFour.from_moves(DRAW_MOVES).board)
    assert position.status is Status.DRAW and not position.problems


def test_valid_position_raises_with_every_problem():
    with pytest.raises(InvalidBoardError) as caught:
        valid_position(grid("..R....", ".......", "R.R...R"))
    assert len(caught.value.problems) == 2


def test_four_in_a_row_cells_by_player():
    game = ConnectFour.from_moves([0, 1, 1, 2, 2, 3, 2, 3, 3, 6, 3])  # rising diagonal
    assert four_in_a_row_cells(game.board) == game.winning_cells
    assert four_in_a_row_cells(game.board, RED) == game.winning_cells
    assert four_in_a_row_cells(game.board, YELLOW) == ()
    assert four_in_a_row_cells(ConnectFour.from_moves(DRAW_MOVES).board) == ()


# ------------------------------------------------- games from a start position


def test_game_from_a_position_continues_with_the_right_player():
    game = ConnectFour.from_position(grid("...Y..."))  # Yellow moved first
    assert game.current_player is RED
    assert game.start.pieces == 1
    assert game.moves == ()
    assert game.play(3) == Move(column=3, row=BOTTOM - 1, player=RED)
    assert game.current_player is YELLOW


def test_equal_counts_start_with_the_chosen_player():
    game = ConnectFour.from_position(grid("...RY.."), to_move=YELLOW)
    assert game.current_player is YELLOW


def test_undo_stops_at_the_start_position():
    start = grid("..YRR..")
    game = ConnectFour.from_position(start)
    with pytest.raises(NothingToUndoError, match="started from this position"):
        game.undo()
    game.play(0)
    game.undo()
    assert [list(row) for row in game.board] == start
    with pytest.raises(NothingToUndoError, match="order of its earlier moves is unknown"):
        game.undo()


def test_a_won_start_position_is_over():
    game = ConnectFour.from_position(grid("R......", "R......", "RYY....", "RYY...."))
    assert game.status is Status.WON and game.winner is RED
    assert game.current_player is None
    with pytest.raises(GameOverError):
        game.play(4)


def test_a_win_from_a_start_position_is_detected():
    game = ConnectFour.from_position(grid("RRR.YYY"))  # equal counts: Red to move
    game.play(3)
    assert game.winner is RED
    assert game.winning_cells == ((5, 0), (5, 1), (5, 2), (5, 3))


def test_invalid_start_positions_are_refused():
    with pytest.raises(InvalidBoardError, match="floating"):
        ConnectFour.from_position(grid("R......", "......."))


def test_reset_goes_back_to_an_empty_board_with_red_first():
    game = ConnectFour.from_position(grid("...Y..."))
    game.reset()
    assert game.board == ConnectFour().board
    assert game.current_player is RED
