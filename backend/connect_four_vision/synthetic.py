"""Synthetic photos of a Connect Four board, for automated tests and the demo.

Everything here is **computer-generated**. These are not photos of a real
board, and passing tests on them does not prove the reader works on real
photos (see the README for a checklist for testing your own).

:class:`FrameSequence` turns a list of moves into video frames, with a hand
reaching in for every move, pieces in mid-fall, flicker, repeated frames and a
hand resting on the board: the obstacles the tracker has to ignore.
:func:`write_webm` saves such a sequence as a video the browser can play.

A flat, front-facing board is drawn with simple shapes: a blue frame, holes
with a shadowed rim, shaded pieces with a ridge ring, and the wall showing
through empty holes. It is then warped into a larger photo with a chosen
perspective (:data:`VIEWS`) and lighting (:data:`LIGHTS`). The same arguments
always give the same image; noise comes from a seeded random generator.
"""

from __future__ import annotations

import tempfile
import threading
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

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


# Skin tones (BGR) for synthetic hands, and the sleeve colour drawn above them.
SKIN_TONES: dict[str, tuple[int, int, int]] = {
    "light": (165, 190, 235),
    "medium": (100, 140, 200),
    "dark": (50, 75, 120),
}


@dataclass(frozen=True)
class Hand:
    """A hand reaching down in front of the board, from above the top edge.

    ``column`` is where the fingers point (0-6, fractions allowed); ``reach``
    is how far down the fingertips come, in rows from the centre of the top row
    (0 = level with the top holes, 1.5 = halfway between rows 2 and 3).
    """

    column: float
    reach: float
    skin: str = "medium"
    sleeve: tuple[int, int, int] = (95, 70, 55)  # dark slate-blue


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
    hands: Iterable[Hand] = (),
    seed: int = 0,
) -> SyntheticPhoto:
    """Draw ``board`` (rows top-down) as a photo seen from ``view`` under ``lighting``.

    ``glare`` lists (row, column) cells to cover with a bright reflection.
    ``hands`` are drawn in front of the board. The board may be any grid of
    pieces, legal or not: a piece in mid-fall is just a piece above a hole.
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
    for hand in hands:
        _draw_hand(photo, hand, homography)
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


def _draw_hand(photo: np.ndarray, hand: Hand, homography: np.ndarray) -> None:
    """Draw ``hand`` onto ``photo`` (float BGR), shaped in flat-board coordinates.

    The palm is about 2.5 holes wide, as an adult hand is on a standard board.
    """
    x = MARGIN + (hand.column + 0.5) * PITCH  # flat coordinates of the fingertips
    tip = MARGIN + (hand.reach + 0.5) * PITCH
    k = 1.6  # shape scale: 1 unit = 1/100 of the hole spacing / 1.6
    skin = np.array(SKIN_TONES[hand.skin], np.float32)

    def fill(points: Sequence[tuple[float, float]], colour: np.ndarray) -> None:
        flat = np.float32([(x + k * dx, tip + k * dy) for dx, dy in points]).reshape(-1, 1, 2)
        warped = cv2.perspectiveTransform(flat, homography).reshape(-1, 2)
        cv2.fillPoly(photo, [np.round(warped).astype(np.int32)], colour.tolist(), cv2.LINE_AA)

    def ellipse(cx: float, cy: float, rx: float, ry: float, colour: np.ndarray) -> None:
        points = cv2.ellipse2Poly((0, 0), (int(rx * 10), int(ry * 10)), 0, 0, 360, 10)
        fill([(cx + px / 10, cy + py / 10) for px, py in points], colour)

    palm = -95  # the palm centre, above the fingertips (offsets are relative to the tips)
    fill([(-70, palm - 60), (70, palm - 60), (110, -900), (-110, -900)], np.array(hand.sleeve, np.float32))  # arm
    fill([(-58, palm - 70), (58, palm - 70), (62, palm - 30), (-62, palm - 30)], skin * 0.9)  # wrist
    ellipse(0, palm, 62, 55, skin)
    for offset, length in ((-39, 0.85), (-13, 1.0), (13, 0.97), (39, 0.8)):  # fingers
        end = palm + 25 + (-palm - 25) * length
        fill([(offset - 11, palm + 20), (offset + 11, palm + 20), (offset + 11, end), (offset - 11, end)], skin * 0.96)
        ellipse(offset, end, 11, 11, skin * 0.96)
    ellipse(-70, palm + 5, 18, 34, skin * 0.92)  # thumb


# ---------------------------------------------------------- frame sequences


@dataclass(frozen=True)
class Frame:
    time: float  # seconds from the start of the sequence
    image: np.ndarray  # BGR
    note: str  # what the frame shows: steady, hand, falling, flicker, repeat, resting hand
    played: int  # moves completed by this frame


@dataclass(frozen=True)
class FrameSequence:
    """A generated recording of ``moves``. Frames are drawn on demand by :meth:`frames`."""

    moves: tuple[int, ...]  # the true moves, in order
    view: str = "front"
    lighting: str | Lighting = "even"
    size: tuple[int, int] = (800, 600)
    fps: float = 5.0
    skins: tuple[str, ...] = ("medium", "light", "dark")
    sleeve: tuple[int, int, int] = (95, 70, 55)
    resting_hand_after: int | None = 2
    seed: int = 0
    lead_frames: int = 4  # frames of the empty board before the first move

    @property
    def corners(self) -> list[tuple[float, float]]:
        """Centres of the four corner holes, for calibration."""
        return render_photo(ConnectFour().board, view=self.view, size=self.size).corners

    def frames(self) -> Iterator[Frame]:
        """The frames, in order. The same sequence always gives the same frames.

        For every move: the board at rest, a hand reaching in over the column,
        the piece in mid-fall behind the hand, the hand leaving and the board at
        rest again. Along the way: a repeated frame after every third move, an
        exposure flicker, a glare flash on a piece, and (after move number
        ``resting_hand_after`` + 1) a hand resting over the board for 1.6 s.
        """
        game = ConnectFour()
        dt = 1 / self.fps
        counter = 0
        previous: np.ndarray | None = None

        def frame(note: str, *, hands: Sequence[Hand] = (), board: Grid | None = None, **options) -> Frame:
            nonlocal counter, previous
            photo = render_photo(
                board if board is not None else game.board,
                view=self.view,
                lighting=options.pop("lighting", self.lighting),
                size=self.size,
                hands=hands,
                seed=self.seed * 10_000 + counter,
                **options,
            )
            result = Frame(time=round(counter * dt, 6), image=photo.image, note=note, played=len(game.moves))
            counter += 1
            previous = photo.image
            return result

        def repeat() -> Frame:
            nonlocal counter
            assert previous is not None
            result = Frame(time=round(counter * dt, 6), image=previous, note="repeat", played=len(game.moves))
            counter += 1
            return result

        def hand(column: float, reach: float, skin: str) -> list[Hand]:
            return [Hand(column, reach, skin, self.sleeve)]

        for _ in range(self.lead_frames):
            yield frame("steady")
        for index, column in enumerate(self.moves):
            player = game.current_player
            assert player is not None, "the game ended before the last move"
            skin = self.skins[index % len(self.skins)]
            landing = max(r for r in range(ROWS) if game.board[r][column] is None)
            yield frame("hand", hands=hand(column + 0.3, -0.6, skin))
            yield frame("hand", hands=hand(column + 0.1, 0.4, skin))
            if landing >= 2:
                falling = [list(row) for row in game.board]
                falling[landing - 2][column] = player
                yield frame("falling", hands=hand(column, 0.5, skin), board=falling)
            game.play(column)
            yield frame("hand", hands=hand(column - 0.2, -0.3, skin))  # leaving; the piece has landed
            for _ in range(4):
                yield frame("steady")
            if index % 3 == 2:
                yield repeat()  # a stuttering camera sends the same frame twice
            if index == 1:
                yield frame("flicker", lighting=Lighting(brightness=0.55))  # exposure dips for one frame
                yield frame("steady")
            if index == 3:
                top = next(r for r in range(ROWS) if game.board[r][column] is not None)
                yield frame("flicker", glare=[(top, column)])  # a reflection flashes over the last piece
                yield frame("steady")
            if self.resting_hand_after is not None and index == self.resting_hand_after:
                # A hand rests on the board, hiding the newest piece, for 1.6 seconds.
                top = next(r for r in range(ROWS) if game.board[r][column] is not None)
                for _ in range(8):
                    yield frame("resting hand", hands=hand(column, top + 0.4, self.skins[0]))
                for _ in range(4):
                    yield frame("steady")
        for _ in range(4):
            yield frame("steady")


def write_y4m(sequence: FrameSequence, path: str | Path) -> None:
    """Save the frames as an uncompressed Y4M video: Chrome and Edge can play one as a fake webcam.

    Large: about 0.5 MB per frame at 640 × 480.
    """
    width, height = sequence.size
    with open(path, "wb") as out:
        out.write(f"YUV4MPEG2 W{width} H{height} F{round(sequence.fps)}:1 Ip A1:1 C420jpeg\n".encode())
        for frame in sequence.frames():
            out.write(b"FRAME\n")
            out.write(cv2.cvtColor(frame.image, cv2.COLOR_BGR2YUV_I420).tobytes())


def write_webm(sequence: FrameSequence, path: str | Path) -> None:
    """Save the frames as a VP8 WebM video, one video frame per sequence frame.

    OpenCV prints a harmless warning ("tag 'VP80' is not supported ... webm")
    and then writes VP8, which every current browser plays.
    """
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"VP80"), sequence.fps, sequence.size)
    if not writer.isOpened():
        raise RuntimeError("OpenCV could not open a VP8 WebM writer.")
    try:
        for frame in sequence.frames():
            writer.write(frame.image)
    finally:
        writer.release()


# The demo recording offered in the UI: columns (as people number them)
# 4 7 6 6 6 7 7 2 7 1 5 3 5. Red wins on move 13 with a rising diagonal.
DEMO_MOVES: tuple[int, ...] = (3, 6, 5, 5, 5, 6, 6, 1, 6, 0, 4, 2, 4)
DEMO_SEQUENCE = FrameSequence(DEMO_MOVES, view="turned", lighting="warm", seed=4)
_demo_lock = threading.Lock()


@lru_cache(maxsize=1)
def _demo_webm() -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "demo.webm"
        write_webm(DEMO_SEQUENCE, path)
        return path.read_bytes()


def demo_webm() -> bytes:
    """The demo recording as WebM bytes. Made once per process (about 20 s), then reused."""
    with _demo_lock:
        return _demo_webm()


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


def main(argv: Sequence[str] | None = None) -> None:
    """Command line: write the demo game as a WebM recording, or as a Y4M fake-camera file."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="python -m connect_four_vision.synthetic",
        description="Write a SYNTHETIC recording of the demo game (13 moves, hands in the way).",
    )
    parser.add_argument("output", help="a .webm file (to upload) or a .y4m file (a fake webcam for Edge/Chrome)")
    args = parser.parse_args(argv)
    path = Path(args.output)
    if path.suffix.lower() == ".y4m":
        # Ten seconds of empty board first, to leave time to calibrate.
        camera = FrameSequence(DEMO_MOVES, size=(640, 480), lead_frames=50, seed=4)
        write_y4m(camera, path)
    elif path.suffix.lower() == ".webm":
        path.write_bytes(demo_webm())
    else:
        parser.error("the output must end in .webm or .y4m")
    print(f"Wrote {path} ({path.stat().st_size / 1e6:.1f} MB). It is computer-generated, not filmed.")


if __name__ == "__main__":
    main()
