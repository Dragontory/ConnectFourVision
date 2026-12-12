import { Fragment, useEffect, useRef, type ReactNode } from "react";
import { formatTime } from "../frames";
import { columnLabel, playerName } from "../labels";
import type { Exploration, Mistake, Segment } from "../types";

interface MoveListProps {
  segments: Segment[];
  /** Replay: the timeline index on show. Rows become buttons that jump to their position. */
  current?: number;
  onSelect?: (index: number) => void;
  /** Moves the review flags, marked in the list. */
  mistakes?: Mistake[];
  /** Moves tried from the current position, listed under it. */
  exploration?: Exploration | null;
}

/**
 * The moves of a game, grouped into segments (a tracked game starts a new one
 * at each resync). In a replay each row is one timeline position: a segment's
 * start, or the position after a move.
 */
export function MoveList({ segments, current, onSelect, mistakes = [], exploration = null }: MoveListProps) {
  const listRef = useRef<HTMLOListElement>(null);
  const replay = current !== undefined;
  const total = segments.reduce((sum, segment) => sum + segment.moves.length + 1, 0);
  const showHeaders = segments.length > 1 || segments.some((segment) => segment.start_time !== null);
  const flagged = new Map(mistakes.map((mistake) => [`${mistake.segment}:${mistake.number}`, mistake]));
  const explored = exploration?.moves.length ?? 0;

  // Keep the current row in view (scrolling only the list), or else the newest move.
  useEffect(() => {
    const list = listRef.current;
    if (!list) return;
    const row = list.querySelector<HTMLElement>("[data-current]");
    if (!row) {
      list.scrollTop = list.scrollHeight;
      return;
    }
    const top = row.offsetTop;
    if (top < list.scrollTop) list.scrollTop = top;
    else if (top + row.offsetHeight > list.scrollTop + list.clientHeight)
      list.scrollTop = top + row.offsetHeight - list.clientHeight;
  }, [current, total, explored]);

  const empty = segments.every((segment) => segment.moves.length === 0 && segment.first_move_number === 1);
  if (segments.length === 0 || (empty && !showHeaders)) return <p className="moves-empty">No moves yet.</p>;

  const row = (index: number, content: ReactNode, className?: string, label?: string) => {
    const isCurrent = replay && index === current;
    const classes = [className, isCurrent && (exploration ? "moves__row--branch" : "moves__row--current")]
      .filter(Boolean)
      .join(" ");
    return (
      <li key={index} className={classes || undefined} data-current={isCurrent && !exploration ? "" : undefined}>
        {onSelect ? (
          <button
            type="button"
            className="moves__button"
            onClick={() => onSelect(index)}
            aria-current={isCurrent ? "step" : undefined}
            aria-label={label}
          >
            {content}
          </button>
        ) : (
          content
        )}
        {isCurrent && exploration && <ExploredMoves exploration={exploration} />}
      </li>
    );
  };

  let offset = 0;
  return (
    <ol className={`moves${replay ? " moves--replay" : ""}${showHeaders ? " moves--tracked" : ""}`} ref={listRef}>
      {segments.map((segment) => {
        const start = offset;
        offset += segment.moves.length + 1;
        const pieces = segment.first_move_number - 1;
        return (
          <Fragment key={segment.index}>
            {showHeaders && (
              <li className={`moves__segment${segment.reason === "resync" ? " moves__segment--resync" : ""}`}>
                <span>
                  Segment {segment.index}
                  {segment.start_time !== null && ` · ${formatTime(segment.start_time)}`}
                </span>
                {segment.note}
              </li>
            )}
            {(pieces > 0 || onSelect) &&
              row(
                start,
                <>
                  <span className="moves__number">{pieces === 0 ? "" : pieces === 1 ? "1." : `1–${pieces}.`}</span>
                  {pieces > 0
                    ? `Start position: ${pieces} ${pieces === 1 ? "piece" : "pieces"}, order unknown`
                    : "Start: empty board"}
                </>,
                "moves__start",
              )}
            {segment.moves.map((move, k) => {
              const mistake = flagged.get(`${segment.index}:${move.number}`);
              const text = `${playerName(move.player)} → column ${columnLabel(move.column)}`;
              return row(
                start + k + 1,
                <>
                  <span className="moves__number">{move.number}.</span>
                  <span className={`disc disc--small disc--${move.player}`} aria-hidden="true" />
                  {text}
                  {mistake && (
                    <span className="moves__flag" title="Flagged by the review: it allowed an immediate win.">
                      allowed a win
                    </span>
                  )}
                  {move.time !== null && <span className="moves__time">{formatTime(move.time)}</span>}
                </>,
                undefined,
                onSelect ? `Move ${move.number}: ${text}${mistake ? ". Flagged by the review" : ""}` : undefined,
              );
            })}
          </Fragment>
        );
      })}
    </ol>
  );
}

function ExploredMoves({ exploration }: { exploration: Exploration }) {
  return (
    <ol className="moves__explored" aria-label="Moves you are exploring">
      <li className="moves__explored-title">Exploring from here (not part of the game):</li>
      {exploration.moves.map((move, k) => (
        <li key={k} data-current={k === exploration.moves.length - 1 ? "" : undefined}>
          <span className="moves__number">{exploration.first_move_number + k}.</span>
          <span className={`disc disc--small disc--${move.player}`} aria-hidden="true" />
          {playerName(move.player)} → column {columnLabel(move.column)}
        </li>
      ))}
    </ol>
  );
}
