import { Fragment, useEffect, useRef } from "react";
import { formatTime } from "../frames";
import { columnLabel, playerName } from "../labels";
import type { Segment } from "../types";

/** Tracked moves with the time each piece was first seen, grouped into history segments. */
export function TrackMoveList({ segments }: { segments: Segment[] }) {
  const listRef = useRef<HTMLOListElement>(null);
  const count = segments.reduce((total, segment) => total + segment.moves.length + 1, 0);

  useEffect(() => {
    const list = listRef.current;
    if (list) list.scrollTop = list.scrollHeight;
  }, [count]);

  if (segments.length === 0) return <p className="moves-empty">No moves yet.</p>;
  return (
    <ol className="moves moves--tracked" ref={listRef}>
      {segments.map((segment) => {
        const pieces = segment.first_move_number - 1;
        return (
          <Fragment key={segment.index}>
            <li className={`moves__segment${segment.reason === "resync" ? " moves__segment--resync" : ""}`}>
              <span>
                Segment {segment.index} · {formatTime(segment.start_time)}
              </span>
              {segment.note}
            </li>
            {pieces > 0 && (
              <li className="moves__start">
                <span className="moves__number">{pieces === 1 ? "1." : `1–${pieces}.`}</span>
                Start position: {pieces} {pieces === 1 ? "piece" : "pieces"}, order unknown
              </li>
            )}
            {segment.moves.map((move) => (
              <li key={move.number}>
                <span className="moves__number">{move.number}.</span>
                <span className={`disc disc--small disc--${move.player}`} aria-hidden="true" />
                {playerName(move.player)} → column {columnLabel(move.column)}
                <span className="moves__time">{formatTime(move.time)}</span>
              </li>
            ))}
          </Fragment>
        );
      })}
    </ol>
  );
}
