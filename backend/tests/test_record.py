import copy
import json
from datetime import UTC, datetime

import pytest

from connect_four_vision import record
from connect_four_vision.engine import ConnectFour, NothingToUndoError, Player, check_position
from connect_four_vision.examples import EXAMPLE_MOVES, REVIEW_EXAMPLE_MOVES
from connect_four_vision.record import GameRecord, RecordedMove, RecordError, RecordSegment, VideoInfo
from connect_four_vision.tracker import Tracker

R, Y, _ = Player.RED, Player.YELLOW, None
WHEN = datetime(2026, 12, 11, 9, 30, tzinfo=UTC)


def board(*rows: str):
    symbols = {".": None, "R": R, "Y": Y}
    return [[symbols[c] for c in row] for row in ("......." for _ in range(6 - len(rows)))] + [
        [symbols[c] for c in row] for row in rows
    ]


def photo_record() -> GameRecord:
    """A photo with equal counts where Yellow moves next, then two moves on the digital board."""
    start = check_position(board("...R...", "..YRY.."), Y)
    game = ConnectFour(start)
    game.play(1)
    game.play(3)
    return GameRecord.from_game(game, "photo")


def tracked_record() -> GameRecord:
    """Two segments: the camera missed moves between them. Timed, with a video."""
    first = RecordSegment(
        check_position(board()),
        [RecordedMove(3, 11.9), RecordedMove(3, 15.2)],
        "start",
        0.4,
        "Started from an empty board.",
    )
    second = RecordSegment(
        check_position(board("...Y...", "..RRR.Y")),
        [RecordedMove(1, 31.25), RecordedMove(0, 36.0)],
        "resync",
        23.1,
        "Resynced: 3 piece(s) appeared without being seen. The order of unseen moves is unknown.",
    )
    return GameRecord("tracked", [first, second], VideoInfo("demo recording", synthetic=True))


RECORDS = {
    "new game": lambda: GameRecord.from_game(ConnectFour(), "new"),
    "example": lambda: GameRecord.from_moves(EXAMPLE_MOVES, "example"),
    "finished game": lambda: GameRecord.from_moves(REVIEW_EXAMPLE_MOVES, "review_example"),
    "photo start, Yellow to move": photo_record,
    "photo of a finished game": lambda: GameRecord.from_game(
        ConnectFour.from_position(board("Y......", "Y......", "YRRR...")), "photo"
    ),
    "tracked, two segments": tracked_record,
}


def summary(game_record: GameRecord):
    """Everything a record holds, in comparable form."""
    return (
        game_record.origin,
        game_record.video,
        [
            (s.reason, s.start_time, s.note, s.start.board, s.start.to_move, s.start.status, s.moves)
            for s in game_record.segments
        ],
    )


# ------------------------------------------------------------------ timeline


def test_the_timeline_has_every_segment_start_and_every_move():
    tracked = tracked_record()
    entries = tracked.timeline()
    assert [(e.segment, e.moves, e.time) for e in entries] == [
        (0, 0, 0.4),
        (0, 1, 11.9),
        (0, 2, 15.2),
        (1, 0, 23.1),
        (1, 1, 31.25),
        (1, 2, 36.0),
    ]
    assert tracked.last_index == 5
    assert [tracked.entry(i) for i in range(6)] == entries
    assert tracked.index_of(1, 1) == 4
    with pytest.raises(RecordError, match="positions 0-5"):
        tracked.entry(6)


def test_positions_come_from_their_own_segment():
    tracked = tracked_record()
    assert tracked.game_at(2).board[4][3] is Y  # segment 1, after both moves
    after_resync = tracked.game_at(3)  # segment 2's start: the resynced position
    assert after_resync.board == check_position(board("...Y...", "..RRR.Y")).board
    assert after_resync.moves == () and after_resync.current_player is Y
    assert tracked.game_at(5).winner is None
    assert [m.column for m in tracked.game_at(5).moves] == [1, 0]


def test_digital_games_grow_and_shrink_but_never_past_the_photo():
    photo = photo_record()
    assert photo.editable and not photo.timed
    photo.append(6)
    assert [m.column for m in photo.segments[0].moves] == [1, 3, 6]
    photo.pop()
    photo.pop()
    photo.pop()
    with pytest.raises(NothingToUndoError, match="order of its earlier moves is unknown"):
        photo.pop()


def test_tracked_games_are_read_only_and_timed():
    tracked = tracked_record()
    assert not tracked.editable and tracked.timed


def test_tracker_segments_become_a_record_with_their_times():
    tracker = Tracker()
    empty = [[None] * 7 for _ in range(6)]
    one = copy.deepcopy(empty)
    one[5][3] = R
    time = 0.0
    for labels, frames in ((empty, 3), (one, 3)):
        for _ in range(frames):
            tracker.observe(labels, time)
            time += 0.2
    tracked = GameRecord.from_segments(tracker.segments, VideoInfo("game.mp4"))
    assert tracked.origin == "tracked"
    assert tracked.segments[0].moves == [RecordedMove(3, pytest.approx(0.6))]
    assert tracked.segments[0].note == "Started from an empty board."
    with pytest.raises(RecordError, match="Nothing has been tracked"):
        GameRecord.from_segments([])


# ------------------------------------------------------------------ JSON file


def test_the_file_is_readable_by_people():
    data = record.to_json(GameRecord.from_moves((3, 3, 4), "new"), exported_at=WHEN)
    assert data == {
        "format": "connect-four-vision-game",
        "version": 1,
        "exported_at": "2026-12-11T09:30:00Z",
        "origin": "new",
        "video": None,
        "segments": [
            {
                "reason": "start",
                "start_time": None,
                "note": "",
                "start": {"board": ["......."] * 6, "to_move": "red"},
                "moves": [
                    {"column": 4, "player": "red", "time": None},  # columns 1-7, as in the app
                    {"column": 4, "player": "yellow", "time": None},
                    {"column": 5, "player": "red", "time": None},
                ],
            }
        ],
        "result": {"status": "in_progress", "winner": None},
    }


@pytest.mark.parametrize("name", RECORDS)
def test_files_round_trip_exactly(name):
    original = RECORDS[name]()
    data = record.to_json(original, exported_at=WHEN)
    text = json.dumps(data)  # through real JSON text, as a file would be
    loaded = record.from_json(json.loads(text))
    assert summary(loaded) == summary(original)
    assert record.to_json(loaded, exported_at=WHEN) == data


def test_a_photo_start_keeps_its_pieces_and_whose_turn_it_was():
    data = record.to_json(photo_record(), exported_at=WHEN)
    segment = data["segments"][0]
    assert segment["start"] == {
        "board": [".......", ".......", ".......", ".......", "...R...", "..YRY.."],
        "to_move": "yellow",
    }
    assert [(m["column"], m["player"]) for m in segment["moves"]] == [(2, "yellow"), (4, "red")]
    loaded = record.from_json(data)
    assert loaded.final_game().current_player is Y
    assert loaded.segments[0].start.pieces == 4  # move numbers continue from 5


def test_tracked_files_keep_times_segments_and_the_video_name():
    data = record.to_json(tracked_record(), exported_at=WHEN)
    assert data["video"] == {"name": "demo recording", "synthetic": True}
    assert [s["start_time"] for s in data["segments"]] == [0.4, 23.1]
    assert [m["time"] for m in data["segments"][1]["moves"]] == [31.25, 36.0]
    assert data["segments"][1]["reason"] == "resync"


def test_minimal_hand_written_files_load():
    loaded = record.from_json(
        {
            "format": "connect-four-vision-game",
            "version": 1,
            "segments": [{"start": {"board": ["......."] * 5 + ["...r..."]}, "moves": [{"column": 4}]}],
        }
    )
    assert loaded.origin == "new" and loaded.video is None
    assert loaded.segments[0].start.to_move is Y  # from the counts
    assert [m.column for m in loaded.segments[0].moves] == [3]


def valid_file() -> dict:
    return record.to_json(tracked_record(), exported_at=WHEN)


def edited(change):
    data = valid_file()
    change(data)
    return data


def set_in(path, value):
    def change(data):
        target = data
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return change


BAD_FILES = {
    "not an object": ([1, 2], "expected a JSON object"),
    "another format": (edited(set_in(["format"], "chess")), "not a Connect Four Vision game file"),
    "a newer version": (edited(set_in(["version"], 2)), "version 2 of the game format, but this app reads version 1"),
    "version as text": (edited(set_in(["version"], "1")), '"version" must be a whole number'),
    "an unknown origin": (edited(set_in(["origin"], "dream")), '"origin" must be one of'),
    "no segments": (edited(set_in(["segments"], [])), "at least one segment"),
    "a short board": (edited(set_in(["segments", 0, "start", "board"], ["......."] * 5)), "must be 6 strings"),
    "a bad cell": (edited(set_in(["segments", 0, "start", "board", 0], "..X....")), "Row 1 of the start board"),
    "a floating piece": (
        edited(set_in(["segments", 0, "start", "board", 0], "R......")),
        "start position is impossible: Column 1 has a piece floating",
    ),
    "a turn the counts rule out": (
        edited(set_in(["segments", 1, "start", "to_move"], "red")),
        "It cannot be Red's turn",
    ),
    "column 0": (edited(set_in(["segments", 0, "moves", 0, "column"], 0)), "Columns are numbered 1-7, not 0"),
    "column as text": (edited(set_in(["segments", 0, "moves", 0, "column"], "4")), '"column" has the wrong type'),
    "the wrong player": (
        edited(set_in(["segments", 0, "moves", 0, "player"], "yellow")),
        "Move 1 (segment 1) says Yellow played column 4, but it was Red's turn",
    ),
    "time going backwards": (
        edited(set_in(["segments", 0, "moves", 1, "time"], 5.0)),
        "Move 2 (segment 1) has a time earlier than the move before it",
    ),
    "a negative time": (edited(set_in(["segments", 0, "moves", 0, "time"], -1)), "0 or more"),
    "a segment that starts too early": (edited(set_in(["segments", 1, "start_time"], 3.0)), "Segment 2 starts before segment 1 ends"),
    "a second start": (edited(set_in(["segments", 1, "reason"], "start")), 'Segment 2 must have "reason": "resync"'),
    "a wrong result": (
        edited(set_in(["result"], {"status": "won", "winner": "red"})),
        "The file says the result is: Red won. Replaying its moves gives: in progress.",
    ),
    "a video without a name": (edited(set_in(["video"], {"synthetic": True})), '"name" is missing (video)'),
}


@pytest.mark.parametrize("name", BAD_FILES)
def test_bad_files_are_refused_with_a_reason(name):
    data, message = BAD_FILES[name]
    with pytest.raises(RecordError) as caught:
        record.from_json(data)
    assert message in str(caught.value)


def test_illegal_moves_name_the_move():
    full_column = {
        "format": "connect-four-vision-game",
        "version": 1,
        "segments": [{"start": {"board": ["......."] * 6}, "moves": [{"column": 1}] * 7}],
    }
    with pytest.raises(RecordError, match=r"Move 7 \(segment 1\) cannot be played: Column 1 is full\."):
        record.from_json(full_column)

    after_the_end = record.to_json(GameRecord.from_moves(REVIEW_EXAMPLE_MOVES), exported_at=WHEN)
    after_the_end["segments"][0]["moves"].append({"column": 1})
    del after_the_end["result"]
    with pytest.raises(RecordError, match="Move 17 .* The game is over"):
        record.from_json(after_the_end)
