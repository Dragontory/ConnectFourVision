import { useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import { api } from "../api";
import { playerName } from "../labels";
import { loadPhoto, type LoadedPhoto } from "../photo";
import type { Cell, GameState, PhotoReading, Player, Point, PositionCheck } from "../types";
import { BoardEditor, cellName, fromLabel, type EditorCell } from "./BoardEditor";
import { CORNER_NAMES, CornerOrderDiagram, CornerPicker } from "./CornerPicker";
import { RectifiedView } from "./RectifiedView";

interface PhotoImportProps {
  /** Called with the new game once the user accepts a position. */
  onAccepted: (game: GameState, askCoach: boolean) => void;
}

type ReadState = { status: "idle" } | { status: "reading" } | { status: "error"; message: string };

const percent = (share: number) => `${Math.round(share * 100)}%`;
const errorText = (error: unknown) => (error instanceof Error ? error.message : String(error));

export function PhotoImport({ onAccepted }: PhotoImportProps) {
  const [photo, setPhoto] = useState<LoadedPhoto | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const [corners, setCorners] = useState<Point[]>([]);
  const [placed, setPlaced] = useState<Point[]>([]); // the corners to read with: not mid-drag
  const [reading, setReading] = useState<PhotoReading | null>(null);
  const [readState, setReadState] = useState<ReadState>({ status: "idle" });

  // The user's corrections, by "row,column". Kept separate from the reading so
  // that moving a corner (which reads the board again) keeps them.
  const [edits, setEdits] = useState<ReadonlyMap<string, EditorCell>>(new Map());
  const [focus, setFocus] = useState<[number, number] | null>(null);
  const [check, setCheck] = useState<{ key: string; result: PositionCheck } | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);
  const [chosenTurn, setChosenTurn] = useState<Player>("red");
  const [askCoach, setAskCoach] = useState(true);
  const [accepting, setAccepting] = useState(false);
  const [acceptError, setAcceptError] = useState<string | null>(null);

  const openPhoto = async (load: () => Promise<LoadedPhoto>) => {
    setLoading(true);
    setLoadError(null);
    try {
      const loaded = await load();
      setPhoto(loaded);
      setCorners([]);
      setPlaced([]);
      setReading(null);
      setEdits(new Map());
      setReadState({ status: "idle" });
      setAcceptError(null);
    } catch (error) {
      setLoadError(errorText(error));
    } finally {
      setLoading(false);
    }
  };

  const onFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = ""; // choosing the same file again still triggers a change
    if (file) void openPhoto(() => loadPhoto(file, file.name));
  };

  const openSample = () =>
    void openPhoto(async () => loadPhoto(await api.samplePhoto(), "synthetic sample", true));

  const changeCorners = (next: Point[], done: boolean) => {
    setCorners(next);
    if (done) setPlaced(next);
  };

  const resetCorners = () => {
    setCorners([]);
    setPlaced([]);
    setReading(null);
    setEdits(new Map());
    setReadState({ status: "idle" });
  };

  // Read the board whenever all four corners are placed (or moved). A newer
  // read aborts an older one, so only the latest corners count.
  const placedKey = placed.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  useEffect(() => {
    if (!photo || placed.length !== 4) return;
    const controller = new AbortController();
    setReadState({ status: "reading" });
    api.readPhoto(photo.dataUrl, placed, controller.signal).then(
      (result) => {
        if (controller.signal.aborted) return;
        setReading(result);
        setReadState({ status: "idle" });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        setReadState({ status: "error", message: errorText(error) });
      },
    );
    return () => controller.abort();
    // `placed` is described by placedKey.
  }, [photo, placedKey]);

  const cells: EditorCell[][] | null = useMemo(() => {
    if (!reading) return null;
    const grid: EditorCell[][] = Array.from({ length: 6 }, () => Array<EditorCell>(7).fill(null));
    for (const cell of reading.cells) {
      const key = `${cell.row},${cell.column}`;
      grid[cell.row][cell.column] = edits.has(key) ? edits.get(key)! : fromLabel(cell.label);
    }
    return grid;
  }, [reading, edits]);

  const editCell = (row: number, column: number, value: EditorCell) => {
    const next = new Map(edits);
    const read = reading ? fromLabel(reading.cells[row * 7 + column].label) : null;
    if (value === read) next.delete(`${row},${column}`);
    else next.set(`${row},${column}`, value);
    setEdits(next);
  };

  const uncertainCount = cells?.flat().filter((cell) => cell === "uncertain").length ?? 0;
  const board: Cell[][] | null = useMemo(
    () => (cells && uncertainCount === 0 ? (cells as Cell[][]) : null),
    [cells, uncertainCount],
  );
  const boardKey = board ? JSON.stringify(board) : null;

  // Check the corrected board against the rules whenever it changes.
  useEffect(() => {
    if (!board || boardKey === null) return;
    const controller = new AbortController();
    setCheckError(null);
    api.checkPosition(board, controller.signal).then(
      (result) => {
        if (!controller.signal.aborted) setCheck({ key: boardKey, result });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setCheckError(errorText(error));
      },
    );
    return () => controller.abort();
  }, [boardKey]);

  const position = check && check.key === boardKey ? check.result : null;
  const turnIsChoice = position !== null && position.status === "in_progress" && !position.turn_from_counts;
  const nextPlayer = position ? (turnIsChoice ? chosenTurn : position.to_move) : null;
  const winning = new Set(position?.winning_cells.map(([row, column]) => `${row},${column}`) ?? []);
  const canAccept = board !== null && position !== null && position.valid && !accepting;

  const accept = async () => {
    if (!board || !position) return;
    setAccepting(true);
    setAcceptError(null);
    try {
      const game = await api.startFromPosition(board, turnIsChoice ? chosenTurn : null);
      onAccepted(game, askCoach && game.status === "in_progress");
    } catch (error) {
      setAcceptError(errorText(error));
    } finally {
      setAccepting(false);
    }
  };

  const focusedReading = focus && reading ? reading.cells[focus[0] * 7 + focus[1]] : null;

  return (
    <div className="import">
      <section className="import__step">
        <h2>1. Choose a photo</h2>
        <div className="controls">
          <button type="button" onClick={() => fileInput.current?.click()} disabled={loading}>
            Upload photo…
          </button>
          <button type="button" onClick={openSample} disabled={loading}>
            Use synthetic sample photo
          </button>
          <input ref={fileInput} type="file" accept="image/*" hidden onChange={onFile} />
        </div>
        <p className="hint">
          Photograph the board straight on, in even light, with the whole grid in view. The photo
          is read on this computer and is not uploaded anywhere.
        </p>
        {loadError && (
          <p className="inline-error" role="alert">
            {loadError}
          </p>
        )}
      </section>

      {photo && (
        <section className="import__step">
          <h2>2. Click the centres of the four corner holes</h2>
          <div className="corner-help">
            <CornerOrderDiagram />
            <div>
              <p>
                Click the <strong>centre of each corner hole</strong>, going clockwise as the board
                stands: <strong>1</strong> top-left, <strong>2</strong> top-right,{" "}
                <strong>3</strong> bottom-right, <strong>4</strong> bottom-left. Use the holes, not
                the corners of the plastic frame.
              </p>
              <p className="corner-help__next" aria-live="polite">
                {corners.length < 4
                  ? `Next: corner ${corners.length + 1}, the ${CORNER_NAMES[corners.length]} hole.`
                  : "All four placed. Drag a marker, or select it and use the arrow keys, to fine-tune."}
              </p>
              <div className="controls">
                <button type="button" onClick={resetCorners} disabled={corners.length === 0}>
                  Reset corners
                </button>
              </div>
            </div>
          </div>
          {photo.synthetic && (
            <p className="synthetic-note">
              This sample is <strong>computer-generated</strong>, not a photo of a real board.
            </p>
          )}
          <CornerPicker
            photo={photo}
            corners={corners}
            onChange={changeCorners}
            cells={reading?.cells ?? null}
            focus={focus}
            onFocusCell={setFocus}
          />
          {readState.status === "reading" && <p className="coach__note coach__note--busy">Reading the board…</p>}
          {readState.status === "error" && (
            <p className="inline-error" role="alert">
              {readState.message}
            </p>
          )}
        </section>
      )}

      {reading && cells && (
        <section className="import__step">
          <h2>3. Check what was read, and correct it</h2>
          <p className="hint">
            Left: the board straightened out, with the area sampled in each hole. Right: what was
            read. Click a hole on the right to change it (empty → red → yellow → empty); a purple
            dot marks your corrections, which are kept if you move a corner. Point at any hole to
            see why it was read that way.
          </p>
          <div className="read-result">
            <RectifiedView reading={reading} focus={focus} onFocusCell={setFocus} />
            <BoardEditor
              cells={cells}
              readings={reading.cells}
              onEdit={editCell}
              focus={focus}
              onFocusCell={setFocus}
              winning={winning}
            />
          </div>
          <p className="cell-detail" aria-live="polite">
            {focusedReading ? (
              <>
                <strong>{cellName(focusedReading.row, focusedReading.column)}</strong> read as{" "}
                <strong>{focusedReading.label}</strong>. {focusedReading.reason} (Centre: {percent(focusedReading.red)} red,{" "}
                {percent(focusedReading.yellow)} yellow, {percent(focusedReading.frame)} frame blue. Edge:{" "}
                {percent(focusedReading.edge_red)} red, {percent(focusedReading.edge_yellow)} yellow.)
              </>
            ) : (
              "Point at a hole to see its reading."
            )}
          </p>

          <div className="validation">
            {uncertainCount > 0 ? (
              <p className="validation__todo">
                <strong>{uncertainCount === 1 ? "1 hole is" : `${uncertainCount} holes are`} uncertain</strong>{" "}
                (marked ?). Look at the photo and set each one to empty, red or yellow.
              </p>
            ) : checkError ? (
              <p className="inline-error" role="alert">
                {checkError}
              </p>
            ) : !position ? (
              <p className="coach__note coach__note--busy">Checking the position…</p>
            ) : (
              <>
                <p className="validation__counts">
                  <span className="disc disc--small disc--red" aria-hidden="true" /> Red {position.red}
                  <span className="disc disc--small disc--yellow" aria-hidden="true" /> Yellow {position.yellow}
                </p>
                {position.valid ? (
                  <p className="validation__ok">This position could come from a real game.</p>
                ) : (
                  <ul className="validation__problems" role="alert">
                    {position.problems.map((problem) => (
                      <li key={problem}>{problem}</li>
                    ))}
                  </ul>
                )}
                {position.valid && position.status === "won" && position.winner && (
                  <p>
                    {playerName(position.winner)} has four in a row, so this game is over. You can still
                    accept it to look at it.
                  </p>
                )}
                {position.valid && position.status === "draw" && <p>The board is full: a draw.</p>}
                {position.valid && position.status === "in_progress" && nextPlayer && (
                  <fieldset className="turn-choice">
                    <legend>Next to move</legend>
                    {(["red", "yellow"] as const).map((player) => (
                      <label key={player}>
                        <input
                          type="radio"
                          name="next-player"
                          value={player}
                          checked={nextPlayer === player}
                          disabled={!turnIsChoice}
                          onChange={() => setChosenTurn(player)}
                        />
                        {playerName(player)}
                      </label>
                    ))}
                    <p className="hint">
                      {turnIsChoice
                        ? "Both colours have the same number of pieces, so either could be next. Red is usual, because Red normally starts."
                        : `${playerName(nextPlayer === "red" ? "yellow" : "red")} has one more piece, so ${playerName(nextPlayer)} moves next.`}
                    </p>
                  </fieldset>
                )}
              </>
            )}

            <div className="accept">
              <label className="accept__coach">
                <input type="checkbox" checked={askCoach} onChange={(event) => setAskCoach(event.target.checked)} />
                Turn on the coach
              </label>
              <button type="button" className="primary" onClick={() => void accept()} disabled={!canAccept}>
                Accept position
              </button>
            </div>
            <p className="hint">
              Accepting replaces the current game. A photo shows where the pieces are, not the order
              they were played in, so the move list starts after it and Undo stops there.
            </p>
            {acceptError && (
              <p className="inline-error" role="alert">
                {acceptError}
              </p>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
