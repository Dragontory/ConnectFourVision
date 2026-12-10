import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Board } from "./components/Board";
import { GameStatus } from "./components/GameStatus";
import { MoveList } from "./components/MoveList";
import type { GameState } from "./types";

export function App() {
  const [game, setGame] = useState<GameState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A ref (not state) so a second click in the same frame is ignored immediately.
  const busyRef = useRef(false);

  const run = useCallback(async (action: () => Promise<GameState>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    try {
      setGame(await action());
      setError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void run(api.getGame);
  }, [run]);

  const drop = useCallback(
    (column: number) => {
      if (game?.legal_columns.includes(column)) void run(() => api.play(column));
    },
    [game, run],
  );

  // Keyboard shortcut: keys 1-7 drop a piece in that column.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.altKey || event.metaKey) return;
      const label = Number(event.key);
      if (Number.isInteger(label) && label >= 1 && label <= 7) drop(label - 1);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [drop]);

  return (
    <div className="app">
      <header className="app-header">
        <h1>Connect Four Vision</h1>
        <p>Two-player digital board. Red moves first.</p>
      </header>

      {error && (
        <div className="alert" role="alert">
          <span>{error}</span>
          {game === null && (
            <button type="button" onClick={() => void run(api.getGame)} disabled={busy}>
              Retry
            </button>
          )}
        </div>
      )}

      {game ? (
        <main className="layout">
          <Board game={game} onDrop={drop} />
          <aside className="panel">
            <GameStatus game={game} />
            <div className="controls">
              <button
                type="button"
                onClick={() => void run(api.undo)}
                disabled={busy || game.moves.length === 0}
              >
                Undo
              </button>
              <button type="button" onClick={() => void run(api.newGame)} disabled={busy}>
                New game
              </button>
              <button type="button" onClick={() => void run(api.loadExample)} disabled={busy}>
                Load example
              </button>
            </div>
            <h2>Moves</h2>
            <MoveList moves={game.moves} />
          </aside>
        </main>
      ) : (
        !error && <p className="loading">Connecting to the backend…</p>
      )}
    </div>
  );
}
