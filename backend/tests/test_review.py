from connect_four_vision.engine import ConnectFour, Player, check_position
from connect_four_vision.examples import COACH_EXAMPLE_MOVES, EXAMPLE_MOVES, REVIEW_EXAMPLE_MOVES
from connect_four_vision.record import GameRecord, RecordedMove, RecordSegment
from connect_four_vision.review import review, threats, winning_columns
from connect_four_vision.synthetic import DEMO_MOVES


def columns(*labels: int) -> tuple[int, ...]:
    """People's column numbers (1-7) to the code's (0-6)."""
    return tuple(label - 1 for label in labels)


def test_the_sample_game_flags_red_ignoring_a_threat_first():
    result = review(GameRecord.from_moves(REVIEW_EXAMPLE_MOVES, "review_example"))
    assert result.complete and result.moves_checked == 16
    first, second = result.mistakes
    assert result.first is first
    # Move 7: Yellow threatens column 6 along the bottom; Red plays column 7.
    assert (first.number, first.player, first.played) == (7, Player.RED, 6)
    assert first.winning_replies == columns(6)
    assert first.threats_before == columns(6)  # the threat was already there
    assert first.safe_alternatives == columns(6) and first.suggestion == 5  # blocking was the only safe move
    assert first.punished is False  # Yellow missed it
    assert first.index_before == 6  # the timeline position before move 7
    # Move 15: Red plays column 2 and Yellow wins in column 5.
    assert (second.number, second.played, second.winning_replies, second.punished) == (15, 1, columns(5), True)


def test_clean_games_have_nothing_flagged():
    for moves in (DEMO_MOVES, EXAMPLE_MOVES, COACH_EXAMPLE_MOVES, ()):
        result = review(GameRecord.from_moves(moves))
        assert result.mistakes == ()


def test_nothing_is_flagged_when_every_move_loses_at_once():
    # Red has three along the bottom with both ends open: Yellow cannot block both.
    moves = columns(2, 2, 3, 3, 4, 1, 5)  # Yellow blocks column 1, Red wins in column 5
    result = review(GameRecord.from_moves(moves))
    assert result.complete and result.mistakes == ()
    # (Yellow's real mistake was move 4, which allowed the double threat; only
    # immediate wins are checked, so it is not flagged.)


def test_a_missed_win_is_the_safe_alternative_to_suggest():
    # Both players stack three in a column. Yellow ignores Red's three (move 6), then
    # Red, who could win in column 1, plays column 4 and Yellow wins in column 7.
    moves = columns(1, 7, 1, 7, 1, 7, 4, 7)
    first, mistake = review(GameRecord.from_moves(moves)).mistakes
    assert (first.number, first.player, first.safe_alternatives, first.punished) == (6, Player.YELLOW, columns(1), False)
    assert (mistake.number, mistake.played) == (7, 3)
    assert mistake.wins_available == columns(1)
    assert mistake.safe_alternatives == columns(1, 7)  # winning first, then blocking
    assert mistake.suggestion == 0 and mistake.punished

    # Mirrored, the win (column 7) is further from the centre than the block
    # (column 1), yet it is still suggested first.
    mirrored = columns(7, 1, 7, 1, 7, 1, 4, 1)
    _, mistake = review(GameRecord.from_moves(mirrored)).mistakes
    assert mistake.wins_available == columns(7)
    assert mistake.safe_alternatives == columns(7, 1) and mistake.suggestion == 6


def test_playing_under_the_opponents_winning_hole_is_flagged():
    # Red's row of three on the second row waits for column 3; Yellow fills the hole beneath it.
    moves = columns(4, 1, 5, 2, 4, 1, 2, 7, 2, 4, 5, 4, 4, 5, 4, 3, 3)
    (mistake,) = review(GameRecord.from_moves(moves)).mistakes
    assert (mistake.number, mistake.player, mistake.played) == (16, Player.YELLOW, 2)
    assert mistake.winning_replies == columns(3)
    assert 2 not in mistake.threats_before  # the hole only became playable because of this move
    assert mistake.punished


def test_segments_are_reviewed_separately_with_their_own_move_numbers():
    R, Y = Player.RED, Player.YELLOW
    resynced = check_position(
        [[None] * 7 for _ in range(4)]
        + [[None, None, None, Y, None, None, None], [None, Y, R, R, R, None, None]]
    )
    # Segment 2: Yellow to move must block column 6, plays column 1 instead; Red wins in column 6.
    second = RecordSegment(resynced, [RecordedMove(0, 30.0), RecordedMove(5, 33.0)], "resync", 25.0)
    first = RecordSegment(check_position([[None] * 7 for _ in range(6)]), [RecordedMove(3, 5.0)], "start", 0.0)
    tracked = GameRecord("tracked", [first, second])
    (mistake,) = review(tracked).mistakes
    assert mistake.segment == 1
    assert mistake.number == 6  # 5 pieces at the resync, so its first move is move 6
    assert mistake.index_before == tracked.index_of(1, 0) == 2
    assert mistake.time == 30.0
    assert mistake.winning_replies == columns(6) and mistake.punished


def test_helpers_find_wins_and_threats():
    game = ConnectFour.from_moves(columns(1, 7, 1, 7, 1))  # Red has three in column 1, Yellow two in column 7
    assert winning_columns(game) == ()  # Yellow, to move, cannot win at once
    assert threats(game, Player.RED) == columns(1)  # but Red would, if it were Red's turn
    assert threats(game, Player.YELLOW) == ()
    game.play(6)
    assert winning_columns(game) == columns(1)
