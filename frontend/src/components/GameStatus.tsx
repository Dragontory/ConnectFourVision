import { playerName } from "../labels";
import type { GameState } from "../types";

export function GameStatus({ game }: { game: GameState }) {
  let disc: string;
  let headline: string;
  let detail: string;

  if (game.status === "won" && game.winner) {
    disc = `disc--${game.winner}`;
    headline = `${playerName(game.winner)} wins!`;
    detail = `Four in a row on move ${game.moves.length}. Undo to take it back, or start a new game.`;
  } else if (game.status === "draw") {
    disc = "disc--empty";
    headline = "Draw";
    detail = "The board is full and nobody connected four.";
  } else {
    disc = `disc--${game.current_player}`;
    headline = `${playerName(game.current_player!)} to move`;
    detail = `Move ${game.moves.length + 1}. Click a column or press 1–7.`;
  }

  return (
    <div className="status" aria-live="polite">
      <span className={`disc ${disc}`} aria-hidden="true" />
      <div>
        <strong>{headline}</strong>
        <p>{detail}</p>
      </div>
    </div>
  );
}
