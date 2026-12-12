"""Photo reading, tested on SYNTHETIC photos only.

Every image here is drawn by connect_four_vision/synthetic.py. Passing these
tests shows the method works on clean, computer-generated boards with known
answers; it does not show it works on real photos of a physical board.
"""

import base64

import cv2
import numpy as np
import pytest

from connect_four_vision import synthetic, vision
from connect_four_vision.engine import COLUMNS, ROWS, ConnectFour, check_position
from connect_four_vision.vision import CellLabel, VisionError

# Every test here reads computer-generated images (see synthetic.py), never a real board.
pytestmark = pytest.mark.synthetic

# 17 moves, still in progress: a full bottom row, both colours in every row
# used, and empty holes beside and above pieces.
MIDGAME = ConnectFour.from_moves([0, 0, 5, 6, 3, 5, 6, 6, 5, 5, 0, 4, 3, 6, 6, 2, 1]).board


def labels_as_board(reading: vision.BoardReading):
    return [[label.player for label in row] for row in reading.labels()]


def read(photo: synthetic.SyntheticPhoto, corners=None) -> vision.BoardReading:
    return vision.read_board(photo.image, photo.corners if corners is None else corners)


# ------------------------------------------------------------ synthetic fixtures


def test_synthetic_photos_are_reproducible():
    first = synthetic.render_photo(MIDGAME, view="turned", lighting="side", seed=3)
    again = synthetic.render_photo(MIDGAME, view="turned", lighting="side", seed=3)
    assert np.array_equal(first.image, again.image)
    other_seed = synthetic.render_photo(MIDGAME, view="turned", lighting="side", seed=4)
    assert not np.array_equal(first.image, other_seed.image)  # only the noise differs


def test_synthetic_hole_centres_follow_the_perspective():
    photo = synthetic.render_photo(MIDGAME, view="turned")
    top_left, top_right, bottom_right, bottom_left = photo.corners
    # Seen from the left, the left side of the board is nearer, so it looks taller.
    assert bottom_left[1] - top_left[1] > bottom_right[1] - top_right[1] + 50


# ---------------------------------------------------------------- reading


@pytest.mark.parametrize("view", sorted(synthetic.VIEWS))
def test_every_view_reads_exactly(view):
    reading = read(synthetic.render_photo(MIDGAME, view=view, seed=1))
    assert labels_as_board(reading) == [list(row) for row in MIDGAME]
    assert not reading.uncertain


@pytest.mark.parametrize("lighting", sorted(synthetic.LIGHTS))
def test_every_lighting_reads_exactly(lighting):
    reading = read(synthetic.render_photo(MIDGAME, view="turned", lighting=lighting, seed=2))
    assert labels_as_board(reading) == [list(row) for row in MIDGAME]
    assert not reading.uncertain


def test_empty_and_full_boards():
    empty = ConnectFour().board
    assert labels_as_board(read(synthetic.render_photo(empty, view="low"))) == [list(r) for r in empty]
    from .test_engine import DRAW_MOVES

    full = ConnectFour.from_moves(DRAW_MOVES).board
    assert labels_as_board(read(synthetic.render_photo(full, view="rotated"))) == [list(r) for r in full]


def test_readings_are_clear_cut():
    """Pieces read far above the 50% bar and empty holes far below 15%."""
    reading = read(synthetic.render_photo(MIDGAME, view="low", lighting="dim", seed=5))
    for cell in reading.cells:
        truth = MIDGAME[cell.row][cell.column]
        if truth is None:
            assert max(cell.red, cell.yellow) < 0.05, cell
        else:
            assert (cell.red if truth.value == "red" else cell.yellow) > 0.9, cell
        assert cell.reason


@pytest.mark.parametrize("error", [0.1, 0.2])
def test_clicks_a_little_off_still_read_correctly(error):
    """Each click off by up to `error` hole spacings, in a fixed random direction."""
    photo = synthetic.render_photo(MIDGAME, view="turned", seed=6)
    corners = np.array(photo.corners)
    spacing = np.linalg.norm(corners[1] - corners[0]) / (COLUMNS - 1)
    offsets = np.random.default_rng(11).uniform(-1, 1, corners.shape)
    reading = read(photo, (corners + offsets * error * spacing).tolist())
    assert labels_as_board(reading) == [list(row) for row in MIDGAME]


def test_clicks_far_off_are_flagged_not_misread():
    photo = synthetic.render_photo(MIDGAME, seed=6)
    corners = np.array(photo.corners)
    spacing = np.linalg.norm(corners[1] - corners[0]) / (COLUMNS - 1)
    inward = np.array([[1, 1], [-1, 1], [-1, -1], [1, -1]])
    reading = read(photo, (corners + inward * 0.35 * spacing).tolist())
    assert reading.uncertain
    assert any("Check the corner clicks" in cell.reason for cell in reading.uncertain)
    for cell in reading.cells:  # nothing confidently wrong
        if cell.label is not CellLabel.UNCERTAIN:
            assert cell.label.player is MIDGAME[cell.row][cell.column]


PIECES = [(r, c) for r in range(ROWS) for c in range(COLUMNS) if MIDGAME[r][c] is not None]


@pytest.mark.parametrize("cell", PIECES)
def test_glare_on_any_piece_makes_it_uncertain_rather_than_wrong(cell):
    reading = read(synthetic.render_photo(MIDGAME, glare=[cell], seed=1))
    assert [(c.row, c.column) for c in reading.uncertain] == [cell]
    colour = MIDGAME[cell[0]][cell[1]].value
    assert f"of the hole's edge is {colour}" in reading.cell(*cell).reason


def test_an_empty_hole_under_a_piece_is_uncertain():
    floating = [list(row) for row in MIDGAME]
    floating[ROWS - 2][1] = floating[ROWS - 1][1]  # a piece on top of column 2...
    floating[ROWS - 1][1] = None  # ...over an empty hole
    reading = read(synthetic.render_photo(floating, seed=1))
    assert [(c.row, c.column) for c in reading.uncertain] == [(ROWS - 1, 1)]
    assert "pieces cannot float" in reading.cell(ROWS - 1, 1).reason


def test_sample_points_map_back_to_the_hole_centres():
    photo = synthetic.render_photo(MIDGAME, view="low", seed=1)
    reading = read(photo)
    for cell in reading.cells:
        expected = photo.hole_centers[cell.row, cell.column]
        assert np.hypot(*(np.array(cell.center) - expected)) < 0.5


def test_the_rectified_view_is_front_facing():
    reading = read(synthetic.render_photo(MIDGAME, view="turned", seed=1))
    assert reading.rectified.shape == (ROWS * vision.CELL, COLUMNS * vision.CELL, 3)
    hsv = cv2.cvtColor(reading.rectified, cv2.COLOR_BGR2HSV)
    # The board frame runs between holes: halfway between two hole centres is blue.
    hue, saturation, _ = hsv[vision.CELL // 2, vision.CELL]
    assert 90 <= hue <= 135 and saturation > 100


def test_the_demo_sample_photo_has_one_glare_cell():
    photo = synthetic.sample_photo()
    reading = read(photo)
    assert [(cell.row, cell.column) for cell in reading.uncertain] == list(synthetic.SAMPLE_GLARE)
    # Once the user marks it yellow, the board matches the true sample position.
    board = labels_as_board(reading)
    row, column = synthetic.SAMPLE_GLARE[0]
    board[row][column] = synthetic.sample_board()[row][column]
    assert board == [list(r) for r in synthetic.sample_board()]
    assert not check_position(board).problems


# --------------------------------------------------------- the decision rule

RED_PIXEL, YELLOW_PIXEL, BLUE_PIXEL = (175, 220, 200), (27, 220, 230), (110, 200, 150)
GREY_PIXEL, DARK_RED_PIXEL = (20, 15, 200), (175, 220, 30)  # wall-like; red but too dark


def sample(**shares: float) -> np.ndarray:
    """100 HSV pixels made up of the given shares of each kind, the rest grey."""
    kinds = {"red": RED_PIXEL, "yellow": YELLOW_PIXEL, "blue": BLUE_PIXEL, "dark": DARK_RED_PIXEL}
    pixels = []
    for kind, share in shares.items():
        pixels += [kinds[kind]] * round(share * 100)
    pixels += [GREY_PIXEL] * (100 - len(pixels))
    return np.array(pixels, np.uint8)


@pytest.mark.parametrize(
    "shares, label",
    [
        ({"red": 0.9}, CellLabel.RED),
        ({"yellow": 0.65, "red": 0.2}, CellLabel.YELLOW),  # over 3 times as much yellow: yellow
        ({"red": 0.55, "yellow": 0.25}, CellLabel.UNCERTAIN),  # mostly red, but too much yellow
        ({"red": 0.4, "yellow": 0.4}, CellLabel.UNCERTAIN),
        ({"yellow": 0.3}, CellLabel.UNCERTAIN),  # too much colour for empty, too little for a piece
        ({"red": 0.1}, CellLabel.EMPTY),
        ({}, CellLabel.EMPTY),
        ({"dark": 0.9}, CellLabel.EMPTY),  # too dark to count as red
        ({"blue": 0.6}, CellLabel.UNCERTAIN),  # sampled the frame
        ({"blue": 0.6, "red": 0.4}, CellLabel.UNCERTAIN),
    ],
)
def test_classify_decision_rule(shares, label):
    result, red, yellow, frame, reason = vision.classify(sample(**shares))
    assert result is label, reason
    assert red == pytest.approx(shares.get("red", 0))
    assert yellow == pytest.approx(shares.get("yellow", 0))
    assert frame == pytest.approx(shares.get("blue", 0))


# ---------------------------------------------------------------- bad input


def test_corners_in_the_wrong_order_are_refused():
    photo = synthetic.render_photo(MIDGAME)
    tl, tr, br, bl = photo.corners
    with pytest.raises(VisionError, match="anticlockwise"):
        vision.read_board(photo.image, [tl, bl, br, tr])
    with pytest.raises(VisionError, match="two of them may be swapped"):
        vision.read_board(photo.image, [tl, tr, bl, br])


@pytest.mark.parametrize(
    "corners, message",
    [
        ([(10, 10), (10, 10), (500, 500), (10, 500)], "on top of each other"),
        ([(10, 10), (500, 10), (500, 500)], "exactly four"),
        ([(10, 10), (5000, 10), (500, 500), (10, 500)], "inside the photo"),
        ([(10, 10), (500, 10), (500, float("nan")), (10, 500)], "exactly four"),
    ],
)
def test_bad_corners_are_refused(corners, message):
    image = np.zeros((600, 800, 3), np.uint8)
    with pytest.raises(VisionError, match=message):
        vision.read_board(image, corners)


def test_decode_accepts_bytes_base64_and_data_urls():
    ok, png = cv2.imencode(".png", np.full((8, 12, 3), 200, np.uint8))
    raw = png.tobytes()
    text = base64.b64encode(raw).decode()
    for data in (raw, text, "data:image/png;base64," + text):
        assert vision.decode_image(data).shape == (8, 12, 3)


@pytest.mark.parametrize("data", ["not base64!", base64.b64encode(b"hello").decode(), b""])
def test_decode_refuses_non_images(data):
    with pytest.raises(VisionError):
        vision.decode_image(data)
