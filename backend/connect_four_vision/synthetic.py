"""Synthetic photos of a Connect Four board, for automated tests and the demo.

Everything here is **computer-generated**. These are not photos of a real
board, and passing tests on them does not prove the reader works on real
photos (see the README for a checklist for testing your own).

A flat, front-facing board is drawn with simple shapes: a blue frame, holes
with a shadowed rim, shaded pieces with a ridge ring, and the wall showing
through empty holes. It is then warped into a larger photo with a chosen
perspective (:data:`VIEWS`) and lighting (:data:`LIGHTS`). The same arguments
always give the same image; noise comes from a seeded random generator.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np

from .engine import COLUMNS, ROWS, ConnectFour, Grid, Player

PITCH = 100  # px between hole centres in the flat render
MARGIN = 45  # px of frame around the outer holes
HOLE_RADIUS = 41
FLAT_SIZE = (COLUMNS * PITCH + 2 * MARGIN, ROWS * PITCH + 2 * MARGIN)  # (width, height)

# Colours are BGR, as OpenCV uses.
BOARD_BLUE = (178, 78, 28)
WALL = (204, 211, 214)  # light grey wall, seen around the board and through empty holes
PIECE_COLOURS = {Player.RED: (48, 38, 206), Player.YELLOW: (40, 196, 242)}

# Where the board's outer corners land in the photo, as fractions of the photo's
# width and height, in the order top-left, top-right, bottom-right, bottom-left.
VIEWS: dict[str, tuple[tuple[float, float], ...]] = {
    "front": ((0.16, 0.12), (0.84, 0.12), (0.84, 0.90), (0.16, 0.90)),
    "turned": ((0.12, 0.06), (0.80, 0.17), (0.80, 0.83), (0.12, 0.95)),  # camera to the left
    "low": ((0.24, 0.10), (0.76, 0.10), (0.90, 0.93), (0.10, 0.93)),  # camera below, looking up
    "rotated": ((0.20, 0.17), (0.84, 0.08), (0.88, 0.85), (0.24, 0.94)),  # camera tilted ~7 degrees
    "far": ((0.36, 0.34), (0.64, 0.34), (0.64, 0.66), (0.36, 0.66)),  # small in the frame
}


@dataclass(frozen=True)
class Lighting:
    brightness: float = 1.0
    tint: tuple[float, float, float] = (1.0, 1.0, 1.0)  # multipliers for R, G, B
    gradient: float = 0.0  # brightness change across the photo, left to right
    noise: float = 3.0  # standard deviation of the pixel noise (0-255 scale)
    haze: float = 0.0  # 0-1: blend towards white, as with flash glare or a hazy lens


LIGHTS: dict[str, Lighting] = {
    "even": Lighting(),
    "dim": Lighting(brightness=0.7),
    "bright": Lighting(brightness=1.2),
    "warm": Lighting(tint=(1.08, 1.0, 0.82)),  # incandescent bulb
    "cool": Lighting(tint=(0.9, 1.0, 1.1)),  # overcast daylight
    "side": Lighting(gradient=0.4),  # window on one side
}


@dataclass(frozen=True)
class SyntheticPhoto:
    image: np.ndarray  # BGR, uint8
    hole_centers: np.ndarray  # (ROWS, COLUMNS, 2): x, y of every hole centre in the photo

    @property
    def corners(self) -> list[tuple[float, float]]:
        """The centres of the corner holes, in the order a person clicks them."""
        c = self.hole_centers
        return [
            tuple(map(float, point))
            for point in (c[0, 0], c[0, COLUMNS - 1], c[ROWS - 1, COLUMNS - 1], c[ROWS - 1, 0])
        ]


def _flat_hole_centre(row: int, column: int) -> tuple[int, int]:
    return MARGIN + column * PITCH + PITCH // 2, MARGIN + row * PITCH + PITCH // 2


def _draw_piece(image: np.ndarray, centre: tuple[int, int], colour: tuple[int, int, int]) -> None:
    base = np.array(colour, dtype=float)
    cv2.circle(image, centre, HOLE_RADIUS, tuple((base * 0.72).tolist()), -1, cv2.LINE_AA)  # dark edge
    cv2.circle(image, centre, HOLE_RADIUS - 4, colour, -1, cv2.LINE_AA)
    cv2.circle(image, centre, int(HOLE_RADIUS * 0.62), tuple((base * 0.86).tolist()), 2, cv2.LINE_AA)  # ridge
    # A soft highlight towards the top left, as from a ceiling light.
    highlight = np.zeros_like(image)
    x, y = centre
    cv2.circle(highlight, (x - 12, y - 14), 9, (70, 70, 70), -1, cv2.LINE_AA)
    image[:] = cv2.add(image, cv2.GaussianBlur(highlight, (0, 0), 5))


def _flat_board(board: Grid, glare: Iterable[tuple[int, int]]) -> np.ndarray:
    width, height = FLAT_SIZE
    image = np.zeros((height, width, 3), np.uint8)
    image[:] = BOARD_BLUE
    for row in range(ROWS):
        for column in range(COLUMNS):
            centre = _flat_hole_centre(row, column)
            cv2.circle(image, centre, HOLE_RADIUS + 3, (120, 50, 15), -1, cv2.LINE_AA)  # rim shadow
            piece = board[row][column]
            if piece is None:
                cv2.circle(image, centre, HOLE_RADIUS, WALL, -1, cv2.LINE_AA)
                x, y = centre  # the frame casts a shadow on the top of the hole
                cv2.ellipse(image, (x, y - 8), (HOLE_RADIUS - 6, 18), 0, 200, 340, (150, 156, 160), 6, cv2.LINE_AA)
            else:
                _draw_piece(image, centre, PIECE_COLOURS[piece])
    for row, column in glare:  # a strong reflection over most of a piece
        x, y = _flat_hole_centre(row, column)
        shine = np.zeros_like(image)
        cv2.ellipse(shine, (x + 4, y - 3), (34, 28), -25, 0, 360, (255, 255, 255), -1, cv2.LINE_AA)
        image[:] = cv2.add(image, cv2.GaussianBlur(shine, (0, 0), 4))
    return image


def render_photo(
    board: Grid,
    *,
    view: str = "front",
    lighting: str | Lighting = "even",
    size: tuple[int, int] = (1280, 960),
    glare: Iterable[tuple[int, int]] = (),
    seed: int = 0,
) -> SyntheticPhoto:
    """Draw ``board`` (rows top-down) as a photo seen from ``view`` under ``lighting``.

    ``glare`` lists (row, column) cells to cover with a bright reflection.
    """
    rng = np.random.default_rng(seed)
    width, height = size
    light = LIGHTS[lighting] if isinstance(lighting, str) else lighting

    flat = _flat_board(board, glare)
    flat_w, flat_h = FLAT_SIZE
    source = np.float32([[0, 0], [flat_w, 0], [flat_w, flat_h], [0, flat_h]])
    target = np.float32([[fx * width, fy * height] for fx, fy in VIEWS[view]])
    homography = cv2.getPerspectiveTransform(source, target)

    photo = np.empty((height, width, 3), np.float32)
    photo[:] = WALL
    photo *= 0.92 + 0.08 * np.linspace(0, 1, height, dtype=np.float32)[:, None, None]  # wall shading
    warped = cv2.warpPerspective(flat, homography, size, flags=cv2.INTER_LINEAR)
    coverage = cv2.warpPerspective(np.ones((flat_h, flat_w), np.float32), homography, size)[..., None]
    photo = photo * (1 - coverage) + warped.astype(np.float32) * coverage
    photo = cv2.GaussianBlur(photo, (0, 0), 0.8)  # a slightly soft lens

    across = np.linspace(-0.5, 0.5, width, dtype=np.float32)[None, :, None]
    photo *= light.brightness * (1 + light.gradient * across)
    red, green, blue = light.tint
    photo *= np.array([blue, green, red], np.float32)  # BGR order
    photo = photo * (1 - light.haze) + 255 * light.haze
    photo += rng.normal(0, light.noise, photo.shape).astype(np.float32)
    image = np.clip(photo, 0, 255).astype(np.uint8)

    flat_centres = np.float32(
        [[_flat_hole_centre(r, c) for c in range(COLUMNS)] for r in range(ROWS)]
    ).reshape(-1, 1, 2)
    centres = cv2.perspectiveTransform(flat_centres, homography).reshape(ROWS, COLUMNS, 2)
    return SyntheticPhoto(image=image, hole_centers=centres)


# ------------------------------------------------------------ demo sample

# The sample photo offered in the UI: columns (as people number them)
# 4 4 3 5 5 3 4 6 6 2 7 2. A glare covers the yellow piece at the bottom of
# column 2, so the reader marks that cell uncertain and the user corrects it.
SAMPLE_MOVES: tuple[int, ...] = (3, 3, 2, 4, 4, 2, 3, 5, 5, 1, 6, 1)
SAMPLE_GLARE: tuple[tuple[int, int], ...] = ((ROWS - 1, 1),)


def sample_board() -> tuple[tuple[Player | None, ...], ...]:
    return ConnectFour.from_moves(SAMPLE_MOVES).board


def sample_photo() -> SyntheticPhoto:
    return render_photo(sample_board(), view="turned", lighting="warm", glare=SAMPLE_GLARE, seed=7)


@lru_cache(maxsize=1)
def sample_photo_jpeg() -> bytes:
    ok, encoded = cv2.imencode(".jpg", sample_photo().image, [cv2.IMWRITE_JPEG_QUALITY, 92])
    assert ok
    return encoded.tobytes()
