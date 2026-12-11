"""Read a Connect Four position from a photo, using plain, explainable OpenCV steps.

1. **Corners.** The user clicks the centres of the four corner holes in the
   order top-left, top-right, bottom-right, bottom-left (clockwise, as the
   board stands). Hole centres are used rather than the frame's outer corners
   because frames have different margins on different boards.
2. **Rectify.** A perspective transform maps those four points onto a
   front-facing grid with ``CELL`` pixels between hole centres. Every other
   hole centre then sits at a known place in this "rectified" view.
3. **Sample.** Each hole is sampled in a disc of radius ``SAMPLE_RADIUS``
   around its centre: well inside the hole, so a click that is a little off
   still samples the right hole. A thin ring nearer the hole's edge
   (``EDGE_RING``) is sampled too.
4. **Classify.** Each sampled pixel is sorted by colour (HSV hue, saturation
   and brightness) into red-like, yellow-like, board-blue-like or other (grey,
   white, dark). The shares in the disc decide the label; see :func:`classify`.
5. **Glare check.** A hole whose centre looks empty but whose edge ring is
   clearly red or yellow is marked uncertain: a reflection can wash out the
   middle of a piece, but rarely all of it.
6. **Gravity check.** A hole that looks empty below a piece is marked
   uncertain, because pieces cannot float.

Every reading keeps its colour shares and a sentence explaining the label, so
the UI can show why a cell was read the way it was.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import Enum

import cv2
import numpy as np

from .engine import COLUMNS, ROWS, Player

CELL = 80  # px between hole centres in the rectified view
RECTIFIED_SIZE = (COLUMNS * CELL, ROWS * CELL)  # (width, height)
SAMPLE_RADIUS = 20  # px: a quarter of the spacing; a hole's radius is about 0.42 of it
EDGE_RING = (24, 30)  # px: inner and outer radius of the ring near the hole's edge

# Colour rules on OpenCV's HSV scale: hue 0-179, saturation and value 0-255.
# Below this saturation a pixel is greyish: wall, glare, shadow. Tuned on the
# synthetic stress set: higher values misread hazy pieces as empty, lower ones
# misread empty holes as yellow under warm light. See README, "Known limits".
MIN_SATURATION = 120
MIN_VALUE = 60  # below this a pixel is too dark to judge
RED_HUES = ((0, 10), (165, 179))
YELLOW_HUES = ((15, 40),)
BLUE_HUES = ((90, 135),)

PIECE_SHARE = 0.5  # at least half the sample must be the piece colour...
PIECE_DOMINANCE = 3  # ...and at least 3 times the other piece colour
EMPTY_SHARE = 0.15  # an empty hole has at most this much red or yellow
FRAME_SHARE = 0.5  # this much board-blue means the sample probably missed the hole
EDGE_PIECE_SHARE = 0.25  # this much piece colour in the edge ring of an "empty" hole is suspicious
TRACKING_PIECE_SHARE = 0.8  # live tracking is stricter: a piece must fill most of the disc

MAX_IMAGE_SIDE = 6000


class CellLabel(str, Enum):
    EMPTY = "empty"
    RED = "red"
    YELLOW = "yellow"
    UNCERTAIN = "uncertain"

    @property
    def player(self) -> Player | None:
        return {CellLabel.RED: Player.RED, CellLabel.YELLOW: Player.YELLOW}.get(self)


class VisionError(ValueError):
    """The photo or the corner clicks cannot be used. The message says why."""


@dataclass(frozen=True)
class CellReading:
    row: int  # 0 = top
    column: int  # 0-6
    label: CellLabel
    red: float  # share of sampled pixels that are red-like (0-1)
    yellow: float
    frame: float  # board-blue-like
    edge_red: float  # shares in the ring near the hole's edge
    edge_yellow: float
    mean_rgb: tuple[int, int, int]
    center: tuple[float, float]  # sample centre in the original photo (x, y)
    reason: str


@dataclass(frozen=True)
class BoardReading:
    rectified: np.ndarray  # BGR front-facing view, RECTIFIED_SIZE
    cells: tuple[CellReading, ...]  # row by row, top row first

    def labels(self) -> list[list[CellLabel]]:
        return [[self.cell(r, c).label for c in range(COLUMNS)] for r in range(ROWS)]

    def cell(self, row: int, column: int) -> CellReading:
        return self.cells[row * COLUMNS + column]

    @property
    def uncertain(self) -> list[CellReading]:
        return [cell for cell in self.cells if cell.label is CellLabel.UNCERTAIN]


# --------------------------------------------------------------------- input


def decode_image(data: str | bytes) -> np.ndarray:
    """Decode a JPEG/PNG/WebP given as bytes, base64 text or a data URL into BGR pixels."""
    if isinstance(data, str):
        if data.startswith("data:"):
            _, _, data = data.partition(",")
        try:
            data = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError) as error:
            raise VisionError("The image is not valid base64 data.") from error
    image = None
    if data:
        try:
            image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        except cv2.error:
            image = None
    if image is None:
        raise VisionError("The file is not an image OpenCV can read (use JPEG, PNG or WebP).")
    if max(image.shape[:2]) > MAX_IMAGE_SIDE:
        raise VisionError(f"The image is larger than {MAX_IMAGE_SIDE} pixels on a side.")
    return image


def check_corners(corners: Sequence[Sequence[float]], image_shape: Sequence[int]) -> np.ndarray:
    """Return the corners as a float32 array, or raise VisionError explaining what is wrong."""
    points = np.asarray(corners, dtype=np.float64)
    if points.shape != (4, 2) or not np.all(np.isfinite(points)):
        raise VisionError("Give exactly four corner points, each as (x, y).")
    height, width = image_shape[:2]
    if np.any(points < 0) or np.any(points[:, 0] > width) or np.any(points[:, 1] > height):
        raise VisionError("Every corner must be inside the photo.")
    if min(np.linalg.norm(points - np.roll(points, -1, axis=0), axis=1)) < 2 * (COLUMNS - 1):
        raise VisionError("Two corners are almost on top of each other.")
    # Turning direction at each corner: positive everywhere means clockwise on
    # screen (where y grows downwards) and a convex shape.
    edges = np.roll(points, -1, axis=0) - points
    turns = edges[:, 0] * np.roll(edges, -1, axis=0)[:, 1] - edges[:, 1] * np.roll(edges, -1, axis=0)[:, 0]
    if np.all(turns < 0):
        raise VisionError(
            "The corners go anticlockwise. Click top-left, top-right, bottom-right, then bottom-left."
        )
    if not np.all(turns > 0):
        raise VisionError(
            "The corners do not form a four-sided shape; two of them may be swapped. "
            "Click top-left, top-right, bottom-right, then bottom-left."
        )
    return points.astype(np.float32)


# ------------------------------------------------------------------- reading

# Where the corner hole centres go in the rectified view.
_TARGET = np.float32(
    [
        [CELL / 2, CELL / 2],
        [(COLUMNS - 0.5) * CELL, CELL / 2],
        [(COLUMNS - 0.5) * CELL, (ROWS - 0.5) * CELL],
        [CELL / 2, (ROWS - 0.5) * CELL],
    ]
)


def _offsets(inner: float, outer: float) -> tuple[np.ndarray, np.ndarray]:
    """Pixel offsets (dy, dx) with inner < distance <= outer from a centre."""
    reach = int(np.ceil(outer))
    dy, dx = np.mgrid[-reach : reach + 1, -reach : reach + 1]
    distance_sq = dy * dy + dx * dx
    keep = (distance_sq > inner * inner) & (distance_sq <= outer * outer)
    return dy[keep], dx[keep]


_DISC_DY, _DISC_DX = _offsets(-1, SAMPLE_RADIUS)
_RING_DY, _RING_DX = _offsets(*EDGE_RING)


_VIEW_CENTRES = np.float32(
    [[(c + 0.5) * CELL, (r + 0.5) * CELL] for r in range(ROWS) for c in range(COLUMNS)]
)


def sample_points(corners: Sequence[Sequence[float]], image_shape: Sequence[int]) -> list[tuple[float, float]]:
    """Where each hole's sample is centred in the photo, row by row from the top."""
    points = check_corners(corners, image_shape)
    homography = cv2.getPerspectiveTransform(points, _TARGET)
    mapped = cv2.perspectiveTransform(_VIEW_CENTRES.reshape(-1, 1, 2), np.linalg.inv(homography))
    return [(float(x), float(y)) for x, y in mapped.reshape(-1, 2)]


def rectify(image: np.ndarray, corners: Sequence[Sequence[float]]) -> tuple[np.ndarray, np.ndarray]:
    """Warp the board to a front-facing view. Returns (view, homography photo -> view)."""
    points = check_corners(corners, image.shape)
    homography = cv2.getPerspectiveTransform(points, _TARGET)
    view = cv2.warpPerspective(
        image, homography, RECTIFIED_SIZE, flags=cv2.INTER_LINEAR, borderValue=(128, 128, 128)
    )
    return view, homography


def _in_ranges(hue: np.ndarray, ranges: Sequence[tuple[int, int]]) -> np.ndarray:
    result = np.zeros(hue.shape, bool)
    for low, high in ranges:
        result |= (hue >= low) & (hue <= high)
    return result


def colour_shares(hsv: np.ndarray) -> tuple[float, float, float]:
    """Shares of red-like, yellow-like and board-blue-like pixels among HSV pixels (N x 3)."""
    hue, saturation, value = hsv[:, 0], hsv[:, 1], hsv[:, 2]
    colourful = (saturation >= MIN_SATURATION) & (value >= MIN_VALUE)
    red = float(np.mean(colourful & _in_ranges(hue, RED_HUES)))
    yellow = float(np.mean(colourful & _in_ranges(hue, YELLOW_HUES)))
    frame = float(np.mean(colourful & _in_ranges(hue, BLUE_HUES)))
    return red, yellow, frame


def classify(hsv: np.ndarray) -> tuple[CellLabel, float, float, float, str]:
    """Label one hole from the HSV pixels (N x 3) sampled at its centre.

    Returns (label, red share, yellow share, board-blue share, reason).
    """
    red, yellow, frame = colour_shares(hsv)

    if red >= PIECE_SHARE and red >= PIECE_DOMINANCE * yellow:
        return CellLabel.RED, red, yellow, frame, f"{red:.0%} of the sampled pixels are red."
    if yellow >= PIECE_SHARE and yellow >= PIECE_DOMINANCE * red:
        return CellLabel.YELLOW, red, yellow, frame, f"{yellow:.0%} of the sampled pixels are yellow."
    if frame >= FRAME_SHARE:
        return (
            CellLabel.UNCERTAIN,
            red,
            yellow,
            frame,
            f"{frame:.0%} of the sample is board blue, so it probably missed the hole. "
            "Check the corner clicks.",
        )
    if max(red, yellow) <= EMPTY_SHARE:
        return (
            CellLabel.EMPTY,
            red,
            yellow,
            frame,
            f"Only {max(red, yellow):.0%} red or yellow pixels, so the hole looks empty.",
        )
    return (
        CellLabel.UNCERTAIN,
        red,
        yellow,
        frame,
        f"Unclear: {red:.0%} red and {yellow:.0%} yellow pixels (glare, shadow or an odd colour?).",
    )


def read_board(image: np.ndarray, corners: Sequence[Sequence[float]]) -> BoardReading:
    """Rectify the photo, then classify all 42 holes."""
    view, homography = rectify(image, corners)
    hsv = cv2.cvtColor(view, cv2.COLOR_BGR2HSV)
    rgb = cv2.cvtColor(view, cv2.COLOR_BGR2RGB)

    view_centres = _VIEW_CENTRES
    photo_centres = cv2.perspectiveTransform(
        view_centres.reshape(-1, 1, 2), np.linalg.inv(homography)
    ).reshape(-1, 2)

    readings: list[CellReading] = []
    for index, (cx, cy) in enumerate(view_centres):
        row, column = divmod(index, COLUMNS)
        ys, xs = int(cy) + _DISC_DY, int(cx) + _DISC_DX
        label, red, yellow, frame, reason = classify(hsv[ys, xs])
        edge_red, edge_yellow, _ = colour_shares(hsv[int(cy) + _RING_DY, int(cx) + _RING_DX])
        edge_piece = max(edge_red, edge_yellow)
        if label is CellLabel.EMPTY and edge_piece >= EDGE_PIECE_SHARE:
            colour = "red" if edge_red >= edge_yellow else "yellow"
            label = CellLabel.UNCERTAIN
            reason = (
                f"The centre looks empty, but {edge_piece:.0%} of the hole's edge is {colour}: "
                "glare on a piece, or a piece in the next hole?"
            )
        mean = rgb[ys, xs].mean(axis=0)
        readings.append(
            CellReading(
                row=row,
                column=column,
                label=label,
                red=red,
                yellow=yellow,
                frame=frame,
                edge_red=edge_red,
                edge_yellow=edge_yellow,
                mean_rgb=(int(mean[0]), int(mean[1]), int(mean[2])),
                center=(float(photo_centres[index][0]), float(photo_centres[index][1])),
                reason=reason,
            )
        )

    # Gravity: an "empty" hole with a piece somewhere above it cannot be right.
    for column in range(COLUMNS):
        piece_above = False
        for row in range(ROWS):
            cell = readings[row * COLUMNS + column]
            if cell.label in (CellLabel.RED, CellLabel.YELLOW):
                piece_above = True
            elif cell.label is CellLabel.EMPTY and piece_above:
                readings[row * COLUMNS + column] = replace(
                    cell,
                    label=CellLabel.UNCERTAIN,
                    reason=cell.reason + " But there is a piece above it, and pieces cannot float.",
                )
    return BoardReading(rectified=view, cells=tuple(readings))


def encode_jpeg_data_url(image: np.ndarray, quality: int = 90) -> str:
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise VisionError("Could not encode the image.")
    return "data:image/jpeg;base64," + base64.b64encode(encoded.tobytes()).decode("ascii")


def tracking_labels(
    reading: BoardReading, min_piece_share: float = TRACKING_PIECE_SHARE
) -> list[list[Player | None | str]]:
    """Labels for the live tracker: a player, None (empty) or "uncertain".

    Stricter than a photo reading: a piece must fill at least
    ``min_piece_share`` of the sampled disc, so that a hand or a sleeve of
    roughly the right colour reads as uncertain rather than as a piece.
    """
    labels: list[list[Player | None | str]] = []
    for row in range(ROWS):
        line: list[Player | None | str] = []
        for column in range(COLUMNS):
            cell = reading.cell(row, column)
            if cell.label is CellLabel.RED and cell.red < min_piece_share:
                line.append(CellLabel.UNCERTAIN.value)
            elif cell.label is CellLabel.YELLOW and cell.yellow < min_piece_share:
                line.append(CellLabel.UNCERTAIN.value)
            elif cell.label is CellLabel.UNCERTAIN:
                line.append(CellLabel.UNCERTAIN.value)
            else:
                line.append(cell.label.player)
        labels.append(line)
    return labels
