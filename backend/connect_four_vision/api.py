"""Local web API for the React interface.

A thin layer over :mod:`connect_four_vision.engine`,
:mod:`connect_four_vision.coach` and :mod:`connect_four_vision.vision`. It keeps
one game record in memory (:mod:`connect_four_vision.record`) with a replay
cursor and an optional exploration, turns engine errors into HTTP errors, and
returns the full state after every request so the UI never has to reproduce
the rules. The coach, photo-reading and position-check endpoints are
stateless. Live tracking (:mod:`connect_four_vision.tracking`) keeps one
tracking session in memory.

Run from the repository root (see README.md)::

    python -m uvicorn connect_four_vision.api:app --app-dir backend --port 8000
"""

from __future__ import annotations

import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import __version__, coach, record, synthetic, vision
from .coach_service import CoachService
from .record import GameRecord, Origin, RecordError, RecordSegment, VideoInfo
from .review import Review, review
from .tracker import AlreadyInSyncError, Segment, TrackStatus
from .tracking import NotTrackingError, Source, TrackingSession, observed_labels
from .engine import (
    COLUMNS,
    ROWS,
    ConnectFour,
    ConnectFourError,
    GameOverError,
    InvalidBoardError,
    Player,
    Status,
    check_position,
)
from .examples import COACH_EXAMPLE_MOVES, EXAMPLE_MOVES, REVIEW_EXAMPLE_MOVES

MAX_BODY_BYTES = 32 * 1024 * 1024  # photos arrive as base64 JSON; the UI sends about 1 MB

BoardIn = list[list[Player | None]]


class MoveRequest(BaseModel):
    column: int = Field(
        ge=0,
        le=COLUMNS - 1,
        description="0-based column index (0-6). The UI labels columns 1-7.",
    )


class MoveOut(BaseModel):
    column: int = Field(description="0-based column index (0-6).")
    row: int = Field(description="0-based row index; 0 is the top row, 5 the bottom.")
    player: Player


class GameState(BaseModel):
    rows: int
    columns: int
    board: list[list[Player | None]] = Field(description="Rows top-down; null is an empty cell.")
    moves: list[MoveOut] = Field(description="Moves in the order they were played.")
    current_player: Player | None = Field(description="Player to move; null once the game ends.")
    status: Status
    winner: Player | None
    winning_cells: list[tuple[int, int]] = Field(
        description="(row, column) of every cell in the winning line(s)."
    )
    legal_columns: list[int] = Field(description="0-based columns that can be played now.")
    origin: Origin = Field(
        description="How this game started. 'photo' means from an imported position; 'tracked' from live tracking."
    )
    start_board: list[list[Player | None]] = Field(
        description="The board before the first move in `moves`. Pieces already on it were "
        "there at the start; the order they were played in is unknown."
    )
    first_move_number: int = Field(
        description="The number of the first move in `moves`: 1 plus the pieces on start_board."
    )


def game_state(game: ConnectFour, origin: Origin) -> GameState:
    return GameState(
        rows=ROWS,
        columns=COLUMNS,
        board=[list(row) for row in game.board],
        moves=[MoveOut(column=m.column, row=m.row, player=m.player) for m in game.moves],
        current_player=game.current_player,
        status=game.status,
        winner=game.winner,
        winning_cells=list(game.winning_cells),
        legal_columns=game.legal_moves(),
        origin=origin,
        start_board=[list(row) for row in game.start.board],
        first_move_number=game.start.pieces + 1,
    )


class PositionRequest(BaseModel):
    board: BoardIn = Field(description="Rows top-down; null is an empty cell.")
    to_move: Player | None = Field(
        default=None,
        description="Who moves next. Only needed when both colours have the same number "
        "of pieces; otherwise the counts decide. Defaults to Red.",
    )


class StartPositionRequest(PositionRequest):
    origin: Literal["photo", "tracked"] = Field(
        default="photo", description="Where the position came from: an imported photo or live tracking."
    )


class PositionCheck(BaseModel):
    valid: bool
    problems: list[str] = Field(description="Why the position cannot come from a real game.")
    to_move: Player | None = Field(description="Who moves next; null when the game is over.")
    turn_from_counts: bool = Field(
        description="True when the piece counts decide who moves next; false when both "
        "colours have the same count, so either could."
    )
    status: Status
    winner: Player | None
    winning_cells: list[tuple[int, int]]
    red: int
    yellow: int


class PhotoReadRequest(BaseModel):
    image: str = Field(description="The photo as a data URL or base64 text (JPEG, PNG or WebP).")
    corners: list[tuple[float, float]] = Field(
        min_length=4,
        max_length=4,
        description="Pixel (x, y) of the centres of the four corner holes, in the order "
        "top-left, top-right, bottom-right, bottom-left.",
    )


class CellReadingOut(BaseModel):
    row: int
    column: int = Field(description="0-based column index (0-6).")
    label: vision.CellLabel
    red: float = Field(description="Share (0-1) of sampled pixels that are red-like.")
    yellow: float
    frame: float = Field(description="Share of sampled pixels that look like the blue frame.")
    edge_red: float = Field(description="Red share in the ring near the hole's edge.")
    edge_yellow: float
    mean_rgb: tuple[int, int, int]
    center: tuple[float, float] = Field(description="Sample centre (x, y) in the photo's pixels.")
    reason: str


class PhotoReadResponse(BaseModel):
    image_width: int
    image_height: int
    rectified: str = Field(description="Front-facing view of the board as a JPEG data URL.")
    cell_size: int = Field(description="Pixels between hole centres in the rectified view.")
    sample_radius: int = Field(description="Radius of each sampled disc in the rectified view.")
    edge_ring: tuple[int, int] = Field(description="Inner and outer radius of the edge ring.")
    cells: list[CellReadingOut] = Field(description="All 42 holes, row by row from the top.")


class TrackStartRequest(BaseModel):
    corners: list[tuple[float, float]] = Field(
        min_length=4,
        max_length=4,
        description="Centres of the four corner holes in frame pixels: top-left, top-right, "
        "bottom-right, bottom-left. Used for every frame (fixed calibration).",
    )
    width: int = Field(gt=0, le=vision.MAX_IMAGE_SIDE, description="Frame width the corners refer to.")
    height: int = Field(gt=0, le=vision.MAX_IMAGE_SIDE)
    source: Source = "camera"


class TrackCalibrateRequest(BaseModel):
    corners: list[tuple[float, float]] = Field(min_length=4, max_length=4)
    width: int = Field(gt=0, le=vision.MAX_IMAGE_SIDE)
    height: int = Field(gt=0, le=vision.MAX_IMAGE_SIDE)


class TrackFrameRequest(BaseModel):
    image: str = Field(description="The frame as a JPEG/PNG data URL, at the calibrated size.")
    time: float = Field(ge=0, description="Seconds: video time for a recording, time since start for a camera.")


class TrackedMoveOut(BaseModel):
    number: int = Field(description="Move number in the game (1 = first move of the game).")
    column: int = Field(description="0-based column index (0-6).")
    row: int
    player: Player
    time: float | None = Field(
        description="When the new piece was first seen, in frame-time seconds; null if not timed."
    )


class SegmentOut(BaseModel):
    index: int = Field(description="1, 2, ...")
    reason: Literal["start", "resync"]
    start_time: float | None
    note: str
    start_board: list[list[Player | None]]
    start_to_move: Player | None
    first_move_number: int
    moves: list[TrackedMoveOut]


class TrackPendingOut(BaseModel):
    column: int
    player: Player
    seen: int
    needed: int


class CalibrationOut(BaseModel):
    corners: list[tuple[float, float]]
    width: int
    height: int
    sample_points: list[tuple[float, float]] = Field(description="Where each hole is sampled, row by row.")


class TrackState(BaseModel):
    active: bool = Field(description="False until tracking starts.")
    source: Source
    status: TrackStatus | Literal["idle"]
    message: str
    game: GameState | None = Field(description="The current segment's game; null before the first segment.")
    segments: list[SegmentOut] = Field(description="History segments: each has a known move order.")
    pending: TrackPendingOut | None = Field(description="A legal drop seen but not yet confirmed.")
    observation: list[list[str]] | None = Field(description="Labels read from the latest frame.")
    proposal: list[list[str]] | None = Field(
        description="The latest steady reading: a starting point for a resync."
    )
    time: float | None = Field(description="Frame time of the latest processed frame.")
    out_of_sync_seconds: float = Field(description="How long the view has disagreed with the record.")
    frames: int
    repeated: int = Field(description="Frames skipped as repeats.")
    calibration: CalibrationOut | None
    processed: bool | None = Field(default=None, description="For /frame: false if the frame was skipped.")


def segment_out(segment: Segment) -> SegmentOut:
    start = segment.game.start
    first = start.pieces + 1
    return SegmentOut(
        index=segment.index,
        reason=segment.reason,
        start_time=segment.start_time,
        note=segment.note,
        start_board=[list(row) for row in start.board],
        start_to_move=start.to_move if start.status is Status.IN_PROGRESS else None,
        first_move_number=first,
        moves=[
            TrackedMoveOut(number=first + i, column=m.column, row=m.row, player=m.player, time=t)
            for i, (m, t) in enumerate(zip(segment.game.moves, segment.times))
        ],
    )


def record_segment_out(segment: RecordSegment, index: int) -> SegmentOut:
    game = ConnectFour(segment.start)
    first = segment.start.pieces + 1
    moves = []
    for k, recorded in enumerate(segment.moves):
        move = game.play(recorded.column)
        moves.append(
            TrackedMoveOut(number=first + k, column=move.column, row=move.row, player=move.player, time=recorded.time)
        )
    start = segment.start
    return SegmentOut(
        index=index,
        reason=segment.reason,
        start_time=segment.start_time,
        note=segment.note,
        start_board=[list(row) for row in start.board],
        start_to_move=start.to_move if start.status is Status.IN_PROGRESS else None,
        first_move_number=first,
        moves=moves,
    )


def track_state(session: TrackingSession, processed: bool | None = None) -> TrackState:
    with session.lock:
        tracker, calibration, source = session.tracker, session.calibration, session.source
        if tracker is None:
            return TrackState(
                active=False,
                source=source,
                status="idle",
                message="Not tracking. Choose a camera or a recording, then calibrate.",
                game=None,
                segments=[],
                pending=None,
                observation=None,
                proposal=None,
                time=None,
                out_of_sync_seconds=0,
                frames=0,
                repeated=0,
                calibration=None,
            )
        game = tracker.game
        pending = tracker.pending
        return TrackState(
            active=True,
            source=source,
            status=tracker.status,
            message=tracker.message,
            game=game_state(game, "tracked") if game else None,
            segments=[segment_out(segment) for segment in tracker.segments],
            pending=TrackPendingOut(column=pending.column, player=pending.player, seen=pending.seen, needed=pending.needed)
            if pending
            else None,
            observation=observed_labels(tracker.latest),
            proposal=observed_labels(tracker.steady or tracker.latest),
            time=tracker.last_time,
            out_of_sync_seconds=round(tracker.out_of_sync_seconds, 3),
            frames=tracker.frames,
            repeated=tracker.repeated,
            calibration=CalibrationOut(
                corners=list(calibration.corners),
                width=calibration.width,
                height=calibration.height,
                sample_points=list(calibration.sample_points),
            )
            if calibration
            else None,
            processed=processed,
        )


class CoachRequest(BaseModel):
    board: BoardIn = Field(description="Rows top-down, as in GameState.board.")
    to_move: Player | None = Field(
        default=None,
        description="Who moves next. Only needed when both colours have the same number "
        "of pieces (for example, a photo of a game Yellow started); defaults to Red.",
    )
    time_budget_ms: int = Field(
        default=1000, ge=0, le=10_000, description="Thinking time in milliseconds (0-10000)."
    )


class CoachMoveOut(BaseModel):
    column: int = Field(description="0-based column index (0-6).")
    rank: int = Field(description="1 is the recommendation.")
    outcome: coach.Outcome = Field(
        description="win/loss/draw are proven; estimate is a heuristic score; "
        "unsearched means only the immediate-win checks ran."
    )
    proven: bool
    score: int | None = Field(
        description=f"From the mover's point of view. |score| >= {coach.MATE} is a proven "
        "win or loss; anything else is a heuristic estimate, not a probability."
    )
    ends_on_move: int | None = Field(
        description="For a proven win or loss: the move number on which the winning piece is played."
    )
    wins_now: bool
    blocks_win: bool
    opponent_wins_after: list[int] = Field(
        description="0-based columns where the opponent could win immediately after this move."
    )
    explanation: list[str] = Field(description="Facts the search can back up; columns are 1-7.")


class CoachResponse(BaseModel):
    to_move: Player
    move_number: int
    depth: int = Field(
        description="Moves ahead (both players) of the last fully completed search; "
        "0 means only the immediate-win checks ran."
    )
    stop_reason: coach.StopReason
    nodes: int
    elapsed_ms: int
    time_budget_ms: int
    moves: list[CoachMoveOut] = Field(description="Every legal column, best first.")


def coach_response(analysis: coach.Analysis, time_budget_ms: int) -> CoachResponse:
    return CoachResponse(
        to_move=analysis.to_move,
        move_number=analysis.move_number,
        depth=analysis.depth,
        stop_reason=analysis.stop_reason,
        nodes=analysis.nodes,
        elapsed_ms=round(analysis.elapsed * 1000),
        time_budget_ms=time_budget_ms,
        moves=[
            CoachMoveOut(
                column=m.column,
                rank=m.rank,
                outcome=m.outcome,
                proven=m.proven,
                score=m.score,
                ends_on_move=m.ends_on_move,
                wins_now=m.wins_now,
                blocks_win=m.blocks_win,
                opponent_wins_after=list(m.opponent_wins_after),
                explanation=list(m.explanation),
            )
            for m in analysis.moves
        ],
    )


class VideoOut(BaseModel):
    name: str
    synthetic: bool


class RecordOut(BaseModel):
    origin: Origin
    editable: bool = Field(
        description="True for games played on the digital board: a move at the end extends the game "
        "and Undo shortens it. False for tracked games: moves explore instead, keeping the recording."
    )
    timed: bool = Field(description="True when moves have times (seconds into the video).")
    video: VideoOut | None = Field(description="The video the times refer to (its name only).")
    imported_from: str | None = Field(description="The file name, for a game loaded from a file.")
    segments: list[SegmentOut]


class TimelineEntryOut(BaseModel):
    index: int
    segment: int = Field(description="Segment number (1, 2, ...).")
    number: int | None = Field(description="Number of the move just played; null at a segment's start.")
    column: int | None
    player: Player | None
    time: float | None = Field(description="When this position appeared, in seconds, if known.")


class ExplorationOut(BaseModel):
    from_index: int = Field(description="The timeline position the exploration branches from.")
    first_move_number: int
    moves: list[MoveOut] = Field(description="Moves tried since the branch point.")


class MistakeOut(BaseModel):
    number: int = Field(description="The flagged move's number.")
    segment: int = Field(description="Segment number (1, 2, ...).")
    index_before: int = Field(description="Timeline index of the position the move was played from.")
    player: Player
    played: int = Field(description="0-based column that was played.")
    time: float | None
    winning_replies: list[int] = Field(description="0-based columns where the opponent then wins at once.")
    safe_alternatives: list[int] = Field(description="0-based columns that were safe, best first.")
    suggestion: int = Field(description="The safe alternative to show: a winning move if any, else nearest the centre.")
    wins_available: list[int] = Field(description="0-based columns where the player could have won at once.")
    threats_before: list[int] = Field(description="0-based columns the opponent already threatened.")
    punished: bool = Field(description="True when the opponent won with the very next move.")


class ReviewOut(BaseModel):
    complete: bool = Field(description="True once the game is over.")
    moves_checked: int
    mistakes: list[MistakeOut] = Field(
        description="Moves that allowed an immediate opponent win when a safe alternative existed, in order. "
        "The first is the one to look at."
    )


class SessionState(GameState):
    """The displayed position (the GameState fields) plus the record it belongs to."""

    record: RecordOut
    timeline: list[TimelineEntryOut] = Field(description="Every position of the record, in order.")
    cursor: int = Field(description="Timeline index of the displayed position (or of the exploration's start).")
    exploration: ExplorationOut | None = Field(description="Moves tried from the cursor; null when not exploring.")
    can_undo: bool
    review: ReviewOut


def timeline_out(game_record: GameRecord) -> list[TimelineEntryOut]:
    entries: list[TimelineEntryOut] = []
    for s, segment in enumerate(game_record.segments):
        entries.append(TimelineEntryOut(index=len(entries), segment=s + 1, number=None, column=None, player=None, time=segment.start_time))
        game = ConnectFour(segment.start)
        for k, recorded in enumerate(segment.moves):
            move = game.play(recorded.column)
            entries.append(
                TimelineEntryOut(
                    index=len(entries),
                    segment=s + 1,
                    number=segment.start.pieces + k + 1,
                    column=move.column,
                    player=move.player,
                    time=recorded.time,
                )
            )
    return entries


def review_out(result: Review) -> ReviewOut:
    return ReviewOut(
        complete=result.complete,
        moves_checked=result.moves_checked,
        mistakes=[
            MistakeOut(
                number=m.number,
                segment=m.segment + 1,
                index_before=m.index_before,
                player=m.player,
                played=m.played,
                time=m.time,
                winning_replies=list(m.winning_replies),
                safe_alternatives=list(m.safe_alternatives),
                suggestion=m.suggestion,
                wins_available=list(m.wins_available),
                threats_before=list(m.threats_before),
                punished=m.punished,
            )
            for m in result.mistakes
        ],
    )


class NotAtEndError(ConnectFourError):
    def __init__(self) -> None:
        super().__init__(
            "Undo takes back the last move of the game. Go to the end first, or use Previous to step back."
        )


class RecordingIsReadOnlyError(ConnectFourError):
    def __init__(self) -> None:
        super().__init__(
            "This game was tracked, so Undo would change the recording. Use Previous to step back, "
            "or click a column to explore a different move."
        )


class PositionOverError(ConnectFourError):
    def __init__(self) -> None:
        super().__init__("The game is over in this position. Step back to try a different move.")


class GameSession:
    """The single in-memory game record, with a replay cursor and an optional exploration.

    * The **record** is the game as played (or tracked). The **cursor** is the
      timeline position on show; the coach analyses that position.
    * Playing a column at the end of a game played on the digital board extends
      it, as before. Anywhere else (an earlier position, or a tracked game)
      the move starts an **exploration**: a variation from the displayed
      position that never changes the record. Undo takes back explored moves;
      moving the cursor or "back to the recording" drops the exploration.

    Endpoints run in a thread pool, hence the lock.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._load(GameRecord.from_game(ConnectFour(), "new"))

    def _load(self, game_record: GameRecord, imported_from: str | None = None) -> None:
        self._record = game_record
        self._cursor = game_record.last_index
        self._exploration: ConnectFour | None = None
        self._imported_from = imported_from
        self._review = review(game_record)

    def export(self) -> dict[str, Any]:
        with self._lock:
            return record.to_json(self._record)

    def _at_end(self) -> bool:
        return self._cursor == self._record.last_index

    def _display(self) -> ConnectFour:
        return self._exploration if self._exploration is not None else self._record.game_at(self._cursor)

    def _state(self) -> SessionState:
        game_record = self._record
        shown = game_state(self._display(), game_record.origin)
        exploration = None
        if self._exploration is not None:
            exploration = ExplorationOut(
                from_index=self._cursor,
                first_move_number=self._exploration.start.pieces + 1,
                moves=[MoveOut(column=m.column, row=m.row, player=m.player) for m in self._exploration.moves],
            )
        can_undo = self._exploration is not None or (
            game_record.editable and self._at_end() and bool(game_record.segments[-1].moves)
        )
        return SessionState(
            **shown.model_dump(),
            record=RecordOut(
                origin=game_record.origin,
                editable=game_record.editable,
                timed=game_record.timed,
                video=VideoOut(name=game_record.video.name, synthetic=game_record.video.synthetic)
                if game_record.video
                else None,
                imported_from=self._imported_from,
                segments=[record_segment_out(segment, s + 1) for s, segment in enumerate(game_record.segments)],
            ),
            timeline=timeline_out(game_record),
            cursor=self._cursor,
            exploration=exploration,
            can_undo=can_undo,
            review=review_out(self._review),
        )

    def read(self) -> SessionState:
        with self._lock:
            return self._state()

    def update(self, change: Callable[[], object]) -> SessionState:
        with self._lock:
            try:
                change()
            except ConnectFourError as error:
                # 409 Conflict: the request is well-formed but the game's
                # current state does not allow it (full column, game over...).
                raise HTTPException(status_code=409, detail=str(error)) from error
            return self._state()

    def replace(self, game_record: GameRecord, imported_from: str | None = None) -> SessionState:
        with self._lock:
            self._load(game_record, imported_from)
            return self._state()

    # Actions: call through update(), which holds the lock.

    def play(self, column: int) -> None:
        if self._exploration is not None:
            self._exploration.play(column)
        elif self._record.editable and self._at_end():
            self._record.append(column)
            self._cursor = self._record.last_index
            self._review = review(self._record)
        else:
            base = self._record.game_at(self._cursor)
            if base.is_over:
                raise PositionOverError()
            explore = ConnectFour(check_position(base.board, base.current_player))
            explore.play(column)  # raises (full column...) before anything changes
            self._exploration = explore

    def undo(self) -> None:
        if self._exploration is not None:
            self._exploration.undo()
            if not self._exploration.moves:
                self._exploration = None
        elif not self._at_end():
            raise NotAtEndError()
        elif not self._record.editable:
            raise RecordingIsReadOnlyError()
        else:
            self._record.pop()
            self._cursor = self._record.last_index
            self._review = review(self._record)

    def goto(self, index: int) -> None:
        if not 0 <= index <= self._record.last_index:
            raise HTTPException(
                status_code=422,
                detail=f"Position {index} does not exist; this game has positions 0-{self._record.last_index}.",
            )
        self._cursor = index
        self._exploration = None

    def stop_exploring(self) -> None:
        self._exploration = None


class GotoRequest(BaseModel):
    index: int = Field(ge=0, description="Timeline index to show (see SessionState.timeline).")


class VideoIn(BaseModel):
    name: str = Field(max_length=300)
    synthetic: bool = False


class FromTrackingRequest(BaseModel):
    video: VideoIn | None = Field(default=None, description="The video the tracked times refer to, if kept.")


class ImportRequest(BaseModel):
    record: Any = Field(description="A parsed game file (see record.py for the format).")
    name: str | None = Field(default=None, max_length=300, description="The file name, to show.")


def create_app() -> FastAPI:
    session = GameSession()
    tracking = TrackingSession()
    coach_service = CoachService()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        coach_service.warm_up()  # start the coach's worker process with the server
        yield
        coach_service.close()

    app = FastAPI(
        title="Connect Four Vision",
        version=__version__,
        lifespan=lifespan,
        max_body_size=MAX_BODY_BYTES,
    )
    app.state.coach_service = coach_service

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/game")
    def get_game() -> SessionState:
        return session.read()

    @app.post("/api/game/moves")
    def play_move(request: MoveRequest) -> SessionState:
        """Play at the end of a digital game, or explore from the displayed position."""
        return session.update(lambda: session.play(request.column))

    @app.post("/api/game/undo")
    def undo_move() -> SessionState:
        return session.update(session.undo)

    @app.post("/api/game/goto")
    def goto(request: GotoRequest) -> SessionState:
        """Show another position of the record (drops any exploration)."""
        return session.update(lambda: session.goto(request.index))

    @app.post("/api/game/stop-exploring")
    def stop_exploring() -> SessionState:
        """Drop the explored moves and show the recorded position again."""
        return session.update(session.stop_exploring)

    @app.post("/api/game/new")
    def new_game() -> SessionState:
        return session.replace(GameRecord.from_game(ConnectFour(), "new"))

    @app.post("/api/game/example")
    def load_example() -> SessionState:
        return session.replace(GameRecord.from_moves(EXAMPLE_MOVES, "example"))

    @app.post("/api/game/coach-example")
    def load_coach_example() -> SessionState:
        return session.replace(GameRecord.from_moves(COACH_EXAMPLE_MOVES, "coach_example"))

    @app.post("/api/game/review-example")
    def load_review_example() -> SessionState:
        """A finished sample game whose review flags a move."""
        return session.replace(GameRecord.from_moves(REVIEW_EXAMPLE_MOVES, "review_example"))

    @app.post("/api/game/position")
    def start_from_position(request: StartPositionRequest) -> SessionState:
        """Replace the game with one that starts from an accepted (photographed or tracked) position."""
        try:
            game = ConnectFour.from_position(request.board, request.to_move)
        except InvalidBoardError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return session.replace(GameRecord.from_game(game, request.origin))

    @app.post("/api/game/from-tracking")
    def from_tracking(request: FromTrackingRequest) -> SessionState:
        """Copy the tracked game (every segment, with move times) into the replay."""
        video = VideoInfo(request.video.name, request.video.synthetic) if request.video else None
        with tracking.lock:
            segments = list(tracking.tracker.segments) if tracking.tracker else []
            try:
                tracked = GameRecord.from_segments(segments, video)
            except RecordError as error:
                raise HTTPException(status_code=409, detail=str(error)) from error
        return session.replace(tracked)

    @app.get("/api/game/export", responses={200: {"content": {"application/json": {}}}})
    def export_game() -> JSONResponse:
        """The recorded game as a version-1 game file (explored moves are not included)."""
        return JSONResponse(
            session.export(),
            headers={"Content-Disposition": 'attachment; filename="connect-four-game.json"', "Cache-Control": "no-store"},
        )

    @app.post("/api/game/import")
    def import_game(request: ImportRequest) -> SessionState:
        """Load a game file: every move is checked against the rules."""
        try:
            loaded = record.from_json(request.record)
        except RecordError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return session.replace(loaded, request.name)

    @app.post("/api/position/check")
    def check(request: PositionRequest) -> PositionCheck:
        try:
            position = check_position(request.board, request.to_move)
        except InvalidBoardError as error:  # wrong shape: not a board at all
            raise HTTPException(status_code=422, detail=str(error)) from error
        return PositionCheck(
            valid=not position.problems,
            problems=list(position.problems),
            to_move=position.to_move if position.status is Status.IN_PROGRESS else None,
            turn_from_counts=position.turn_from_counts,
            status=position.status,
            winner=position.winner,
            winning_cells=list(position.winning_cells),
            red=position.red,
            yellow=position.yellow,
        )

    @app.post("/api/vision/read")
    def read_photo(request: PhotoReadRequest) -> PhotoReadResponse:
        try:
            image = vision.decode_image(request.image)
            reading = vision.read_board(image, request.corners)
            rectified = vision.encode_jpeg_data_url(reading.rectified)
        except vision.VisionError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        height, width = image.shape[:2]
        return PhotoReadResponse(
            image_width=width,
            image_height=height,
            rectified=rectified,
            cell_size=vision.CELL,
            sample_radius=vision.SAMPLE_RADIUS,
            edge_ring=vision.EDGE_RING,
            cells=[
                CellReadingOut(
                    row=cell.row,
                    column=cell.column,
                    label=cell.label,
                    red=round(cell.red, 3),
                    yellow=round(cell.yellow, 3),
                    frame=round(cell.frame, 3),
                    edge_red=round(cell.edge_red, 3),
                    edge_yellow=round(cell.edge_yellow, 3),
                    mean_rgb=cell.mean_rgb,
                    center=(round(cell.center[0], 1), round(cell.center[1], 1)),
                    reason=cell.reason,
                )
                for cell in reading.cells
            ],
        )

    @app.get(
        "/api/vision/sample-photo",
        response_class=Response,
        responses={200: {"content": {"image/jpeg": {}}}},
    )
    def sample_photo() -> Response:
        """A computer-generated photo (not a real board) for trying the import without a camera."""
        return Response(
            content=synthetic.sample_photo_jpeg(),
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store"},
        )

    # ------------------------------------------------------------ live tracking

    def tracking_call(action: Callable[[], object]) -> None:
        try:
            action()
        except NotTrackingError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except AlreadyInSyncError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except (vision.VisionError, InvalidBoardError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.get("/api/track")
    def get_tracking() -> TrackState:
        return track_state(tracking)

    @app.post("/api/track/start")
    def start_tracking(request: TrackStartRequest) -> TrackState:
        """Start a new tracking session with fixed calibration. Replaces any earlier session."""
        tracking_call(lambda: tracking.start(request.corners, request.width, request.height, request.source))
        return track_state(tracking)

    @app.post("/api/track/frame")
    def track_frame(request: TrackFrameRequest) -> TrackState:
        processed: list[bool] = []
        tracking_call(lambda: processed.append(tracking.frame(request.image, request.time)))
        return track_state(tracking, processed[0])

    @app.post("/api/track/calibrate")
    def recalibrate(request: TrackCalibrateRequest) -> TrackState:
        """New corners for the same game, e.g. after the camera was bumped."""
        tracking_call(lambda: tracking.recalibrate(request.corners, request.width, request.height))
        return track_state(tracking)

    @app.post("/api/track/pause")
    def pause_tracking() -> TrackState:
        tracking_call(tracking.pause)
        return track_state(tracking)

    @app.post("/api/track/resume")
    def resume_tracking() -> TrackState:
        tracking_call(tracking.resume)
        return track_state(tracking)

    @app.post("/api/track/resync")
    def resync(request: PositionRequest) -> TrackState:
        """Start a new history segment from a position the user confirmed."""
        tracking_call(lambda: tracking.resync(request.board, request.to_move))
        return track_state(tracking)

    @app.get(
        "/api/track/demo-video",
        response_class=Response,
        responses={200: {"content": {"video/webm": {}}}},
    )
    def demo_video() -> Response:
        """A generated (synthetic) recording of a 13-move game with hands in the way."""
        return Response(
            content=synthetic.demo_webm(),
            media_type="video/webm",
            headers={"Cache-Control": "no-store"},
        )

    # A plain `def` endpoint: FastAPI runs it in a thread, which waits while the
    # search runs in the coach's own process (see coach_service.py).
    @app.post("/api/coach")
    def analyze_position(request: CoachRequest) -> CoachResponse:
        try:
            analysis = coach_service.analyze(request.board, request.time_budget_ms, request.to_move)
        except InvalidBoardError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except GameOverError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return coach_response(analysis, request.time_budget_ms)

    return app


app = create_app()
