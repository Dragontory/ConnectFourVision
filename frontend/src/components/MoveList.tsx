import { useEffect, useRef } from "react";
import { columnLabel, playerName } from "../labels";
import type { Move } from "../types";

export function MoveList({ moves }: { moves: Move[] }) {
  const listRef = useRef<HTMLOListElement>(null);

  // Keep the newest move in view.
  useEffect(() => {
    const list = listRef.current;
    if (list) list.scrollTop = list.scrollHeight;
  }, [moves.length]);

  if (moves.length === 0) {
    return <p className="moves-empty">No moves yet.</p>;
  }
  return (
    <ol className="moves" ref={listRef}>
      {moves.map((move, index) => (
        <li key={index}>
          <span className="moves__number">{index + 1}.</span>
          <span className={`disc disc--small disc--${move.player}`} aria-hidden="true" />
          {playerName(move.player)} → column {columnLabel(move.column)}
        </li>
      ))}
    </ol>
  );
}
