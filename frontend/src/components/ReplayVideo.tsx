import { useCallback, useEffect, useRef } from "react";
import type { TimelineEntry } from "../types";

export interface ReplayVideoSource {
  url: string; // an object URL owned by the caller
  name: string;
  synthetic: boolean;
  savable: boolean; // recorded in this tab, so it exists nowhere else yet
}

interface ReplayVideoProps {
  video: ReplayVideoSource;
  timeline: TimelineEntry[];
  cursor: number;
  /** While exploring, the video is paused and does not move the replay. */
  exploring: boolean;
  /** The video was played or scrubbed to a time that shows another position. */
  onSelect: (index: number) => void;
}

// Show a move a moment after the time its piece was first seen, so that frame
// (not the one before it) is on screen.
const SHOW_AFTER = 0.05;

/** The position (timeline index) a video time shows: the latest one that had appeared by then. */
export function indexForTime(timeline: TimelineEntry[], time: number): number {
  let found = 0;
  for (const entry of timeline) {
    if (entry.time !== null && entry.time <= time + 1e-3) found = entry.index;
  }
  return found;
}

/**
 * The game's video, kept in step with the replay both ways: stepping through
 * the moves seeks the video to each move's time, and playing or scrubbing the
 * video moves the replay to the position on screen.
 */
export function ReplayVideo({ video, timeline, cursor, exploring, onSelect }: ReplayVideoProps) {
  const ref = useRef<HTMLVideoElement>(null);
  // The time of a seek this component started (to show the cursor), until it lands. A seek the
  // person starts meanwhile replaces it, and then lands somewhere else: that one must be followed.
  const ownSeek = useRef<number | null>(null);

  const showCursor = useCallback(() => {
    const element = ref.current;
    if (!element || element.readyState < 1) return;
    if (indexForTime(timeline, element.currentTime) === cursor) return; // already on screen (e.g. while playing)
    const entry = timeline[cursor];
    if (entry?.time === null || entry === undefined) return;
    ownSeek.current = entry.time + SHOW_AFTER;
    element.currentTime = ownSeek.current;
  }, [timeline, cursor]);

  useEffect(showCursor, [showCursor]);

  useEffect(() => {
    if (exploring) ref.current?.pause();
  }, [exploring]);

  const follow = () => {
    const element = ref.current;
    if (!element || exploring || ownSeek.current !== null) return;
    const index = indexForTime(timeline, element.currentTime);
    if (index !== cursor) onSelect(index);
  };

  return (
    <figure className="replay-video">
      <video
        ref={ref}
        src={video.url}
        controls
        muted
        playsInline
        preload="auto"
        onLoadedMetadata={showCursor}
        onSeeked={() => {
          const target = ownSeek.current;
          ownSeek.current = null;
          const landed = ref.current?.currentTime ?? 0;
          // Our own seek landed on the position it was for: nothing to follow. Anywhere else, the
          // person scrubbed meanwhile (one "seeked" event covers both seeks), so follow them.
          if (target !== null && indexForTime(timeline, landed) === indexForTime(timeline, target)) return;
          follow();
        }}
        onTimeUpdate={() => {
          if (!ref.current?.paused) follow();
        }}
        aria-label={`Video of the game: ${video.name}`}
      />
      <figcaption>
        {video.name}
        {video.synthetic && " · computer-generated, not filmed"}
        {" · the video and the board stay in step: step through the moves, or play the video"}
      </figcaption>
    </figure>
  );
}
