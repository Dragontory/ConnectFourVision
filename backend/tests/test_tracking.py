"""Live tracking end to end: SYNTHETIC frames -> photo reading -> tracker.

Every frame here is drawn by connect_four_vision/synthetic.py (hands, falling
pieces, flicker, repeated frames). None comes from a real camera.
"""

import hashlib

import cv2
import pytest

from connect_four_vision import synthetic, vision
from connect_four_vision.engine import Player
from connect_four_vision.synthetic import FrameSequence
from connect_four_vision.tracker import Tracker, TrackStatus


# Every test here reads computer-generated images (see synthetic.py), never a real board.
pytestmark = pytest.mark.synthetic

def track(frames, corners, tracker: Tracker | None = None) -> Tracker:
    tracker = tracker or Tracker()
    for frame in frames:
        labels = vision.tracking_labels(vision.read_board(frame.image, corners))
        tracker.observe(labels, frame.time, hashlib.sha1(frame.image.tobytes()).hexdigest())
    return tracker


def recorded(tracker: Tracker) -> list[list[int]]:
    return [[move.column for move in segment.game.moves] for segment in tracker.segments]


def test_the_demo_recording_reconstructs_the_moves_exactly_once(tmp_path):
    """Decode the actual demo video (VP8 WebM), as a user would upload it."""
    path = tmp_path / "demo.webm"
    path.write_bytes(synthetic.demo_webm())
    capture = cv2.VideoCapture(str(path))
    sequence = synthetic.DEMO_SEQUENCE
    corners = sequence.corners
    tracker = Tracker()
    index = 0
    while True:
        ok, image = capture.read()
        if not ok:
            break
        labels = vision.tracking_labels(vision.read_board(image, corners))
        tracker.observe(labels, index / sequence.fps)
        index += 1
    capture.release()
    assert index == sum(1 for _ in sequence.frames())
    assert recorded(tracker) == [list(synthetic.DEMO_MOVES)]
    times = tracker.segments[0].times
    assert times == sorted(times) and len(set(times)) == len(times)
    assert tracker.status is TrackStatus.GAME_OVER
    assert tracker.game.winner is Player.RED


SHORT_GAME = (3, 3, 4, 2, 2, 5)


@pytest.mark.parametrize(
    "options",
    [
        {"view": "front", "lighting": "dim", "skins": ("dark",)},
        {"view": "low", "lighting": "side", "sleeve": (40, 40, 200)},  # a red sleeve
        {"view": "rotated", "lighting": "cool", "sleeve": (40, 200, 235)},  # a yellow sleeve
    ],
    ids=["dim-dark-hands", "red-sleeve", "yellow-sleeve"],
)
def test_hands_flicker_and_repeats_never_add_moves(options):
    sequence = FrameSequence(SHORT_GAME, size=(640, 480), seed=2, **options)
    tracker = track(sequence.frames(), sequence.corners)
    assert recorded(tracker) == [list(SHORT_GAME)]
    assert tracker.repeated >= 1  # the stuttered frame was skipped
    assert tracker.status is TrackStatus.TRACKING


def test_a_resting_hand_pauses_and_then_tracking_resumes():
    sequence = FrameSequence(SHORT_GAME, size=(640, 480), seed=3, resting_hand_after=2)
    statuses = []
    tracker = Tracker()
    corners = sequence.corners
    for frame in sequence.frames():
        track([frame], corners, tracker)
        statuses.append((frame.note, tracker.status))
    resting = {status for note, status in statuses if note == "resting hand"}
    assert resting & {TrackStatus.OBSTRUCTED, TrackStatus.OUT_OF_SYNC}  # noticed, not recorded
    assert recorded(tracker) == [list(SHORT_GAME)]  # and every move after it was still recorded


def test_missed_moves_are_reported_and_resynced_never_guessed():
    sequence = FrameSequence(SHORT_GAME, size=(640, 480), seed=5, resting_hand_after=None)
    frames = list(sequence.frames())
    corners = sequence.corners
    # The camera is off while moves 2, 3 and 4 are played.
    before = [f for f in frames if f.played <= 1]
    after = [f for f in frames if f.played >= 4]
    tracker = track(before, corners)
    assert recorded(tracker) == [[3]]
    tracker = track(after[:8], corners, tracker)
    assert tracker.status is TrackStatus.OUT_OF_SYNC
    assert "3 new pieces appeared at once" in tracker.message
    assert recorded(tracker) == [[3]]  # nothing guessed

    # The user confirms the position the camera now sees (offered as tracker.steady).
    board = [[cell if cell != "uncertain" else None for cell in row] for row in tracker.steady]
    segment = tracker.resync(board)
    assert segment.index == 2 and "3 piece(s) appeared without being seen" in segment.note
    track(after[8:], corners, tracker)
    assert recorded(tracker) == [[3], [2, 5]]  # moves 5 and 6, in a new segment


def test_y4m_fake_camera_files_have_one_raw_frame_per_sequence_frame(tmp_path):
    sequence = FrameSequence((3,), size=(160, 120), resting_hand_after=None, lead_frames=2)
    path = tmp_path / "camera.y4m"
    synthetic.write_y4m(sequence, path)
    data = path.read_bytes()
    header, _, body = data.partition(b"\n")
    assert header == b"YUV4MPEG2 W160 H120 F5:1 Ip A1:1 C420jpeg"
    frame_bytes = len(b"FRAME\n") + 160 * 120 * 3 // 2
    assert len(body) == frame_bytes * sum(1 for _ in sequence.frames())


def test_the_command_line_refuses_other_formats(capsys):
    with pytest.raises(SystemExit):
        synthetic.main(["demo.mp4"])
    assert "must end in .webm or .y4m" in capsys.readouterr().err
