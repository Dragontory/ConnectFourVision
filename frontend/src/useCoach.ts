import { useEffect, useState } from "react";
import { api } from "./api";
import type { Cell, CoachAnalysis, Player } from "./types";

export type CoachView =
  | { status: "analyzing" }
  | { status: "ready"; analysis: CoachAnalysis }
  | { status: "error"; message: string };

type Stored = CoachView & { key: string };

/** A compact text key for a board: same pieces in the same holes, same key. */
export const boardKey = (board: Cell[][]): string =>
  board.map((row) => row.map((cell) => (cell ? cell[0] : ".")).join("")).join("/");

/**
 * Analyses `board` with `toMove` to play whenever either changes. Pass null
 * when there is nothing to analyse (coach off, or the game is over).
 *
 * Stale results are dropped in two ways: changing the board aborts the request
 * still in flight, and a result is only ever shown for the board it was
 * computed for.
 */
export function useCoach(
  board: Cell[][] | null,
  toMove: Player | null,
  timeBudgetMs: number,
): CoachView | null {
  // The side to move is part of the key: a photo with equal counts can be
  // either player's turn.
  const key = board && toMove ? `${boardKey(board)} ${toMove}` : null;
  const [stored, setStored] = useState<Stored | null>(null);

  useEffect(() => {
    if (board === null || toMove === null || key === null) return;
    const controller = new AbortController();
    setStored({ key, status: "analyzing" });
    api.coach(board, toMove, timeBudgetMs, controller.signal).then(
      (analysis) => {
        if (!controller.signal.aborted) setStored({ key, status: "ready", analysis });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        const message = error instanceof Error ? error.message : String(error);
        setStored({ key, status: "error", message });
      },
    );
    return () => controller.abort();
    // `board` and `toMove` are deliberately not dependencies: `key` describes
    // both, and the array is new after every request even when nothing moved.
  }, [key, timeBudgetMs]);

  if (key === null) return null;
  if (stored === null || stored.key !== key) return { status: "analyzing" };
  return stored;
}
