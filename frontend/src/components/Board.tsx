import type { CSSProperties } from "react";
import { columnLabel, playerName } from "../labels";
import type { GameState } from "../types";

interface BoardProps {
  game: GameState;
  onDrop: (column: number) => void;
  /** The coach's top recommendation, or null when the coach has nothing to show. */
  recommended: number | null;
  /** Show the board without letting anyone drop pieces (e.g. a tracked game). */
  readOnly?: boolean;
}

/** Lowest empty row in a column (rows are top-down), or -1 when the column is full. */
function landingRow(game: GameState, column: number): number {
  for (let row = game.rows - 1; row >= 0; row--) {
    if (game.board[row][column] === null) return row;
  }
  return -1;
}

export function Board({ game, onDrop, recommended, readOnly = false }: BoardProps) {
  const turn = game.current_player;
  const winning = new Set(game.winning_cells.map(([row, column]) => `${row},${column}`));
  const last = game.moves.at(-1);
  const columns = Array.from({ length: game.columns }, (_, column) => column);
  const rows = Array.from({ length: game.rows }, (_, row) => row);

  const style = { "--turn": turn ? `var(--${turn})` : "transparent" } as CSSProperties;

  return (
    <div className="board-frame">
      <div className="column-labels" aria-hidden="true">
        {columns.map((column) => (
          <span key={column} className={column === recommended ? "column-label--recommended" : undefined}>
            {columnLabel(column)}
          </span>
        ))}
      </div>
      <div
        className={`board${game.status === "won" ? " board--won" : ""}`}
        style={style}
        role="group"
        aria-label={readOnly ? "Tracked board" : "Connect Four board"}
      >
        {columns.map((column) => {
          const playable = !readOnly && turn !== null && game.legal_columns.includes(column);
          const landing = landingRow(game, column);
          const label =
            `Column ${columnLabel(column)}` +
            (playable ? `: drop a ${playerName(turn)} piece` : landing === -1 ? " (full)" : "") +
            (column === recommended ? ". Coach's top recommendation" : "");
          return (
            <button
              key={column}
              type="button"
              className="column"
              aria-label={label}
              aria-disabled={!playable}
              onClick={() => playable && onDrop(column)}
            >
              {rows.map((row) => {
                const piece = game.board[row][column];
                const classes = ["piece", `piece--${piece}`];
                if (winning.has(`${row},${column}`)) classes.push("piece--win");
                if (last && last.row === row && last.column === column) classes.push("piece--last");
                return (
                  <span key={row} className={`cell${row === landing ? " cell--landing" : ""}`}>
                    {row === landing && column === recommended && <span className="coach-marker" />}
                    {piece && (
                      <span
                        key={piece}
                        className={classes.join(" ")}
                        style={{ "--fall": row + 1 } as CSSProperties}
                      />
                    )}
                  </span>
                );
              })}
            </button>
          );
        })}
      </div>
    </div>
  );
}
