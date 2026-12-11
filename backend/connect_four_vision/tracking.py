"""A live tracking session: fixed calibration + photo reading + the tracker.

The browser sends frames (from a webcam or a recording) one at a time. Each is
read with the same four corner points, chosen once when tracking starts
(*fixed calibration*), turned into hole labels and passed to
:class:`tracker.Tracker`. No web framework imports here; ``api.py`` wraps it.
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from . import vision
from .engine import Player
from .tracker import ObservedGrid, Segment, Tracker

Source = Literal["camera", "recording"]


@dataclass(frozen=True)
class Calibration:
    corners: tuple[tuple[float, float], ...]  # centres of the corner holes, clockwise from top-left
    width: int  # frame size the corners refer to
    height: int
    sample_points: tuple[tuple[float, float], ...]  # where each hole is sampled, row by row from the top


class NotTrackingError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Tracking has not started. Calibrate first.")


def make_calibration(corners: Sequence[Sequence[float]], width: int, height: int) -> Calibration:
    points = vision.sample_points(corners, (height, width))  # also checks the corners
    return Calibration(
        corners=tuple((float(x), float(y)) for x, y in corners),
        width=width,
        height=height,
        sample_points=tuple(points),
    )


class TrackingSession:
    """The one tracking session of this backend. Endpoints run in threads, hence the lock."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.tracker: Tracker | None = None
        self.calibration: Calibration | None = None
        self.source: Source = "camera"

    def start(self, corners: Sequence[Sequence[float]], width: int, height: int, source: Source) -> None:
        calibration = make_calibration(corners, width, height)
        with self._lock:
            self.tracker = Tracker()
            self.calibration = calibration
            self.source = source

    def recalibrate(self, corners: Sequence[Sequence[float]], width: int, height: int) -> None:
        calibration = make_calibration(corners, width, height)
        with self._lock:
            tracker = self._tracker()
            self.calibration = calibration
            tracker.recalibrated()

    def frame(self, image_data: str, time: float) -> bool:
        """Read one frame and show it to the tracker. False if it was skipped (paused or repeated)."""
        with self._lock:
            tracker = self._tracker()
            calibration = self.calibration
            assert calibration is not None
            if tracker.status.value == "paused":
                return False
        # Reading the image is the slow part: do it outside the lock.
        key = hashlib.sha1(image_data.encode("ascii", "replace")).hexdigest()
        image = vision.decode_image(image_data)
        height, width = image.shape[:2]
        if (width, height) != (calibration.width, calibration.height):
            raise vision.VisionError(
                f"This frame is {width}×{height}, but the calibration was made on "
                f"{calibration.width}×{calibration.height} frames. Recalibrate."
            )
        labels = vision.tracking_labels(vision.read_board(image, calibration.corners))
        with self._lock:
            if self.tracker is not tracker or self.calibration is not calibration:
                return False  # restarted or recalibrated while this frame was being read
            return tracker.observe(labels, time, key)

    def pause(self) -> None:
        with self._lock:
            self._tracker().pause()

    def resume(self) -> None:
        with self._lock:
            self._tracker().resume()

    def resync(self, board: Sequence[Sequence[Player | None]], to_move: Player | None) -> Segment:
        with self._lock:
            return self._tracker().resync(board, to_move)

    def snapshot(self) -> tuple[Tracker | None, Calibration | None, Source]:
        """The tracker and calibration, for building a response. Call under no lock."""
        with self._lock:
            return self.tracker, self.calibration, self.source

    @property
    def lock(self) -> threading.Lock:
        return self._lock

    def _tracker(self) -> Tracker:
        if self.tracker is None:
            raise NotTrackingError()
        return self.tracker


def observed_labels(grid: ObservedGrid | None) -> list[list[str]] | None:
    """Observation labels as the API spells them: red, yellow, empty or uncertain."""
    if grid is None:
        return None
    return [
        [cell.value if isinstance(cell, Player) else "empty" if cell is None else "uncertain" for cell in row]
        for row in grid
    ]
