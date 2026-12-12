import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import { api } from "../api";
import { captureFrame, formatTime, frameSize, seekTo, sleep, type FrameSize } from "../frames";
import type { LoadedPhoto } from "../photo";
import type { CellLabel, GameState, PhotoReading, Point, SessionState, TrackState } from "../types";
import { Board } from "./Board";
import { BoardEditor, fromLabel, type EditorCell } from "./BoardEditor";
import { CORNER_NAMES, CornerOrderDiagram, CornerPicker } from "./CornerPicker";
import { PositionReview, usePositionReview } from "./PositionReview";
import { MoveList } from "./MoveList";

type Source =
  | { kind: "camera"; stream: MediaStream | null } // null while the camera is turned off
  | { kind: "recording"; url: string; name: string; synthetic: boolean; blob: Blob };

const CAMERA: MediaStreamConstraints = { video: { width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false };

/**
 * Why the camera is off, and what to restore when it comes back. "away": this tab was left (or the
 * browser tab hidden), so it comes back by itself; "user": it stays off until turned on again.
 */
interface CameraOff {
  reason: "away" | "user";
  wasRunning: boolean;
  since: number; // performance.now(): the time off is left out of move times and the kept video
}

/** The video a tracked game's move times refer to, handed to the replay. */
export interface TrackedVideo {
  blob: Blob;
  name: string;
  synthetic: boolean;
  /** Recorded from the camera in this tab, so it exists nowhere else: offer to save it. */
  recorded: boolean;
}

// Camera video kept for the replay: VP8 is quick to encode on a laptop CPU. It is recorded from a
// canvas the camera is copied onto, so that one video can pause while the camera is off and carry on
// from a new camera stream when it is turned on again.
const RECORDING_TYPES = ["video/webm;codecs=vp8", "video/webm"];
const RECORDING_BITS_PER_SECOND = 1_000_000; // about 7.5 MB a minute
const RECORDING_FPS = 30;
const canRecord = typeof MediaRecorder !== "undefined";

function recordingName(started: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `camera-${started.getFullYear()}-${pad(started.getMonth() + 1)}-${pad(started.getDate())}-${pad(started.getHours())}${pad(started.getMinutes())}.webm`;
}

const FRAME_INTERVAL_MS = 200; // camera: at most 5 frames a second
const RECORDING_STEP = 0.2; // recording: analyse one frame every 0.2 s of video
const OUT_OF_SYNC_PAUSE_SECONDS = 2; // recording: pause when the view disagrees this long

const STATUS_LABELS: Record<TrackState["status"], string> = {
  idle: "Not tracking",
  waiting: "Waiting",
  tracking: "Tracking",
  obstructed: "View blocked",
  out_of_sync: "Out of sync",
  paused: "Paused",
  game_over: "Game over",
};

const EMPTY_GAME: GameState = {
  rows: 6,
  columns: 7,
  board: Array.from({ length: 6 }, () => Array(7).fill(null)),
  moves: [],
  current_player: null,
  status: "in_progress",
  winner: null,
  winning_cells: [],
  legal_columns: [],
  origin: "tracked",
  start_board: Array.from({ length: 6 }, () => Array(7).fill(null)),
  first_move_number: 1,
};

const errorText = (error: unknown) => (error instanceof Error ? error.message : String(error));

function cameraError(error: unknown): string {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return (
      "The browser was not allowed to use the camera. Click the camera icon at the right of the address bar, " +
      "choose Allow, and try again. On Windows, also check Settings → Privacy & security → Camera."
    );
  if (name === "NotFoundError" || name === "OverconstrainedError")
    return "No camera was found. Connect one, or try the demo recording instead.";
  if (name === "NotReadableError")
    return "The camera is in use by another app (Camera, Teams, Zoom…). Close it and try again.";
  return `The camera could not be opened: ${errorText(error)}`;
}

const labelsToCells = (labels: CellLabel[][]): EditorCell[][] => labels.map((row) => row.map(fromLabel));

interface TrackViewProps {
  /** False while another tab is shown: the camera is turned off meanwhile, and on again on return. */
  active: boolean;
  /** The tracked game, loaded into the replay, with its video when there is one. */
  onOpenInPlay: (game: SessionState, video: TrackedVideo | null) => void;
}

export function TrackView({ active, onOpenInPlay }: TrackViewProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [source, setSource] = useState<Source | null>(null);
  const sourceRef = useRef<Source | null>(null);
  sourceRef.current = source;
  // Camera video kept for the replay (in this tab only).
  const [keepVideo, setKeepVideo] = useState(canRecord);
  const recorder = useRef<MediaRecorder | null>(null);
  const recorded = useRef<{ chunks: Blob[]; started: Date }>({ chunks: [], started: new Date() });
  const recordCanvas = useRef<HTMLCanvasElement | null>(null);
  const drawId = useRef(0);
  const [videoReady, setVideoReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  // The camera is on only while this tab is on screen, or until you turn it off.
  const [pageVisible, setPageVisible] = useState(() => document.visibilityState !== "hidden");
  const onScreen = active && pageVisible;
  const onScreenRef = useRef(onScreen);
  onScreenRef.current = onScreen;
  const cameraOff = useRef<CameraOff | null>(null);
  const cameraBack = useRef<CameraOff | null>(null); // turned on again; settled once its picture arrives
  const turningOn = useRef(false);
  const [cameraBusy, setCameraBusy] = useState(false);
  const [cameraNote, setCameraNote] = useState<string | null>(null);

  // Calibration: corners clicked on a still frame.
  const [calibrating, setCalibrating] = useState(false);
  const [still, setStill] = useState<LoadedPhoto | null>(null);
  const [size, setSize] = useState<FrameSize | null>(null);
  const [corners, setCorners] = useState<Point[]>([]);
  const [placed, setPlaced] = useState<Point[]>([]);
  const [preview, setPreview] = useState<PhotoReading | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [stillTime, setStillTime] = useState(0); // recording: which frame to calibrate on

  // Tracking.
  const [track, setTrack] = useState<TrackState | null>(null);
  const [running, setRunning] = useState(false);
  const [finished, setFinished] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [progress, setProgress] = useState({ time: 0, duration: 0 });
  const runningRef = useRef(false);
  runningRef.current = running;
  const loopId = useRef(0);
  const clock = useRef(0); // camera: performance.now() when tracking started, moved on by the time the camera was off
  const nextIndex = useRef(0); // recording: index of the next frame to analyse
  const sizeRef = useRef<FrameSize | null>(null);
  sizeRef.current = size;

  // Resync panel.
  const [resyncBase, setResyncBase] = useState<EditorCell[][] | null>(null);
  const [resyncEdits, setResyncEdits] = useState<ReadonlyMap<string, EditorCell>>(new Map());
  const [resyncError, setResyncError] = useState<string | null>(null);
  const resyncCells = useMemo(
    () =>
      resyncBase?.map((line, row) =>
        line.map((value, column) => resyncEdits.get(`${row},${column}`) ?? value),
      ) ?? null,
    [resyncBase, resyncEdits],
  );
  const review = usePositionReview(resyncCells);

  const tracking = track?.active === true && !calibrating;
  const isCamera = source?.kind === "camera";
  const cameraOn = source?.kind === "camera" && source.stream !== null;
  const trackRef = useRef(track);
  trackRef.current = track;

  // ---------------------------------------------------------- sources

  const stopLoop = useCallback(() => {
    loopId.current++;
    setRunning(false);
  }, []);

  const stopDrawing = useCallback(() => {
    drawId.current++;
  }, []);

  /** Copy the camera picture onto the recorded canvas, up to RECORDING_FPS times a second. */
  const startDrawing = useCallback(() => {
    const id = ++drawId.current;
    let last = -Infinity;
    const draw = (now: number) => {
      if (drawId.current !== id) return;
      const video = videoRef.current;
      const canvas = recordCanvas.current;
      if (!video || !canvas) return;
      if (now - last >= 1000 / RECORDING_FPS - 4 && video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) {
        canvas.getContext("2d")?.drawImage(video, 0, 0, canvas.width, canvas.height);
        last = now;
      }
      requestAnimationFrame(draw);
    };
    requestAnimationFrame(draw);
  }, []);

  const stopRecorder = useCallback(() => {
    stopDrawing();
    if (recorder.current && recorder.current.state !== "inactive") recorder.current.stop();
    recorder.current = null;
    recordCanvas.current = null;
    recorded.current = { chunks: [], started: new Date() };
  }, [stopDrawing]);

  const startRecorder = () => {
    stopRecorder();
    const video = videoRef.current;
    if (!canRecord || !keepVideo || !video) return;
    const mimeType = RECORDING_TYPES.find((type) => MediaRecorder.isTypeSupported(type));
    try {
      const canvas = document.createElement("canvas");
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      const next = new MediaRecorder(canvas.captureStream(RECORDING_FPS), {
        mimeType,
        videoBitsPerSecond: RECORDING_BITS_PER_SECOND,
      });
      const store = { chunks: [] as Blob[], started: new Date() };
      next.ondataavailable = (event) => {
        if (event.data.size > 0) store.chunks.push(event.data);
      };
      recordCanvas.current = canvas;
      next.start(1000);
      recorder.current = next;
      recorded.current = store;
      startDrawing();
    } catch {
      recordCanvas.current = null;
      setNotice("This browser can't record the camera, so the replay will have no video. Tracking works as usual.");
    }
  };

  /** The video the move times refer to, or null when none was kept. */
  const keptVideo = async (): Promise<TrackedVideo | null> => {
    const current = sourceRef.current;
    if (current?.kind === "recording")
      return { blob: current.blob, name: current.name, synthetic: current.synthetic, recorded: false };
    const active = recorder.current;
    if (!active) return null;
    if (active.state !== "inactive") {
      await new Promise<void>((resolve) => {
        active.addEventListener("dataavailable", () => resolve(), { once: true });
        active.requestData(); // everything recorded so far; recording carries on
      });
    }
    const { chunks, started } = recorded.current;
    if (chunks.length === 0) return null;
    return {
      blob: new Blob(chunks, { type: active.mimeType || "video/webm" }),
      name: recordingName(started),
      synthetic: false,
      recorded: true,
    };
  };

  const closeSource = useCallback(() => {
    stopLoop();
    stopRecorder();
    const current = sourceRef.current;
    if (current?.kind === "camera") current.stream?.getTracks().forEach((t) => t.stop());
    if (current?.kind === "recording") URL.revokeObjectURL(current.url);
    sourceRef.current = null;
    cameraOff.current = null;
    cameraBack.current = null;
    setSource(null);
    setVideoReady(false);
    setCameraNote(null);
    setTrack(null);
    setStill(null);
    setCalibrating(false);
    setResyncBase(null);
    setFinished(false);
    setNotice(null);
  }, [stopLoop, stopRecorder]);

  const chooseSource = (next: Source) => {
    closeSource();
    setError(null);
    sourceRef.current = next;
    setSource(next);
    setCalibrating(true);
    setCorners([]);
    setPlaced([]);
    setPreview(null);
    setStillTime(0);
    nextIndex.current = 0;
  };

  const openCamera = async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Camera access needs a secure page: open the app at http://localhost:5173 (not an IP address).");
      return;
    }
    setBusy("Waiting for camera permission…");
    setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia(CAMERA);
      chooseSource({ kind: "camera", stream });
      if (!onScreenRef.current) void turnCameraOff("away"); // the tab was left while the browser asked
    } catch (caught) {
      setError(cameraError(caught));
    } finally {
      setBusy(null);
    }
  };

  const onFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file)
      chooseSource({ kind: "recording", url: URL.createObjectURL(file), name: file.name, synthetic: false, blob: file });
  };

  const openDemo = async () => {
    setBusy("Preparing the demo recording (under a minute the first time)…");
    setError(null);
    try {
      const blob = await api.demoVideo();
      chooseSource({ kind: "recording", url: URL.createObjectURL(blob), name: "demo recording", synthetic: true, blob });
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(null);
    }
  };

  // Connect the source to the video element.
  useEffect(() => {
    const video = videoRef.current;
    if (!video || !source) return;
    setVideoReady(false);
    const ready = () => {
      setVideoReady(true);
      setProgress({ time: 0, duration: Number.isFinite(video.duration) ? video.duration : 0 });
    };
    const failed = () =>
      setError("This browser can't play that video. Use MP4 (H.264) or WebM, or try the demo recording.");
    if (source.kind === "camera" && !source.stream) {
      video.srcObject = null; // the camera is off
      return;
    }
    video.addEventListener("loadeddata", ready, { once: true });
    video.addEventListener("error", failed, { once: true });
    if (source.kind === "camera") {
      video.srcObject = source.stream;
      void video.play().catch(() => undefined);
    } else {
      video.srcObject = null;
      video.src = source.url;
      video.load();
    }
    return () => {
      video.removeEventListener("loadeddata", ready);
      video.removeEventListener("error", failed);
    };
  }, [source]);

  useEffect(() => () => closeSource(), [closeSource]); // stop the camera when leaving the page

  // ------------------------------------------------------- calibration

  const takeStill = useCallback(async () => {
    const video = videoRef.current;
    if (!video || !source) return;
    if (source.kind === "recording") await seekTo(video, stillTime);
    const frame = frameSize(video);
    setSize(frame);
    setStill({
      dataUrl: captureFrame(video, frame),
      width: frame.width,
      height: frame.height,
      name: "frame",
      synthetic: source.kind === "recording" && source.synthetic,
    });
  }, [source, stillTime]);

  // Recordings: show the chosen frame as soon as the video can be read.
  useEffect(() => {
    if (calibrating && videoReady && source?.kind === "recording") void takeStill().catch((e) => setError(errorText(e)));
  }, [calibrating, videoReady, source, takeStill]);

  const changeCorners = (next: Point[], done: boolean) => {
    setCorners(next);
    if (done) setPlaced(next);
  };

  // Preview what the corners read on the still, so the user can check the dots sit in the holes.
  const placedKey = placed.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  useEffect(() => {
    setPreview(null);
    setPreviewError(null);
    if (!still || placed.length !== 4) return;
    const controller = new AbortController();
    api.readPhoto(still.dataUrl, placed, controller.signal).then(
      (result) => !controller.signal.aborted && setPreview(result),
      (caught: unknown) => !controller.signal.aborted && setPreviewError(errorText(caught)),
    );
    return () => controller.abort();
    // `placed` is described by placedKey.
  }, [still, placedKey]);

  const startRecognition = async () => {
    if (!size || placed.length !== 4 || !source) return;
    setError(null);
    try {
      if (track?.active) {
        let state = await api.recalibrate(placed, size.width, size.height);
        // The camera's frames are read again from here on, so a pause (say, for the camera being off) ends.
        if (source.kind === "camera" && state.status === "paused") state = await api.resumeTracking();
        setTrack(state);
      } else {
        setTrack(await api.startTracking(placed, size.width, size.height, source.kind));
        clock.current = performance.now(); // move times count from here; so does the kept video
        if (source.kind === "camera") startRecorder();
        nextIndex.current = 0;
        setFinished(false);
      }
      setCalibrating(false);
      setStill(null);
      if (source.kind === "camera") void runCamera();
      else void runRecording();
    } catch (caught) {
      setError(errorText(caught));
    }
  };

  const recalibrate = async () => {
    const wasRecording = source?.kind === "recording";
    stopLoop();
    setCorners(track?.calibration?.corners ?? []);
    setPlaced(track?.calibration?.corners ?? []);
    if (wasRecording && videoRef.current) setStillTime(videoRef.current.currentTime);
    setCalibrating(true);
    if (!wasRecording) await takeStill();
  };

  // --------------------------------------------------------- frame loops

  const runCamera = async () => {
    const id = ++loopId.current;
    setRunning(true);
    try {
      while (loopId.current === id) {
        const started = performance.now();
        const video = videoRef.current;
        const frame = sizeRef.current;
        if (!video || !frame) break;
        const state = await api.trackFrame(captureFrame(video, frame), (started - clock.current) / 1000);
        if (loopId.current !== id) break;
        setTrack(state);
        const wait = FRAME_INTERVAL_MS - (performance.now() - started);
        if (wait > 0) await sleep(wait);
      }
    } catch (caught) {
      if (loopId.current === id) setError(errorText(caught));
    } finally {
      if (loopId.current === id) setRunning(false);
    }
  };

  const runRecording = async () => {
    const id = ++loopId.current;
    setRunning(true);
    setNotice(null);
    try {
      while (loopId.current === id) {
        const video = videoRef.current;
        const frame = sizeRef.current;
        if (!video || !frame) break;
        const time = (nextIndex.current + 0.5) * RECORDING_STEP; // the middle of each 0.2 s step
        if (time >= video.duration) {
          setFinished(true);
          break;
        }
        await seekTo(video, time);
        if (loopId.current !== id) break;
        const state = await api.trackFrame(captureFrame(video, frame), time);
        if (loopId.current !== id) break;
        nextIndex.current += 1;
        setTrack(state);
        setProgress({ time, duration: video.duration });
        if (state.status === "out_of_sync" && state.out_of_sync_seconds >= OUT_OF_SYNC_PAUSE_SECONDS) {
          setNotice(
            "Analysis paused: the board has disagreed with the recorded game for 2 seconds. " +
              "Check the frame, then resync or continue.",
          );
          break;
        }
      }
    } catch (caught) {
      if (loopId.current === id) setError(errorText(caught));
    } finally {
      if (loopId.current === id) setRunning(false);
    }
  };

  const pause = async () => {
    stopLoop();
    if (!isCamera) return;
    try {
      setTrack(await api.pauseTracking());
    } catch (caught) {
      setError(errorText(caught));
    }
  };

  const resume = async () => {
    setError(null);
    if (isCamera) {
      try {
        setTrack(await api.resumeTracking());
      } catch (caught) {
        setError(errorText(caught));
        return;
      }
      void runCamera();
    } else {
      void runRecording();
    }
  };

  // ------------------------------------------------------- camera on/off

  /** Release the camera (its light goes off). Tracking pauses; the kept video pauses with it. */
  const turnCameraOff = useCallback(
    async (reason: CameraOff["reason"]) => {
      const current = sourceRef.current;
      if (current?.kind !== "camera" || !current.stream) return;
      // Turned off again before the camera's picture came back: that earlier time off carries on.
      const back = cameraBack.current;
      cameraBack.current = null;
      const wasRunning = back?.wasRunning ?? runningRef.current;
      stopLoop();
      stopDrawing();
      if (recorder.current?.state === "recording") recorder.current.pause();
      current.stream.getTracks().forEach((t) => t.stop());
      cameraOff.current = { reason, wasRunning, since: back?.since ?? performance.now() };
      const off: Source = { kind: "camera", stream: null };
      sourceRef.current = off;
      setSource(off);
      setVideoReady(false);
      setCameraNote(null);
      if (wasRunning && trackRef.current?.active && trackRef.current.status !== "paused") {
        try {
          setTrack(await api.pauseTracking());
        } catch (caught) {
          setError(errorText(caught));
        }
      }
    },
    [stopLoop, stopDrawing],
  );

  const turnCameraOn = async () => {
    const off = cameraOff.current;
    if (!off || turningOn.current) return;
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Camera access needs a secure page: open the app at http://localhost:5173 (not an IP address).");
      return;
    }
    turningOn.current = true;
    setCameraBusy(true);
    setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia(CAMERA);
      if (cameraOff.current !== off || sourceRef.current?.kind !== "camera") {
        stream.getTracks().forEach((t) => t.stop()); // the source was closed meanwhile
        return;
      }
      if (!onScreenRef.current) {
        stream.getTracks().forEach((t) => t.stop()); // the tab was left meanwhile: turn on when back
        off.reason = "away";
        return;
      }
      cameraOff.current = null;
      cameraBack.current = off;
      const next: Source = { kind: "camera", stream };
      sourceRef.current = next;
      setSource(next);
    } catch (caught) {
      setError(cameraError(caught));
    } finally {
      turningOn.current = false;
      setCameraBusy(false);
    }
  };

  // Once the camera's picture is back: carry on where it left off.
  useEffect(() => {
    const back = cameraBack.current;
    const video = videoRef.current;
    if (!back || !videoReady || !video || source?.kind !== "camera" || !source.stream) return;
    cameraBack.current = null;
    // Leave the time off out of move times, as it is left out of the kept video.
    clock.current += performance.now() - back.since;
    if (recorder.current?.state === "paused") {
      recorder.current.resume();
      startDrawing();
    }
    // The corners only fit a picture of the same shape (another camera may have been picked).
    const calibrated = sizeRef.current;
    const now = frameSize(video);
    const reshaped = calibrated !== null && Math.abs(now.width / now.height - calibrated.width / calibrated.height) > 0.01;
    if (reshaped && (still !== null || trackRef.current?.active)) {
      setCameraNote("The camera came back with a picture of a different shape, so click the four corners again.");
      if (trackRef.current?.active) void recalibrate();
      else void takeStill();
      setCorners([]); // after recalibrate(), which offers the old corners
      setPlaced([]);
      return;
    }
    if (back.wasRunning) void resume();
    // Runs when the new camera picture is ready.
  }, [videoReady, source]);

  // The camera is on only while this tab is on screen: leaving it (or hiding the browser tab) turns
  // the camera off, and coming back turns it on again unless you turned it off yourself.
  useEffect(() => {
    const changed = () => setPageVisible(document.visibilityState !== "hidden");
    document.addEventListener("visibilitychange", changed);
    return () => document.removeEventListener("visibilitychange", changed);
  }, []);

  useEffect(() => {
    if (!onScreen) void turnCameraOff("away");
    else if (cameraOff.current?.reason === "away") void turnCameraOn();
    // Only going off or on screen matters here.
  }, [onScreen]);

  // ------------------------------------------------------------- resync

  const openResync = () => {
    if (!track?.proposal) return;
    if (!isCamera) stopLoop();
    setResyncBase(labelsToCells(track.proposal));
    setResyncEdits(new Map());
    setResyncError(null);
  };

  const refreshResync = () => {
    if (track?.proposal) setResyncBase(labelsToCells(track.proposal));
  };

  const editResync = (row: number, column: number, value: EditorCell) => {
    const next = new Map(resyncEdits);
    if (resyncBase && resyncBase[row][column] === value) next.delete(`${row},${column}`);
    else next.set(`${row},${column}`, value);
    setResyncEdits(next);
  };

  const confirmResync = async () => {
    if (!review.board) return;
    try {
      setTrack(await api.resync(review.board, review.chosenToMove));
      setResyncBase(null);
      setNotice(null);
      if (!isCamera && !finished) void runRecording();
    } catch (caught) {
      setResyncError(errorText(caught));
    }
  };

  const openInPlay = async () => {
    try {
      const video = await keptVideo();
      const state = await api.fromTracking(video && { name: video.name, synthetic: video.synthetic });
      onOpenInPlay(state, video);
    } catch (caught) {
      setError(errorText(caught));
    }
  };

  // --------------------------------------------------------------- view

  const status = track?.status ?? "idle";
  const hasSegments = (track?.segments.length ?? 0) > 0;
  const resyncLabel = hasSegments ? "Resync…" : "Start from this position…";
  const winning = new Set(review.position?.winning_cells.map(([r, c]) => `${r},${c}`) ?? []);

  return (
    <div className="track">
      {!source && (
        <section className="import__step">
          <h2>Choose what to watch</h2>
          <div className="controls">
            <button type="button" onClick={() => void openCamera()} disabled={busy !== null}>
              Use camera
            </button>
            <button type="button" onClick={() => fileInput.current?.click()} disabled={busy !== null}>
              Upload recording…
            </button>
            <button type="button" onClick={() => void openDemo()} disabled={busy !== null}>
              Use demo recording
            </button>
            <input ref={fileInput} type="file" accept="video/*" hidden onChange={onFile} />
          </div>
          {canRecord && (
            <label className="keep-video">
              <input type="checkbox" checked={keepVideo} onChange={(event) => setKeepVideo(event.target.checked)} />
              Keep the camera video for the replay. It stays in this browser tab (about 7.5 MB a minute) until you save
              it from the Play tab; nothing is uploaded.
            </label>
          )}
          <p className="hint">
            Point the camera at the front of the board and keep it still: the corners you click are used
            for every frame. The picture stays on this computer; frames go only to the local backend. The
            demo recording is computer-generated and needs no camera.
          </p>
          {busy && <p className="coach__note coach__note--busy">{busy}</p>}
        </section>
      )}

      {error && (
        <p className="inline-error" role="alert">
          {error}
        </p>
      )}

      {source && (
        <div className="track__layout">
          <section className="track__camera">
            <div className="track__header">
              <strong>{source.kind === "camera" ? (cameraOn ? "Camera" : "Camera (off)") : source.name}</strong>
              <span className="track__header-actions">
                {source.kind === "camera" && (
                  <button
                    type="button"
                    className="link-button"
                    onClick={() => void (cameraOn ? turnCameraOff("user") : turnCameraOn())}
                    disabled={cameraBusy}
                  >
                    {cameraOn ? "Turn camera off" : "Turn camera on"}
                  </button>
                )}
                <button type="button" className="link-button" onClick={closeSource}>
                  Change source
                </button>
              </span>
            </div>
            {source.kind === "camera" && !cameraOn && (
              <div className="camera-off" role="status">
                <p>
                  <strong>The camera is off.</strong>{" "}
                  {track?.active
                    ? "Tracking is paused until it is back. The game so far and the corners are kept; moves made meanwhile are checked when it comes back."
                    : still
                      ? "The still and the corners you clicked are kept."
                      : ""}
                </p>
                <p className="hint">
                  It turns off whenever you leave this tab and comes back on when you return, unless you turned it off
                  yourself.
                </p>
                <button type="button" className="primary" onClick={() => void turnCameraOn()} disabled={cameraBusy}>
                  {cameraBusy ? "Turning the camera on…" : "Turn camera on"}
                </button>
              </div>
            )}
            {cameraNote && <p className="track__notice">{cameraNote}</p>}
            {source.kind === "recording" && source.synthetic && (
              <p className="synthetic-note">
                This recording is <strong>computer-generated</strong>, not filmed with a real board.
              </p>
            )}
            {/* Kept rendered (just invisible) behind a still, so a recording can still be read. */}
            <div
              className={`video-frame${calibrating && still !== null ? " video-frame--behind" : isCamera && !cameraOn ? " video-frame--off" : ""}`}
            >
              <video ref={videoRef} muted playsInline aria-label={source.kind === "camera" ? "Camera picture" : "Recording"} />
              {tracking && track?.calibration && (
                <svg
                  className="video-overlay"
                  viewBox={`0 0 ${track.calibration.width} ${track.calibration.height}`}
                  aria-hidden="true"
                >
                  <polygon
                    points={track.calibration.corners.map(([x, y]) => `${x},${y}`).join(" ")}
                    className="corner-picker__outline"
                    strokeWidth={track.calibration.width / 400}
                    fill="none"
                  />
                  {track.calibration.sample_points.map(([x, y], index) => {
                    const label = track.observation?.[Math.floor(index / 7)][index % 7] ?? "empty";
                    return (
                      <circle
                        key={index}
                        cx={x}
                        cy={y}
                        r={track.calibration!.width / 160}
                        className={`sample-dot sample-dot--${label} video-overlay__dot`}
                        strokeWidth={track.calibration!.width / 700}
                      />
                    );
                  })}
                </svg>
              )}
            </div>
            {source.kind === "recording" && tracking && (
              <div className="track__progress">
                <progress max={progress.duration || 1} value={progress.time} />
                <span>
                  {formatTime(progress.time)} / {formatTime(progress.duration)}
                  {finished ? " · finished" : running ? " · analysing" : ""}
                </span>
              </div>
            )}

            {calibrating && (
              <div className="track__calibrate">
                <h2>{track?.active ? "Recalibrate" : "Calibrate"}: click the centres of the four corner holes</h2>
                <div className="corner-help">
                  <CornerOrderDiagram />
                  <div>
                    <p>
                      Clockwise as the board stands: <strong>1</strong> top-left, <strong>2</strong> top-right,{" "}
                      <strong>3</strong> bottom-right, <strong>4</strong> bottom-left. The same corners are used for
                      every frame, so the camera and the board must not move afterwards.
                    </p>
                    <p className="corner-help__next" aria-live="polite">
                      {!still
                        ? "First take a still picture."
                        : corners.length < 4
                          ? `Next: corner ${corners.length + 1}, the ${CORNER_NAMES[corners.length]} hole.`
                          : "Check that every dot sits inside its hole. Drag a marker to fine-tune."}
                    </p>
                    <div className="controls">
                      {source.kind === "camera" && (
                        <button type="button" onClick={() => void takeStill()} disabled={!videoReady}>
                          {still ? "Retake still" : "Take a still"}
                        </button>
                      )}
                      <button type="button" onClick={() => changeCorners([], true)} disabled={corners.length === 0}>
                        Reset corners
                      </button>
                      <button
                        type="button"
                        className="primary"
                        onClick={() => void startRecognition()}
                        disabled={placed.length !== 4 || preview === null || (isCamera && !cameraOn)}
                      >
                        {track?.active ? "Use these corners" : "Start tracking"}
                      </button>
                    </div>
                  </div>
                </div>
                {source.kind === "recording" && videoReady && (
                  <label className="still-time">
                    Frame to calibrate on: {formatTime(stillTime)}
                    <input
                      type="range"
                      min={0}
                      max={Math.max(0, progress.duration - 0.05)}
                      step={0.1}
                      value={stillTime}
                      onChange={(event) => setStillTime(Number(event.target.value))}
                    />
                  </label>
                )}
                {still && (
                  <CornerPicker
                    photo={still}
                    corners={corners}
                    onChange={changeCorners}
                    cells={preview?.cells ?? null}
                    focus={null}
                    onFocusCell={() => undefined}
                  />
                )}
                {previewError && (
                  <p className="inline-error" role="alert">
                    {previewError}
                  </p>
                )}
              </div>
            )}
          </section>

          {track?.active && (
            <aside className="track__panel">
              <div className={`track-status track-status--${isCamera && !cameraOn ? "paused" : status}`} aria-live="polite">
                <strong>{isCamera && !cameraOn ? "Camera off" : STATUS_LABELS[status]}</strong>
                <span>
                  {isCamera && !cameraOn ? "Tracking is paused while the camera is off. Turn it on to carry on." : track.message}
                </span>
                {status === "out_of_sync" && resyncBase === null && (
                  <button type="button" onClick={openResync} disabled={!track.proposal}>
                    {resyncLabel}
                  </button>
                )}
              </div>
              {notice && <p className="track__notice">{notice}</p>}

              <Board game={track.game ?? EMPTY_GAME} onDrop={() => undefined} recommended={null} readOnly />

              <div className="controls">
                {running ? (
                  <button type="button" onClick={() => void pause()}>
                    {isCamera ? "Pause" : "Pause analysis"}
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => void resume()}
                    disabled={calibrating || finished || resyncBase !== null || (isCamera && !cameraOn)}
                  >
                    {isCamera ? "Resume" : "Continue analysis"}
                  </button>
                )}
                <button type="button" onClick={() => void recalibrate()} disabled={calibrating || (isCamera && !cameraOn)}>
                  Recalibrate
                </button>
                <button type="button" onClick={openResync} disabled={!track.proposal || resyncBase !== null}>
                  {resyncLabel}
                </button>
                <button type="button" onClick={() => void openInPlay()} disabled={track.segments.length === 0}>
                  Replay in Play tab
                </button>
              </div>

              {resyncBase && resyncCells && (
                <div className="resync">
                  <h2>{hasSegments ? "Resync" : "Start"} from the position the camera sees</h2>
                  <p className="hint">
                    Make sure nothing is in front of the board, and correct any hole that is wrong. This position
                    starts a new segment of the game. The order of moves the camera did not see stays unknown.
                  </p>
                  <BoardEditor
                    cells={resyncCells}
                    original={resyncBase}
                    onEdit={editResync}
                    focus={null}
                    onFocusCell={() => undefined}
                    winning={winning}
                  />
                  <div className="validation">
                    <PositionReview review={review} name="resync-next-player" />
                    <div className="controls">
                      <button type="button" onClick={refreshResync}>
                        Use the latest camera view
                      </button>
                      <button type="button" onClick={() => setResyncBase(null)}>
                        Cancel
                      </button>
                      <button
                        type="button"
                        className="primary"
                        onClick={() => void confirmResync()}
                        disabled={!review.board || !review.position?.valid}
                      >
                        {hasSegments ? "Resync from this position" : "Start from this position"}
                      </button>
                    </div>
                    {resyncError && (
                      <p className="inline-error" role="alert">
                        {resyncError}
                      </p>
                    )}
                  </div>
                </div>
              )}

              <h2>Moves</h2>
              <MoveList segments={track.segments} />
              <p className="track__stats">
                {track.frames} frames read
                {track.repeated > 0 ? ` · ${track.repeated} repeated frames skipped` : ""}
              </p>
            </aside>
          )}
        </div>
      )}
    </div>
  );
}
