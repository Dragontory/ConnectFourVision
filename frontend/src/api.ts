import type { GameState } from "./types";

export const BACKEND_UNREACHABLE =
  "Can't reach the backend on port 8000. Start it in a second terminal (see README, Quick start), then press Retry.";

async function call(method: "GET" | "POST", path: string, body?: unknown): Promise<GameState> {
  const init: RequestInit = { method };
  if (body !== undefined) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }

  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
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
  return (await response.json()) as GameState;
}

export const api = {
  getGame: () => call("GET", "/game"),
  play: (column: number) => call("POST", "/game/moves", { column }),
  undo: () => call("POST", "/game/undo"),
  newGame: () => call("POST", "/game/new"),
  loadExample: () => call("POST", "/game/example"),
};
