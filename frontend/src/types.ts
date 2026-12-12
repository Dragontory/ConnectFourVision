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
  origin: GameOrigin;
  start_board: Cell[][]; // the board before moves[0]; for a photo, its pieces' order is unknown
  first_move_number: number; // number of moves[0]: 1 + pieces on start_board
}

export type GameOrigin = "new" | "example" | "coach_example" | "review_example" | "photo" | "tracked";

// Mirrors SessionState in backend/connect_four_vision/api.py: the displayed
// position (the GameState fields) plus the game record it belongs to.

export interface SessionState extends GameState {
  record: GameRecordInfo;
  timeline: TimelineEntry[]; // every position of the record, in order
  cursor: number; // timeline index on show (or where the exploration branches off)
  exploration: Exploration | null; // moves tried from the cursor; null when not exploring
  can_undo: boolean;
  review: Review;
}

export interface VideoInfo {
  name: string;
  synthetic: boolean;
}

export interface GameRecordInfo {
  origin: GameOrigin;
  editable: boolean; // digital games: a move at the end extends them. Tracked: moves explore.
  timed: boolean; // moves have times (seconds into the video)
  video: VideoInfo | null; // which video the times refer to (name only)
  imported_from: string | null; // file name, for a game loaded from a file
  segments: Segment[];
}

export interface TimelineEntry {
  index: number;
  segment: number; // 1, 2, ...
  number: number | null; // the move just played; null at a segment's start
  column: number | null;
  player: Player | null;
  time: number | null; // seconds, when known
}

export interface Exploration {
  from_index: number;
  first_move_number: number;
  moves: Move[];
}

export interface Mistake {
  number: number; // the flagged move
  segment: number;
  index_before: number; // timeline index of the position it was played from
  player: Player;
  played: number;
  time: number | null;
  winning_replies: number[]; // the opponent's immediate wins after it
  safe_alternatives: number[]; // best first
  suggestion: number;
  wins_available: number[]; // the player could have won here
  threats_before: number[]; // the opponent already threatened these
  punished: boolean; // the opponent won with the very next move
}

export interface Review {
  complete: boolean; // the game is over
  moves_checked: number;
  mistakes: Mistake[]; // in order; the first is the one to look at
}

// Mirrors PositionCheck in backend/connect_four_vision/api.py.

export interface PositionCheck {
  valid: boolean;
  problems: string[]; // why the position cannot come from a real game
  to_move: Player | null; // null when the game is over
  turn_from_counts: boolean; // false when the counts are equal, so either player could move
  status: GameStatus;
  winner: Player | null;
  winning_cells: [row: number, column: number][];
  red: number;
  yellow: number;
}

// Mirrors PhotoReadResponse in backend/connect_four_vision/api.py.

export type CellLabel = "empty" | "red" | "yellow" | "uncertain";

export interface CellReading {
  row: number; // 0 = top
  column: number;
  label: CellLabel;
  red: number; // share (0-1) of sampled pixels that are red-like
  yellow: number;
  frame: number; // share that looks like the blue frame
  edge_red: number; // shares in the ring near the hole's edge
  edge_yellow: number;
  mean_rgb: [number, number, number];
  center: [x: number, y: number]; // sample centre in the photo's pixels
  reason: string;
}

export interface PhotoReading {
  image_width: number;
  image_height: number;
  rectified: string; // JPEG data URL of the front-facing view
  cell_size: number; // px between hole centres in the rectified view
  sample_radius: number;
  edge_ring: [inner: number, outer: number];
  cells: CellReading[]; // 42, row by row from the top
}

export type Point = [x: number, y: number];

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

// Mirrors TrackState in backend/connect_four_vision/api.py.

export type TrackStatus = "idle" | "waiting" | "tracking" | "obstructed" | "out_of_sync" | "paused" | "game_over";
export type TrackSource = "camera" | "recording";

export interface TrackedMove {
  number: number; // move number in the game
  column: number;
  row: number;
  player: Player;
  time: number | null; // seconds: when the new piece was first seen; null if not timed
}

export interface Segment {
  index: number;
  reason: "start" | "resync";
  start_time: number | null;
  note: string;
  start_board: Cell[][];
  start_to_move: Player | null;
  first_move_number: number;
  moves: TrackedMove[];
}

export interface TrackState {
  active: boolean;
  source: TrackSource;
  status: TrackStatus;
  message: string;
  game: GameState | null; // the current segment's game
  segments: Segment[];
  pending: { column: number; player: Player; seen: number; needed: number } | null;
  observation: CellLabel[][] | null; // labels read from the latest frame
  proposal: CellLabel[][] | null; // the latest steady reading, for a resync
  time: number | null;
  out_of_sync_seconds: number;
  frames: number;
  repeated: number;
  calibration: { corners: Point[]; width: number; height: number; sample_points: Point[] } | null;
  processed: boolean | null;
}
