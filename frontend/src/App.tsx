import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";
import { api } from "./api";
import { Board } from "./components/Board";
import { CoachPanel } from "./components/CoachPanel";
import { GameStatus, type ViewMode } from "./components/GameStatus";
import { MoveList } from "./components/MoveList";
import { PhotoImport } from "./components/PhotoImport";
import { ReplayBar } from "./components/ReplayBar";
import { ReplayVideo, type ReplayVideoSource } from "./components/ReplayVideo";
import { ReviewPanel } from "./components/ReviewPanel";
import { TrackView, type TrackedVideo } from "./components/TrackView";
import type { SessionState } from "./types";
import { useCoach } from "./useCoach";

type Tab = "play" | "import" | "track";

const DEMO_VIDEO_NAME = "demo recording";

const errorText = (error: unknown) => (error instanceof Error ? error.message : String(error));

/** Save a game file through the browser's download. */
function download(data: unknown, origin: string) {
  const stamp = new Date().toISOString().slice(0, 16).replace("T", "-").replace(":", "");
  const blob = new Blob([JSON.stringify(data, null, 2) + "\n"], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `connect-four-${origin.replace("_", "-")}-${stamp}.json`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function App() {
  const [tab, setTab] = useState<Tab>("play");
  const [game, setGame] = useState<SessionState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A ref (not state) so a second click in the same frame is ignored immediately.
  const busyRef = useRef(false);
  const gameFile = useRef<HTMLInputElement>(null);
  const videoFile = useRef<HTMLInputElement>(null);

  // The video the game's move times refer to, if there is one in this tab.
  const [video, setVideo] = useState<ReplayVideoSource | null>(null);
  useEffect(
    () => () => {
      if (video) URL.revokeObjectURL(video.url);
    },
    [video],
  );
  const showVideo = (blob: Blob | null, name = "", synthetic = false, savable = false) =>
    setVideo(blob ? { url: URL.createObjectURL(blob), name, synthetic, savable } : null);

  const [coachOn, setCoachOn] = useState(false);
  const [thinkMs, setThinkMs] = useState(1000);
  // The coach analyses the position on show: the replay's, or the exploration's.
  const coachBoard = coachOn && game?.status === "in_progress" ? game.board : null;
  const coach = useCoach(coachBoard, game?.current_player ?? null, thinkMs);
  const recommended = coach?.status === "ready" ? coach.analysis.moves[0].column : null;

  const run = useCallback(async (action: () => Promise<SessionState>) => {
    if (busyRef.current) return false;
    busyRef.current = true;
    setBusy(true);
    try {
      setGame(await action());
      setError(null);
      return true;
    } catch (caught) {
      setError(errorText(caught));
      return false;
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }, []);

  /** Load another game: its video (if any) no longer applies. */
  const replaceGame = async (action: () => Promise<SessionState>) => {
    if (await run(action)) {
      setVideo(null);
      return true;
    }
    return false;
  };

  useEffect(() => {
    void run(api.getGame);
  }, [run]);

  const drop = useCallback(
    (column: number) => {
      if (game?.legal_columns.includes(column)) void run(() => api.play(column));
    },
    [game, run],
  );

  const goto = useCallback(
    (index: number) => {
      if (game && index >= 0 && index < game.timeline.length && (index !== game.cursor || game.exploration))
        void run(() => api.goto(index));
    },
    [game, run],
  );

  const loadCoachExample = async () => {
    if (await replaceGame(api.loadCoachExample)) setCoachOn(true);
  };

  const openTracked = (opened: SessionState, tracked: TrackedVideo | null) => {
    setGame(opened);
    setError(null);
    showVideo(tracked?.blob ?? null, tracked?.name, tracked?.synthetic, tracked?.recorded);
    setCoachOn(true);
    setTab("play");
  };

  const acceptPhoto = (accepted: SessionState, askCoach: boolean) => {
    setGame(accepted);
    setError(null);
    setVideo(null);
    if (askCoach) setCoachOn(true);
    setTab("play");
  };

  const exportGame = async () => {
    try {
      download(await api.exportGame(), game?.origin ?? "game");
    } catch (caught) {
      setError(errorText(caught));
    }
  };

  const importGame = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    let data: unknown;
    try {
      data = JSON.parse(await file.text());
    } catch {
      setError(`${file.name} is not a game file: it is not valid JSON.`);
      return;
    }
    await replaceGame(() => api.importGame(data, file.name));
  };

  const attachVideo = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file) showVideo(file, file.name, false);
  };

  const loadDemoVideo = async () => {
    setBusy(true);
    try {
      showVideo(await api.demoVideo(), DEMO_VIDEO_NAME, true);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  };

  // Keyboard: 1-7 drop a piece in that column; ← → step through the moves; Home and End jump.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (tab !== "play" || !game) return;
      if (event.ctrlKey || event.altKey || event.metaKey) return;
      const target = event.target;
      if (
        target instanceof HTMLSelectElement ||
        target instanceof HTMLInputElement ||
        target instanceof HTMLVideoElement
      )
        return;
      const label = Number(event.key);
      if (Number.isInteger(label) && label >= 1 && label <= 7) drop(label - 1);
      const last = game.timeline.length - 1;
      const step = { ArrowLeft: game.cursor - 1, ArrowRight: game.cursor + 1, Home: 0, End: last }[event.key];
      if (step !== undefined) {
        event.preventDefault();
        goto(Math.max(0, Math.min(last, step)));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [drop, goto, game, tab]);

  const atEnd = game !== null && game.cursor === game.timeline.length - 1;
  const mode: ViewMode = !game
    ? "live"
    : game.exploration
      ? "exploring"
      : !atEnd
        ? "replay"
        : game.record.editable
          ? "live"
          : "recorded";
  const branch = game?.exploration ? game.timeline[game.exploration.from_index] : null;
  const recordVideo = game?.record.video ?? null;

  return (
    <div className="app">
      <header className="app-header">
        <h1>Connect Four Vision</h1>
        <p>
          Two-player digital board with an optional coach. Start from an empty board or a photo, or track a game on
          camera, then replay and review it.
        </p>
        <nav className="tabs" aria-label="Views">
          <button
            type="button"
            className={tab === "play" ? "tab tab--active" : "tab"}
            aria-current={tab === "play" ? "page" : undefined}
            onClick={() => setTab("play")}
          >
            Play
          </button>
          <button
            type="button"
            className={tab === "import" ? "tab tab--active" : "tab"}
            aria-current={tab === "import" ? "page" : undefined}
            onClick={() => setTab("import")}
          >
            Import photo
          </button>
          <button
            type="button"
            className={tab === "track" ? "tab tab--active" : "tab"}
            aria-current={tab === "track" ? "page" : undefined}
            onClick={() => setTab("track")}
          >
            Track live
          </button>
        </nav>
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

      {/* Kept mounted while hidden, so switching tabs keeps the photo and corrections. */}
      <main hidden={tab !== "import"}>
        <PhotoImport onAccepted={acceptPhoto} />
      </main>
      <main hidden={tab !== "track"}>
        <TrackView active={tab === "track"} onOpenInPlay={openTracked} />
      </main>

      {tab !== "play" ? null : game ? (
        <main className="layout">
          <div className="play-board">
            {game.record.timed &&
              (video ? (
                <ReplayVideo
                  video={video}
                  timeline={game.timeline}
                  cursor={game.cursor}
                  exploring={game.exploration !== null}
                  onSelect={goto}
                />
              ) : (
                <div className="replay-video replay-video--missing">
                  <p>
                    This game has move times
                    {recordVideo ? (
                      <>
                        {" "}
                        for the video <strong>{recordVideo.name}</strong>
                      </>
                    ) : null}
                    . Open that video to watch it in step with the moves.
                  </p>
                  <div className="controls">
                    <button type="button" onClick={() => videoFile.current?.click()}>
                      Open video…
                    </button>
                    {recordVideo?.synthetic && recordVideo.name === DEMO_VIDEO_NAME && (
                      <button type="button" onClick={() => void loadDemoVideo()} disabled={busy}>
                        Load the demo recording
                      </button>
                    )}
                  </div>
                </div>
              ))}
            <Board game={game} onDrop={drop} recommended={recommended} />
            {game.timeline.length > 1 && <ReplayBar state={game} onGoto={goto} disabled={busy} />}
            {game.exploration && branch && (
              <div className="explore-banner" role="status">
                <span>
                  Exploring from{" "}
                  {branch.number === null ? "the start" : `move ${branch.number}`}:{" "}
                  {game.exploration.moves.length} {game.exploration.moves.length === 1 ? "move" : "moves"} tried. The
                  recorded game is unchanged.
                </span>
                <button type="button" onClick={() => void run(api.stopExploring)} disabled={busy}>
                  Back to the recording
                </button>
              </div>
            )}
          </div>
          <aside className="panel">
            <GameStatus game={game} mode={mode} />
            <div className="controls">
              <button type="button" onClick={() => void run(api.undo)} disabled={busy || !game.can_undo}>
                Undo
              </button>
              <button type="button" onClick={() => void replaceGame(api.newGame)} disabled={busy}>
                New game
              </button>
              <button type="button" onClick={() => void replaceGame(api.loadExample)} disabled={busy}>
                Load example
              </button>
              <button type="button" onClick={() => void loadCoachExample()} disabled={busy}>
                Coach example
              </button>
              <button type="button" onClick={() => void replaceGame(api.loadReviewExample)} disabled={busy}>
                Review example
              </button>
            </div>
            <div className="controls">
              <button type="button" onClick={() => void exportGame()} disabled={busy}>
                Export game
              </button>
              <button type="button" onClick={() => gameFile.current?.click()} disabled={busy}>
                Import game…
              </button>
              {game.record.timed && video && (
                <button type="button" onClick={() => videoFile.current?.click()}>
                  Change video…
                </button>
              )}
              {video?.savable && (
                <a className="button-link" href={video.url} download={video.name}>
                  Save video
                </a>
              )}
              <input ref={gameFile} type="file" accept=".json,application/json" hidden onChange={importGame} />
              <input ref={videoFile} type="file" accept="video/*" hidden onChange={attachVideo} />
            </div>
            {game.record.imported_from && <p className="file-note">Loaded from {game.record.imported_from}.</p>}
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
            <MoveList
              segments={game.record.segments}
              current={game.cursor}
              onSelect={goto}
              mistakes={game.review.mistakes}
              exploration={game.exploration}
            />
            <h2>Review</h2>
            <ReviewPanel review={game.review} onShow={goto} disabled={busy} />
          </aside>
        </main>
      ) : (
        !error && <p className="loading">Connecting to the backend…</p>
      )}
    </div>
  );
}
