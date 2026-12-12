import { formatTime } from "../frames";
import { columnLabel, playerName } from "../labels";
import type { SessionState } from "../types";

interface ReplayBarProps {
  state: SessionState;
  onGoto: (index: number) => void;
  disabled: boolean;
}

/** Previous / next / jump through the recorded positions. Arrow keys, Home and End do the same. */
export function ReplayBar({ state, onGoto, disabled }: ReplayBarProps) {
  const { timeline, cursor } = state;
  const last = timeline.length - 1;
  const entry = timeline[cursor];
  const segments = state.record.segments.length;
  const moves = timeline.filter((e) => e.number !== null).length;

  let where: string;
  if (entry.number === null || entry.player === null || entry.column === null) {
    where = entry.segment === 1 ? "Start of the game" : `Start of segment ${entry.segment} (after a resync)`;
  } else {
    where = `Move ${entry.number}: ${playerName(entry.player)} → column ${columnLabel(entry.column)}`;
  }

  return (
    <div className="replay" role="group" aria-label="Replay">
      <div className="replay__buttons">
        <button type="button" onClick={() => onGoto(0)} disabled={disabled || cursor === 0} aria-label="First position" title="First (Home)">
          ⏮
        </button>
        <button
          type="button"
          onClick={() => onGoto(cursor - 1)}
          disabled={disabled || cursor === 0}
          aria-label="Previous move"
          title="Previous (←)"
        >
          ◀
        </button>
        <input
          type="range"
          min={0}
          max={last}
          value={cursor}
          onChange={(event) => onGoto(Number(event.target.value))}
          aria-label="Jump to a position"
          aria-valuetext={where}
        />
        <button
          type="button"
          onClick={() => onGoto(cursor + 1)}
          disabled={disabled || cursor === last}
          aria-label="Next move"
          title="Next (→)"
        >
          ▶
        </button>
        <button type="button" onClick={() => onGoto(last)} disabled={disabled || cursor === last} aria-label="Last position" title="Last (End)">
          ⏭
        </button>
      </div>
      <p className="replay__where" aria-live="polite">
        <strong>{where}</strong>
        <span>
          {cursor === last ? "the latest position" : `position ${cursor + 1} of ${last + 1}`}
          {segments > 1 ? ` · ${segments} segments` : ""}
          {moves > 0 && entry.time !== null ? ` · ${formatTime(entry.time)}` : ""}
        </span>
      </p>
    </div>
  );
}
