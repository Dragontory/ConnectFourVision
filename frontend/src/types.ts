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

// Mirrors CoachResponse in backend/connect_four_vision/api.py.

export type CoachOutcome = "win" | "loss" | "draw" | "estimate" | "unsearched";
export type StopReason = "proven" | "time" | "depth_limit" | "cancelled";

export interface CoachMove {
  column: number;
  rank: number; // 1 = recommendation
  outcome: CoachOutcome; // win/loss/draw are proven
  proven: boolean;
  score: number | null; // heuristic unless proven; never a probability
  ends_on_move: number | null; // proven win/loss: move number of the winning piece
  wins_now: boolean;
  blocks_win: boolean;
  opponent_wins_after: number[];
  explanation: string[]; // already uses columns 1-7
}

export interface CoachAnalysis {
  to_move: Player;
  move_number: number;
  depth: number; // moves ahead, both players; 0 = quick checks only
  stop_reason: StopReason;
  nodes: number;
  elapsed_ms: number;
  time_budget_ms: number;
  moves: CoachMove[]; // every legal column, best first
}
