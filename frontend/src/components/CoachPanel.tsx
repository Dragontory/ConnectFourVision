import { columnLabel, playerName } from "../labels";
import type { CoachAnalysis, CoachMove } from "../types";
import type { CoachView } from "../useCoach";

export const THINK_TIMES_MS = [500, 1000, 2000, 5000];

interface CoachPanelProps {
  enabled: boolean;
  onToggle: (enabled: boolean) => void;
  timeBudgetMs: number;
  onTimeBudget: (ms: number) => void;
  gameOver: boolean;
  view: CoachView | null;
}

export function CoachPanel({
  enabled,
  onToggle,
  timeBudgetMs,
  onTimeBudget,
  gameOver,
  view,
}: CoachPanelProps) {
  return (
    <section className="coach" aria-label="Coach">
      <div className="coach__controls">
        <label className="switch">
          <input
            type="checkbox"
            role="switch"
            checked={enabled}
            onChange={(event) => onToggle(event.target.checked)}
          />
          <span className="switch__track" aria-hidden="true" />
          Coach
        </label>
        <label className="think-time">
          Think time
          <select
            value={timeBudgetMs}
            onChange={(event) => onTimeBudget(Number(event.target.value))}
          >
            {THINK_TIMES_MS.map((ms) => (
              <option key={ms} value={ms}>
                {ms / 1000} s
              </option>
            ))}
          </select>
        </label>
      </div>
      <CoachBody enabled={enabled} gameOver={gameOver} view={view} timeBudgetMs={timeBudgetMs} />
    </section>
  );
}

function CoachBody({
  enabled,
  gameOver,
  view,
  timeBudgetMs,
}: Pick<CoachPanelProps, "enabled" | "gameOver" | "view" | "timeBudgetMs">) {
  if (!enabled) {
    return <p className="coach__note">Turn on to rank every column for the player to move. You still choose the move.</p>;
  }
  if (gameOver || view === null) {
    return <p className="coach__note">The game is over, so there is nothing to analyse.</p>;
  }
  if (view.status === "analyzing") {
    return (
      <p className="coach__note coach__note--busy" aria-live="polite">
        Analysing… (up to {timeBudgetMs / 1000} s)
      </p>
    );
  }
  if (view.status === "error") {
    return (
      <p className="coach__note coach__note--error" role="alert">
        {view.message}
      </p>
    );
  }
  return <CoachResult analysis={view.analysis} />;
}

function searchSummary(analysis: CoachAnalysis): string {
  const seconds = (analysis.elapsed_ms / 1000).toFixed(2);
  if (analysis.depth === 0) {
    return `Quick checks only: time ran out before the first search depth finished (${seconds} s).`;
  }
  const positions = analysis.nodes.toLocaleString("en-US");
  const ahead = `Looked ${analysis.depth} move${analysis.depth === 1 ? "" : "s"} ahead`;
  const why = analysis.stop_reason === "proven" ? ", where every result is proven" : "";
  return `${ahead}${why} · ${positions} positions · ${seconds} s`;
}

const BADGES: Record<CoachMove["outcome"], string> = {
  win: "Proven win",
  loss: "Proven loss",
  draw: "Proven draw",
  estimate: "Estimate",
  unsearched: "Quick check",
};

function tieNote(moves: CoachMove[]): string | null {
  const best = moves[0];
  if (best.score === null) return null;
  const tied = moves.filter((move) => move.score === best.score);
  if (tied.length < 2) return null;
  const labels = tied.map((move) => columnLabel(move.column)).join(", ");
  return `Columns ${labels} score the same. Ties go to the column nearest the centre, then the left.`;
}

function CoachResult({ analysis }: { analysis: CoachAnalysis }) {
  const player = playerName(analysis.to_move);
  const tie = tieNote(analysis.moves);
  return (
    <div aria-live="polite">
      <p className="coach__summary">
        <strong>
          Best for {player} on move {analysis.move_number}: column {columnLabel(analysis.moves[0].column)}
        </strong>
        <span>{searchSummary(analysis)}</span>
      </p>
      <ol className="coach__moves">
        {analysis.moves.map((move) => (
          <li key={move.column} className={move.rank === 1 ? "coach-move coach-move--best" : "coach-move"}>
            <span className="coach-move__rank">{move.rank}</span>
            <span className="coach-move__column">Col {columnLabel(move.column)}</span>
            <span
              className={`badge badge--${move.outcome}`}
              title={
                move.proven
                  ? "Proven by the search: holds whatever the opponent does."
                  : "Not proven: a heuristic estimate or a quick check."
              }
            >
              {BADGES[move.outcome]}
            </span>
            <span className="coach-move__text">{move.explanation.join(" ")}</span>
          </li>
        ))}
      </ol>
      {tie && <p className="coach__legend">{tie}</p>}
      <p className="coach__legend">
        <b>Proven</b> results hold whatever the opponent does.{" "}
        {analysis.depth > 0 ? (
          <>
            <b>Estimates</b> are heuristic scores after looking {analysis.depth} moves ahead;
            positive favours {player}. They are not win probabilities.
          </>
        ) : (
          <>
            <b>Quick checks</b> only look for immediate wins, so try a longer think time.
          </>
        )}
      </p>
    </div>
  );
}
