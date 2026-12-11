import { playerName } from "../labels";
import type { GameState } from "../types";

export function GameStatus({ game }: { game: GameState }) {
  let disc: string;
  let headline: string;
  let detail: string;

  const lastMove = game.first_move_number + game.moves.length - 1;
  const endedAtStart = game.moves.length === 0; // e.g. a photo of a finished game

  if (game.status === "won" && game.winner) {
    disc = `disc--${game.winner}`;
    headline = `${playerName(game.winner)} wins!`;
    detail = endedAtStart
      ? "The position already has four in a row. Start a new game or import another photo."
      : `Four in a row on move ${lastMove}. Undo to take it back, or start a new game.`;
  } else if (game.status === "draw") {
    disc = "disc--empty";
    headline = "Draw";
    detail = "The board is full and nobody connected four.";
  } else {
    disc = `disc--${game.current_player}`;
    headline = `${playerName(game.current_player!)} to move`;
    detail = `Move ${lastMove + 1}. Click a column or press 1–7.`;
  }

  return (
    <div className="status" aria-live="polite">
      <span className={`disc ${disc}`} aria-hidden="true" />
      <div>
        <strong>{headline}</strong>
        <p>{detail}</p>
        {(game.origin === "photo" || game.origin === "tracked") && game.first_move_number > 1 && (
          <p className="status__origin">
            Started from {game.origin === "photo" ? "a photo" : "a tracked position"} with{" "}
            {game.first_move_number - 1} pieces. Their order is unknown, so Undo stops there.
          </p>
        )}
      </div>
    </div>
  );
}
