import pytest
from fastapi.testclient import TestClient

from connect_four_vision.api import create_app
from connect_four_vision.examples import EXAMPLE_MOVES


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())  # a fresh in-memory game per test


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
