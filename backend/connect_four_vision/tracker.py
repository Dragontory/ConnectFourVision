"""Turn a stream of camera observations into a move list, without guessing.

An *observation* is what one video frame showed: a label for each of the 42
holes (a player, empty, or :data:`UNCLEAR`), as produced from
:func:`vision.read_board`. The tracker compares each observation with the game
recorded so far, and records a move only when both of these hold:

1. **One legal drop.** Exactly one new piece is visible, in the hole a piece
   dropped in that column would land in, in the colour of the player to move,
   and every other hole matches the record. (A hole the camera cannot read is
   tolerated only where the record already has a piece, e.g. glare on it.)
2. **Stable.** The same reading was seen in ``stable_frames`` consecutive
   frames spanning at least ``stable_seconds``.

Everything else is either ignored or reported, but never turned into a move:

* A hand, an arm or a falling piece makes holes unreadable, or shows pieces
  where there can be none. The tracker reports the board as *obstructed* and
  carries on once the view is clear again.
* A frame that differs from its neighbours (flicker) breaks the run of agreeing
  frames, so it can never be confirmed on its own.
* Repeated frames (the same frame again, or a timestamp that does not move
  forward) are skipped and do not count towards stability.
* A *stable* view that is not the record plus one legal drop means moves were
  missed or pieces were moved: two new pieces at once, the wrong colour, a
  piece gone. The tracker stops recording (*out of sync*) and offers a resync.
  It never infers the order of missed moves. A resync starts a new history
  segment from a position the user confirms. If the board goes back to the
  recorded position (say, a stray piece is taken out again), tracking resumes.

Times are seconds on whatever clock the caller uses: video time for a
recording, time since the start for a camera.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

from .engine import COLUMNS, ROWS, Board, ConnectFour, ConnectFourError, Player, Status

UNCLEAR: Literal["uncertain"] = "uncertain"
Observed = Player | None | Literal["uncertain"]
ObservedGrid = tuple[tuple[Observed, ...], ...]

STABLE_FRAMES = 3  # frames that must agree before a change counts...
STABLE_SECONDS = 0.4  # ...spanning at least this long
RECALIBRATE_HINT_SECONDS = 3.0  # obstructed this long: suggest the camera may have moved


class TrackStatus(str, Enum):
    WAITING = "waiting"  # no position yet: waiting for a steady, clear view of the board
    TRACKING = "tracking"  # in step with the board, watching for the next move
    OBSTRUCTED = "obstructed"  # part of the board is hidden or changing; nothing is recorded
    OUT_OF_SYNC = "out_of_sync"  # a steady view disagrees with the record; resync needed
    PAUSED = "paused"  # frames are ignored
    GAME_OVER = "game_over"  # the recorded game has ended


class AlreadyInSyncError(ConnectFourError):
    def __init__(self) -> None:
        super().__init__("The board already matches the recorded game; there is nothing to resync.")


@dataclass
class Segment:
    """A stretch of the game whose move order is known."""

    index: int  # 1, 2, ...
    reason: Literal["start", "resync"]
    start_time: float
    note: str  # for people: how this segment began
    game: ConnectFour
    times: list[float] = field(default_factory=list)  # when each move's piece was first seen


@dataclass(frozen=True)
class Pending:
    """A legal drop that has been seen, but not yet often enough to record."""

    column: int
    player: Player
    seen: int
    needed: int


@dataclass(frozen=True)
class Comparison:
    kind: Literal["unclear", "same", "drop", "different"]
    column: int | None = None  # for "drop"
    unclear: int = 0  # unreadable holes where the record has no piece
    explanation: str = ""  # for "different"


def _check_grid(labels: Sequence[Sequence[Observed]]) -> ObservedGrid:
    if len(labels) != ROWS or any(len(row) != COLUMNS for row in labels):
        raise ValueError("An observation must have 6 rows of 7 labels.")
    for row in labels:
        for cell in row:
            if cell is not None and cell != UNCLEAR and not isinstance(cell, Player):
                raise ValueError(f"{cell!r} is not a valid observation label.")
    return tuple(tuple(row) for row in labels)


def _hole(row: int, column: int) -> str:
    return f"column {column + 1}, row {ROWS - row}"


def _columns(cells: list[tuple[int, int]]) -> str:
    columns = sorted({column + 1 for _, column in cells})
    return ", ".join(str(c) for c in columns)


def compare(record: Board, observed: ObservedGrid, to_move: Player | None) -> Comparison:
    """How does ``observed`` relate to the recorded board? ``to_move`` is None once the game is over."""
    added: list[tuple[int, int]] = []
    removed: list[tuple[int, int]] = []
    recoloured: list[tuple[int, int]] = []
    unclear = 0
    for row in range(ROWS):
        for column in range(COLUMNS):
            before, now = record[row][column], observed[row][column]
            if now == UNCLEAR:
                unclear += before is None  # unreadable over a recorded piece is tolerated
            elif before is None and now is not None:
                added.append((row, column))
            elif before is not None and now is None:
                removed.append((row, column))
            elif before is not now:
                recoloured.append((row, column))

    if unclear:
        return Comparison("unclear", unclear=unclear)
    if not (added or removed or recoloured):
        return Comparison("same")

    if len(added) == 1 and not removed and not recoloured:
        row, column = added[0]
        landing = max(r for r in range(ROWS) if record[r][column] is None)
        colour = observed[row][column]
        assert isinstance(colour, Player)
        if to_move is None:
            explanation = f"The game is over, but a new piece appeared in column {column + 1}."
        elif row != landing:
            explanation = f"A piece appeared in column {column + 1} above an empty hole."
        elif colour is not to_move:
            explanation = (
                f"A {colour.value} piece appeared in column {column + 1}, "
                f"but it is {to_move.label}'s turn."
            )
        else:
            return Comparison("drop", column=column)
        return Comparison("different", explanation=explanation)

    parts = []
    if added:
        if len(added) > 1 and not removed and not recoloured:
            parts.append(
                f"{len(added)} new pieces appeared at once (columns {_columns(added)}). "
                "Moves were missed, and the order they were played in is unknown."
            )
        else:
            parts.append(f"{len(added)} new piece(s) appeared (columns {_columns(added)}).")
    if removed:
        if all(cell is None for line in observed for cell in line):
            parts.append("The board was cleared.")
        else:
            parts.append(f"{len(removed)} piece(s) disappeared (columns {_columns(removed)}).")
    for row, column in recoloured:
        parts.append(f"The piece in {_hole(row, column)} changed colour.")
    return Comparison("different", explanation=" ".join(parts))


class Tracker:
    def __init__(self, stable_frames: int = STABLE_FRAMES, stable_seconds: float = STABLE_SECONDS) -> None:
        self.stable_frames = stable_frames
        self.stable_seconds = stable_seconds
        self.segments: list[Segment] = []
        self.status = TrackStatus.WAITING
        self.pending: Pending | None = None
        self.difference = ""  # why the tracker is out of sync
        self.unclear = 0  # unreadable holes in the latest frame (where no piece is recorded)
        self.latest: ObservedGrid | None = None  # the latest processed observation
        self.steady: ObservedGrid | None = None  # the latest observation that was stable
        self.last_time: float | None = None
        self.frames = 0  # observations processed
        self.repeated = 0  # observations skipped as repeats
        self._status_before_pause = TrackStatus.WAITING
        self._last_key: str | None = None
        self._obstructed_since: float | None = None
        self._out_of_sync_since: float | None = None
        self._reset_run()

    # -------------------------------------------------------------- queries

    @property
    def game(self) -> ConnectFour | None:
        return self.segments[-1].game if self.segments else None

    @property
    def out_of_sync_seconds(self) -> float:
        """How long the tracker has been out of sync (0 when it is not)."""
        if self.status is not TrackStatus.OUT_OF_SYNC or self._out_of_sync_since is None or self.last_time is None:
            return 0.0
        return self.last_time - self._out_of_sync_since

    @property
    def message(self) -> str:
        game = self.game
        if self.status is TrackStatus.PAUSED:
            return "Paused. Frames are ignored until you resume."
        if self.status is TrackStatus.WAITING:
            if self.unclear:
                return f"Waiting for a clear view of the board: {self.unclear} holes are unclear."
            return "Waiting for a steady view of the board."
        if self.status is TrackStatus.OUT_OF_SYNC:
            if game is None:
                return self.difference
            return f"{self.difference} Nothing is recorded until you resync, or the board matches the record again."
        if self.status is TrackStatus.OBSTRUCTED:
            if self.unclear:
                text = (
                    f"Something is in front of the board ({self.unclear} holes unclear). "
                    "Nothing is recorded until it moves away."
                )
            else:
                text = "The board changed in a way that is not one legal move. Waiting for it to settle."
            since = self._obstructed_since
            if since is not None and self.last_time is not None and self.last_time - since >= RECALIBRATE_HINT_SECONDS:
                text += " If nothing is in front of the board, the camera or the board may have moved: recalibrate."
            return text
        if self.status is TrackStatus.GAME_OVER and game is not None:
            if game.winner is not None:
                return f"{game.winner.label} has four in a row: the game is over. Resync to track a new game."
            return "The board is full: a draw. Resync to track a new game."
        assert game is not None and game.current_player is not None
        if self.pending is not None:
            p = self.pending
            return f"{p.player.label} in column {p.column + 1}? Seen {p.seen} of {p.needed} times."
        return f"Watching for {game.current_player.label}'s move."

    # ------------------------------------------------------------- frames

    def observe(self, labels: Sequence[Sequence[Observed]], time: float, frame_key: str | None = None) -> bool:
        """Process one frame's labels. Returns False if the frame was skipped."""
        if self.status is TrackStatus.PAUSED:
            return False
        if (frame_key is not None and frame_key == self._last_key) or (
            self.last_time is not None and time <= self.last_time
        ):
            self.repeated += 1
            return False
        grid = _check_grid(labels)
        self._last_key = frame_key
        self.last_time = time
        self.frames += 1
        self.latest = grid

        game = self.game
        if game is None:
            self._observe_without_record(grid, time)
            return True

        comparison = compare(game.board, grid, game.current_player)
        self.unclear = comparison.unclear
        if comparison.kind == "unclear":
            self._reset_run()
            self.pending = None
            self._set_obstructed(time)
            return True

        key = {"same": "same", "drop": f"drop:{comparison.column}"}.get(comparison.kind, _signature(grid))
        stable = self._extend_run(key, time)
        if stable:
            self.steady = grid

        if comparison.kind == "same":
            self.pending = None
            if stable or self.status is not TrackStatus.OUT_OF_SYNC:
                self._set_in_step()
        elif comparison.kind == "drop":
            assert comparison.column is not None and game.current_player is not None
            if stable:
                segment = self.segments[-1]
                segment.game.play(comparison.column)
                segment.times.append(self._run_start)
                self.pending = None
                self._set_in_step()
            else:
                self.pending = Pending(comparison.column, game.current_player, self._run_count, self.stable_frames)
                if self.status is not TrackStatus.OUT_OF_SYNC:
                    self._set_in_step()
        else:
            self.pending = None
            if stable:
                self._set_out_of_sync(comparison.explanation, time)
            elif self.status is not TrackStatus.OUT_OF_SYNC:
                self._set_obstructed(time)
        return True

    def _observe_without_record(self, grid: ObservedGrid, time: float) -> None:
        self.unclear = sum(cell == UNCLEAR for line in grid for cell in line)
        if self.unclear:
            self._reset_run()
            if self.status is not TrackStatus.OUT_OF_SYNC:
                self.status = TrackStatus.WAITING
            return
        if not self._extend_run(_signature(grid), time):
            return
        self.steady = grid
        pieces = sum(cell is not None for line in grid for cell in line)
        if pieces == 0:
            self._start_segment([[None] * COLUMNS for _ in range(ROWS)], None, "start", "Started from an empty board.")
            return
        self._set_out_of_sync(
            f"The board already has {pieces} pieces. The order they were played in is unknown: "
            "check the position and start from it.",
            time,
        )

    # ------------------------------------------------------------ controls

    def resync(self, board: Sequence[Sequence[Player | None]], to_move: Player | None = None) -> Segment:
        """Start a new history segment from a position the user has confirmed.

        Raises engine.InvalidBoardError if the position breaks the rules, and
        AlreadyInSyncError if it is exactly the recorded position.
        """
        new_game = ConnectFour.from_position(board, to_move)  # validates the position
        game = self.game
        if game is not None and new_game.board == game.board and new_game.current_player is game.current_player:
            raise AlreadyInSyncError()
        if game is None:
            pieces = new_game.start.pieces
            note = f"Started from a position with {pieces} pieces; their order is unknown." if pieces else "Started from an empty board."
            return self._start_segment(board, to_move, "start", note, new_game)
        appeared = sum(
            game.board[r][c] is None and new_game.board[r][c] is not None
            for r in range(ROWS)
            for c in range(COLUMNS)
        )
        gone = sum(
            game.board[r][c] is not None and new_game.board[r][c] is not game.board[r][c]
            for r in range(ROWS)
            for c in range(COLUMNS)
        )
        facts = []
        if appeared:
            facts.append(f"{appeared} piece(s) appeared without being seen")
        if gone:
            facts.append(f"{gone} piece(s) were removed or changed")
        if not facts:
            facts.append("the side to move was changed")
        note = "Resynced: " + " and ".join(facts) + ". The order of unseen moves is unknown."
        return self._start_segment(board, to_move, "resync", note, new_game)

    def pause(self) -> None:
        if self.status is not TrackStatus.PAUSED:
            self._status_before_pause = self.status
            self.status = TrackStatus.PAUSED
        self.pending = None
        self._reset_run()

    def resume(self) -> None:
        if self.status is TrackStatus.PAUSED:
            previous = self._status_before_pause
            # Whatever happened while paused is judged afresh from new frames.
            if previous is TrackStatus.OUT_OF_SYNC:
                self.status = TrackStatus.OUT_OF_SYNC
            else:
                self.status = TrackStatus.WAITING
                if self.game is not None:
                    self._set_in_step()
        self._reset_run()

    def recalibrated(self) -> None:
        """The camera view was recalibrated: forget the run of agreeing frames."""
        self.pending = None
        self._last_key = None
        self._reset_run()

    # ------------------------------------------------------------- helpers

    def _start_segment(
        self,
        board: Sequence[Sequence[Player | None]],
        to_move: Player | None,
        reason: Literal["start", "resync"],
        note: str,
        game: ConnectFour | None = None,
    ) -> Segment:
        segment = Segment(
            index=len(self.segments) + 1,
            reason=reason,
            start_time=self.last_time if self.last_time is not None else 0.0,
            note=note,
            game=game or ConnectFour.from_position(board, to_move),
        )
        self.segments.append(segment)
        self.pending = None
        self.difference = ""
        self._reset_run()
        self._set_in_step()
        return segment

    def _set_in_step(self) -> None:
        game = self.game
        assert game is not None
        self.status = TrackStatus.GAME_OVER if game.status is not Status.IN_PROGRESS else TrackStatus.TRACKING
        self.difference = ""
        self._obstructed_since = None
        self._out_of_sync_since = None

    def _set_out_of_sync(self, explanation: str, time: float) -> None:
        if self.status is not TrackStatus.OUT_OF_SYNC:
            self._out_of_sync_since = self._run_start  # since the disagreeing view was first seen
        self.status = TrackStatus.OUT_OF_SYNC
        self.difference = explanation
        self._obstructed_since = None

    def _set_obstructed(self, time: float) -> None:
        if self.status is TrackStatus.OUT_OF_SYNC:
            return  # still out of sync; an obstruction does not change that
        if self.status is not TrackStatus.OBSTRUCTED:
            self._obstructed_since = time
        self.status = TrackStatus.OBSTRUCTED

    def _reset_run(self) -> None:
        self._run_key: str | None = None
        self._run_count = 0
        self._run_start = 0.0

    def _extend_run(self, key: str, time: float) -> bool:
        """Count this frame towards a run of agreeing frames. True once the run is stable."""
        if key == self._run_key:
            self._run_count += 1
        else:
            self._run_key, self._run_count, self._run_start = key, 1, time
        return (
            self._run_count >= self.stable_frames
            and time - self._run_start >= self.stable_seconds - 1e-9
        )


def _signature(grid: ObservedGrid) -> str:
    symbols = {None: ".", Player.RED: "R", Player.YELLOW: "Y", UNCLEAR: "?"}
    return "/".join("".join(symbols[cell] for cell in line) for line in grid)
