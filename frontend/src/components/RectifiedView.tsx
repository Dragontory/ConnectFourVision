import type { PhotoReading } from "../types";
import { cellName } from "./BoardEditor";

interface RectifiedViewProps {
  reading: PhotoReading;
  focus: [number, number] | null;
  onFocusCell: (cell: [number, number] | null) => void;
}

/**
 * The photo warped to a front-facing view, with the disc sampled in every
 * hole. Uncertain holes are ringed in orange; the focused hole also shows the
 * ring near its edge that is checked for glare.
 */
export function RectifiedView({ reading, focus, onFocusCell }: RectifiedViewProps) {
  const width = reading.cell_size * 7;
  const height = reading.cell_size * 6;
  return (
    <svg className="rectified" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Front-facing view of the board with the sampled areas">
      <image href={reading.rectified} width={width} height={height} />
      {reading.cells.map((cell) => {
        const cx = (cell.column + 0.5) * reading.cell_size;
        const cy = (cell.row + 0.5) * reading.cell_size;
        const focused = focus?.[0] === cell.row && focus?.[1] === cell.column;
        return (
          <g
            key={`${cell.row},${cell.column}`}
            className={`sample sample--${cell.label}${focused ? " sample--focus" : ""}`}
            onPointerEnter={() => onFocusCell([cell.row, cell.column])}
            onPointerLeave={() => onFocusCell(null)}
          >
            <title>{`${cellName(cell.row, cell.column)}: ${cell.label}. ${cell.reason}`}</title>
            <circle cx={cx} cy={cy} r={reading.sample_radius} className="sample__disc" />
            {focused &&
              reading.edge_ring.map((radius) => (
                <circle key={radius} cx={cx} cy={cy} r={radius} className="sample__ring" />
              ))}
            {cell.label === "uncertain" && (
              <text x={cx} y={cy + 9} textAnchor="middle" className="sample__flag">
                ?
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}
