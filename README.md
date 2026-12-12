# Connect Four Vision

[![CI](https://github.com/Dragontory/ConnectFourVision/actions/workflows/ci.yml/badge.svg)](https://github.com/Dragontory/ConnectFourVision/actions/workflows/ci.yml)

Point a webcam at a physical Connect Four board, and the app reconstructs the game, lets you replay it, and offers an optional Coach that ranks the best next moves. It runs locally on a regular Windows laptop CPU, with no accounts, API keys, paid services or GPU.

![The app tracking its demo recording: the camera picture with a sampling dot on every hole, beside the board it reconstructs move by move](docs/images/tracking-demo.gif)

*The running app tracking its built-in demo recording: the camera picture with a dot on every sampled hole (left), and the board it reconstructs (right). The status shows a move being confirmed, and "View blocked" while a hand covers the board. The recording is **computer-generated**, not filmed, and the GIF runs faster than real time.*

> **Status: complete (all six planned iterations).** The digital board, Coach, photo import, live tracking, replay, review and game files all work.
>
> **Not yet tested with a real board or a real webcam.** Photo reading and tracking have been tested only on **synthetic (computer-generated) images and recordings**, including a fake webcam fed with them. See [Test results](#test-results) and [Physical-board checks](#physical-board-checks).

## Contents

- [What it does](#what-it-does)
- [60-second demo](#60-second-demo)
- [Windows quick start](#windows-quick-start)
- Using the app: [How to play](#how-to-play) · [Coach mode](#coach-mode) · [Import a photo](#import-a-photo) · [Track a live game](#track-a-live-game) · [Replay and review](#replay-and-review)
- [Camera calibration guide](#camera-calibration-guide)
- [Coach algorithm and limitations](#coach-algorithm-and-limitations)
- [Architecture](#architecture)
- [Running the tests](#running-the-tests) · [Test results](#test-results) · [Synthetic fixtures](#synthetic-fixtures) · [Physical-board checks](#physical-board-checks)
- [Known failure cases](#known-failure-cases)
- [Troubleshooting](#troubleshooting)
- [Roadmap](#roadmap)

## What it does

- **Play** two-player Connect Four on the standard upright board: 7 columns (numbered 1–7) and 6 rows. Red moves first. Click a column or press **1–7**. Wins (horizontal, vertical, both diagonals) and draws are detected, and **Undo**, **New game** and **Load example** work as you would expect.
- **Coach** (optional): ranks every legal column for the player to move, marks the top pick on the board, and explains each choice with facts the search can prove. You still choose the move.
- **Import photo**: upload a photo of a board, click the four corner holes, and see the straightened board with every sampled spot marked. Correct any hole, let the app check the position against the rules, then play on from it or ask the coach.
- **Track live**: watch a real game through the webcam, or analyse an uploaded recording (a computer-generated demo recording is built in). A move is recorded only once several frames agree on exactly one legal drop by the player to move. Hands, flicker and repeated frames are ignored. Missed moves pause recording and offer a resync instead of a guess.
- **Replay**: step through any game with the board, the move list and the video in step. The coach analyses whichever position is on show, and trying another move **explores** without changing the recorded game.
- **Review**: flags the first move that let the opponent win immediately although a safe move existed, with the winning reply and a safe alternative.
- **Game files**: export a game as versioned JSON (start position, moves, timestamps) and import it again.

## 60-second demo

No camera or board needed. Start the app ([Windows quick start](#windows-quick-start)), open **http://localhost:5173**, and follow the steps in order. The clicking takes about a minute; the demo recording is then analysed for about 30 seconds on its own before the last step.

| When | Do this | You should see |
| --- | --- | --- |
| 0:00 | **Track live → Use demo recording** | "Preparing the demo recording…". It is made the first time you ask, in under a minute. Carry on meanwhile. |
| 0:05 | **Play → Coach example** | The coach turns on and marks **column 7**: "Blocks Yellow's immediate win." Every other column is a **Proven loss**. |
| 0:15 | **Review example** | Yellow wins on move 16. The **Review** card flags **move 7**: Red played column 7 although Yellow threatened column 6. |
| 0:25 | **Show the position before move 7**, then press **→** and **←** | The board, the move list and the replay bar step together. Before move 7, the coach says **Best for Red on move 7: column 6**. |
| 0:45 | **Track live**: once the recording shows, click the centres of its four corner holes, clockwise from the top-left, then **Start tracking** | A dot on every hole. The moves then appear one by one as the recording is analysed, with **View blocked** while a hand covers the board, until **Game over**: Red wins on move 13. |
| 1:30 | **Replay in Play tab** | The recording above the board. Stepping through the moves moves the video, and playing the video moves the board. |

![Replaying the review example: the position before move 7, with the coach recommending column 6 and the replay bar showing position 7 of 17](docs/images/coach-replay.png)

## Windows quick start

### Requirements

| Tool | Version | Check with |
| --- | --- | --- |
| Windows | 10 or 11 | |
| Python | 3.12 or newer (NumPy 2.5 needs 3.12) | `py --list` |
| Node.js | 20.19+ or 22.12+ | `node --version` |
| Browser | Microsoft Edge (tested) or Chrome, for the camera and video features | |

Tested with Python 3.13, Node 22.19 and Edge on Windows 11, and with Python 3.12, Python 3.14 and Node 22.24 on Linux. The backend installs OpenCV (`opencv-python-headless`) and NumPy from prebuilt wheels: no compiler is needed, but the first install downloads about 60 MB.

> **Use PowerShell in a normal Windows folder** such as `C:\dev\ConnectFourVision`. Running the Windows commands below on a WSL path (`\\wsl.localhost\...`) breaks `npm run`, because `cmd.exe` cannot use a UNC path as its working directory. If your clone is inside WSL, use the bash commands in [Linux or WSL](#linux-or-wsl-bash) instead.

### Install and start (PowerShell)

Clone the repository, then run every command from its root folder, in two terminals.

**Terminal 1: backend (FastAPI, port 8000).** First time only:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Start it:

```powershell
.\.venv\Scripts\python.exe -m uvicorn connect_four_vision.api:app --app-dir backend --reload --reload-dir backend --port 8000
```

The commands call the virtual environment's `python.exe` directly, so you never need to run `Activate.ps1`, which PowerShell's default execution policy often blocks.

**Terminal 2: frontend (Vite, port 5173).** First time only:

```powershell
npm --prefix frontend ci
```

Start it:

```powershell
npm --prefix frontend run dev
```

Open **http://localhost:5173**. Stop either server with `Ctrl+C`. If the page shows "Can't reach the backend on port 8000", start terminal 1 and press **Retry**.

### Linux or WSL (bash)

The PowerShell commands above fail in a bash terminal, WSL's included:

- bash reads `\` as an escape character, so `.\.venv\Scripts\python.exe` becomes `..venvScriptspython.exe`;
- `py` is not the Windows Python launcher;
- WSL's `npm` may be the Windows one, which reports `node: not found`.

In bash, use a Linux Python and a Linux Node, from the repository root. First time only:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
```

On Ubuntu, if `venv` fails, install it with `sudo apt install python3-venv`. Python must be 3.12 or newer (`python3 --version`).

You also need a Linux Node.js 20.19+ or 22.12+. If `node --version` says "not found", install Node 22 for your user with [nvm](https://github.com/nvm-sh/nvm) (its official installer):

```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.42.0/install.sh | bash
```

Then open a new terminal and run:

```bash
nvm install 22
npm --prefix frontend ci
```

Start the app in two terminals:

```bash
# Terminal 1: backend
.venv/bin/python -m uvicorn connect_four_vision.api:app --app-dir backend --reload --reload-dir backend --port 8000

# Terminal 2: frontend
npm --prefix frontend run dev
```

Open **http://localhost:5173**. On WSL, a Windows browser works, because WSL forwards `localhost` to Windows. In the test commands below, use `.venv/bin/python` in place of `.\.venv\Scripts\python.exe`.

This route was checked in WSL Ubuntu with Python 3.14 and Node 22.24, from a copy of the repository:

- the install runs;
- both servers start;
- Windows reaches the page and the API on `localhost`.

## How to play

1. Red moves first in a new game. Click anywhere in a column, or press its number key (1–7). The piece falls to the lowest empty hole. Hovering a column previews where the piece will land.
2. The panel says whose turn it is and which move comes next (for example, "Red to move" and "Move 9"), and lists every move.
3. Connecting four rings the winning pieces, fades the others and ends the game. A full board with no four in a row is a draw. Further clicks do nothing until you press **Undo** (which takes back any move, including a winning one) or **New game**.
4. To look back, use the replay bar under the board, the arrow keys or the move list; see [Replay and review](#replay-and-review).
5. **Load example** plays columns 4, 4, 4, 4, 3, 2, 5, 6. Red is then to move, with three in a row along the bottom, blocked at both ends by Yellow.

The game lives in the backend's memory. Refreshing the page keeps it; restarting the backend starts a new game, so [export it](#game-files-json) first if you want to keep it.

## Coach mode

Turn on the **Coach** switch. It analyses the board on screen whenever the board changes, using up to the **Think time** you pick (0.5–5 s). The panel says "Analysing…" while it works; you can keep playing.

- The **top recommendation** gets a green label above its column and a dashed green ring where the piece would land.
- The **ranked list** below the switch shows every legal column, best first. Full columns are left out.
- **Coach example** loads columns 3, 4, 4, 5, 5, 6 and switches the coach on. Yellow has three in a row along the bottom and threatens column 7. Expect column 7 at the top with "Blocks Yellow's immediate win.", and every other column marked **Proven loss** with "Lets Yellow win immediately in column 7."

How the search works and where it falls short: see [Coach algorithm and limitations](#coach-algorithm-and-limitations).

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

![The synthetic sample photo after the four clicks: the straightened board with every sampled disc marked (left) and the board as read (right), with the glare hole in column 2 flagged as uncertain](docs/images/photo-read.png)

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

What can go wrong with photos: see [Known failure cases](#known-failure-cases).

## Track a live game

Open the **Track live** tab and choose what to watch:

- **Use camera**: the browser asks for permission the first time (see [Camera permissions](#camera-permissions)).
- **Upload recording…**: a video of a game, in MP4 (H.264) or WebM.
- **Use demo recording**: a generated 26-second recording of a 13-move game with hands in the way. It is computer-generated, the page says so, and it needs no camera. It is made the first time you ask for it: about 20 seconds on Linux and 45 on a Windows laptop. It is then kept until the backend restarts.

Frames go only to the local backend. Nothing is uploaded or saved.

### 1. Calibrate once

Click the centres of the four corner holes, clockwise from the top-left, as when [importing a photo](#2-click-the-four-corner-holes-in-order). For a camera, first press **Take a still**. For a recording, pick a frame where the board is clearly visible with the slider. Check that a dot sits inside every hole, then press **Start tracking**. The [Camera calibration guide](#camera-calibration-guide) covers camera placement, lighting and when to recalibrate.

### 2. Play

The camera picture (or the recording) is shown beside the tracked board. Dots on the picture show what each hole reads in the latest frame: white for empty, red or yellow for a piece, orange for unclear.

A move is recorded only when **both** of these hold:

1. **Exactly one legal drop.** One new piece is visible, in the hole a piece dropped into that column would land in, in the colour of the player to move, and every other hole matches the game so far. For tracking, a piece must fill at least 80% of the sampled disc (photos need 50%), so a hand or sleeve of roughly the right colour reads as unclear rather than as a piece.
2. **Stable.** The same reading appears in **3 frames in a row, spanning at least 0.4 seconds**.

The time recorded with a move is when its piece was first seen. That is seconds into the recording, or, for a camera, seconds since **Start tracking**, not counting time with the camera off. This keeps move times in step with the kept camera video, which leaves out the same time.

What does **not** become a move:

| What happens | What the tracker does |
| --- | --- |
| A hand or arm in front of the board | The status shows **View blocked**: holes are unclear, or pieces seem to appear in impossible places. Nothing is recorded. Tracking carries on by itself once the view is clear. |
| A piece falling past the holes | It appears above an empty hole for a frame or two, which is never a legal drop. |
| Flicker: a frame that misreads, an exposure change or a reflection | One odd frame breaks the run of 3 agreeing frames, so it never counts. Glare on a piece already recorded is tolerated. |
| Repeated frames: the same image twice, or a timestamp that does not move forward | Skipped. They do not count towards the 3 frames. |
| A hand resting on the board, hiding a piece | After 0.4 s it reads as "a piece disappeared": **Out of sync**. Nothing is recorded. Remove the hand and tracking resumes. |

### Missed moves and resync

If a steady view shows anything other than the game so far plus one legal drop, the tracker goes **Out of sync** and says why. For example: "2 new pieces appeared at once (columns 4, 5). Moves were missed, and the order they were played in is unknown." Other reasons are a piece of the wrong colour, a piece above an empty hole, a piece gone, or the board cleared. It **never** guesses the order of missed moves.

Press **Resync…** to see the position the camera last saw steadily. Correct any hole, check that the position is legal, choose who moves next if the counts allow either player, and press **Resync from this position**. This starts a new **segment** in the move list:

```text
Segment 1 · 0:00.4   Started from an empty board.
  1. Red → column 4                        0:11.9
Segment 2 · 0:23.1   Resynced: 2 piece(s) appeared without being seen. The order of unseen moves is unknown.
  1–3. Start position: 3 pieces, order unknown
  4. Yellow → column 3                      0:29.8
```

If the board goes back to matching the game (for example, a wrongly dropped piece is taken out again), tracking resumes without a resync. If tracking starts on a board that already has pieces, the same panel offers **Start from this position**.

### Controls

- **Turn camera off / Turn camera on** (camera, above the picture): turning the camera off really releases it, so its light goes off. Tracking pauses, and the game so far, the corners and any still you took are kept.
  - Turning it on carries on where you were, with no need to recalibrate if the camera and board have not moved.
  - Moves made while it was off are checked as on **Resume**: a single new piece is recorded as usual, and more than one shows up as missed moves.
  - If the camera comes back with a picture of a different shape (another camera was picked), you are asked to click the corners again.
- **The camera is on only while you can see it.** Switching to another tab of the app, or to another browser tab, or minimising the browser, turns the camera off. Coming back turns it on again and carries on tracking, unless you turned it off yourself, in which case it stays off until you press **Turn camera on**.
- **Pause / Resume** (camera): frames are ignored while paused, but the camera stays on. Moves made meanwhile show up as missed moves when you resume.
- **Pause analysis / Continue analysis** (recording): a recording is analysed at 5 frames per second of video, as fast as the computer allows (the demo recording takes about 30 seconds). It is read from start to end. Analysis pauses by itself when the board has been out of sync for 2 seconds, so you can resync at that point.
- **Recalibrate**: click the corners again; the game so far is kept.
- **Replay in Play tab**: copies the tracked game, every segment with its move times, to the Play tab, with its video, and turns the coach on. See [Replay and review](#replay-and-review). You can come back and keep tracking; press it again for the latest moves.
- **Change source**: stops the camera or closes the recording.
- **Keep the camera video for the replay** (on the first screen, on by default): records the camera in the browser while tracking, so the replay can show it. The time with the camera off is left out, so it stays one video. It stays in the browser tab's memory, about 7.5 MB a minute, and is never uploaded. Use **Save video** in the Play tab to keep it.

### Camera permissions

- The browser asks once per site. If you blocked it, click the camera icon at the right of the address bar (or the padlock), set Camera to **Allow**, and press **Use camera** again.
- On Windows, check **Settings → Privacy & security → Camera**: "Camera access" and "Let desktop apps access your camera" must be on.
- Only one app can use a camera at a time. Close the Camera app, Teams, Zoom and similar before you start.
- Browsers allow cameras only on secure pages. `http://localhost:5173` counts as secure; opening the app via an IP address such as `http://192.168.x.x:5173` does not.
- The preview is not mirrored: it shows the board as the camera sees it.

### Running without hardware

- **In the app:** **Use demo recording** needs neither a camera nor a board.
- **A recording file:** write the same demo to a WebM file and upload it with **Upload recording…**:

  ```powershell
  Push-Location backend; ..\.venv\Scripts\python.exe -m connect_four_vision.synthetic ..\demo.webm; Pop-Location
  ```

- **A fake webcam (optional):** Edge and Chrome can play a Y4M file as if it were a webcam. This exercises the camera path end to end. The command writes the demo game with a 10-second empty board at the start, to leave time to calibrate. The file is about 80 MB. The second command opens Edge with a separate profile, so it works even if Edge is already open:

  ```powershell
  Push-Location backend; ..\.venv\Scripts\python.exe -m connect_four_vision.synthetic ..\camera.y4m; Pop-Location
  & "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe" --user-data-dir="$env:TEMP\cfv-fake-camera" --use-fake-device-for-media-stream --use-file-for-fake-video-capture="$PWD\camera.y4m" http://localhost:5173
  ```

  Then choose **Track live → Use camera**, take a still and click the corners. If the first moves are played before you press **Start tracking**, the tracker sees pieces already on the board and offers **Start from this position**. The fake camera loops when the file ends, so the board empties and the tracker reports it as out of sync. It also starts the file again each time the camera is turned back on, for example after you switch tabs, with the same effect. A real camera shows the board as it is.

## Replay and review

Every game in the Play tab can be replayed: games played on the digital board, photo starts, the examples, tracked games and games loaded from a file.

### Step through a game

- Use the replay bar under the board: **⏮** first, **◀** previous, **▶** next, **⏭** last, or drag the slider. On the keyboard, **←** and **→** step, and **Home** and **End** jump.
- Click any move in the move list to jump to the position after it. The first row is the start position.
- The board, the highlighted row of the move list and the replay bar ("Move 7: Red → column 7", "position 8 of 17") always show the same position. For a tracked game the bar also shows the move's time.
- **The coach analyses the position on show.** Turn it on and step through the game: it ranks the moves for that position ("Best for Red on move 7: column 6").
- Stepping back changes nothing. At the last position of a game played on the digital board, play carries on as before.

### Explore without changing the game

Click a column while an earlier position is on show, or any position of a tracked game. The move is played in an **exploration**, a side line that is not part of the game:

- a purple banner says "Exploring from move 6: 1 move tried. The recorded game is unchanged.";
- the tried moves are listed under the position they start from, and the coach follows them;
- **Undo** takes back tried moves;
- **Back to the recording**, a replay button or a click in the move list drops them.

Which games grow when you play: a game played on the digital board (new games, the examples, photo starts and files of those) grows when you play at its last position, and **Undo** shortens it. A **tracked** game records what happened at a real board, so it never changes: moves explore, and **Undo** only takes back explored moves.

### Video in step with the moves

After **Track live → Replay in Play tab**, the video appears above the board:

- for an uploaded recording or the demo recording, the video itself;
- for a camera, the camera video kept while tracking (see [Controls](#controls)). **Save video** downloads it as a WebM file.

Stepping through the moves moves the video to the moment each piece was first seen. Playing or scrubbing the video moves the board to the position on screen. Exploring pauses the video. A game file keeps the move times and the video's name, but not the video. After importing one, press **Open video…** to watch the game again, or **Load the demo recording** for the demo.

### Post-game review

The **Review** section under the move list checks every move of the game:

- It flags **the first move that let the opponent win immediately while a safe move existed**. A safe move is one after which the opponent cannot win with their next piece. A move that wins at once counts as safe.
- For that move it shows the column played and why it was a mistake: it did not block an existing threat, or it opened the hole above it. It also shows the opponent's winning reply, and whether the opponent took it or missed it.
- It suggests a **safe alternative**: a winning move if there was one, otherwise the safe column nearest the centre. It says whether that move blocks the threat, and lists the other safe columns.
- **Show the position before move N** jumps there, so the coach can analyse it.
- Later moves with the same mistake are listed below, and every flagged move is marked **allowed a win** in the move list.

<img src="docs/images/review-card.png" width="381" alt="The review card for the review example: first flagged move, move 7, Red played column 7; Yellow could win at once in column 6 and missed it; column 6 would have blocked">

Its limits: only one move ahead is checked, so mistakes that lose more slowly are not flagged. When every move would have lost at once, as against two threats, nothing is flagged, because the real mistake came earlier. Each segment of a tracked game is reviewed on its own, because the moves between segments are unknown.

**Review example** loads a sample game: columns 3 4 4 5 4 7 7 4 6 6 4 4 3 5 2 5, which Yellow wins on move 16. The review flags **move 7** first. Yellow threatened column 6 along the bottom, but Red played column 7. Yellow could have won in column 6 but missed it, and column 6 was Red's only safe move. It also lists move 15, where Red played column 2 and Yellow won in column 5.

### Game files (JSON)

**Export game** downloads the game as `connect-four-<origin>-<date>-<time>.json`. **Import game…** loads such a file and replaces the current game. Every move is replayed against the rules first, so a damaged file is refused with the reason, and the current game is kept.

A file holds the game as recorded: each segment's start position, the moves and their times, where the game came from and the name of its video. It does not hold explored moves, the video itself or the coach settings. Version 1 looks like this:

```json
{
  "format": "connect-four-vision-game",
  "version": 1,
  "exported_at": "2026-12-11T09:30:00Z",
  "origin": "tracked",
  "video": {"name": "demo recording", "synthetic": true},
  "segments": [
    {
      "reason": "start",
      "start_time": 0.4,
      "note": "Started from an empty board.",
      "start": {
        "board": [".......", ".......", ".......", ".......", ".......", "......."],
        "to_move": "red"
      },
      "moves": [
        {"column": 4, "player": "red", "time": 1.6},
        {"column": 7, "player": "yellow", "time": 3.4}
      ]
    }
  ],
  "result": {"status": "in_progress", "winner": null}
}
```

| Field | Meaning |
| --- | --- |
| `format`, `version` | Always `"connect-four-vision-game"` and `1`. A file with a higher version is refused with "It was probably saved by a newer version of the app." |
| `origin` | `new`, `example`, `coach_example`, `review_example`, `photo` or `tracked`. Tracked games stay read-only after import; the others can be continued. |
| `video` | The name of the video the times refer to, and whether it is computer-generated; `null` without one. |
| `segments` | One for a digital game. A tracked game starts a new one at each resync (`"reason": "resync"`), because the order of the missed moves is unknown. |
| `start.board` | Six strings, top row first: `R` red, `Y` yellow, `.` empty. A photo start has pieces here. |
| `start.to_move` | Who moves first in the segment: needed when both colours have the same number of pieces, `null` for a finished position. |
| `moves[].column` | **1–7**, as in the app. |
| `moves[].time` | Seconds into the video, or since tracking started; `null` for moves played on the digital board. Times may not go backwards. |
| `player`, `result`, `exported_at` | For people reading the file. On import, `player` and `result` must match the replayed moves; `exported_at` is ignored. |

Only `format`, `version`, `segments`, each segment's `start.board` and `moves` list (which may be empty), and each move's `column` are required, so a hand-written file can be short.

## Camera calibration guide

Tracking reads every frame through one fixed calibration: the four corner-hole positions you click. Good placement and a careful calibration matter more than anything else.

### 1. Place the camera

- **Fix the camera** on a stand, a pile of books or a tripod. Do not hold it: the calibration assumes that neither the camera nor the board moves.
- **Face the board from the front**, at about the height of the middle row. A camera off to one side works (the demo recording is filmed from the left), but a steep angle shows the inside walls of the holes, which can be misread.
- **Keep the whole grid in view**, with a little margin, and fill as much of the picture as you can.

### 2. Light it

- Light the board evenly from the front or from above. Avoid a window behind the board (the board becomes a silhouette) and a single lamp to one side (glare).
- Put a plain, light background behind the board: empty holes then read as empty. A red, yellow or blue wall, or coloured objects seen through the holes, will confuse the reader.
- Turn off flickering lights if the status keeps saying **View blocked**.

### 3. Click the corners

1. **Track live → Use camera → Take a still** (for a recording, pick a frame with the slider where the board is clearly visible).
2. Click the **centres** of the corner holes, clockwise as the board stands: **top-left, top-right, bottom-right, bottom-left**. Use the holes, not the corners of the plastic frame. See the diagram under [Import a photo](#2-click-the-four-corner-holes-in-order).
3. A dot appears on every hole, coloured by what it reads: white empty, red, yellow, or orange for unclear. **Every dot must sit inside its hole.** If a row of dots drifts, drag the nearest corner marker (or select it with Tab and use the arrow keys).
4. Press **Start tracking**. With an empty board, expect **Tracking: Watching for Red's move.**

In synthetic tests, clicks up to about a fifth of the hole spacing off still read every hole correctly. Further off, holes are flagged unclear ("Check the corner clicks") rather than misread.

### 4. Check it before a real game

Drop one piece and take your hand away: it should appear in the move list about half a second later. Then hold your hand in front of the board: expect **View blocked**, and nothing recorded. The full checklist is in [Testing with a real camera](#testing-with-a-real-camera).

### When to recalibrate

Press **Recalibrate** (the game so far is kept) when:

- the camera or the board moved: everything reads as unclear, and a long **View blocked** suggests recalibrating after 3 seconds;
- the camera changed resolution: "This frame is 640×480, but the calibration was made on…";
- the light changed a lot, for example a lamp switched on.

There is no automatic re-alignment: a moved camera is never corrected silently.

## Coach algorithm and limitations

The coach lives in `backend/connect_four_vision/coach.py`. It reuses the engine's board checks but searches on its own fast bitboard.

### How the search works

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

## Architecture

Two local processes: a **React + TypeScript** frontend that you open in the browser, and a **FastAPI** backend in Python that holds the game and does all the rules, vision and search work. Nothing leaves the computer.

```mermaid
flowchart LR
    subgraph browser["Browser: React + TypeScript (frontend/src)"]
        ui["Play, Import photo and Track live tabs"]
        media["Webcam, video file or photo"]
    end
    subgraph backend["FastAPI backend on port 8000 (backend/connect_four_vision)"]
        api["api.py: one game record, replay cursor, exploration"]
        engine["engine.py: rules"]
        coach["coach.py: search, in a worker process"]
        vision["vision.py: read the 42 holes"]
        tracking["tracking.py + tracker.py: frames to moves"]
        record["record.py: game records and JSON files"]
        review["review.py: post-game review"]
    end
    media --> ui
    ui -- "JSON over HTTP, /api/* through the Vite proxy" --> api
    api --> engine
    api --> coach
    api --> vision
    api --> tracking
    api --> record
    api --> review
    tracking --> vision
    coach --> engine
    tracking --> engine
    record --> engine
    review --> engine
```

The **engine** owns the rules (legal moves, gravity, turns, wins, draws, undo, position checks) and knows nothing about HTTP or React. Everything else reuses it: the coach, the photo import, the tracker, the records and the review. The vision module only labels holes; the engine decides whether a position is legal, and the tracker decides whether a change is a move.

**From a camera frame to a move:**

1. The browser draws the current video frame on a canvas (at most 5 per second for a camera) and posts it as a JPEG with its time to `/api/track/frame`.
2. `tracking.py` passes the frame and the fixed calibration to `vision.py`, which straightens the board and labels each of the 42 holes: empty, red, yellow or unclear.
3. `tracker.py` compares the labels with the game so far. It records a move only after 3 agreeing frames over at least 0.4 s show exactly one legal drop, which the engine then plays. Anything else is "View blocked" or "Out of sync".
4. **Replay in Play tab** turns the tracker's segments into a game record (`record.py`). The review (`review.py`) checks it, and the coach analyses whichever position is on show.

### Project layout

```text
.github/workflows/ci.yml   CI: backend tests on Windows and Linux, frontend build
backend/
  connect_four_vision/
    engine.py       Rules engine: board, gravity, turns, wins, draws, undo, position checks. No web or UI imports.
    coach.py        Coach search: quick checks, alpha-beta, iterative deepening, explanations.
    coach_service.py  Runs the coach in a worker process; newer requests cancel older ones.
    vision.py       Photo reading: corner checks, perspective rectification, cell sampling and classification.
    tracker.py      Turns per-frame hole labels into moves: stability, one legal drop, segments, resync.
    tracking.py     A tracking session: fixed calibration + reading each frame + the tracker.
    record.py       Game records (segments of timed moves), the replay timeline and the JSON file format.
    review.py       Post-game review: moves that allowed an immediate win while a safe move existed.
    synthetic.py    Draws SYNTHETIC photos and recordings (hands, falling pieces, flicker) for tests and demos.
    examples.py     Built-in demo move sequences.
    api.py          FastAPI app holding one game record with a replay cursor and an exploration;
                    a thin layer over the engine, coach, vision, tracking and review.
  tests/            pytest suite for the engine, the coach, photo reading, tracking, records, the review and the API
  requirements.txt  Pinned Python dependencies
  pyproject.toml    pytest settings, including the "synthetic" marker
docs/images/        The screenshots and the GIF in this README, taken from the running app
frontend/
  src/
    App.tsx         Page layout, tabs, actions, keyboard shortcuts
    api.ts          Calls to the backend
    photo.ts        Opens a photo in the browser: upright, scaled down, re-encoded as JPEG
    frames.ts       Captures video frames, seeks recordings, formats times
    useCoach.ts     Requests analyses; aborts and ignores stale ones
    components/     Board, GameStatus, MoveList, CoachPanel, ReplayBar, ReplayVideo, ReviewPanel,
                    PhotoImport, CornerPicker, RectifiedView, BoardEditor, PositionReview,
                    TrackView
  vite.config.ts    Dev server; forwards /api/* to the backend on 127.0.0.1:8000
```

### Conventions

- **Columns** are 0–6 in the engine and the API and are shown as 1–7 in the UI and in game files. Error messages meant for people already use 1–7, for example "Column 1 is full."
- **Rows** are numbered top-down in the code and the API: row 0 is the top row and row 5 the bottom, the same way a photo of the board is read. The UI counts rows from the bottom ("Column 2, row 1" is the bottom hole of column 2).
- **Red** moves first in a new game. A position from a photo may have been reached with either player starting.
- **Photo coordinates** are pixels from the top-left corner of the (upright, scaled-down) photo.

### API

Every `/api/game...` endpoint (except export) returns the full state. The game fields describe the **position on show**: board, moves, current player, status, winner, winning cells and legal columns, plus `origin` (`new`, `example`, `coach_example`, `review_example`, `photo` or `tracked`), `start_board` (the board before the first listed move) and `first_move_number`. Then come:

- `record`: the whole game, with segments, timed moves, whether it is editable, and the video name;
- `timeline`: every position in order;
- `cursor`: the timeline index on show;
- `exploration`: the tried moves, or `null`;
- `can_undo`;
- `review`: the flagged moves.

| Method | Path | Body | Effect |
| --- | --- | --- | --- |
| GET | `/api/game` | | Current state |
| POST | `/api/game/moves` | `{"column": 0-6}` | Drop the current player's piece: extends a digital game at its end, otherwise explores |
| POST | `/api/game/undo` | | Take back a tried move, or the last move of a digital game |
| POST | `/api/game/goto` | `{"index": 7}` | Show another position of the game (drops any exploration) |
| POST | `/api/game/stop-exploring` | | Back to the recorded position |
| POST | `/api/game/new` | | Empty board |
| POST | `/api/game/example` | | Load the example opening |
| POST | `/api/game/coach-example` | | Load the coach example (Red must block) |
| POST | `/api/game/review-example` | | Load the review sample game |
| POST | `/api/game/from-tracking` | `{"video": {"name": "game.webm", "synthetic": false}}` | Replace the game with the tracked one (all segments and times) |
| GET | `/api/game/export` | | The game as a version-1 game file (JSON download) |
| POST | `/api/game/import` | `{"record": {...game file...}, "name": "game.json"}` | Load a game file, checking every move |
| POST | `/api/game/position` | `{"board": [[...]], "to_move": null, "origin": "photo"}` | Start a game from a position (origin `photo` or `tracked`) |
| POST | `/api/coach` | `{"board": [[...]], "to_move": null, "time_budget_ms": 1000}` | Rank every legal column of the given board; does not change the game |
| POST | `/api/position/check` | `{"board": [[...]], "to_move": null}` | List rule problems, whose turn it is and the status; changes nothing |
| POST | `/api/vision/read` | `{"image": "data:image/jpeg;base64,...", "corners": [[x, y], ...]}` | Read a photo: the straightened view as a JPEG, and a label, colour shares, sample point and reason for each of the 42 holes |
| GET | `/api/vision/sample-photo` | | The synthetic sample photo (JPEG) |
| GET | `/api/track` | | The tracking state (status `idle` before it starts) |
| POST | `/api/track/start` | `{"corners": [[x, y], ...], "width": 960, "height": 540, "source": "camera"}` | Start tracking with fixed calibration; replaces any earlier session |
| POST | `/api/track/frame` | `{"image": "data:image/jpeg;base64,...", "time": 12.4}` | Read one frame (at the calibrated size) and update the tracker |
| POST | `/api/track/calibrate` | `{"corners": [...], "width": 960, "height": 540}` | New corners; the game so far is kept |
| POST | `/api/track/pause`, `/api/track/resume` | | Ignore frames, or start watching again |
| POST | `/api/track/resync` | `{"board": [[...]], "to_move": null}` | Start a new history segment from a confirmed position |
| GET | `/api/track/demo-video` | | The synthetic demo recording (WebM) |
| GET | `/api/health` | | Liveness check |

Boards are rows top-down, with `null` for empty and `"red"`/`"yellow"` for pieces. `to_move` is optional. It matters only when both colours have the same number of pieces; otherwise the counts decide, and a conflicting `to_move` is reported as a problem. `corners` are the centres of the top-left, top-right, bottom-right and bottom-left holes, in photo pixels.

Every `/api/track...` endpoint returns the tracking state: status, message, the current segment's game, all segments with timestamped moves, the latest frame's labels, the latest steady reading (for a resync) and the calibration with every sample point. The coach, position-check and photo-reading endpoints are stateless. A move the rules forbid, such as a full column, a finished game or nothing to undo, returns **409** with a readable `detail`. So does asking the coach about a finished game. A malformed request returns **422**, as do an impossible board (floating piece, wrong piece counts), an unreadable image, bad corners and a frame of the wrong size. Tracking calls before **start** return **409**, as does a resync to the position already recorded. Undo away from the end of a game, Undo of a tracked game and replaying a game before anything was tracked return **409**; a position that does not exist and a bad game file return **422**. Requests over 32 MB return **413**. Interactive docs are at http://127.0.0.1:8000/docs while the backend runs.

## Running the tests

From the repository root:

```powershell
# Everything (278 tests): about 1 minute on Linux, 3 on a Windows laptop
.\.venv\Scripts\python.exe -m pytest backend

# Only the 73 tests that read computer-generated photos and recordings
.\.venv\Scripts\python.exe -m pytest backend -m synthetic

# The other 205: rules, coach, tracker logic, records, review and API
.\.venv\Scripts\python.exe -m pytest backend -m "not synthetic"

# Type-check and build the frontend into frontend/dist/
npm --prefix frontend run build
```

No test needs a camera, a board, a browser or the network. Most of the time goes into drawing the synthetic photos and making the demo recording once.

### Continuous integration

`.github/workflows/ci.yml` runs on every push and pull request; the results are in the repository's **Actions** tab.

| Job | Runs on | Steps |
| --- | --- | --- |
| Backend tests | Windows, Python 3.13 | `pip install -r backend/requirements.txt`, then `pytest backend` |
| Backend tests | Ubuntu, Python 3.12 (the oldest supported) and 3.14 | the same |
| Frontend build | Ubuntu, Node 22 | `npm ci`, then `npm run build` (type check and bundle) |

### Test results

Last full run: 11 and 12 December 2026, on fresh copies of the repository. On a Windows 11 laptop (Python 3.13, Node 22.19) the copy was set up with the commands in [Windows quick start](#windows-quick-start). On Linux (Python 3.12 and 3.14, Node 22.24) it was set up with the same steps as [CI](#continuous-integration). Together, these runs repeat every CI job locally.

**Automated tests on synthetic fixtures** (`pytest -m synthetic`, computer-generated photos and recordings only):

| Area | Tests | Result |
| --- | --- | --- |
| Photo reading (`test_vision.py`) | 58 | all pass |
| Tracking end to end, from frames to moves (`test_tracking.py`) | 8 | all pass |
| API: sample photo to coach, tracking through the API, the demo video (in `test_api.py`) | 7 | all pass |

What these measured is listed under [Synthetic fixtures](#synthetic-fixtures), for example the 13 moves of the demo recording recorded exactly once, in order, in 10 view and lighting combinations.

**Automated tests without images** (`pytest -m "not synthetic"`):

| Area | Tests | Result |
| --- | --- | --- |
| Rules engine | 47 | all pass |
| Coach | 44 | all pass |
| Tracker logic, fed hole labels directly | 27 | all pass |
| Game records and JSON files | 35 | all pass |
| Review | 7 | all pass |
| API (game, replay, files, coach, positions, tracking errors) | 45 | all pass |

**Frontend build:** passes on Windows and Linux (TypeScript type check and Vite build).

**In the browser (Edge on Windows):** the [60-second demo](#60-second-demo), the walkthrough of every tab, and the camera path with a fake webcam (see [Running without hardware](#running-without-hardware)), including turning the camera off and on, were all run against the real app. These runs used synthetic input only.

**Physical board: no checks yet.** No photo of a real board, no real webcam and no phone video has been tried. Until someone runs the [Physical-board checks](#physical-board-checks), treat photo reading and tracking as working on synthetic input only.

### What the tests cover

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

**Tracker** (fed hole labels directly)

- a legal drop recorded once, after 3 agreeing frames spanning at least 0.4 s, with the time it was first seen
- flicker, repeated frames (the same image, or time not moving forward), hands, falling pieces: never moves
- glare on a recorded piece tolerated; a hand resting on a piece: out of sync, then resumes
- missed moves, the wrong colour, a floating piece, a changed colour, a cleared board: out of sync with a reason, nothing guessed
- resync: new segments, refused for impossible or unchanged positions, Yellow to move on equal counts
- a non-empty first view needing an explicit start; pause, resume, recalibrate; the hint to recalibrate

**Tracking end to end** (synthetic frames → photo reading → tracker)

- the demo recording decoded from WebM: 13 moves exactly once
- dark hands in dim light, red and yellow sleeves: no extra moves
- a resting hand; a camera gap that is resynced, not guessed
- the Y4M fake-camera writer and the command line

**Game records and files**

- the replay timeline across segments, and each position coming from its own segment
- digital games growing and shrinking, never past a photo start; tracked games read-only
- tracker segments becoming a record with their times
- the file format, readable by people: columns 1–7, boards as text
- exact round trips through JSON text: a new game, an example, a finished game, a photo start with Yellow to move, a photo of a finished game, a tracked game with two segments, times and a video
- short hand-written files loading
- bad files refused with a reason: another format, a newer version, an unknown origin, bad boards, impossible starts, a turn the counts rule out, bad columns, the wrong player, times going backwards, a wrong result, illegal moves and moves after the end

**Review**

- the sample game: move 7 first (an ignored threat, missed by Yellow), then move 15
- nothing flagged in clean games, or when every move loses at once
- a missed win suggested before a block, even when the block is nearer the centre
- a move that opens the hole under the opponent's winning spot
- segments reviewed separately, with their own move numbers and times

**API**

- replay: stepping to any position, out-of-range positions refused, the coach analysing the position on show
- exploring: the record and the review unchanged, Undo of tried moves, back to the recording, a move along the recording dropping the exploration, game-over and full-column refusals
- Undo only at the end of a digital game; tracked games read-only
- the review following the game as it is played
- export and import round trips: a digital game, a photo start, a tracked game with times and video name; explored moves not exported; bad files refused and the game kept
- tracking through the API: start, frames, repeated frames, frame size checks, pause, resume, recalibrate, resync, the demo video
- the full photo flow: read the sample photo, correct the glare hole, check, accept, ask the coach
- position checks and starting from a position, including Yellow to move, a finished position, and refusals
- the coach endpoint and its error codes
- a newer analysis stopping an older one
- game requests staying fast while the coach thinks
- requests over the 32 MB size limit being refused

## Synthetic fixtures

The automated vision tests, the **Use synthetic sample photo** button and the demo recording use images **drawn by the program**, not photographs. `backend/connect_four_vision/synthetic.py` renders a board with simple shapes: a blue frame, holes with shadowed rims, and shaded pieces with a ridge and a highlight. It then warps the board into a larger "photo":

- **Views:** `front`, `turned` (camera to the left), `low` (camera below), `rotated` (tilted about 7°) and `far` (small in the frame).
- **Lighting:** `even`, `dim`, `bright`, `warm`, `cool` and `side` (brightness falling across the photo), plus pixel noise.
- **Glare:** optional bright reflections on chosen pieces.
- **Recordings** (`FrameSequence`): a game played move by move at 5 frames per second. Every move has a hand reaching in over the column (light, medium and dark skin tones, with a sleeve) and the piece in mid-fall behind the hand. There are also repeated frames, an exposure dip, a glare flash and a hand resting on the board for 1.6 seconds. The **demo recording** is one of these, saved as a VP8 WebM file, which browsers can play.

Every image is reproducible: the same arguments and seed always give the same pixels. The repository stores no test images or videos; the sample photo and the demo recording are made when requested. (The only image files are the README screenshots in `docs/images/`.)

Measured on synthetic photos only:

| Check | Result |
| --- | --- |
| 4 positions × 5 views × 6 lightings (120 photos), each read with exact clicks and with clicks up to 0.12 of the hole spacing off (10,080 hole readings) | 0 misread, 0 uncertain |
| Glare on each piece of a 17-piece position, in 3 views (51 cases) | all 51 flagged uncertain, none misread |
| All four clicks moved inward by 0.25–0.35 of the hole spacing | some holes flagged "Check the corner clicks", none misread |
| The demo sample photo | 1 uncertain hole (the glare on the yellow piece in column 2); everything else correct |
| The demo recording, decoded from its WebM file and tracked (132 frames, 13 moves) | all 13 moves recorded exactly once, in order, and the win detected |
| The demo game in 9 more view and lighting combinations | all 13 moves exactly once every time, with 4 repeated frames skipped in each |
| Dark hands in dim light, a red sleeve, a yellow sleeve (6-move game each) | no extra or missing moves |
| The camera off while 3 moves are played | reported as "3 new pieces appeared at once"; nothing guessed; after a resync, the next moves go into segment 2 |
| In Edge: the demo recording, and a fake webcam playing generated frames, with a pause that misses 2 moves | moves exactly once; the missed moves are reported; the resync works |
| In Edge: the demo game played in real time through a fake webcam (the Y4M file from [Running without hardware](#running-without-hardware)) | all 13 moves exactly once, then game over |
| In Edge, with a fake webcam, the camera is turned off and on: by leaving the tab while calibrating and while tracking, with **Turn camera off/on**, and by hiding the browser tab (simulated with a `visibilitychange` event) | 25 of 25 checks pass. The camera is released each time and comes back on return, but not after **Turn camera off**. The still, the corners and the game are kept, and a move made after the camera came back is recorded. The kept video is one file that matches the move clock to 0.02 s, with the 12 s the camera was off left out of both. |

Synthetic photos are cleaner than real ones: no lens distortion, no motion blur, perfectly uniform pieces, and no reflections from the plastic frame. **Good results here do not show that real photos will work.**

## Physical-board checks

None of these has been run yet: no physical board, real webcam or phone video was available while building the app. They are the next thing to try, and the results belong in [Test results](#test-results).

| Check | Status |
| --- | --- |
| A photo of a real board read correctly | not yet tested |
| A real webcam tracking a real game | not yet tested |
| A phone video of a game analysed with **Upload recording…** | not yet tested |

### Testing with your own photo

1. Stand the board on a table in **even light**: daylight from a window behind you, or a ceiling light, rather than a single lamp to one side. Put something plain and light behind the board, such as a wall or a sheet of paper, so empty holes show a light colour.
2. Photograph it from in front, at roughly the height of the middle row, with the **whole grid in the frame**. Turn the flash off: it causes glare.
3. Copy the photo to the computer as **JPEG** or PNG and choose **Upload photo…**.
4. Click the four corner-hole centres in order. Check that the dots on the photo sit inside their holes, and drag a marker if a row of dots drifts.
5. Compare the editor with the photo, hole by hole. Note any hole that was **wrong**, not just uncertain: point at it and write down its reason and colour shares.
6. Correct the holes, check that validation agrees, accept, and play on.

If holes are read wrongly, the colour shares shown on hover usually say why. Typical causes are low saturation in dim or coloured light, or a background that is red or yellow. Please report what you find; it will help tune the thresholds in `vision.py`.

### Testing with a real camera

1. Set up the board and camera as in the [Camera calibration guide](#camera-calibration-guide). Check that **Import photo** reads a still of the board correctly first. Tracking uses the same reader, with a stricter threshold for pieces.
2. **Track live → Use camera → Take a still**, click the corners, check that the dots sit in the holes, and press **Start tracking**. Expect **Tracking: Watching for Red's move.**
3. Play a few moves normally. Each should appear in the move list about half a second after your hand leaves the board.
4. Hold your hand in front of the board for a few seconds. Expect **View blocked** or **Out of sync**, and nothing recorded. Take it away, and tracking resumes.
5. Press **Pause**, play two moves, press **Resume**. Expect **Out of sync: 2 new pieces appeared at once**. Then **Resync…** → **Resync from this position**.
6. Switch to the **Play** tab: the camera's light should go off. Play one move on the board, then come back to **Track live**. The camera comes back on, and the move is recorded without recalibrating.
7. Note anything recorded wrongly or missed, with the lighting and camera you used. You can also record the session with your phone and analyse the file with **Upload recording…**.

## Known failure cases

Known ways the app fails or misleads, and what to do about each. Most come from testing on synthetic input; real boards and cameras will add more.

**Reading photos and frames**

- **Untested on real input.** Everything was verified on synthetic photos and recordings only (see [Test results](#test-results)).
- **Board colours are assumed:** a blue frame, red and yellow pieces, and a plain background behind the empty holes that is not red, yellow or blue. A board in other colours, a red or yellow wall behind the board, or coloured objects seen through empty holes will confuse it.
- **Coloured light.** Strong coloured light can push colours across the hue limits. In synthetic tests, a strong warm tint (blue channel at 60%) made every empty hole read as yellow; validation then refused the board because of impossible piece counts. A heavy washed-out haze made some pieces read as empty.
- **Glare** is caught only when some piece colour still shows at the edge of the hole. A reflection covering a whole piece reads as empty.
- **Corner clicks** within about a fifth of the hole spacing read correctly. Further off, holes are flagged uncertain ("Check the corner clicks") rather than misread.
- **Steep angles.** The perspective transform assumes a flat grid. A very oblique view also shows the inside walls of the holes, which may be misread.

**Tracking**

- **The camera must not move.** There is no automatic re-alignment; a moved camera or board shows as **View blocked**. Recalibrate.
- **A still hand can still fool it, in theory.** A hand of almost exactly a piece's colour, held still for half a second over exactly the next hole of the player to move, would be recorded as a move. The 80% rule, the legal-drop rule and the stability rule make this unlikely, not impossible. If it happens, resync.
- **Missed moves lose their order.** If the camera misses several moves (paused, blocked or switched tab), the tracker stops at **Out of sync** and a resync starts a new segment. The order of the missed moves is unknown and is never guessed, so the review cannot check them.
- **No undo while tracking.** Taking a piece back out of the board shows up as out of sync. Resync from the new position.
- **Speed.** Reading a 960 × 540 frame took about 8 ms in the backend on a laptop CPU, plus the time to send it from the browser. A camera is sampled at up to 5 frames per second, so a move is recorded about half a second after the hand clears.
- **The fake webcam loops.** When the Y4M file ends the board empties, and the tracker reports it as out of sync. The same happens each time the fake camera is turned back on (after switching tabs, for example), because it starts the file again.

**Video**

- **Phone videos in HEVC/H.265** (often `.mov`) do not play in Edge or Chrome without extra codecs. Use MP4 (H.264) or WebM.
- **Kept camera video lives in the tab's memory** (about 7.5 MB a minute). A long session uses a lot of memory, and reloading the page loses the video unless you used **Save video**.
- **Game files do not contain the video**, only its name and the move times. Open the video again after importing.
- **Cameras need a secure page:** `http://localhost:5173` works, an IP address such as `http://192.168.x.x:5173` does not.

**Coach and review**

- **The coach does not play perfectly from the opening**; with 1 s it looks about 9–13 moves ahead, and early columns are mostly **Estimates**. Estimates are heuristic scores, not probabilities.
- **The review looks one move ahead only.** Slower losses, and positions where every move already lost (two threats at once), are not flagged.

**One local user**

- The backend holds **one game and one tracking session**, shared by every browser tab. A second tab sees and changes the same game, and a new coach request stops the previous one.
- **The game is kept in memory.** Restarting the backend starts a new game: export it first.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Red banner "Can't reach the backend on port 8000" | Start the backend in terminal 1, then press **Retry**. |
| `npm : ... running scripts is disabled on this system` | Type `npm.cmd` instead of `npm`, or run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once. |
| `'py' is not recognized` | Install Python from python.org with the "py launcher" option, or use `python -m venv .venv`. |
| `Port 5173 is already in use` or `address already in use` for port 8000 | Another copy is already running. Close it, or stop the program that uses that port. |
| `tsc` prints its help text, or "UNC paths are not supported" | The project is on a `\\wsl.localhost\...` path. Clone it into a normal Windows folder, or run the [bash commands](#linux-or-wsl-bash) inside WSL. |
| `..venvScriptspython.exe: command not found`, `py: error: unrecognized arguments`, or `exec: node: not found` | PowerShell commands were typed into a bash terminal, such as WSL's. Use the [Linux or WSL](#linux-or-wsl-bash) commands. |
| Coach stays on "Analysing…" much longer than the think time | The backend starts a separate worker process for the coach. Check terminal 1 for errors, then restart the backend. |
| `ModuleNotFoundError: No module named 'cv2'` or `'numpy'` | Run the `pip install -r backend\requirements.txt` line again. |
| "This browser can't open that file" | Use a JPEG or PNG. Convert HEIC photos to JPEG first. |
| "The corners go anticlockwise" | Click top-left, top-right, bottom-right, then bottom-left. Press **Reset corners** to start again. |
| Many holes uncertain with "Check the corner clicks" | A corner marker is off its hole. Check that the dots on the photo sit inside the holes, and drag the markers. |
| Many holes uncertain or wrong on a real photo | See [Testing with your own photo](#testing-with-your-own-photo): even light, no flash, a plain light background. |
| "The browser was not allowed to use the camera" | See [Camera permissions](#camera-permissions). |
| "The camera is in use by another app" | Close the Camera app, Teams, Zoom or any other app using it, then press **Use camera** again. |
| "This frame is 640×480, but the calibration was made on…" | The camera changed resolution. Press **Recalibrate**. |
| Stays on **View blocked** with nothing in front of the board | The camera or the board moved, or the light changed a lot. Press **Recalibrate**. |
| "This browser can't play that video" | Use MP4 (H.264) or WebM. Some phone videos (HEVC/H.265 `.mov`) do not play in Edge or Chrome without extra codecs. |
| The backend prints `OpenCV: FFMPEG: tag 0x30385056/'VP80' is not supported…` | Harmless. OpenCV says this while it writes the demo recording in VP8, which browsers play. |
| **Undo** is greyed out | You are looking at an earlier position (press **⏭** first), or the game was tracked, which Undo never changes. |
| "This file uses version 2 of the game format…" | The file was saved by a newer version of the app. Update the app. |
| "Move 9 (segment 1) cannot be played: …" when importing | The file was edited or damaged. The message names the first move that breaks the rules. |
| The video does not match the moves | The times belong to the video named in the replay. Open that video with **Change video…**. |

## Roadmap

The app was built in six iterations, each a usable app on its own:

1. **Playable digital board** ✅: two-player game, win and draw detection, undo, example.
2. **Coach mode** ✅: rank every legal column for the side to move with an alpha-beta search, and explain only what the search can prove.
3. **Read a photographed board** ✅: click the four corner holes, rectify the image, classify each hole, correct it, validate it and accept the position. Tested on synthetic photos only.
4. **Track a live game or recorded video** ✅: fixed calibration, a move only after stable observations of one legal drop, resync segments, a generated demo recording. Tested on synthetic recordings and a fake webcam only.
5. **Replay and review** ✅: step through any game with the board, move list and video in step; the coach on any position; explorations that keep the game; a review flagging the first move that allowed an immediate win; versioned JSON export and import.
6. **GitHub-ready release** ✅: README with screenshots and guides, CI for the backend tests and the frontend build, the full test suite with synthetic and physical-board results reported separately.

Next, outside the plan: run the [Physical-board checks](#physical-board-checks) with a real board and webcam, and tune the colour thresholds in `vision.py` with what they show.
