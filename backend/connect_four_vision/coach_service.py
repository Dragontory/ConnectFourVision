"""Runs coach analyses in a separate worker process.

The search is CPU-bound pure Python. Run in a thread of the web server, it
would hold the GIL and slow every other request: on a test laptop, dropping a
piece took about 230 ms during a search instead of about 16 ms. In its own
process it cannot get in the way.

There is a single worker, so at most one search uses the CPU at a time. Every
request takes a ticket; a running search stops at its next clock check once a
newer ticket exists, so a superseded analysis frees the worker within
milliseconds.
"""

from __future__ import annotations

import multiprocessing
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from . import coach
from .engine import GameOverError, Grid, Player, Status, valid_position

# ------------------------------------------------------------ worker process

_latest_ticket = None  # set in the worker by _init_worker


def _init_worker(latest_ticket) -> None:
    global _latest_ticket
    _latest_ticket = latest_ticket


def _run_analysis(
    board: Grid, to_move: Player | None, time_budget: float, ticket: int
) -> coach.Analysis:
    return coach.analyze(
        board,
        to_move=to_move,
        time_budget=time_budget,
        cancelled=lambda: _latest_ticket.value != ticket,
    )


def _ready() -> bool:
    return True


# ------------------------------------------------------------ server process


class CoachService:
    def __init__(self) -> None:
        # "spawn" behaves the same on Windows, macOS and Linux.
        self._context = multiprocessing.get_context("spawn")
        self._latest_ticket = self._context.Value("q", 0)
        self._executor: ProcessPoolExecutor | None = None
        self._lock = threading.Lock()

    def _pool(self) -> ProcessPoolExecutor:
        with self._lock:
            if self._executor is None:
                self._executor = ProcessPoolExecutor(
                    max_workers=1,
                    mp_context=self._context,
                    initializer=_init_worker,
                    initargs=(self._latest_ticket,),
                )
            return self._executor

    def warm_up(self) -> None:
        """Start the worker now, so the first analysis does not wait for it."""
        self._pool().submit(_ready).result()

    def analyze(
        self, board: Grid, time_budget_ms: int, to_move: Player | None = None
    ) -> coach.Analysis:
        # Check the board here, so bad requests fail fast without the worker.
        if valid_position(board, to_move).status is not Status.IN_PROGRESS:
            raise GameOverError()

        with self._latest_ticket.get_lock():
            self._latest_ticket.value += 1
            ticket = self._latest_ticket.value
        args = (board, to_move, time_budget_ms / 1000, ticket)
        try:
            return self._pool().submit(_run_analysis, *args).result()
        except BrokenProcessPool:
            # The worker died (for example, it was killed). Start a new one once.
            with self._lock:
                self._executor = None
            return self._pool().submit(_run_analysis, *args).result()

    def close(self) -> None:
        with self._lock:
            if self._executor is not None:
                self._executor.shutdown(cancel_futures=True)
                self._executor = None
