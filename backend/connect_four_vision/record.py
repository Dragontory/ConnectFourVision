"""Game records: a start position, the moves in order and when they were played.

A record is what the replay steps through, what the post-game review checks and
what is saved to (and loaded from) a JSON file. It is split into **segments**,
like the tracker's history: within a segment the move order is known. A new
segment starts from a position whose earlier moves are unknown: a photo, the
first view of a tracked board or a resync after missed moves. A game played on
the digital board has a single segment.

The file format (version 1) is plain JSON, written for people as well as
programs: columns are numbered 1-7 from the left, as in the app, and each start
board is six strings, top row first (``R`` red, ``Y`` yellow, ``.`` empty)::

    {
      "format": "connect-four-vision-game",
      "version": 1,
      "origin": "tracked",
      "video": {"name": "demo recording", "synthetic": true},
      "segments": [
        {
          "reason": "start",
          "start_time": 0.4,
          "note": "Started from an empty board.",
          "start": {"board": [".......", ..., "......."], "to_move": "red"},
          "moves": [{"column": 4, "player": "red", "time": 11.9}, ...]
        }
      ],
      "result": {"status": "won", "winner": "red"}
    }

``time`` is seconds into the video (or since tracking started) and is null for
moves played on the digital board. ``player``, ``result`` and ``exported_at``
are written for people reading the file; on import, ``player`` and ``result``
are checked against the replayed moves.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, get_args

from .engine import (
    COLUMNS,
    ROWS,
    ConnectFour,
    ConnectFourError,
    NothingToUndoError,
    Player,
    Position,
    Status,
    check_position,
)

FORMAT = "connect-four-vision-game"
VERSION = 1
MAX_SEGMENTS = 500

Origin = Literal["new", "example", "coach_example", "review_example", "photo", "tracked"]
ORIGINS: tuple[str, ...] = get_args(Origin)
# Games played on the digital board grow as people play. Tracked games record
# what happened at a real board: playing a move there explores a variation instead.
EDITABLE_ORIGINS = frozenset({"new", "example", "coach_example", "review_example", "photo"})

_SYMBOLS = {None: ".", Player.RED: "R", Player.YELLOW: "Y"}
_FROM_SYMBOL = {".": None, "R": Player.RED, "Y": Player.YELLOW}


class RecordError(ConnectFourError):
    """A record (or record file) that cannot be loaded. The message says where and why."""


@dataclass(frozen=True)
class RecordedMove:
    column: int  # 0-6
    time: float | None = None  # seconds; None when not timed


@dataclass
class RecordSegment:
    """A start position and the moves played from it, in a known order."""

    start: Position
    moves: list[RecordedMove] = field(default_factory=list)
    reason: Literal["start", "resync"] = "start"
    start_time: float | None = None
    note: str = ""

    def game(self, count: int | None = None) -> ConnectFour:
        """The segment's game after its first ``count`` moves (all of them by default)."""
        game = ConnectFour(self.start)
        for move in self.moves[:count]:
            game.play(move.column)
        return game


@dataclass(frozen=True)
class VideoInfo:
    """Which video the move times refer to. Only its name is kept, never the video."""

    name: str
    synthetic: bool = False


@dataclass(frozen=True)
class TimelineEntry:
    """One position of the replay: a segment's start, or the position after a move."""

    index: int
    segment: int  # 0-based index into GameRecord.segments
    moves: int  # how many of the segment's moves have been played
    time: float | None  # when this position appeared, if known

    @property
    def is_start(self) -> bool:
        return self.moves == 0


@dataclass
class GameRecord:
    origin: Origin
    segments: list[RecordSegment]
    video: VideoInfo | None = None

    # ------------------------------------------------------------- building

    @classmethod
    def from_game(cls, game: ConnectFour, origin: Origin) -> GameRecord:
        moves = [RecordedMove(move.column) for move in game.moves]
        return cls(origin, [RecordSegment(game.start, moves)])

    @classmethod
    def from_moves(cls, columns: Iterable[int], origin: Origin = "new") -> GameRecord:
        return cls.from_game(ConnectFour.from_moves(columns), origin)

    @classmethod
    def from_segments(cls, segments: Sequence[Any], video: VideoInfo | None = None) -> GameRecord:
        """A tracked game, from the tracker's segments (see :class:`tracker.Segment`)."""
        if not segments:
            raise RecordError("Nothing has been tracked yet.")
        return cls(
            "tracked",
            [
                RecordSegment(
                    start=segment.game.start,
                    moves=[RecordedMove(m.column, t) for m, t in zip(segment.game.moves, segment.times)],
                    reason=segment.reason,
                    start_time=segment.start_time,
                    note=segment.note,
                )
                for segment in segments
            ],
            video,
        )

    # -------------------------------------------------------------- queries

    @property
    def editable(self) -> bool:
        """True for games played on the digital board: new moves extend them, Undo shortens them."""
        return self.origin in EDITABLE_ORIGINS

    @property
    def timed(self) -> bool:
        return any(move.time is not None for segment in self.segments for move in segment.moves)

    def timeline(self) -> list[TimelineEntry]:
        entries: list[TimelineEntry] = []
        for s, segment in enumerate(self.segments):
            entries.append(TimelineEntry(len(entries), s, 0, segment.start_time))
            for k, move in enumerate(segment.moves, start=1):
                entries.append(TimelineEntry(len(entries), s, k, move.time))
        return entries

    @property
    def last_index(self) -> int:
        return sum(len(segment.moves) + 1 for segment in self.segments) - 1

    def entry(self, index: int) -> TimelineEntry:
        if not 0 <= index <= self.last_index:
            raise RecordError(f"Position {index} does not exist; this game has positions 0-{self.last_index}.")
        for s, segment in enumerate(self.segments):
            if index <= len(segment.moves):
                time = segment.start_time if index == 0 else segment.moves[index - 1].time
                return TimelineEntry(self.index_of(s, index), s, index, time)
            index -= len(segment.moves) + 1
        raise AssertionError("unreachable")

    def index_of(self, segment: int, moves: int) -> int:
        return sum(len(s.moves) + 1 for s in self.segments[:segment]) + moves

    def game_at(self, index: int) -> ConnectFour:
        """The position at a timeline index, as a game whose moves are the segment's so far."""
        entry = self.entry(index)
        return self.segments[entry.segment].game(entry.moves)

    def final_game(self) -> ConnectFour:
        return self.segments[-1].game()

    # ------------------------------------------------------------- changing

    def append(self, column: int) -> None:
        """Play ``column`` at the end of the game (digital games only)."""
        segment = self.segments[-1]
        segment.game().play(column)  # raises if the move is not allowed
        segment.moves.append(RecordedMove(column))

    def pop(self) -> None:
        """Take back the last move (digital games only). Stops at the start position."""
        segment = self.segments[-1]
        if not segment.moves:
            raise NothingToUndoError(from_position=segment.start.pieces > 0)
        segment.moves.pop()


# ------------------------------------------------------------------- JSON file


def _board_rows(board: Sequence[Sequence[Player | None]]) -> list[str]:
    return ["".join(_SYMBOLS[cell] for cell in row) for row in board]


def _time(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


def to_json(record: GameRecord, exported_at: datetime | None = None) -> dict[str, Any]:
    """The record as a version-1 file (a JSON-ready dict)."""
    final = record.final_game()
    data: dict[str, Any] = {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": (exported_at or datetime.now(UTC)).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "origin": record.origin,
        "video": {"name": record.video.name, "synthetic": record.video.synthetic} if record.video else None,
        "segments": [],
        "result": {"status": final.status.value, "winner": final.winner.value if final.winner else None},
    }
    for segment in record.segments:
        game = ConnectFour(segment.start)
        moves = []
        for move in segment.moves:
            player = game.play(move.column).player
            moves.append({"column": move.column + 1, "player": player.value, "time": _time(move.time)})
        start = segment.start
        data["segments"].append(
            {
                "reason": segment.reason,
                "start_time": _time(segment.start_time),
                "note": segment.note,
                "start": {
                    "board": _board_rows(start.board),
                    "to_move": start.to_move.value if start.status is Status.IN_PROGRESS else None,
                },
                "moves": moves,
            }
        )
    return data


def _where(path: str) -> str:
    return f" ({path})" if path else ""


def _require(data: Any, key: str, path: str, kinds: type | tuple[type, ...], *, optional: bool = False) -> Any:
    if not isinstance(data, dict):
        raise RecordError(f"Expected an object{_where(path)}.")
    if key not in data or data[key] is None:
        if optional:
            return None
        raise RecordError(f'"{key}" is missing{_where(path)}.')
    value = data[key]
    if isinstance(value, bool) and bool not in (kinds if isinstance(kinds, tuple) else (kinds,)):
        raise RecordError(f'"{key}" has the wrong type{_where(path)}.')
    if not isinstance(value, kinds):
        raise RecordError(f'"{key}" has the wrong type{_where(path)}.')
    return value


def _number(data: Any, key: str, path: str) -> float | None:
    value = _require(data, key, path, (int, float), optional=True)
    if value is None:
        return None
    if not math.isfinite(value) or value < 0:
        raise RecordError(f'"{key}" must be a number of seconds, 0 or more{_where(path)}.')
    return float(value)


def _player(value: Any, what: str) -> Player | None:
    if value is None:
        return None
    try:
        return Player(value)
    except ValueError:
        raise RecordError(f'{what} must be "red", "yellow" or null, not {value!r}.') from None


def _parse_board(value: Any, path: str) -> list[list[Player | None]]:
    if not isinstance(value, list) or len(value) != ROWS:
        raise RecordError(f"The start board must be {ROWS} strings, top row first{_where(path)}.")
    board = []
    for number, row in enumerate(value, start=1):
        if not isinstance(row, str) or len(row) != COLUMNS or any(c not in _FROM_SYMBOL for c in row.upper()):
            raise RecordError(
                f"Row {number} of the start board must be {COLUMNS} characters of R, Y or .{_where(path)}."
            )
        board.append([_FROM_SYMBOL[c] for c in row.upper()])
    return board


def _parse_segment(data: Any, s: int) -> RecordSegment:
    path = f"segment {s + 1}"
    reason = _require(data, "reason", path, str, optional=True) or ("start" if s == 0 else "resync")
    expected = "start" if s == 0 else "resync"
    if reason != expected:
        raise RecordError(f'Segment {s + 1} must have "reason": "{expected}" (the first segment starts the game; later ones are resyncs).')
    start_time = _number(data, "start_time", path)
    note = _require(data, "note", path, str, optional=True) or ""
    start = _require(data, "start", path, dict)
    board = _parse_board(_require(start, "board", f"{path}, start", list), f"{path}, start")
    to_move = _player(start.get("to_move"), f'"to_move" in segment {s + 1}')
    position = check_position(board, to_move)
    if position.problems:
        raise RecordError(f"Segment {s + 1}'s start position is impossible: {' '.join(position.problems)}")
    segment = RecordSegment(position, reason=reason, start_time=start_time, note=note)

    moves = _require(data, "moves", path, list)
    game = ConnectFour(position)
    last_time = start_time
    for k, move in enumerate(moves):
        move_path = f"segment {s + 1}, move {k + 1}"
        column = _require(move, "column", move_path, int)
        if not 1 <= column <= COLUMNS:
            raise RecordError(f"Columns are numbered 1-{COLUMNS}, not {column}{_where(move_path)}.")
        number = position.pieces + k + 1
        try:
            played = game.play(column - 1)
        except ConnectFourError as error:
            raise RecordError(f"Move {number} (segment {s + 1}) cannot be played: {error}") from None
        claimed = _player(move.get("player"), f'"player" in {move_path}')
        if claimed is not None and claimed is not played.player:
            raise RecordError(
                f"Move {number} (segment {s + 1}) says {claimed.label} played column {column}, "
                f"but it was {played.player.label}'s turn."
            )
        time = _number(move, "time", move_path)
        if time is not None and last_time is not None and time < last_time:
            raise RecordError(f"Move {number} (segment {s + 1}) has a time earlier than the move before it.")
        last_time = time if time is not None else last_time
        segment.moves.append(RecordedMove(column - 1, time))
    return segment


def from_json(data: Any) -> GameRecord:
    """Load a record from a parsed JSON file, checking every move against the rules.

    Raises :class:`RecordError` with a message for people.
    """
    if not isinstance(data, dict):
        raise RecordError("This is not a Connect Four Vision game file: expected a JSON object.")
    if data.get("format") != FORMAT:
        raise RecordError(f'This is not a Connect Four Vision game file: "format" must be "{FORMAT}".')
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise RecordError('"version" must be a whole number, 1 or more.')
    if version > VERSION:
        raise RecordError(
            f"This file uses version {version} of the game format, but this app reads version {VERSION}. "
            "It was probably saved by a newer version of the app."
        )
    origin = data.get("origin", "new")
    if origin not in ORIGINS:
        raise RecordError(f'"origin" must be one of {", ".join(ORIGINS)}, not {origin!r}.')

    video_data = data.get("video")
    video = None
    if video_data is not None:
        name = _require(video_data, "name", "video", str)
        synthetic = _require(video_data, "synthetic", "video", bool, optional=True) or False
        video = VideoInfo(name, synthetic)

    segments_data = _require(data, "segments", "", list)
    if not segments_data:
        raise RecordError("A game file needs at least one segment.")
    if len(segments_data) > MAX_SEGMENTS:
        raise RecordError(f"A game file can have at most {MAX_SEGMENTS} segments.")
    segments = [_parse_segment(segment, s) for s, segment in enumerate(segments_data)]
    for s in range(1, len(segments)):
        before, after = segments[s - 1], segments[s]
        last = next((m.time for m in reversed(before.moves) if m.time is not None), before.start_time)
        if after.start_time is not None and last is not None and after.start_time < last:
            raise RecordError(f"Segment {s + 1} starts before segment {s} ends.")
    record = GameRecord(origin, segments, video)

    result = data.get("result")
    if result is not None:
        final = record.final_game()
        status = _require(result, "status", "result", str)
        winner = _player(result.get("winner"), '"winner" in "result"')
        if status != final.status.value or winner is not final.winner:
            said = f"{winner.label} won" if winner else status.replace("_", " ")
            got = f"{final.winner.label} won" if final.winner else final.status.value.replace("_", " ")
            raise RecordError(f"The file says the result is: {said}. Replaying its moves gives: {got}.")
    return record
