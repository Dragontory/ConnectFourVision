import { playerName } from "../labels";
import type { GameState } from "../types";

/**
 * What the board shows:
 * - live: the end of a game played on the digital board; moves extend it
 * - replay: an earlier position of the recorded game
 * - recorded: the end of a tracked game, which moves do not change
 * - exploring: moves tried from a recorded position
 */
export type ViewMode = "live" | "replay" | "recorded" | "exploring";

export function GameStatus({ game, mode = "live" }: { game: GameState; mode?: ViewMode }) {
  let disc: string;
  let headline: string;
  let detail: string;

  const lastMove = game.first_move_number + game.moves.length - 1;
  const endedAtStart = game.moves.length === 0; // e.g. a photo of a finished game

  if (game.status === "won" && game.winner) {
    disc = `disc--${game.winner}`;
    headline = `${playerName(game.winner)} wins!`;
    if (endedAtStart) detail = "The position already has four in a row.";
    else if (mode === "exploring")
      detail = `Four in a row on move ${lastMove} in your exploration. Undo, or go back to the recording.`;
    else if (mode === "live") detail = `Four in a row on move ${lastMove}. Undo to take it back, or start a new game.`;
    else detail = `Four in a row on move ${lastMove}. Step back through the moves, or see the review below.`;
  } else if (game.status === "draw") {
    disc = "disc--empty";
    headline = "Draw";
    detail = "The board is full and nobody connected four.";
  } else {
    disc = `disc--${game.current_player}`;
    headline = `${playerName(game.current_player!)} to move`;
    const next = lastMove + 1;
    detail = {
      live: `Move ${next}. Click a column or press 1–7.`,
      replay: `Move ${next}. Click a column to try a different move: the recorded game is kept.`,
      recorded: `Move ${next}. This game was tracked: click a column to explore what could come next. The recording is kept.`,
      exploring: `Move ${next} in your exploration. Undo takes back a tried move.`,
    }[mode];
  }

  let origin: string | null = null;
  if (mode !== "exploring" && game.first_move_number > 1) {
    const pieces = game.first_move_number - 1;
    if (game.origin === "photo")
      origin = `Started from a photo with ${pieces} pieces. Their order is unknown, so Undo stops there.`;
    else if (game.origin === "tracked")
      origin = `This part of the game starts from a position with ${pieces} pieces whose order is unknown.`;
  }

  return (
    <div className="status" aria-live="polite">
      <span className={`disc ${disc}`} aria-hidden="true" />
      <div>
        <strong>{headline}</strong>
        <p>{detail}</p>
        {origin && <p className="status__origin">{origin}</p>}
      </div>
    </div>
  );
}
