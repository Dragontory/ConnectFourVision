import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import type { LoadedPhoto } from "../photo";
import type { CellReading, Point } from "../types";
import { cellName } from "./BoardEditor";

export const CORNER_NAMES = ["top-left", "top-right", "bottom-right", "bottom-left"] as const;

interface CornerPickerProps {
  photo: LoadedPhoto;
  corners: Point[];
  /** `done` is false while a corner is being dragged, true once it is placed. */
  onChange: (corners: Point[], done: boolean) => void;
  /** Where each hole was sampled, once the board has been read. */
  cells: CellReading[] | null;
  focus: [number, number] | null;
  onFocusCell: (cell: [number, number] | null) => void;
}

const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

/**
 * The photo with numbered corner markers. Click to place the next corner;
 * drag a marker (or focus it and use the arrow keys) to adjust it.
 */
export function CornerPicker({ photo, corners, onChange, cells, focus, onFocusCell }: CornerPickerProps) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [dragging, setDragging] = useState<number | null>(null);
  // Sizes in photo pixels, so markers look the same size whatever the photo's resolution.
  const unit = Math.max(photo.width, photo.height) / 100;

  const toPhoto = (event: PointerEvent): Point | null => {
    const matrix = svgRef.current?.getScreenCTM();
    if (!matrix) return null;
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    return [clamp(point.x, 0, photo.width), clamp(point.y, 0, photo.height)];
  };

  const moved = (index: number, point: Point) => corners.map((corner, i) => (i === index ? point : corner));

  const placeNext = (event: PointerEvent<SVGSVGElement>) => {
    if (corners.length >= 4 || event.button !== 0) return;
    const point = toPhoto(event);
    if (point) onChange([...corners, point], true);
  };

  const nudge = (index: number, event: KeyboardEvent) => {
    const step = event.shiftKey ? 10 : 1;
    const delta: Record<string, Point> = {
      ArrowLeft: [-step, 0],
      ArrowRight: [step, 0],
      ArrowUp: [0, -step],
      ArrowDown: [0, step],
    };
    const d = delta[event.key];
    if (!d) return;
    event.preventDefault();
    const [x, y] = corners[index];
    onChange(moved(index, [clamp(x + d[0], 0, photo.width), clamp(y + d[1], 0, photo.height)]), true);
  };

  return (
    <svg
      ref={svgRef}
      className={`corner-picker${corners.length < 4 ? " corner-picker--placing" : ""}`}
      viewBox={`0 0 ${photo.width} ${photo.height}`}
      onPointerDown={placeNext}
      role="img"
      aria-label={`Photo${photo.synthetic ? " (synthetic sample)" : ""} with ${corners.length} of 4 corners placed`}
    >
      <image href={photo.dataUrl} width={photo.width} height={photo.height} />

      {corners.length >= 2 && (
        <polygon
          className="corner-picker__outline"
          points={corners.map(([x, y]) => `${x},${y}`).join(" ")}
          strokeWidth={unit * 0.25}
          fill="none"
        />
      )}

      {cells?.map((cell) => {
        const focused = focus?.[0] === cell.row && focus?.[1] === cell.column;
        return (
          <g
            key={`${cell.row},${cell.column}`}
            className={`sample-dot sample-dot--${cell.label}${focused ? " sample-dot--focus" : ""}`}
            onPointerEnter={() => onFocusCell([cell.row, cell.column])}
            onPointerLeave={() => onFocusCell(null)}
          >
            <title>{`${cellName(cell.row, cell.column)}: ${cell.label}. ${cell.reason}`}</title>
            <circle cx={cell.center[0]} cy={cell.center[1]} r={unit * (focused ? 0.9 : 0.55)} strokeWidth={unit * 0.18} />
            {cell.label === "uncertain" && (
              <circle
                className="sample-dot__flag"
                cx={cell.center[0]}
                cy={cell.center[1]}
                r={unit * 1.5}
                strokeWidth={unit * 0.3}
                fill="none"
              />
            )}
          </g>
        );
      })}

      {corners.map(([x, y], index) => (
        <g
          key={index}
          className={`corner-marker${dragging === index ? " corner-marker--dragging" : ""}`}
          tabIndex={0}
          role="button"
          aria-label={`Corner ${index + 1}, ${CORNER_NAMES[index]} hole. Drag or use the arrow keys to adjust.`}
          onPointerDown={(event) => {
            event.stopPropagation();
            event.currentTarget.setPointerCapture(event.pointerId);
            setDragging(index);
          }}
          onPointerMove={(event) => {
            if (dragging !== index) return;
            const point = toPhoto(event);
            if (point) onChange(moved(index, point), false);
          }}
          onPointerUp={() => {
            if (dragging !== index) return;
            setDragging(null);
            onChange(corners, true);
          }}
          onKeyDown={(event) => nudge(index, event)}
        >
          <circle cx={x} cy={y} r={unit * 2.2} className="corner-marker__grab" />
          <circle cx={x} cy={y} r={unit * 1.4} className="corner-marker__ring" strokeWidth={unit * 0.35} />
          <path
            d={`M${x - unit * 0.7} ${y}h${unit * 1.4}M${x} ${y - unit * 0.7}v${unit * 1.4}`}
            className="corner-marker__cross"
            strokeWidth={unit * 0.18}
          />
          <text
            x={x + (index === 0 || index === 3 ? -unit * 2.4 : unit * 2.4)}
            y={y + (index < 2 ? -unit * 1.8 : unit * 3.2)}
            fontSize={unit * 2.4}
            textAnchor="middle"
            className="corner-marker__label"
          >
            {index + 1}
          </text>
        </g>
      ))}
    </svg>
  );
}

/** A small board diagram showing which holes to click, and in what order. */
export function CornerOrderDiagram() {
  const holes = [];
  for (let row = 0; row < 6; row++) {
    for (let column = 0; column < 7; column++) {
      holes.push(<circle key={`${row},${column}`} cx={14 + column * 20} cy={14 + row * 20} r={7} className="order-diagram__hole" />);
    }
  }
  const corners: Point[] = [
    [14, 14],
    [134, 14],
    [134, 114],
    [14, 114],
  ];
  return (
    <svg className="order-diagram" viewBox="-12 -12 172 152" role="img" aria-label="Corner order: 1 top-left, 2 top-right, 3 bottom-right, 4 bottom-left">
      <rect x={0} y={0} width={148} height={128} rx={8} className="order-diagram__board" />
      {holes}
      <polyline points="22,14 126,14 134,22 134,106 126,114 22,114 14,106 14,30" className="order-diagram__path" />
      {corners.map(([x, y], index) => (
        <g key={index}>
          <circle cx={x} cy={y} r={9} className="order-diagram__corner" />
          <text x={x} y={y + 4} textAnchor="middle" className="order-diagram__number">
            {index + 1}
          </text>
        </g>
      ))}
    </svg>
  );
}
