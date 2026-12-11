# Connect Four Vision

Point a webcam at a physical Connect Four board, and the app reconstructs the game, lets you replay it, and offers an optional Coach that ranks the best next moves.

> **Status: Iteration 3 of 6 — digital board, Coach mode and photo import.**
> Camera tracking and replay are not built yet. See [Roadmap](#roadmap).
>
> Photo reading has been tested only on **synthetic (computer-generated) photos**, not on photos of a real board. See [Testing with your own photo](#testing-with-your-own-photo).

Runs locally on a regular Windows laptop CPU. No accounts, API keys, paid services or GPU.

## What works now

- Two-player Connect Four on the standard upright board: 7 columns (numbered 1–7) and 6 rows. Red moves first.
- Click a column, or press keys **1–7**, to drop a piece. Hovering a column previews where the piece will land.
- The panel shows whose turn it is and the move list.
- Wins are detected horizontally, vertically and on both diagonals. The winning line is ringed and the other pieces fade.
- A full board with no four in a row is a draw.
- **Undo** takes back the last move, including a winning one. **New game** clears the board. **Load example** loads a short legal opening.
- **Coach** (optional): ranks every legal column for the player to move, marks the top pick on the board and explains each choice with facts the search can prove. You still choose the move. **Coach example** loads a position where Red must block, so you can check the coach in seconds.
- **Import photo**: upload a photo of a board (or use the built-in synthetic sample), click the four corner holes, and see the straightened board with every sampled spot marked. Correct any hole, let the app check the position against the rules, then accept it and play on or ask the coach.

## Requirements

| Tool | Version | Check with |
| --- | --- | --- |
| Windows | 10 or 11 | |
| Python | 3.12 or newer (NumPy 2.5 needs 3.12) | `py --list` |
| Node.js | 20.19+ or 22.12+ | `node --version` |

Tested with Python 3.13 and Node 22.19 on Windows 11, and with Python 3.14 on Linux. The backend installs OpenCV (`opencv-python-headless`) and NumPy from prebuilt wheels: no compiler is needed, but the first install downloads about 60 MB.

> **Use a normal Windows folder** such as `C:\dev\ConnectFourVision`. Running the Windows commands below on a WSL path (`\\wsl.localhost\...`) breaks `npm run`, because `cmd.exe` cannot use a UNC path as its working directory.

## Quick start (PowerShell)

Run every command from the repository root. Use two terminals.

### Terminal 1: backend (FastAPI, port 8000)

First time only (after pulling Iteration 3, run the `pip install` line again: it adds OpenCV and NumPy):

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

1. Red moves first in a new game. Click anywhere in a column, or press its number key (1–7). The piece falls to the lowest empty hole.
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
- **Side to move.** It comes from the piece counts. When both colours have the same number of pieces (possible after a photo import), the UI sends the player you chose when you accepted the photo.

## Import a photo

Open the **Import photo** tab. Everything happens on your computer: the photo goes only to the local backend.

### 1. Choose a photo

Click **Upload photo…** and pick a JPEG or PNG, or click **Use synthetic sample photo** to try it without a board. The sample is drawn by the program (see [Synthetic fixtures](#synthetic-fixtures)); it is not a photo of a real board, and the page says so.

Phone photos are turned upright using their EXIF orientation and scaled down to at most 1600 pixels on the longer side. HEIC photos (the iPhone default) cannot be opened by most browsers; share or export them as JPEG first.

### 2. Click the four corner holes, in order

Click the **centre of each corner hole**, clockwise as the board stands:

```text
 (1) o  o  o  o  o  o (2)      1  top-left hole
  o  o  o  o  o  o  o          2  top-right hole
  o  o  o  o  o  o  o          3  bottom-right hole
  o  o  o  o  o  o  o          4  bottom-left hole
  o  o  o  o  o  o  o
 (4) o  o  o  o  o  o (3)
```

Click the holes, not the corners of the plastic frame: frames differ in margin, but the holes always form an even 7 × 6 grid. The page shows which corner comes next. Once all four are placed, drag a marker (or select it with Tab and use the arrow keys; hold Shift for bigger steps) to fine-tune it. Every change reads the board again.

Corners clicked anticlockwise, or in an order that crosses over, are refused with a message saying so. **Reset corners** starts again.

### 3. Check and correct what was read

Two pictures appear side by side:

- **Left: the straightened board.** The four clicks define a perspective transform (OpenCV `getPerspectiveTransform`), which warps the photo into a front-facing view with 80 pixels between hole centres. Each circle marks the disc sampled in that hole. Uncertain holes are ringed in orange with a **?**.
- **Right: what was read**, as an editable board. Click a hole to cycle it **empty → red → yellow → empty**. A purple dot marks your corrections. They are kept if you move a corner afterwards, and cleared by **Reset corners** or a new photo.

The sampled spots are also drawn as dots on the photo itself, so you can see that each landed in its hole. Point at any hole, in either picture or the editor, to see why it was read that way, with the colour shares behind it.

### How each hole is read

The method is deliberately simple, so every decision can be explained:

1. **Sample** the pixels in a disc in the middle of the hole (a quarter of the hole spacing in radius). Staying in the middle means a click that is a little off still samples the right hole.
2. **Sort each pixel by colour** in HSV (hue, saturation, brightness). It is **red-like** if its hue is red (0–10 or 165–179 on OpenCV's 0–179 scale), **yellow-like** (hue 15–40), or **frame-blue-like** (hue 90–135). It must also be clearly coloured (saturation at least 120 of 255) and not too dark (brightness at least 60). Anything else (grey, white, the wall behind an empty hole, shadow, glare) is "other".
3. **Decide:**
   - **red** or **yellow** if at least 50% of the disc is that colour and at least 3 times as much as the other piece colour;
   - **uncertain** if at least 50% is frame blue: the sample probably missed the hole, so check the corners;
   - **empty** if at most 15% is red or yellow;
   - **uncertain** otherwise (for example 30% yellow, or a red and yellow mix).
4. **Glare check:** a hole that looks empty in the middle, but whose edge ring is at least 25% red or yellow, becomes **uncertain**. A reflection can wash out the middle of a piece, but rarely all of it.
5. **Gravity check:** a hole that looks empty under a piece becomes **uncertain**, because pieces cannot float.

The code is in `backend/connect_four_vision/vision.py`.

### Validation

Once no hole is uncertain, the corrected board is checked against the rules, and every problem found is listed:

- **Gravity:** no piece above an empty hole.
- **Piece counts:** the colours differ by at most one.
- **Wins:** at most one player has four in a row. All of that player's lines must pass through one piece that could have been played last. The winner cannot have fewer pieces than the loser.
- **Whose turn:** the player with fewer pieces moves next, or the loser after a win. When the counts are equal, either player could be next. Red is preselected, because Red normally starts, but you can pick Yellow.

**Accept position** is enabled only when nothing is uncertain and the position is valid. It replaces the current game. A finished position (a win or a full board) can be accepted to look at, but not played on. With **Turn on the coach** ticked, the coach starts analysing at once.

### After accepting

A photo shows where the pieces are, not the order in which they were played. So the game starts **from** the photo:

- the move list begins with "1–12. Start position: 12 pieces, order unknown", and new moves are numbered from 13;
- **Undo** takes back moves played since the photo, and stops there;
- the coach and the rules work exactly as in a normal game.

### Known limits

- **No real photos were tested.** Everything above was verified on synthetic photos only.
- **Board colours are assumed:** a blue frame, red and yellow pieces, and a plain background behind the empty holes that is not red, yellow or blue. A board in other colours, a red or yellow wall behind the board, or coloured objects seen through empty holes will confuse it.
- **Lighting.** Strong coloured light can push colours across the hue limits. In synthetic tests, a strong warm tint (blue channel at 60%) made every empty hole read as yellow; validation then refused the board because of impossible piece counts. A heavy washed-out haze made some pieces read as empty.
- **Glare** is caught only when some piece colour still shows at the edge of the hole. A reflection covering a whole piece reads as empty.
- **Corner clicks** within about a fifth of the hole spacing read correctly. Further off, holes are flagged uncertain ("Check the corner clicks") rather than misread.
- **Steep angles.** The perspective transform assumes a flat grid. A very oblique view also shows the inside walls of the holes, which may be misread.

## Synthetic fixtures

The automated vision tests and the **Use synthetic sample photo** button use images **drawn by the program**, not photographs. `backend/connect_four_vision/synthetic.py` renders a board with simple shapes: a blue frame, holes with shadowed rims, and shaded pieces with a ridge and a highlight. It then warps the board into a larger "photo":

- **Views:** `front`, `turned` (camera to the left), `low` (camera below), `rotated` (tilted about 7°) and `far` (small in the frame).
- **Lighting:** `even`, `dim`, `bright`, `warm`, `cool` and `side` (brightness falling across the photo), plus pixel noise.
- **Glare:** optional bright reflections on chosen pieces.

Every image is reproducible: the same arguments and seed always give the same pixels. No image files are stored in the repository; the sample photo is drawn when requested.

Measured on synthetic photos only:

| Check | Result |
| --- | --- |
| 4 positions × 5 views × 6 lightings (120 photos), each read with exact clicks and with clicks up to 0.12 of the hole spacing off (10,080 hole readings) | 0 misread, 0 uncertain |
| Glare on each piece of a 17-piece position, in 3 views (51 cases) | all 51 flagged uncertain, none misread |
| All four clicks moved inward by 0.25–0.35 of the hole spacing | some holes flagged "Check the corner clicks", none misread |
| The demo sample photo | 1 uncertain hole (the glare on the yellow piece in column 2); everything else correct |

Synthetic photos are cleaner than real ones: no lens distortion, no motion blur, perfectly uniform pieces, and no reflections from the plastic frame. **Good results here do not show that real photos will work.**

## Testing with your own photo

No photos of a physical board were available while building this iteration, so it has not been checked on one. To try your own:

1. Stand the board on a table in **even light**: daylight from a window behind you, or a ceiling light, rather than a single lamp to one side. Put something plain and light behind the board, such as a wall or a sheet of paper, so empty holes show a light colour.
2. Photograph it from in front, at roughly the height of the middle row, with the **whole grid in the frame**. Turn the flash off: it causes glare.
3. Copy the photo to the computer as **JPEG** or PNG and choose **Upload photo…**.
4. Click the four corner-hole centres in order. Check that the dots on the photo sit inside their holes, and drag a marker if a row of dots drifts.
5. Compare the editor with the photo, hole by hole. Note any hole that was **wrong**, not just uncertain: point at it and write down its reason and colour shares.
6. Correct the holes, check that validation agrees, accept, and play on.

If holes are read wrongly, the colour shares shown on hover usually say why. Typical causes are low saturation in dim or coloured light, or a background that is red or yellow. Please report what you find; it will help tune the thresholds in `vision.py`.

## Running the tests

```powershell
.\.venv\Scripts\python.exe -m pytest backend
npm --prefix frontend run build
```

The pytest suite covers the rules engine, the coach, photo reading and the API.

**Engine**

- wins horizontally, vertically and on both diagonals
- lines longer than four
- full and invalid columns
- draws
- undo, including undoing a win or a draw
- moves attempted after the game has ended
- position checks: gravity, piece counts, contradictory or impossible wins, whose turn it is (including games Yellow started)
- games that start from a position: whose turn it is, move numbering, undo stopping at the start, a finished start position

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

**Photo reading** (on synthetic photos, see [Synthetic fixtures](#synthetic-fixtures))

- every view and every lighting, read exactly
- empty and full boards
- clicks a little off (read correctly) and far off (flagged, not misread)
- glare on each piece (uncertain, not wrong), and a floating empty hole (gravity check)
- sample points mapping back onto the true hole centres
- the decision rule on mixed colour samples
- corners in the wrong order, degenerate or outside the photo; files that are not images
- reproducible rendering

**API**

- the full photo flow: read the sample photo, correct the glare hole, check, accept, ask the coach
- position checks and starting from a position, including Yellow to move, a finished position, and refusals
- the coach endpoint and its error codes
- a newer analysis stopping an older one
- game requests staying fast while the coach thinks
- requests over the 32 MB size limit being refused

The frontend build type-checks the TypeScript and produces `frontend/dist/`.

## Project layout

```text
backend/
  connect_four_vision/
    engine.py       Rules engine: board, gravity, turns, wins, draws, undo, position checks. No web or UI imports.
    coach.py        Coach search: quick checks, alpha-beta, iterative deepening, explanations.
    coach_service.py  Runs the coach in a worker process; newer requests cancel older ones.
    vision.py       Photo reading: corner checks, perspective rectification, cell sampling and classification.
    synthetic.py    Draws SYNTHETIC board photos for the tests and the demo sample.
    examples.py     Built-in demo move sequences.
    api.py          FastAPI app holding one in-memory game; a thin layer over the engine, coach and vision.
  tests/            pytest suite for the engine, the coach, photo reading and the API
  requirements.txt  Pinned Python dependencies
  pyproject.toml    pytest settings
frontend/
  src/
    App.tsx         Page layout, tabs, actions, keyboard shortcuts
    api.ts          Calls to the backend
    photo.ts        Opens a photo in the browser: upright, scaled down, re-encoded as JPEG
    useCoach.ts     Requests analyses; aborts and ignores stale ones
    components/     Board, GameStatus, MoveList, CoachPanel,
                    PhotoImport, CornerPicker, RectifiedView, BoardEditor
  vite.config.ts    Dev server; forwards /api/* to the backend on 127.0.0.1:8000
```

The engine knows nothing about HTTP or React. The coach and the photo import reuse it for legal moves, gravity, turns and outcomes. The vision module only labels holes; the engine decides whether the result is a legal position.

### Conventions

- **Columns** are 0–6 in the engine and the API and are shown as 1–7 in the UI. Error messages meant for people already use 1–7, for example "Column 1 is full."
- **Rows** are numbered top-down in the code and the API: row 0 is the top row and row 5 the bottom, the same way a photo of the board is read. The UI counts rows from the bottom ("Column 2, row 1" is the bottom hole of column 2).
- **Red** moves first in a new game. A position from a photo may have been reached with either player starting.
- **Photo coordinates** are pixels from the top-left corner of the (upright, scaled-down) photo.

## API

Every `/api/game...` endpoint returns the full game state: board, moves, current player, status, winner, winning cells and legal columns. It also returns `origin` (`new`, `example`, `coach_example` or `photo`), `start_board` (the board before the first listed move) and `first_move_number`.

| Method | Path | Body | Effect |
| --- | --- | --- | --- |
| GET | `/api/game` | | Current state |
| POST | `/api/game/moves` | `{"column": 0-6}` | Drop the current player's piece |
| POST | `/api/game/undo` | | Take back the last move |
| POST | `/api/game/new` | | Empty board |
| POST | `/api/game/example` | | Load the example opening |
| POST | `/api/game/coach-example` | | Load the coach example (Red must block) |
| POST | `/api/game/position` | `{"board": [[...]], "to_move": null}` | Start a game from a position (origin `photo`) |
| POST | `/api/coach` | `{"board": [[...]], "to_move": null, "time_budget_ms": 1000}` | Rank every legal column of the given board; does not change the game |
| POST | `/api/position/check` | `{"board": [[...]], "to_move": null}` | List rule problems, whose turn it is and the status; changes nothing |
| POST | `/api/vision/read` | `{"image": "data:image/jpeg;base64,...", "corners": [[x, y], ...]}` | Read a photo: the straightened view as a JPEG, and a label, colour shares, sample point and reason for each of the 42 holes |
| GET | `/api/vision/sample-photo` | | The synthetic sample photo (JPEG) |
| GET | `/api/health` | | Liveness check |

Boards are rows top-down, with `null` for empty and `"red"`/`"yellow"` for pieces. `to_move` is optional. It matters only when both colours have the same number of pieces; otherwise the counts decide, and a conflicting `to_move` is reported as a problem. `corners` are the centres of the top-left, top-right, bottom-right and bottom-left holes, in photo pixels.

The coach, position-check and photo-reading endpoints are stateless. A move the rules forbid, such as a full column, a finished game or nothing to undo, returns **409** with a readable `detail`. So does asking the coach about a finished game. A malformed request returns **422**, as do an impossible board (floating piece, wrong piece counts), an unreadable image and bad corners. Requests over 32 MB return **413**. Interactive docs are at http://127.0.0.1:8000/docs while the backend runs.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Red banner "Can't reach the backend on port 8000" | Start the backend in terminal 1, then press **Retry**. |
| `npm : ... running scripts is disabled on this system` | Type `npm.cmd` instead of `npm`, or run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once. |
| `'py' is not recognized` | Install Python from python.org with the "py launcher" option, or use `python -m venv .venv`. |
| `Port 5173 is already in use` or `address already in use` for port 8000 | Another copy is already running. Close it, or stop the program that uses that port. |
| `tsc` prints its help text, or "UNC paths are not supported" | The project is on a `\\wsl.localhost\...` path. Clone it into a normal Windows folder. |
| Coach stays on "Analysing…" much longer than the think time | The backend starts a separate worker process for the coach. Check terminal 1 for errors, then restart the backend. |
| `ModuleNotFoundError: No module named 'cv2'` or `'numpy'` | Run the `pip install -r backend\requirements.txt` line again; Iteration 3 added OpenCV and NumPy. |
| "This browser can't open that file" | Use a JPEG or PNG. Convert HEIC photos to JPEG first. |
| "The corners go anticlockwise" | Click top-left, top-right, bottom-right, then bottom-left. Press **Reset corners** to start again. |
| Many holes uncertain with "Check the corner clicks" | A corner marker is off its hole. Check that the dots on the photo sit inside the holes, and drag the markers. |
| Many holes uncertain or wrong on a real photo | See [Testing with your own photo](#testing-with-your-own-photo): even light, no flash, a plain light background. |

## Roadmap

Each iteration is a usable app on its own.

1. **Playable digital board** ✅: two-player game, win and draw detection, undo, example.
2. **Coach mode** ✅: rank every legal column for the side to move with an alpha-beta search, and explain only what the search can prove.
3. **Read a photographed board** ✅: click the four corner holes, rectify the image, classify each hole, correct it, validate it and accept the position. Tested on synthetic photos only.
4. **Track a live game or recorded video**: record a move only after stable, legal observations.
5. **Replay and review**: timeline, coach on historical positions, a missed-block insight, JSON import and export.
6. **GitHub-ready release**: screenshots, guides and CI.
