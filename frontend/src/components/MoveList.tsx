import { useEffect, useRef } from "react";
import { columnLabel, playerName } from "../labels";
import type { GameState } from "../types";

export function MoveList({ game }: { game: GameState }) {
  const listRef = useRef<HTMLOListElement>(null);
  const { moves, first_move_number: first } = game;
  const fromPhoto = first > 1;

  // Keep the newest move in view.
  useEffect(() => {
    const list = listRef.current;
    if (list) list.scrollTop = list.scrollHeight;
  }, [moves.length]);

  if (moves.length === 0 && !fromPhoto) {
    return <p className="moves-empty">No moves yet.</p>;
  }
  return (
    <ol className="moves" ref={listRef}>
      {fromPhoto && (
        <li className="moves__start">
          <span className="moves__number">{first === 2 ? "1." : `1–${first - 1}.`}</span>
          Start position: {first - 1} {first === 2 ? "piece" : "pieces"}, order unknown
        </li>
      )}
      {moves.map((move, index) => (
        <li key={index}>
          <span className="moves__number">{first + index}.</span>
          <span className={`disc disc--small disc--${move.player}`} aria-hidden="true" />
          {playerName(move.player)} → column {columnLabel(move.column)}
        </li>
      ))}
    </ol>
  );
}
