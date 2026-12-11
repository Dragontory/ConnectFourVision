import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { playerName } from "../labels";
import type { Cell, Player, PositionCheck } from "../types";
import type { EditorCell } from "./BoardEditor";

export interface PositionReviewState {
  board: Cell[][] | null; // null while any hole is uncertain
  uncertain: number;
  position: PositionCheck | null; // the rules check of `board`, once it arrives
  error: string | null;
  /** Who moves next: chosen by the user when the counts allow either player. */
  nextPlayer: Player | null;
  /** The side to send with the position: only when the check said it is a choice. */
  chosenToMove: Player | null;
  turnIsChoice: boolean;
  setChosenTurn: (player: Player) => void;
}

/** Checks an edited board against the rules whenever it changes; stale answers are dropped. */
export function usePositionReview(cells: EditorCell[][] | null): PositionReviewState {
  const [check, setCheck] = useState<{ key: string; result: PositionCheck } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chosenTurn, setChosenTurn] = useState<Player>("red");

  const uncertain = cells?.flat().filter((cell) => cell === "uncertain").length ?? 0;
  const board = useMemo(() => (cells && uncertain === 0 ? (cells as Cell[][]) : null), [cells, uncertain]);
  const key = board ? JSON.stringify(board) : null;

  useEffect(() => {
    if (!board || key === null) return;
    const controller = new AbortController();
    setError(null);
    api.checkPosition(board, controller.signal).then(
      (result) => {
        if (!controller.signal.aborted) setCheck({ key, result });
      },
      (caught: unknown) => {
        if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : String(caught));
      },
    );
    return () => controller.abort();
    // `board` is described by `key`.
  }, [key]);

  const position = check && check.key === key ? check.result : null;
  const turnIsChoice = position !== null && position.status === "in_progress" && !position.turn_from_counts;
  return {
    board,
    uncertain,
    position,
    error,
    nextPlayer: position ? (turnIsChoice ? chosenTurn : position.to_move) : null,
    chosenToMove: turnIsChoice ? chosenTurn : null,
    turnIsChoice,
    setChosenTurn,
  };
}

/** Counts, rule problems, game status and the "next to move" choice for a reviewed board. */
export function PositionReview({ review, name }: { review: PositionReviewState; name: string }) {
  const { uncertain, error, position, nextPlayer, turnIsChoice } = review;
  if (uncertain > 0) {
    return (
      <p className="validation__todo">
        <strong>{uncertain === 1 ? "1 hole is" : `${uncertain} holes are`} uncertain</strong> (marked ?).
        Look at the image and set each one to empty, red or yellow.
      </p>
    );
  }
  if (error) {
    return (
      <p className="inline-error" role="alert">
        {error}
      </p>
    );
  }
  if (!position) return <p className="coach__note coach__note--busy">Checking the position…</p>;
  return (
    <>
      <p className="validation__counts">
        <span className="disc disc--small disc--red" aria-hidden="true" /> Red {position.red}
        <span className="disc disc--small disc--yellow" aria-hidden="true" /> Yellow {position.yellow}
      </p>
      {position.valid ? (
        <p className="validation__ok">This position could come from a real game.</p>
      ) : (
        <ul className="validation__problems" role="alert">
          {position.problems.map((problem) => (
            <li key={problem}>{problem}</li>
          ))}
        </ul>
      )}
      {position.valid && position.status === "won" && position.winner && (
        <p>{playerName(position.winner)} has four in a row, so this game is over.</p>
      )}
      {position.valid && position.status === "draw" && <p>The board is full: a draw.</p>}
      {position.valid && position.status === "in_progress" && nextPlayer && (
        <fieldset className="turn-choice">
          <legend>Next to move</legend>
          {(["red", "yellow"] as const).map((player) => (
            <label key={player}>
              <input
                type="radio"
                name={name}
                value={player}
                checked={nextPlayer === player}
                disabled={!turnIsChoice}
                onChange={() => review.setChosenTurn(player)}
              />
              {playerName(player)}
            </label>
          ))}
          <p className="hint">
            {turnIsChoice
              ? "Both colours have the same number of pieces, so either could be next. Red is usual, because Red normally starts."
              : `${playerName(nextPlayer === "red" ? "yellow" : "red")} has one more piece, so ${playerName(nextPlayer)} moves next.`}
          </p>
        </fieldset>
      )}
    </>
  );
}
