import statistics
import threading
import time

import pytest
from fastapi.testclient import TestClient

import base64

import cv2
import numpy as np

from connect_four_vision import synthetic
from connect_four_vision.api import MAX_BODY_BYTES, create_app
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


# ------------------------------------------------------------ photo import


def as_json_board(board):
    return [[cell.value if cell else None for cell in row] for row in board]


def photo_data_url() -> str:
    return "data:image/jpeg;base64," + base64.b64encode(synthetic.sample_photo_jpeg()).decode()


def test_new_games_start_from_an_empty_board(client):
    state = client.get("/api/game").json()
    assert state["origin"] == "new"
    assert state["start_board"] == [[None] * 7 for _ in range(6)]
    assert state["first_move_number"] == 1
    assert client.post("/api/game/example").json()["origin"] == "example"
    assert client.post("/api/game/coach-example").json()["origin"] == "coach_example"


@pytest.mark.synthetic
def test_sample_photo_is_a_jpeg_of_the_synthetic_board(client):
    response = client.get("/api/vision/sample-photo")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    image = cv2.imdecode(np.frombuffer(response.content, np.uint8), cv2.IMREAD_COLOR)
    assert image.shape == (960, 1280, 3)


@pytest.mark.synthetic
def test_photo_to_coach_end_to_end(client):
    """Read the synthetic sample photo, fix the glare cell, accept it, ask the coach."""
    corners = synthetic.sample_photo().corners
    response = client.post("/api/vision/read", json={"image": photo_data_url(), "corners": corners})
    assert response.status_code == 200, response.text
    reading = response.json()
    assert (reading["image_width"], reading["image_height"]) == (1280, 960)
    assert reading["rectified"].startswith("data:image/jpeg;base64,")
    assert len(reading["cells"]) == 42
    uncertain = [cell for cell in reading["cells"] if cell["label"] == "uncertain"]
    assert [(c["row"], c["column"]) for c in uncertain] == list(synthetic.SAMPLE_GLARE)
    first = reading["cells"][0]
    assert first["center"] == pytest.approx(corners[0], abs=0.5)

    # The user marks the glare cell yellow, which the check confirms is consistent.
    board = [[None] * 7 for _ in range(6)]
    for cell in reading["cells"]:
        board[cell["row"]][cell["column"]] = None if cell["label"] in ("empty", "uncertain") else cell["label"]
    row, column = synthetic.SAMPLE_GLARE[0]
    board[row][column] = "yellow"
    check = client.post("/api/position/check", json={"board": board}).json()
    assert check["valid"] and check["problems"] == []
    assert check["to_move"] == "red" and check["turn_from_counts"] is False
    assert (check["red"], check["yellow"]) == (6, 6)

    state = client.post("/api/game/position", json={"board": board}).json()
    assert state["origin"] == "photo"
    assert state["board"] == board == state["start_board"]
    assert state["first_move_number"] == 13
    assert state["moves"] == []
    assert state["current_player"] == "red"

    analysis = client.post("/api/coach", json={"board": state["board"], "to_move": "red", "time_budget_ms": 1000}).json()
    assert analysis["to_move"] == "red"
    assert analysis["move_number"] == 13
    assert len(analysis["moves"]) == 7


def test_a_photo_game_continues_and_undo_stops_at_the_photo(client):
    start = as_json_board(ConnectFour.from_moves([3, 3, 2]).board)
    state = client.post("/api/game/position", json={"board": start}).json()
    assert state["current_player"] == "yellow"
    state = play(client, 4)
    assert state["moves"] == [{"column": 4, "row": 5, "player": "yellow"}]
    assert state["first_move_number"] == 4
    assert client.post("/api/game/undo").json()["board"] == start
    refused = client.post("/api/game/undo")
    assert refused.status_code == 409
    assert "order of its earlier moves is unknown" in refused.json()["detail"]


def test_equal_counts_can_start_with_yellow(client):
    start = as_json_board(ConnectFour.from_moves([3, 3]).board)
    state = client.post("/api/game/position", json={"board": start, "to_move": "yellow"}).json()
    assert state["current_player"] == "yellow"
    analysis = client.post("/api/coach", json={"board": start, "to_move": "yellow", "time_budget_ms": 100})
    assert analysis.json()["to_move"] == "yellow"


def test_impossible_positions_are_explained_and_refused(client):
    board = [[None] * 7 for _ in range(6)]
    board[4][0] = "red"  # floating
    board[5][1] = board[5][2] = board[5][3] = "red"
    check = client.post("/api/position/check", json={"board": board}).json()
    assert not check["valid"]
    assert check["problems"] == [
        "Column 1 has a piece floating above an empty hole.",
        "Red has 4 pieces and Yellow has 0. Players take turns, so the counts can differ by at most one.",
    ]
    refused = client.post("/api/game/position", json={"board": board})
    assert refused.status_code == 422
    assert "Column 1 has a piece floating" in refused.json()["detail"]
    assert client.get("/api/game").json()["origin"] == "new"  # the game is unchanged


def test_a_finished_position_can_be_checked_and_accepted(client):
    won = as_json_board(ConnectFour.from_moves([0, 1, 0, 1, 0, 1, 0]).board)
    check = client.post("/api/position/check", json={"board": won}).json()
    assert check["valid"] and check["status"] == "won" and check["winner"] == "red"
    assert check["to_move"] is None
    state = client.post("/api/game/position", json={"board": won}).json()
    assert state["status"] == "won" and state["legal_columns"] == []


def test_a_turn_that_conflicts_with_the_counts_is_reported(client):
    start = as_json_board(ConnectFour.from_moves([3]).board)
    check = client.post("/api/position/check", json={"board": start, "to_move": "red"}).json()
    assert check["problems"] == ["It cannot be Red's turn: the piece counts say otherwise."]
    coach_reply = client.post("/api/coach", json={"board": start, "to_move": "red"})
    assert coach_reply.status_code == 422


def test_boards_of_the_wrong_shape_are_rejected(client):
    response = client.post("/api/position/check", json={"board": [[None] * 7] * 5})
    assert response.status_code == 422
    assert "6 rows of 7 cells" in response.json()["detail"]


@pytest.mark.parametrize(
    "body, message",
    [
        ({"image": "not an image", "corners": [[1, 1], [9, 1], [9, 9], [1, 9]]}, "base64"),
        ({"corners": [[1, 1], [9, 1], [9, 9], [1, 9]]}, None),  # no image
        ({"image": "", "corners": [[1, 1], [9, 1], [9, 9]]}, None),  # three corners
    ],
)
def test_bad_photo_requests_are_rejected(client, body, message):
    response = client.post("/api/vision/read", json=body)
    assert response.status_code == 422
    if message:
        assert message in response.json()["detail"]


@pytest.mark.synthetic
def test_corners_in_the_wrong_order_are_explained(client):
    tl, tr, br, bl = synthetic.sample_photo().corners
    response = client.post("/api/vision/read", json={"image": photo_data_url(), "corners": [tl, bl, br, tr]})
    assert response.status_code == 422
    assert "anticlockwise" in response.json()["detail"]


def test_huge_requests_are_refused(client):
    response = client.post(
        "/api/vision/read",
        content=b'{"image": "' + b"A" * MAX_BODY_BYTES + b'"}',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413


# ------------------------------------------------------------ live tracking


def jpeg_url(image) -> str:
    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
    assert ok
    return "data:image/jpeg;base64," + base64.b64encode(data.tobytes()).decode()


TRACK_SEQUENCE = synthetic.FrameSequence((3, 3, 4), size=(640, 480), resting_hand_after=None, seed=8)


def start_tracking(client, corners=None, size=(640, 480)) -> dict:
    body = {"corners": corners or TRACK_SEQUENCE.corners, "width": size[0], "height": size[1], "source": "recording"}
    response = client.post("/api/track/start", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_tracking_is_idle_until_started(client):
    state = client.get("/api/track").json()
    assert state["active"] is False and state["status"] == "idle"
    response = client.post("/api/track/frame", json={"image": "x", "time": 0})
    assert response.status_code == 409
    assert "Calibrate first" in response.json()["detail"]


@pytest.mark.synthetic
def test_tracking_a_recording_through_the_api(client):
    state = start_tracking(client)
    assert state["status"] == "waiting"
    assert len(state["calibration"]["sample_points"]) == 42
    assert state["calibration"]["sample_points"][0] == pytest.approx(TRACK_SEQUENCE.corners[0], abs=0.01)
    previous = None
    for frame in TRACK_SEQUENCE.frames():
        url = jpeg_url(frame.image)
        state = client.post("/api/track/frame", json={"image": url, "time": frame.time}).json()
        if url == previous:
            assert state["processed"] is False  # the stuttered frame
        previous = url
    assert state["status"] == "tracking"
    assert [(m["number"], m["column"], m["player"]) for m in state["segments"][0]["moves"]] == [
        (1, 3, "red"),
        (2, 3, "yellow"),
        (3, 4, "red"),
    ]
    assert state["game"]["current_player"] == "yellow"
    assert state["game"]["origin"] == "tracked"
    assert state["observation"][5][4] == "red"
    assert state["repeated"] >= 1
    assert state["message"] == "Watching for Yellow's move."

    # The tracked position can become the main game, e.g. to ask the coach.
    game = client.post(
        "/api/game/position", json={"board": state["game"]["board"], "origin": "tracked"}
    ).json()
    assert game["origin"] == "tracked" and game["first_move_number"] == 4


@pytest.mark.synthetic
def test_frames_must_match_the_calibrated_size(client):
    start_tracking(client)
    frame = next(TRACK_SEQUENCE.frames())
    small = cv2.resize(frame.image, (320, 240))
    response = client.post("/api/track/frame", json={"image": jpeg_url(small), "time": 0})
    assert response.status_code == 422
    assert "Recalibrate" in response.json()["detail"]


def test_bad_calibration_is_explained(client):
    tl, tr, br, bl = TRACK_SEQUENCE.corners
    response = client.post(
        "/api/track/start", json={"corners": [tl, bl, br, tr], "width": 640, "height": 480}
    )
    assert response.status_code == 422 and "anticlockwise" in response.json()["detail"]


@pytest.mark.synthetic
def test_pause_resume_recalibrate_and_resync(client):
    start_tracking(client)
    frames = list(TRACK_SEQUENCE.frames())[:4]  # the empty board at rest
    for frame in frames[:3]:
        state = client.post("/api/track/frame", json={"image": jpeg_url(frame.image), "time": frame.time}).json()
    assert state["status"] == "tracking" and state["segments"][0]["reason"] == "start"

    assert client.post("/api/track/pause").json()["status"] == "paused"
    skipped = client.post("/api/track/frame", json={"image": jpeg_url(frames[3].image), "time": 5}).json()
    assert skipped["processed"] is False and skipped["status"] == "paused"
    assert client.post("/api/track/resume").json()["status"] == "tracking"

    recalibrated = client.post(
        "/api/track/calibrate", json={"corners": TRACK_SEQUENCE.corners, "width": 640, "height": 480}
    )
    assert recalibrated.status_code == 200

    empty = [[None] * 7 for _ in range(6)]
    assert client.post("/api/track/resync", json={"board": empty}).status_code == 409  # already in sync
    floating = [row[:] for row in empty]
    floating[0][0] = "red"
    refused = client.post("/api/track/resync", json={"board": floating})
    assert refused.status_code == 422 and "floating" in refused.json()["detail"]
    board = [row[:] for row in empty]
    board[5][3], board[5][4] = "red", "yellow"
    state = client.post("/api/track/resync", json={"board": board, "to_move": "yellow"}).json()
    assert [s["reason"] for s in state["segments"]] == ["start", "resync"]
    assert state["segments"][1]["start_to_move"] == "yellow"
    assert state["game"]["current_player"] == "yellow"


@pytest.mark.synthetic
def test_demo_video_is_a_webm(client):
    response = client.get("/api/track/demo-video")
    assert response.status_code == 200
    assert response.headers["content-type"] == "video/webm"
    assert response.content[:4] == b"\x1a\x45\xdf\xa3"  # the EBML header every WebM file starts with


# ------------------------------------------------------------- replay, review, files


def goto(client, index: int) -> dict:
    response = client.post("/api/game/goto", json={"index": index})
    assert response.status_code == 200, response.text
    return response.json()


def recorded_columns(state: dict) -> list[list[int]]:
    return [[m["column"] for m in segment["moves"]] for segment in state["record"]["segments"]]


def comparable(data: dict) -> dict:
    return {key: value for key, value in data.items() if key != "exported_at"}


def test_replay_steps_through_the_recorded_positions(client):
    from connect_four_vision.examples import REVIEW_EXAMPLE_MOVES

    state = client.post("/api/game/review-example").json()
    assert state["origin"] == "review_example" and state["status"] == "won" and state["winner"] == "yellow"
    assert len(state["timeline"]) == 17 and state["cursor"] == 16  # the start plus 16 moves; shown at the end
    assert [e["column"] for e in state["timeline"][1:]] == list(REVIEW_EXAMPLE_MOVES)

    state = goto(client, 6)  # after move 6: the position the review flags
    assert sum(cell is not None for row in state["board"] for cell in row) == 6
    assert len(state["moves"]) == 6 and state["current_player"] == "red" and state["status"] == "in_progress"
    assert state["moves"][-1] == {"column": 6, "row": 5, "player": "yellow"}  # the last piece is marked
    assert state["can_undo"] is False  # Undo only works at the end
    assert recorded_columns(state) == [list(REVIEW_EXAMPLE_MOVES)]

    assert goto(client, 0)["moves"] == []
    response = client.post("/api/game/goto", json={"index": 17})
    assert response.status_code == 422 and "positions 0-16" in response.json()["detail"]


def test_the_coach_analyses_the_displayed_position(client):
    client.post("/api/game/review-example")
    goto_state = goto(client, 6)  # Red to move, Yellow threatens column 6
    analysis = coach(client, goto_state["board"]).json()
    assert analysis["to_move"] == "red" and analysis["move_number"] == 7
    assert analysis["moves"][0]["column"] == 5 and analysis["moves"][0]["blocks_win"]


def test_exploring_keeps_the_recording(client):
    from connect_four_vision.examples import REVIEW_EXAMPLE_MOVES

    client.post("/api/game/review-example")
    goto(client, 6)
    state = play(client, 5)  # the block the review suggests, instead of column 7
    assert state["exploration"] == {
        "from_index": 6,
        "first_move_number": 7,
        "moves": [{"column": 5, "row": 5, "player": "red"}],
    }
    assert state["board"][5][5] == "red" and state["cursor"] == 6
    assert state["can_undo"] is True
    state = play(client, 3, 2)
    assert len(state["exploration"]["moves"]) == 3
    assert recorded_columns(state) == [list(REVIEW_EXAMPLE_MOVES)]  # unchanged
    assert len(state["review"]["mistakes"]) == 2  # still about the recorded game

    state = client.post("/api/game/undo").json()
    assert len(state["exploration"]["moves"]) == 2
    state = client.post("/api/game/stop-exploring").json()
    assert state["exploration"] is None and len(state["moves"]) == 6 and state["cursor"] == 6

    play(client, 0)
    state = goto(client, 10)  # moving along the recording drops the exploration
    assert state["exploration"] is None and len(state["moves"]) == 10

    state = client.post("/api/game/undo")
    assert state.status_code == 409 and "Go to the end first" in state.json()["detail"]

    state = goto(client, 16)  # Yellow has won here
    response = client.post("/api/game/moves", json={"column": 0})
    assert response.status_code == 409 and "The game is over" in response.json()["detail"]
    goto(client, 15)
    response = client.post("/api/game/moves", json={"column": 3})  # column 4 is full
    assert response.status_code == 409 and "Column 4 is full" in response.json()["detail"]
    assert client.get("/api/game").json()["exploration"] is None


def test_playing_at_the_end_of_a_digital_game_extends_it(client):
    state = play(client, 3, 3)
    assert recorded_columns(state) == [[3, 3]] and state["cursor"] == 2 and state["exploration"] is None
    assert state["record"]["editable"] is True and state["can_undo"] is True
    state = client.post("/api/game/undo").json()
    assert recorded_columns(state) == [[3]] and state["cursor"] == 1


def test_the_review_flags_the_first_move_that_allowed_a_win(client):
    review = client.post("/api/game/review-example").json()["review"]
    assert review["complete"] is True and review["moves_checked"] == 16
    first = review["mistakes"][0]
    assert first == {
        "number": 7,
        "segment": 1,
        "index_before": 6,
        "player": "red",
        "played": 6,  # column 7
        "time": None,
        "winning_replies": [5],  # Yellow could win in column 6
        "safe_alternatives": [5],
        "suggestion": 5,
        "wins_available": [],
        "threats_before": [5],
        "punished": False,
    }
    assert [m["number"] for m in review["mistakes"]] == [7, 15]

    # The review follows the game as it is played.
    state = client.post("/api/game/new").json()
    assert state["review"] == {"complete": False, "moves_checked": 0, "mistakes": []}
    state = play(client, 1, 6, 1, 6, 1, 6)  # Yellow's move 6 ignores Red's three in column 2
    assert [m["number"] for m in state["review"]["mistakes"]] == [6]


def export(client) -> dict:
    response = client.get("/api/game/export")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert "attachment" in response.headers["content-disposition"]
    return response.json()


def import_file(client, data, name="game.json"):
    return client.post("/api/game/import", json={"record": data, "name": name})


def test_export_and_import_round_trip_a_digital_game(client):
    play(client, 3, 3, 4)
    data = export(client)
    assert data["version"] == 1 and [m["column"] for m in data["segments"][0]["moves"]] == [4, 4, 5]
    client.post("/api/game/new")
    state = import_file(client, data).json()
    assert recorded_columns(state) == [[3, 3, 4]]
    assert state["record"]["imported_from"] == "game.json" and state["record"]["editable"] is True
    assert state["current_player"] == "yellow" and state["cursor"] == 3
    assert comparable(export(client)) == comparable(data)
    play(client, 2)  # an imported digital game can be continued
    assert len(export(client)["segments"][0]["moves"]) == 4


def test_export_and_import_round_trip_a_photo_start(client):
    start = [[None] * 7] * 4 + [
        [None, None, None, "red", None, None, None],
        [None, None, "yellow", "red", "yellow", None, None],
    ]
    client.post("/api/game/position", json={"board": start, "to_move": "yellow"})
    play(client, 1, 3)
    data = export(client)
    assert data["origin"] == "photo"
    assert data["segments"][0]["start"]["to_move"] == "yellow"
    assert data["segments"][0]["start"]["board"][-2:] == ["...R...", "..YRY.."]
    before = client.get("/api/game").json()
    client.post("/api/game/new")
    after = import_file(client, data).json()
    for key in ("board", "moves", "start_board", "first_move_number", "current_player", "origin"):
        assert after[key] == before[key], key
    assert comparable(export(client)) == comparable(data)


def test_explored_moves_are_not_exported(client):
    client.post("/api/game/review-example")
    goto(client, 6)
    play(client, 5)
    data = export(client)
    assert len(data["segments"][0]["moves"]) == 16
    assert data["result"] == {"status": "won", "winner": "yellow"}


def test_bad_game_files_are_refused_with_a_reason(client):
    play(client, 3)
    response = import_file(client, {"format": "connect-four-vision-game", "version": 3, "segments": []})
    assert response.status_code == 422 and "version 3" in response.json()["detail"]
    data = export(client)
    data["segments"][0]["moves"][0]["column"] = 9
    response = import_file(client, data)
    assert response.status_code == 422 and "not 9" in response.json()["detail"]
    assert recorded_columns(client.get("/api/game").json()) == [[3]]  # the game is unchanged


def track(client, sequence=TRACK_SEQUENCE):
    start_tracking(client)
    state = {}
    for frame in sequence.frames():
        state = client.post("/api/track/frame", json={"image": jpeg_url(frame.image), "time": frame.time}).json()
    return state


def test_a_tracked_game_is_replayed_with_its_times(client):
    response = client.post("/api/game/from-tracking", json={})
    assert response.status_code == 409 and "Nothing has been tracked" in response.json()["detail"]

    tracked = track(client)
    video = {"name": "game.webm", "synthetic": True}
    state = client.post("/api/game/from-tracking", json={"video": video}).json()
    assert state["origin"] == "tracked"
    assert state["record"]["editable"] is False and state["record"]["timed"] is True
    assert state["record"]["video"] == video
    assert recorded_columns(state) == [[3, 3, 4]]
    times = [m["time"] for m in tracked["segments"][0]["moves"]]
    assert [e["time"] for e in state["timeline"][1:]] == times
    assert state["timeline"][0]["time"] == tracked["segments"][0]["start_time"]

    # Moves explore instead of changing the recording; Undo cannot change it either.
    state = play(client, 2)
    assert state["exploration"]["moves"][0]["column"] == 2 and recorded_columns(state) == [[3, 3, 4]]
    client.post("/api/game/stop-exploring")
    response = client.post("/api/game/undo")
    assert response.status_code == 409 and "Undo would change the recording" in response.json()["detail"]

    # The file keeps the times and the video's name.
    data = export(client)
    assert [m["time"] for m in data["segments"][0]["moves"]] == [round(t, 3) for t in times]
    assert data["video"] == video
    client.post("/api/game/new")
    state = import_file(client, data).json()
    assert state["record"]["timed"] is True and state["record"]["editable"] is False
    assert comparable(export(client)) == comparable(data)
