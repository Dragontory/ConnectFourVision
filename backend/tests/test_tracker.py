"""The tracker, fed observations (hole labels) directly; no images involved."""

import pytest

from connect_four_vision.engine import ConnectFour, InvalidBoardError, Player, Status
from connect_four_vision.tracker import (
    UNCLEAR,
    AlreadyInSyncError,
    Tracker,
    TrackStatus,
)

RED, YELLOW = Player.RED, Player.YELLOW
EMPTY_ROWS = ["......."] * 6


def grid(*rows: str):
    """Labels from text rows, top row first: '.' empty, 'R', 'Y', '?' unclear. Missing top rows are empty."""
    symbols = {".": None, "R": RED, "Y": YELLOW, "?": UNCLEAR}
    text = ["......."] * (6 - len(rows)) + list(rows)
    return [[symbols[ch] for ch in row] for row in text]


def board(*rows: str):
    return [[None if cell == UNCLEAR else cell for cell in row] for row in grid(*rows)]


class Feed:
    """Feeds frames 0.2 s apart (5 frames per second)."""

    def __init__(self, tracker: Tracker | None = None) -> None:
        self.tracker = tracker or Tracker()
        self.time = 0.0

    def __call__(self, labels, frames: int = 1, dt: float = 0.2):
        for _ in range(frames):
            self.time += dt
            self.tracker.observe(labels, self.time)
        return self.tracker

    def columns(self):
        return [move.column for segment in self.tracker.segments for move in segment.game.moves]


@pytest.fixture
def feed():
    feed = Feed()
    feed(grid(), 3)  # a steady empty board starts the game
    assert feed.tracker.status is TrackStatus.TRACKING
    return feed


# ------------------------------------------------------------------ starting


def test_a_steady_empty_board_starts_a_game_with_red_to_move():
    feed = Feed()
    feed(grid(), 2)
    assert feed.tracker.status is TrackStatus.WAITING and feed.tracker.game is None
    feed(grid())
    tracker = feed.tracker
    assert tracker.status is TrackStatus.TRACKING
    assert tracker.game.current_player is RED
    assert tracker.segments[0].reason == "start"
    assert tracker.message == "Watching for Red's move."


def test_unclear_holes_delay_the_start():
    feed = Feed()
    feed(grid("..?...."), 5)
    assert feed.tracker.status is TrackStatus.WAITING
    assert "1 holes are unclear" in feed.tracker.message


def test_a_board_with_pieces_needs_an_explicit_start():
    feed = Feed()
    start = ("...R...", "..YRY..")
    feed(grid(*start), 3)
    tracker = feed.tracker
    assert tracker.status is TrackStatus.OUT_OF_SYNC and tracker.game is None
    assert "already has 4 pieces" in tracker.message
    segment = tracker.resync(board(*start))
    assert segment.reason == "start" and "their order is unknown" in segment.note
    assert tracker.game.current_player is RED and tracker.status is TrackStatus.TRACKING


# ------------------------------------------------------------- recording moves


def test_a_legal_drop_is_recorded_once_after_three_agreeing_frames(feed):
    feed(grid("...R..."), 2)
    assert feed.tracker.pending.column == 3 and feed.tracker.pending.seen == 2
    assert "Red in column 4? Seen 2 of 3 times." == feed.tracker.message
    assert feed.columns() == []
    first_seen = feed.time - 0.2
    feed(grid("...R..."), 10)  # it stays there
    assert feed.columns() == [3]
    assert feed.tracker.segments[0].times == [pytest.approx(first_seen)]
    assert feed.tracker.message == "Watching for Yellow's move."


def test_agreeing_frames_must_also_span_enough_time(feed):
    feed(grid("...R..."), 3, dt=0.05)  # three frames in 0.1 s
    assert feed.columns() == []
    feed(grid("...R..."), 1, dt=0.4)
    assert feed.columns() == [3]


def test_a_whole_game_is_recorded_in_order(feed):
    game = ConnectFour()
    for column in [3, 3, 2, 4, 4, 2, 1]:
        game.play(column)
        feed([list(row) for row in game.board], 3)
    assert feed.columns() == [3, 3, 2, 4, 4, 2, 1]
    times = feed.tracker.segments[0].times
    assert times == sorted(times)


def test_two_agreeing_frames_are_not_enough_even_far_apart(feed):
    feed(grid("...R..."), 2, dt=1.0)
    assert feed.columns() == []
    feed(grid("...R..."), 1, dt=1.0)
    assert feed.columns() == [3]


def test_a_stuttering_camera_resending_a_frame_does_not_count(feed):
    """The same image again with a new timestamp is still the same observation."""
    tracker = feed.tracker
    for step in range(1, 6):
        tracker.observe(grid("...R..."), feed.time + 0.2 * step, frame_key="same-image")
    assert tracker.repeated == 4 and feed.columns() == []


def test_flicker_never_becomes_a_move(feed):
    for _ in range(10):  # the new piece shows in every other frame only
        feed(grid("...R..."))
        feed(grid())
    assert feed.columns() == []
    feed(grid("...R..."), 2)
    feed(grid("..YR..."))  # one misread frame breaks the run
    feed(grid("...R..."), 2)
    assert feed.columns() == []
    feed(grid("...R..."))
    assert feed.columns() == [3]


def test_repeated_frames_are_skipped_and_do_not_count(feed):
    tracker = feed.tracker
    feed.time += 0.2
    for _ in range(5):  # the same frame five times
        tracker.observe(grid("...R..."), feed.time, frame_key="frame-1")
    assert tracker.repeated == 4 and feed.columns() == []
    tracker.observe(grid("...R..."), feed.time - 1)  # time going backwards
    assert tracker.repeated == 5
    tracker.observe(grid("...R..."), feed.time + 0.2, frame_key="frame-2")
    tracker.observe(grid("...R..."), feed.time + 0.4, frame_key="frame-3")
    assert feed.columns() == [3]


def test_a_hand_in_front_of_the_board_is_ignored(feed):
    feed(grid("...R..."), 3)
    hand = grid("..???..", "..???..", "...?...", ".......", ".......", "...R...")
    feed(hand, 6)
    assert feed.tracker.status is TrackStatus.OBSTRUCTED
    assert "Something is in front of the board (7 holes unclear)" in feed.tracker.message
    assert feed.columns() == [3]
    feed(grid("...Y...", "...R..."), 3)  # the hand leaves; Yellow's piece is there
    assert feed.columns() == [3, 3]
    assert feed.tracker.status is TrackStatus.TRACKING


def test_a_falling_piece_is_not_a_move(feed):
    feed(grid("...R...", ".......", "......."))  # in mid-air, two holes above the bottom
    assert feed.tracker.status is TrackStatus.OBSTRUCTED
    feed(grid("...R..."), 3)
    assert feed.columns() == [3]


def test_unreadable_recorded_pieces_are_tolerated(feed):
    feed(grid("...R..."), 3)
    feed(grid("...?..."), 3)  # glare on Red's piece
    assert feed.tracker.status is TrackStatus.TRACKING
    feed(grid("..Y?..."), 3)  # Yellow plays while the glare persists
    assert feed.columns() == [3, 2]


def test_a_hand_resting_on_a_piece_pauses_until_it_is_removed(feed):
    feed(grid("...R..."), 3)
    feed(grid("...RY.."), 3)
    feed(grid("...R..."), 5)  # a hand hides Yellow's piece, which reads as empty, for a second
    tracker = feed.tracker
    assert tracker.status is TrackStatus.OUT_OF_SYNC
    assert "1 piece(s) disappeared (columns 5)" in tracker.message
    feed(grid("...RY.."), 3)  # the hand is removed
    assert tracker.status is TrackStatus.TRACKING
    feed(grid("...RY.R"), 3)
    assert feed.columns() == [3, 4, 6]


# --------------------------------------------------------------- out of sync


def test_missed_moves_stop_recording_and_need_a_resync(feed):
    feed(grid("...R..."), 3)
    feed(grid("...R...", "..YRY.."), 6)  # Yellow, Red, Yellow played while nobody watched
    tracker = feed.tracker
    assert tracker.status is TrackStatus.OUT_OF_SYNC
    assert "3 new pieces appeared at once (columns 3, 4, 5)" in tracker.message
    assert "order they were played in is unknown" in tracker.message
    assert feed.columns() == [3]  # nothing was guessed

    segment = tracker.resync(board("...R...", "..YRY.."))
    assert segment.index == 2 and segment.reason == "resync"
    assert "3 piece(s) appeared without being seen" in segment.note
    assert tracker.game.current_player is RED  # 2 red, 2 yellow: Red by default
    assert [m.column for m in tracker.segments[0].game.moves] == [3]  # the first segment is kept
    feed(grid("...R...", "...R...", "..YRY.."), 3)
    assert [m.column for m in tracker.segments[1].game.moves] == [3]


def test_how_long_it_has_been_out_of_sync_is_reported(feed):
    assert feed.tracker.out_of_sync_seconds == 0
    feed(grid("...Y..."), 3)
    assert feed.tracker.out_of_sync_seconds == pytest.approx(0.4)
    feed(grid("...Y..."), 5)
    assert feed.tracker.out_of_sync_seconds == pytest.approx(1.4)
    feed(grid(), 3)
    assert feed.tracker.out_of_sync_seconds == 0


def test_the_wrong_colour_is_reported(feed):
    feed(grid("...Y..."), 3)
    assert feed.tracker.status is TrackStatus.OUT_OF_SYNC
    assert "A yellow piece appeared in column 4, but it is Red's turn." in feed.tracker.message
    assert feed.columns() == []


def test_a_steady_floating_piece_is_reported(feed):
    feed(grid("...R...", "......."), 3)
    assert "A piece appeared in column 4 above an empty hole." in feed.tracker.message


def test_a_changed_colour_is_reported(feed):
    feed(grid("...R..."), 3)
    feed(grid("...Y..."), 3)
    assert "The piece in column 4, row 1 changed colour." in feed.tracker.message


def test_an_obstruction_while_out_of_sync_keeps_it_out_of_sync(feed):
    feed(grid("...Y..."), 3)
    feed(grid("..???.."), 3)
    assert feed.tracker.status is TrackStatus.OUT_OF_SYNC


def test_the_game_over_and_a_cleared_board(feed):
    for column in [0, 1, 0, 1, 0, 1, 0]:
        game = feed.tracker.game
        rows = [list(row) for row in game.board]
        row = max(r for r in range(6) if rows[r][column] is None)
        rows[row][column] = game.current_player
        feed(rows, 3)
    tracker = feed.tracker
    assert tracker.game.status is Status.WON and tracker.status is TrackStatus.GAME_OVER
    assert "Red has four in a row" in tracker.message
    feed(grid(), 3)  # the players empty the board
    assert tracker.status is TrackStatus.OUT_OF_SYNC and "The board was cleared." in tracker.message
    tracker.resync(board())
    assert tracker.status is TrackStatus.TRACKING and len(tracker.segments) == 2
    assert tracker.game.current_player is RED


def test_resync_refuses_impossible_and_unchanged_positions(feed):
    with pytest.raises(InvalidBoardError, match="floating"):
        feed.tracker.resync(board("...R...", "......."))
    with pytest.raises(AlreadyInSyncError):
        feed.tracker.resync(board())


def test_resync_with_yellow_to_move_on_equal_counts(feed):
    segment = feed.tracker.resync(board("...RY.."), YELLOW)
    assert feed.tracker.game.current_player is YELLOW
    assert segment.reason == "resync"


# ------------------------------------------------------------------ controls


def test_pause_ignores_frames_and_resume_starts_counting_again(feed):
    tracker = feed.tracker
    feed(grid("...R..."), 2)
    tracker.pause()
    assert tracker.status is TrackStatus.PAUSED
    assert not tracker.observe(grid("...R..."), feed.time + 0.2)
    tracker.resume()
    feed(grid("...R..."))  # the two frames before the pause do not count
    assert feed.columns() == []
    feed(grid("...R..."), 2)
    assert feed.columns() == [3]


def test_recalibrating_forgets_the_run(feed):
    feed(grid("...R..."), 2)
    feed.tracker.recalibrated()
    feed(grid("...R..."), 2)
    assert feed.columns() == []
    feed(grid("...R..."))
    assert feed.columns() == [3]


def test_a_long_obstruction_suggests_recalibrating(feed):
    feed(grid("..???.."), 5)
    assert "recalibrate" not in feed.tracker.message
    feed(grid("..???.."), 15)
    assert "the camera or the board may have moved: recalibrate" in feed.tracker.message


def test_malformed_observations_are_refused(feed):
    with pytest.raises(ValueError, match="6 rows of 7"):
        feed.tracker.observe(grid()[:5], 100.0)
    with pytest.raises(ValueError, match="not a valid observation label"):
        bad = grid()
        bad[0][0] = "red"
        feed.tracker.observe(bad, 100.0)
