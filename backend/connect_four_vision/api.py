"""Local web API for the React interface.

A thin layer over :mod:`connect_four_vision.engine`: it keeps one game in
memory, turns engine errors into HTTP errors, and returns the full game state
after every request so the UI never has to reproduce the rules.

Run from the repository root (see README.md)::

    python -m uvicorn connect_four_vision.api:app --app-dir backend --port 8000
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import __version__
from .engine import COLUMNS, ROWS, ConnectFour, ConnectFourError, Player, Status
from .examples import EXAMPLE_MOVES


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
    app = FastAPI(title="Connect Four Vision", version=__version__)
    session = GameSession()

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

    return app


app = create_app()
