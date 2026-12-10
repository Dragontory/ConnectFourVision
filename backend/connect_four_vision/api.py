"""Local web API for the React interface.

A thin layer over :mod:`connect_four_vision.engine` and
:mod:`connect_four_vision.coach`. It keeps one game in memory, turns engine
errors into HTTP errors, and returns the full game state after every request so
the UI never has to reproduce the rules. The coach endpoint is stateless: it
analyses whatever board it is sent.

Run from the repository root (see README.md)::

    python -m uvicorn connect_four_vision.api:app --app-dir backend --port 8000
"""

from __future__ import annotations

import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import __version__, coach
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
)
from .examples import COACH_EXAMPLE_MOVES, EXAMPLE_MOVES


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


def game_state(game: ConnectFour) -> GameState:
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
    )


class CoachRequest(BaseModel):
    board: list[list[Player | None]] = Field(
        description="Rows top-down, as in GameState.board. The side to move is worked out "
        "from the piece counts (Red moves first)."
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
        self._lock = threading.Lock()

    def read(self) -> GameState:
        with self._lock:
            return game_state(self._game)

    def update(self, change: Callable[[ConnectFour], object]) -> GameState:
        with self._lock:
            try:
                change(self._game)
            except ConnectFourError as error:
                # 409 Conflict: the request is well-formed but the game's
                # current state does not allow it (full column, game over...).
                raise HTTPException(status_code=409, detail=str(error)) from error
            return game_state(self._game)

    def replace(self, game: ConnectFour) -> GameState:
        with self._lock:
            self._game = game
            return game_state(self._game)


def create_app() -> FastAPI:
    session = GameSession()
    coach_service = CoachService()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        coach_service.warm_up()  # start the coach's worker process with the server
        yield
        coach_service.close()

    app = FastAPI(title="Connect Four Vision", version=__version__, lifespan=lifespan)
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
        return session.replace(ConnectFour())

    @app.post("/api/game/example")
    def load_example() -> GameState:
        return session.replace(ConnectFour.from_moves(EXAMPLE_MOVES))

    @app.post("/api/game/coach-example")
    def load_coach_example() -> GameState:
        return session.replace(ConnectFour.from_moves(COACH_EXAMPLE_MOVES))

    # A plain `def` endpoint: FastAPI runs it in a thread, which waits while the
    # search runs in the coach's own process (see coach_service.py).
    @app.post("/api/coach")
    def analyze_position(request: CoachRequest) -> CoachResponse:
        try:
            analysis = coach_service.analyze(request.board, request.time_budget_ms)
        except InvalidBoardError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except GameOverError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return coach_response(analysis, request.time_budget_ms)

    return app


app = create_app()
