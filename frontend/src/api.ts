import type {
  Cell,
  CoachAnalysis,
  GameState,
  PhotoReading,
  Player,
  Point,
  PositionCheck,
  TrackSource,
  TrackState,
} from "./types";

export const BACKEND_UNREACHABLE =
  "Can't reach the backend on port 8000. Start it in a second terminal (see README, Quick start), then press Retry.";

async function call<T>(
  method: "GET" | "POST",
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const init: RequestInit = { method, signal };
  if (body !== undefined) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }

  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch (error) {
    if (signal?.aborted) throw error; // cancelled on purpose; callers ignore it
    throw new Error(BACKEND_UNREACHABLE);
  }
  if (!response.ok) {
    // FastAPI reports rule violations as {"detail": "Column 1 is full."}.
    // The Vite proxy answers 500 with an empty body when the backend is down.
    const detail = await response
      .json()
      .then((data: { detail?: unknown }) => data.detail)
      .catch(() => undefined);
    if (typeof detail === "string") throw new Error(detail);
    if (response.status >= 500) throw new Error(BACKEND_UNREACHABLE);
    throw new Error(`Request failed (HTTP ${response.status}).`);
  }
  return (await response.json()) as T;
}

export const api = {
  getGame: () => call<GameState>("GET", "/game"),
  play: (column: number) => call<GameState>("POST", "/game/moves", { column }),
  undo: () => call<GameState>("POST", "/game/undo"),
  newGame: () => call<GameState>("POST", "/game/new"),
  loadExample: () => call<GameState>("POST", "/game/example"),
  loadCoachExample: () => call<GameState>("POST", "/game/coach-example"),
  coach: (board: Cell[][], toMove: Player, timeBudgetMs: number, signal: AbortSignal) =>
    call<CoachAnalysis>(
      "POST",
      "/coach",
      { board, to_move: toMove, time_budget_ms: timeBudgetMs },
      signal,
    ),
  readPhoto: (image: string, corners: Point[], signal: AbortSignal) =>
    call<PhotoReading>("POST", "/vision/read", { image, corners }, signal),
  /** Checked without a side to move: the counts (or a win) decide it, or say it is open. */
  checkPosition: (board: Cell[][], signal: AbortSignal) =>
    call<PositionCheck>("POST", "/position/check", { board }, signal),
  /** `toMove` only when the check said either player could be next. */
  startFromPosition: (board: Cell[][], toMove: Player | null, origin: "photo" | "tracked" = "photo") =>
    call<GameState>("POST", "/game/position", { board, to_move: toMove, origin }),
  samplePhoto: () => fetchBlob("/api/vision/sample-photo"),

  // Live tracking
  getTracking: () => call<TrackState>("GET", "/track"),
  startTracking: (corners: Point[], width: number, height: number, source: TrackSource) =>
    call<TrackState>("POST", "/track/start", { corners, width, height, source }),
  trackFrame: (image: string, time: number) => call<TrackState>("POST", "/track/frame", { image, time }),
  recalibrate: (corners: Point[], width: number, height: number) =>
    call<TrackState>("POST", "/track/calibrate", { corners, width, height }),
  pauseTracking: () => call<TrackState>("POST", "/track/pause"),
  resumeTracking: () => call<TrackState>("POST", "/track/resume"),
  resync: (board: Cell[][], toMove: Player | null) =>
    call<TrackState>("POST", "/track/resync", { board, to_move: toMove }),
  demoVideo: () => fetchBlob("/api/track/demo-video"),
};

async function fetchBlob(url: string): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(url);
  } catch {
    throw new Error(BACKEND_UNREACHABLE);
  }
  if (!response.ok) throw new Error(BACKEND_UNREACHABLE);
  return response.blob();
}
