import type { Cell, CoachAnalysis, GameState } from "./types";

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
  coach: (board: Cell[][], timeBudgetMs: number, signal: AbortSignal) =>
    call<CoachAnalysis>("POST", "/coach", { board, time_budget_ms: timeBudgetMs }, signal),
};
