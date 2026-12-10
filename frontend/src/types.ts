// Mirrors the GameState returned by the FastAPI backend (backend/connect_four_vision/api.py).
// Columns and rows are 0-based here; convert with columnLabel() before showing them.

export type Player = "red" | "yellow";
export type Cell = Player | null;
export type GameStatus = "in_progress" | "won" | "draw";

export interface Move {
  column: number;
  row: number; // 0 = top row
  player: Player;
}

export interface GameState {
  rows: number;
  columns: number;
  board: Cell[][]; // top row first
  moves: Move[];
  current_player: Player | null; // null once the game is over
  status: GameStatus;
  winner: Player | null;
  winning_cells: [row: number, column: number][];
  legal_columns: number[];
}
