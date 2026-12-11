"""Local web API for the React interface.

A thin layer over :mod:`connect_four_vision.engine`,
:mod:`connect_four_vision.coach` and :mod:`connect_four_vision.vision`. It keeps
one game in memory, turns engine errors into HTTP errors, and returns the full
game state after every request so the UI never has to reproduce the rules. The
coach, photo-reading and position-check endpoints are stateless.

Run from the repository root (see README.md)::

    python -m uvicorn connect_four_vision.api:app --app-dir backend --port 8000
"""

from __future__ import annotations

import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from . import __version__, coach, synthetic, vision
from .coach_service import CoachService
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
from .examples import COACH_EXAMPLE_MOVES, EXAMPLE_MOVES

MAX_BODY_BYTES = 32 * 1024 * 1024  # photos arrive as base64 JSON; the UI sends about 1 MB

Origin = Literal["new", "example", "coach_example", "photo"]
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
    origin: Origin = Field(description="How this game started. 'photo' means from an imported position.")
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


class GameSession:
    """The single in-memory game. Endpoints run in a thread pool, hence the lock."""

    def __init__(self) -> None:
        self._game = ConnectFour()
        self._origin: Origin = "new"
        self._lock = threading.Lock()

    def read(self) -> GameState:
        with self._lock:
            return game_state(self._game, self._origin)

    def update(self, change: Callable[[ConnectFour], object]) -> GameState:
        with self._lock:
            try:
                change(self._game)
            except ConnectFourError as error:
                # 409 Conflict: the request is well-formed but the game's
                # current state does not allow it (full column, game over...).
                raise HTTPException(status_code=409, detail=str(error)) from error
            return game_state(self._game, self._origin)

    def replace(self, game: ConnectFour, origin: Origin) -> GameState:
        with self._lock:
            self._game = game
            self._origin = origin
            return game_state(self._game, self._origin)


def create_app() -> FastAPI:
    session = GameSession()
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
    def get_game() -> GameState:
        return session.read()

    @app.post("/api/game/moves")
    def play_move(request: MoveRequest) -> GameState:
        return session.update(lambda game: game.play(request.column))

    @app.post("/api/game/undo")
    def undo_move() -> GameState:
        return session.update(lambda game: game.undo())

    @app.post("/api/game/new")
    def new_game() -> GameState:
        return session.replace(ConnectFour(), "new")

    @app.post("/api/game/example")
    def load_example() -> GameState:
        return session.replace(ConnectFour.from_moves(EXAMPLE_MOVES), "example")

    @app.post("/api/game/coach-example")
    def load_coach_example() -> GameState:
        return session.replace(ConnectFour.from_moves(COACH_EXAMPLE_MOVES), "coach_example")

    @app.post("/api/game/position")
    def start_from_position(request: PositionRequest) -> GameState:
        """Replace the game with one that starts from an accepted (e.g. photographed) position."""
        try:
            game = ConnectFour.from_position(request.board, request.to_move)
        except InvalidBoardError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return session.replace(game, "photo")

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
