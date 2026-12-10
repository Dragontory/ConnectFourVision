# Connect Four Vision

Point a webcam at a physical Connect Four board, and the app reconstructs the game, lets you replay it, and offers an optional Coach that ranks the best next moves.

> **Status: Iteration 1 of 6 — playable digital board.**
> The coach, photo import, camera tracking and replay are not built yet. See [Roadmap](#roadmap).

Runs locally on a regular Windows laptop CPU. No accounts, API keys, paid services or GPU.

## What works now

- Two-player Connect Four on the standard upright board: 7 columns (numbered 1–7) and 6 rows. Red moves first.
- Click a column, or press keys **1–7**, to drop a piece. Hovering a column previews where the piece will land.
- The panel shows whose turn it is and the move list.
- Wins are detected horizontally, vertically and on both diagonals. The winning line is ringed and the other pieces fade.
- A full board with no four in a row is a draw.
- **Undo** takes back the last move, including a winning one. **New game** clears the board. **Load example** loads a short legal opening.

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

## Running the tests

```powershell
.\.venv\Scripts\python.exe -m pytest backend
npm --prefix frontend run build
```

The pytest suite covers the rules engine and the API:

- wins horizontally, vertically and on both diagonals
- lines longer than four
- full and invalid columns
- draws
- undo, including undoing a win or a draw
- moves attempted after the game has ended

The frontend build type-checks the TypeScript and produces `frontend/dist/`.

## Project layout

```text
backend/
  connect_four_vision/
    engine.py       Rules engine: board, gravity, turns, wins, draws, undo. No web or UI imports.
    examples.py     Built-in demo move sequences.
    api.py          FastAPI app holding one in-memory game; a thin layer over the engine.
  tests/            pytest suite for the engine and the API
  requirements.txt  Pinned Python dependencies
  pyproject.toml    pytest settings
frontend/
  src/
    App.tsx         Page layout, actions, keyboard shortcuts
    api.ts          Calls to the backend
    components/     Board, GameStatus, MoveList
  vite.config.ts    Dev server; forwards /api/* to the backend on 127.0.0.1:8000
```

The engine knows nothing about HTTP or React. The coach and the vision features in later iterations will reuse it for legal moves, gravity, turns and outcomes.

### Conventions

- **Columns** are 0–6 in the engine and the API and are shown as 1–7 in the UI. Error messages meant for people already use 1–7, for example "Column 1 is full."
- **Rows** are numbered top-down: row 0 is the top row and row 5 the bottom, the same way a photo of the board is read.
- **Red** always moves first.

## API

Every game endpoint returns the full game state: board, moves, current player, status, winner, winning cells and legal columns.

| Method | Path | Body | Effect |
| --- | --- | --- | --- |
| GET | `/api/game` | | Current state |
| POST | `/api/game/moves` | `{"column": 0-6}` | Drop the current player's piece |
| POST | `/api/game/undo` | | Take back the last move |
| POST | `/api/game/new` | | Empty board |
| POST | `/api/game/example` | | Load the example opening |
| GET | `/api/health` | | Liveness check |

A move the rules forbid, such as a full column, a finished game or nothing to undo, returns **409** with a readable `detail`. A malformed request returns **422**. Interactive docs are at http://127.0.0.1:8000/docs while the backend runs.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Red banner "Can't reach the backend on port 8000" | Start the backend in terminal 1, then press **Retry**. |
| `npm : ... running scripts is disabled on this system` | Type `npm.cmd` instead of `npm`, or run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once. |
| `'py' is not recognized` | Install Python from python.org with the "py launcher" option, or use `python -m venv .venv`. |
| `Port 5173 is already in use` or `address already in use` for port 8000 | Another copy is already running. Close it, or stop the program that uses that port. |
| `tsc` prints its help text, or "UNC paths are not supported" | The project is on a `\\wsl.localhost\...` path. Clone it into a normal Windows folder. |

## Roadmap

Each iteration is a usable app on its own.

1. **Playable digital board** ✅: two-player game, win and draw detection, undo, example.
2. **Coach mode**: rank every legal column for the side to move with an alpha-beta search, and explain only what the search can prove.
3. **Read a photographed board**: click the four corners, rectify the image, classify each cell, correct it and accept the position.
4. **Track a live game or recorded video**: record a move only after stable, legal observations.
5. **Replay and review**: timeline, coach on historical positions, a missed-block insight, JSON import and export.
6. **GitHub-ready release**: screenshots, guides and CI.
