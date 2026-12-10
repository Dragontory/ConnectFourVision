import statistics
import threading
import time

import pytest
from fastapi.testclient import TestClient

from connect_four_vision.api import create_app
from connect_four_vision.coach_service import CoachService
from connect_four_vision.engine import ConnectFour
from connect_four_vision.examples import COACH_EXAMPLE_MOVES, EXAMPLE_MOVES


@pytest.fixture
def client():
    app = create_app()  # a fresh in-memory game per test
    yield TestClient(app)
    app.state.coach_service.close()  # stop the coach's worker process, if one started


def play(client: TestClient, *columns: int) -> dict:
    state = {}
    for column in columns:
        response = client.post("/api/game/moves", json={"column": column})
        assert response.status_code == 200, response.text
        state = response.json()
    return state


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_initial_state(client):
    state = client.get("/api/game").json()
    assert state["rows"] == 6
    assert state["columns"] == 7
    assert state["board"] == [[None] * 7 for _ in range(6)]
    assert state["moves"] == []
    assert state["current_player"] == "red"
    assert state["status"] == "in_progress"
    assert state["winner"] is None
    assert state["winning_cells"] == []
    assert state["legal_columns"] == [0, 1, 2, 3, 4, 5, 6]


def test_move_drops_to_the_bottom_and_passes_the_turn(client):
    state = play(client, 3)
    assert state["board"][5][3] == "red"
    assert state["moves"] == [{"column": 3, "row": 5, "player": "red"}]
    assert state["current_player"] == "yellow"
    assert client.get("/api/game").json() == state  # state persists between requests


def test_full_column_is_a_conflict(client):
    play(client, 0, 0, 0, 0, 0, 0)
    response = client.post("/api/game/moves", json={"column": 0})
    assert response.status_code == 409
    assert response.json()["detail"] == "Column 1 is full."
    assert 0 not in client.get("/api/game").json()["legal_columns"]


@pytest.mark.parametrize("body", [{"column": 7}, {"column": -1}, {"column": "left"}, {}])
def test_malformed_moves_are_rejected(client, body):
    assert client.post("/api/game/moves", json=body).status_code == 422
    assert client.get("/api/game").json()["moves"] == []


def test_win_is_reported_and_further_moves_are_refused(client):
    state = play(client, 0, 1, 0, 1, 0, 1, 0)
    assert state["status"] == "won"
    assert state["winner"] == "red"
    assert state["winning_cells"] == [[2, 0], [3, 0], [4, 0], [5, 0]]
    assert state["current_player"] is None
    assert state["legal_columns"] == []

    response = client.post("/api/game/moves", json={"column": 4})
    assert response.status_code == 409
    assert "game is over" in response.json()["detail"]


def test_undo_with_no_moves_is_a_conflict(client):
    response = client.post("/api/game/undo")
    assert response.status_code == 409
    assert response.json()["detail"] == "There are no moves to undo."


def test_vertical_win_undo_and_continue(client):
    """The Iteration 1 acceptance check, through the API."""
    before_win = play(client, 0, 1, 0, 1, 0, 1)
    assert play(client, 0)["winner"] == "red"

    restored = client.post("/api/game/undo").json()
    assert restored == before_win

    state = play(client, 4, 0)  # Red plays elsewhere, Yellow blocks column 1
    assert state["status"] == "in_progress"
    assert state["board"][2][0] == "yellow"
    assert state["current_player"] == "red"


def test_new_game_clears_the_board(client):
    play(client, 0, 1, 0, 1, 0, 1, 0)
    state = client.post("/api/game/new").json()
    assert state == client.get("/api/game").json()
    assert state["moves"] == []
    assert state["status"] == "in_progress"
    assert state["current_player"] == "red"


def test_load_example(client):
    play(client, 6)
    state = client.post("/api/game/example").json()
    assert [move["column"] for move in state["moves"]] == list(EXAMPLE_MOVES)
    assert state["status"] == "in_progress"
    assert state["current_player"] == "red"


# ---------------------------------------------------------------------- coach


def coach(client: TestClient, board, budget_ms: int = 300):
    return client.post("/api/coach", json={"board": board, "time_budget_ms": budget_ms})


def test_load_coach_example(client):
    state = client.post("/api/game/coach-example").json()
    assert [move["column"] for move in state["moves"]] == list(COACH_EXAMPLE_MOVES)
    assert state["current_player"] == "red"


def test_coach_recommends_the_block_in_the_coach_example(client):
    board = client.post("/api/game/coach-example").json()["board"]
    response = coach(client, board)
    assert response.status_code == 200, response.text
    analysis = response.json()
    assert analysis["to_move"] == "red"
    assert analysis["move_number"] == 7
    assert analysis["depth"] >= 1
    assert analysis["time_budget_ms"] == 300
    best, *others = analysis["moves"]
    assert best["column"] == 6 and best["rank"] == 1 and best["blocks_win"]
    assert best["explanation"][0] == "Blocks Yellow's immediate win."
    assert len(others) == 6
    assert all(m["outcome"] == "loss" and m["opponent_wins_after"] == [6] for m in others)


def test_coach_does_not_change_the_game(client):
    state = play(client, 3)
    analysis = coach(client, state["board"]).json()
    assert analysis["to_move"] == "yellow"
    assert client.get("/api/game").json() == state


def test_coach_rejects_impossible_boards(client):
    board = [[None] * 7 for _ in range(6)]
    board[0][0] = "red"  # floating at the top of column 1
    response = coach(client, board)
    assert response.status_code == 422
    assert response.json()["detail"] == "Column 1 has a piece floating above an empty hole."


def test_coach_refuses_finished_games(client):
    board = play(client, 0, 1, 0, 1, 0, 1, 0)["board"]
    response = coach(client, board)
    assert response.status_code == 409
    assert "game is over" in response.json()["detail"]


@pytest.mark.parametrize("budget", [-1, 10_001])
def test_coach_budget_is_limited(client, budget):
    assert coach(client, ConnectFour().board, budget).status_code == 422


def test_a_newer_coach_request_stops_an_older_one():
    service = CoachService()
    service.warm_up()
    board = ConnectFour().board
    results = {}
    older = threading.Thread(target=lambda: results.update(old=service.analyze(board, 10_000)))
    try:
        older.start()
        time.sleep(0.5)  # let the first search get going
        results["new"] = service.analyze(board, 100)
        older.join(timeout=5)
    finally:
        service.close()
    assert not older.is_alive(), "the older search should stop well before its 10 s budget"
    assert results["old"].stop_reason == "cancelled"
    assert results["old"].depth >= 1  # it still reports its last completed depth
    assert results["new"].stop_reason == "time"


def test_game_requests_stay_fast_while_the_coach_thinks():
    """The search runs in its own process, so it must not slow the game down."""
    with TestClient(create_app()) as client:  # runs startup: the worker starts here
        board = ConnectFour().board
        thinking = threading.Thread(target=lambda: coach(client, board, 2000))
        thinking.start()
        time.sleep(0.3)  # the search is now running
        timings = []
        for column in (3, 3, 2, 4, 2, 4):
            started = time.perf_counter()
            play(client, column)
            timings.append(time.perf_counter() - started)
        assert thinking.is_alive(), "the search should still be running"
        thinking.join()
    # About 3 ms with the worker process; about 100 ms when the search shared
    # the server's process (and its GIL).
    assert statistics.median(timings) < 0.05, timings
