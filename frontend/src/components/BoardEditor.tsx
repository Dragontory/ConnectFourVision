import { columnLabel } from "../labels";
import type { CellLabel } from "../types";

/** What a cell holds in the editor: a piece, empty (null), or not yet decided. */
export type EditorCell = "red" | "yellow" | null | "uncertain";

const ROWS = 6;

/** "column 2, row 1" with rows counted from the bottom, as people count them. */
export const cellName = (row: number, column: number) =>
  `Column ${columnLabel(column)}, row ${ROWS - row}`;

export const fromLabel = (label: CellLabel): EditorCell => (label === "empty" ? null : label);

const NEXT: Record<string, EditorCell> = { uncertain: "red", red: "yellow", yellow: null, null: "red" };
const SPOKEN: Record<string, string> = { uncertain: "uncertain", red: "red", yellow: "yellow", null: "empty" };

interface BoardEditorProps {
  cells: EditorCell[][];
  /** What was read, before any correction: corrected holes are marked. */
  original: EditorCell[][];
  onEdit: (row: number, column: number, value: EditorCell) => void;
  focus: [number, number] | null;
  onFocusCell: (cell: [number, number] | null) => void;
  winning: Set<string>;
}

/** The board as read from the photo. Click a hole to cycle empty → red → yellow → empty. */
export function BoardEditor({ cells, original, onEdit, focus, onFocusCell, winning }: BoardEditorProps) {
  const set = (row: number, column: number) => onEdit(row, column, NEXT[String(cells[row][column])]);

  return (
    <div className="editor">
      <div className="editor__labels" aria-hidden="true">
        {cells[0].map((_, column) => (
          <span key={column}>{columnLabel(column)}</span>
        ))}
      </div>
      <div className="editor__grid" role="grid" aria-label="Board read from the photo">
        {cells.map((line, row) => (
          <div key={row} role="row" className="editor__row">
            {line.map((value, column) => {
              const read = original[row][column];
              const edited = read !== value;
              const focused = focus?.[0] === row && focus?.[1] === column;
              const classes = ["editor-cell", `editor-cell--${value ?? "empty"}`];
              if (edited) classes.push("editor-cell--edited");
              if (focused) classes.push("editor-cell--focus");
              if (winning.has(`${row},${column}`)) classes.push("editor-cell--win");
              return (
                <button
                  key={column}
                  type="button"
                  role="gridcell"
                  className={classes.join(" ")}
                  aria-label={`${cellName(row, column)}: ${SPOKEN[String(value)]}${edited ? " (corrected)" : ""}. Click to change.`}
                  title={`${cellName(row, column)}: ${SPOKEN[String(value)]}${edited ? ` (read as ${SPOKEN[String(read)]})` : ""}`}
                  onClick={() => set(row, column)}
                  onPointerEnter={() => onFocusCell([row, column])}
                  onPointerLeave={() => onFocusCell(null)}
                  onFocus={() => onFocusCell([row, column])}
                  onBlur={() => onFocusCell(null)}
                >
                  {value === "uncertain" ? "?" : ""}
                </button>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}
