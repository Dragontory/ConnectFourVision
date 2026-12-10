# Connect Four Vision

Point a webcam at a physical Connect Four board, and the app reconstructs the game, lets you replay it, and offers an optional Coach that ranks the best next moves.

> **Status: Iteration 2 of 6 — digital board with Coach mode.**
> Photo import, camera tracking and replay are not built yet. See [Roadmap](#roadmap).

Runs locally on a regular Windows laptop CPU. No accounts, API keys, paid services or GPU.

## What works now

- Two-player Connect Four on the standard upright board: 7 columns (numbered 1–7) and 6 rows. Red moves first.
- Click a column, or press keys **1–7**, to drop a piece. Hovering a column previews where the piece will land.
- The panel shows whose turn it is and the move list.
- Wins are detected horizontally, vertically and on both diagonals. The winning line is ringed and the other pieces fade.
- A full board with no four in a row is a draw.
- **Undo** takes back the last move, including a winning one. **New game** clears the board. **Load example** loads a short legal opening.
- **Coach** (optional): ranks every legal column for the player to move, marks the top pick on the board and explains each choice with facts the search can prove. You still choose the move. **Coach example** loads a position where Red must block, so you can check the coach in seconds.

## Requirements

| Tool | Version | Check with |
| --- | --- | --- |
| Windows | 10 or 11 | |
| Python | 3.11 or newer | `py --list` |
| Node.js | 20.19+ or 22.12+ | `node --version` |

Tested with Python 3.13 and Node 22.19 on Windows 11, and with Python 3.14 on Linux.

> **Use a normal Windows folder** such as `C:\dev\ConnectFourVision`. Running the Windows commands below on a WSL path (`\\wsl.localhost\...`) breaks `npm run`, because `cmd.exe` cannot use a UNC path as its working directory.

## Quick start (PowerShell)

Run every command from the repository root. Use two terminals.

### Terminal 1: backend (FastAPI, port 8000)

First time only:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Start it:

```powershell
.\.venv\Scripts\python.exe -m uvicorn connect_four_vision.api:app --app-dir backend --reload --reload-dir backend --port 8000
```

The commands call the virtual environment's `python.exe` directly, so you never need to run `Activate.ps1`, which PowerShell's default execution policy often blocks.

### Terminal 2: frontend (Vite, port 5173)

First time only:

```powershell
npm --prefix frontend ci
```

Start it:

```powershell
npm --prefix frontend run dev
```

Open **http://localhost:5173**. Stop either server with `Ctrl+C`.

## How to play

1. Red moves first. Click anywhere in a column, or press its number key (1–7). The piece falls to the lowest empty hole.
2. The panel says whose turn it is and which move comes next (for example, "Red to move" and "Move 9"), and lists every move.
3. Connecting four rings the winning pieces and ends the game. Further clicks do nothing until you press **Undo** or **New game**.
4. **Load example** plays columns 4, 4, 4, 4, 3, 2, 5, 6. Red is then to move, with three in a row along the bottom, blocked at both ends by Yellow.

The game lives in the backend's memory. Refreshing the page keeps it; restarting the backend starts a new game.

## Coach mode

Turn on the **Coach** switch. It analyses the board on screen whenever the board changes, using up to the **Think time** you pick (0.5–5 s). The panel says "Analysing…" while it works; you can keep playing.

- The **top recommendation** gets a green label above its column and a dashed green ring where the piece would land.
- The **ranked list** below the switch shows every legal column, best first. Full columns are left out.
- **Coach example** loads columns 3, 4, 4, 5, 5, 6 and switches the coach on. Yellow has three in a row along the bottom and threatens column 7. Expect column 7 at the top with "Blocks Yellow's immediate win.", and every other column marked **Proven loss** with "Lets Yellow win immediately in column 7."

### Reading the rankings

The summary line reads like "Looked 12 moves ahead · 50,176 positions · 1.00 s". "Moves ahead" counts both players' moves. It is the deepest search that finished completely within the think time; a search cut off by the clock is thrown away.

Each column gets one badge:

| Badge | Meaning |
| --- | --- |
| **Proven win** | The player to move wins whatever the opponent does. "Can win by move 13" uses the numbering of the move list. |
| **Proven loss** | The opponent can force a win, whatever the player to move does. |
| **Proven draw** | The search reached the end of the game on every line; nobody can force a win. |
| **Estimate** | Nothing was proven within the search depth. The number in the text is a heuristic score: positive favours the player to move, and higher ranks higher. It is **not** a win probability, and it can change with depth. |
| **Quick check** | The time ran out before even one full search depth. Only the immediate checks below ran. |

The explanation under each column only states things the engine checks directly:

- "Wins immediately."
- "Blocks Yellow's immediate win." (or "one of Yellow's 2 immediate wins" when blocking one is not enough)
- "Lets Yellow win immediately in column 5."
- "Forced win…", "Loses by force…" or "Proven draw…", for proven results.
- "No forced result found. Heuristic estimate +12.", for everything else.

**Ties** are broken the same way every time: the column nearest the centre first, then the one further left (4, 3, 5, 2, 6, 1, 7). The panel says when the top columns tie.

### How the search works

The coach lives in `backend/connect_four_vision/coach.py`. It reuses the engine's board checks but searches on its own fast bitboard.

1. **Quick checks** run first, with no time limit: immediate wins, immediate blocks, and moves that hand the opponent an immediate win. They always produce a usable ranking, even with a think time of 0.
2. **Negamax with alpha-beta pruning** then searches each legal column with a full window, so every column gets an exact score at that depth, not just the best one. A transposition table remembers positions it has already searched. Moves are tried **centre-first**.
3. **Iterative deepening** searches to depth 1, then 2, and so on until the think time runs out. Only the last depth that finished is used.
4. Positions at the depth limit get a **heuristic**: open three-in-a-row threats, plus how many possible lines of four pass through each piece. A win always scores higher than any heuristic value, so proven results and estimates never mix up.

The search runs in a separate worker process. Pure-Python search would otherwise hold Python's GIL and slow every other request; measured on a Windows laptop, a move took about 230 ms during a search instead of 16 ms. When the board changes, the UI cancels the request it no longer needs and ignores any answer for an old board. The backend stops a superseded search within milliseconds.

### Limits

- **Search depth.** With the default 1 s think time, expect roughly 9–13 moves ahead in the middlegame on a laptop CPU. That was measured with Python 3.13 on Windows, which searches about 65,000 positions per second. Connect Four games last up to 42 moves, so the coach does not play perfectly from the opening: early on, most columns are **Estimates**. Near the end of a game, the search often proves every result.
- **The heuristic is simple.** It knows nothing about deeper Connect Four strategy such as odd and even threats. Treat close estimates (a few points apart) as roughly equal.
- **One analysis at a time.** A new request stops the previous one, even from another browser tab.
- **Red always moves first.** The side to move is worked out from the piece counts.

## Running the tests

```powershell
.\.venv\Scripts\python.exe -m pytest backend
npm --prefix frontend run build
```

The pytest suite covers the rules engine, the coach and the API.

**Engine**

- wins horizontally, vertically and on both diagonals
- lines longer than four
- full and invalid columns
- draws
- undo, including undoing a win or a draw
- moves attempted after the game has ended
- checks for board snapshots: gravity, piece counts, side to move

**Coach**

- immediate win, mandatory block, and winning now rather than blocking
- full columns, finished games, proven draws and forced wins
- deterministic tie-breaking
- a think time of 0 (quick checks only)
- keeping the last completed depth on timeout
- cancellation
- correctness checks against independent references:
  - plain negamax without pruning
  - search with and without the transposition table
  - exhaustive minimax built on the rules engine, for endgames

**API**

- the coach endpoint and its error codes
- a newer analysis stopping an older one
- game requests staying fast while the coach thinks

The frontend build type-checks the TypeScript and produces `frontend/dist/`.

## Project layout

```text
backend/
  connect_four_vision/
    engine.py       Rules engine: board, gravity, turns, wins, draws, undo, board checks. No web or UI imports.
    coach.py        Coach search: quick checks, alpha-beta, iterative deepening, explanations.
    coach_service.py  Runs the coach in a worker process; newer requests cancel older ones.
    examples.py     Built-in demo move sequences.
    api.py          FastAPI app holding one in-memory game; a thin layer over the engine and coach.
  tests/            pytest suite for the engine, the coach and the API
  requirements.txt  Pinned Python dependencies
  pyproject.toml    pytest settings
frontend/
  src/
    App.tsx         Page layout, actions, keyboard shortcuts
    api.ts          Calls to the backend
    useCoach.ts     Requests analyses; aborts and ignores stale ones
    components/     Board, GameStatus, MoveList, CoachPanel
  vite.config.ts    Dev server; forwards /api/* to the backend on 127.0.0.1:8000
```

The engine knows nothing about HTTP or React. The coach reuses it, and the vision features in later iterations will too, for legal moves, gravity, turns and outcomes.

### Conventions

- **Columns** are 0–6 in the engine and the API and are shown as 1–7 in the UI. Error messages meant for people already use 1–7, for example "Column 1 is full."
- **Rows** are numbered top-down: row 0 is the top row and row 5 the bottom, the same way a photo of the board is read.
- **Red** always moves first.

## API

Every `/api/game...` endpoint returns the full game state: board, moves, current player, status, winner, winning cells and legal columns.

| Method | Path | Body | Effect |
| --- | --- | --- | --- |
| GET | `/api/game` | | Current state |
| POST | `/api/game/moves` | `{"column": 0-6}` | Drop the current player's piece |
| POST | `/api/game/undo` | | Take back the last move |
| POST | `/api/game/new` | | Empty board |
| POST | `/api/game/example` | | Load the example opening |
| POST | `/api/game/coach-example` | | Load the coach example (Red must block) |
| POST | `/api/coach` | `{"board": [[...]], "time_budget_ms": 1000}` | Rank every legal column of the given board; does not change the game |
| GET | `/api/health` | | Liveness check |

`/api/coach` is stateless: send any board (rows top-down, `null` for empty, `"red"`/`"yellow"` for pieces) and it works out who is to move from the piece counts. A move the rules forbid, such as a full column, a finished game or nothing to undo, returns **409** with a readable `detail`. So does asking the coach about a finished game. A malformed request returns **422**, as does an impossible board, such as a floating piece or wrong piece counts. Interactive docs are at http://127.0.0.1:8000/docs while the backend runs.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Red banner "Can't reach the backend on port 8000" | Start the backend in terminal 1, then press **Retry**. |
| `npm : ... running scripts is disabled on this system` | Type `npm.cmd` instead of `npm`, or run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once. |
| `'py' is not recognized` | Install Python from python.org with the "py launcher" option, or use `python -m venv .venv`. |
| `Port 5173 is already in use` or `address already in use` for port 8000 | Another copy is already running. Close it, or stop the program that uses that port. |
| `tsc` prints its help text, or "UNC paths are not supported" | The project is on a `\\wsl.localhost\...` path. Clone it into a normal Windows folder. |
| Coach stays on "Analysing…" much longer than the think time | The backend starts a separate worker process for the coach. Check terminal 1 for errors, then restart the backend. |

## Roadmap

Each iteration is a usable app on its own.

1. **Playable digital board** ✅: two-player game, win and draw detection, undo, example.
2. **Coach mode** ✅: rank every legal column for the side to move with an alpha-beta search, and explain only what the search can prove.
3. **Read a photographed board**: click the four corners, rectify the image, classify each cell, correct it and accept the position.
4. **Track a live game or recorded video**: record a move only after stable, legal observations.
5. **Replay and review**: timeline, coach on historical positions, a missed-block insight, JSON import and export.
6. **GitHub-ready release**: screenshots, guides and CI.
