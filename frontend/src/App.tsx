import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Board } from "./components/Board";
import { CoachPanel } from "./components/CoachPanel";
import { GameStatus } from "./components/GameStatus";
import { MoveList } from "./components/MoveList";
import type { GameState } from "./types";
import { useCoach } from "./useCoach";

export function App() {
  const [game, setGame] = useState<GameState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A ref (not state) so a second click in the same frame is ignored immediately.
  const busyRef = useRef(false);

  const [coachOn, setCoachOn] = useState(false);
  const [thinkMs, setThinkMs] = useState(1000);
  const coachBoard = coachOn && game?.status === "in_progress" ? game.board : null;
  const coach = useCoach(coachBoard, thinkMs);
  const recommended = coach?.status === "ready" ? coach.analysis.moves[0].column : null;

  const run = useCallback(async (action: () => Promise<GameState>) => {
    if (busyRef.current) return false;
    busyRef.current = true;
    setBusy(true);
    try {
      setGame(await action());
      setError(null);
      return true;
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
      return false;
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

  const loadCoachExample = async () => {
    if (await run(api.loadCoachExample)) setCoachOn(true);
  };

  // Keyboard shortcut: keys 1-7 drop a piece in that column.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.altKey || event.metaKey) return;
      if (event.target instanceof HTMLSelectElement) return;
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
        <p>Two-player digital board with an optional coach. Red moves first.</p>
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
          <Board game={game} onDrop={drop} recommended={recommended} />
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
              <button type="button" onClick={() => void loadCoachExample()} disabled={busy}>
                Coach example
              </button>
            </div>
            <h2>Coach</h2>
            <CoachPanel
              enabled={coachOn}
              onToggle={setCoachOn}
              timeBudgetMs={thinkMs}
              onTimeBudget={setThinkMs}
              gameOver={game.status !== "in_progress"}
              view={coach}
            />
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
