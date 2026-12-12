import { columnLabel, playerName } from "../labels";
import type { Mistake, Player, Review } from "../types";

const opponent = (player: Player): Player => (player === "red" ? "yellow" : "red");

/** "column 6", "columns 2 and 6", "columns 1, 2 and 6" (labels 1-7). */
function columnsText(columns: number[]): string {
  const labels = columns.map(columnLabel);
  if (labels.length === 1) return `column ${labels[0]}`;
  return `columns ${labels.slice(0, -1).join(", ")} and ${labels.at(-1)}`;
}

interface ReviewPanelProps {
  review: Review;
  /** Show the position the flagged move was played from. */
  onShow: (index: number) => void;
  disabled: boolean;
}

export function ReviewPanel({ review, onShow, disabled }: ReviewPanelProps) {
  if (review.moves_checked === 0) {
    return <p className="coach__note">Play or load a game: the review checks every move once there are some.</p>;
  }
  const [first, ...later] = review.mistakes;
  return (
    <section className="review" aria-label="Game review">
      <p className="review__scope">
        {review.complete ? "The game is over." : "The game is not over yet: this reviews the moves so far."}{" "}
        {review.moves_checked} {review.moves_checked === 1 ? "move" : "moves"} checked.
      </p>
      {first ? (
        <>
          <MistakeCard mistake={first} onShow={onShow} disabled={disabled} />
          {later.length > 0 && (
            <p className="review__later">
              Later, the same kind of mistake:{" "}
              {later.map((mistake, k) => (
                <span key={mistake.number}>
                  {k > 0 && ", "}
                  <button
                    type="button"
                    className="link-button"
                    onClick={() => onShow(mistake.index_before)}
                    disabled={disabled}
                  >
                    move {mistake.number}
                  </button>{" "}
                  ({playerName(mistake.player)}, column {columnLabel(mistake.played)})
                </span>
              ))}
              .
            </p>
          )}
        </>
      ) : (
        <p className="review__clean">
          No move handed the opponent an immediate win while a safe move was available.
        </p>
      )}
      <p className="coach__legend">
        Only one move ahead is checked: a move is flagged when the opponent could win with their very next piece,
        although a safe move existed. Mistakes that lose more slowly are not flagged.
      </p>
    </section>
  );
}

function MistakeCard({ mistake, onShow, disabled }: { mistake: Mistake; onShow: (index: number) => void; disabled: boolean }) {
  const mover = playerName(mistake.player);
  const other = playerName(opponent(mistake.player));
  const replies = mistake.winning_replies;
  const ignored = replies.filter((column) => mistake.threats_before.includes(column));
  const opened = replies.filter((column) => !mistake.threats_before.includes(column));
  const others = mistake.safe_alternatives.filter((column) => column !== mistake.suggestion);

  let why: string;
  if (mistake.wins_available.includes(mistake.suggestion)) why = `it wins at once for ${mover}.`;
  else if (mistake.threats_before.includes(mistake.suggestion)) why = `it blocks ${other}'s threat.`;
  else why = `after it, ${other} has no immediate win.`;

  return (
    <div className="mistake">
      <p className="mistake__title">
        <span className={`disc disc--small disc--${mistake.player}`} aria-hidden="true" />
        <strong>
          First flagged move: move {mistake.number}, {mover} played column {columnLabel(mistake.played)}
        </strong>
      </p>
      <dl className="mistake__facts">
        <dt>Played</dt>
        <dd>
          Column {columnLabel(mistake.played)}.{" "}
          {ignored.length > 0 && `${other} already threatened ${columnsText(ignored)}, and this did not block it. `}
          {opened.length > 0 && `It opened the hole above it, where ${other} wins. `}
        </dd>
        <dt>Winning reply</dt>
        <dd>
          {other} could win at once in {columnsText(replies)}.{" "}
          {mistake.punished ? `${other} did, on move ${mistake.number + 1}.` : `${other} missed it.`}
        </dd>
        <dt>Safe instead</dt>
        <dd>
          Column {columnLabel(mistake.suggestion)}: {why}
          {others.length > 0 && ` Also safe: ${columnsText(others)}.`}
        </dd>
      </dl>
      <button type="button" onClick={() => onShow(mistake.index_before)} disabled={disabled}>
        Show the position before move {mistake.number}
      </button>
    </div>
  );
}
