/** Frames are scaled down to at most this many pixels on the longer side before sending. */
export const MAX_FRAME_SIDE = 960;

export interface FrameSize {
  width: number;
  height: number;
}

/** The size frames from this video are sent at; corners are given in the same pixels. */
export function frameSize(video: HTMLVideoElement): FrameSize {
  const scale = Math.min(1, MAX_FRAME_SIDE / Math.max(video.videoWidth, video.videoHeight));
  return { width: Math.round(video.videoWidth * scale), height: Math.round(video.videoHeight * scale) };
}

let canvas: HTMLCanvasElement | null = null;

/** The picture the video shows right now, as a JPEG data URL of the given size. */
export function captureFrame(video: HTMLVideoElement, size: FrameSize): string {
  canvas ??= document.createElement("canvas");
  canvas.width = size.width;
  canvas.height = size.height;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("This browser can't capture video frames (no canvas support).");
  context.drawImage(video, 0, 0, size.width, size.height);
  return canvas.toDataURL("image/jpeg", 0.85);
}

/** Move a recording to `time` seconds and wait until that frame can be drawn. */
export function seekTo(video: HTMLVideoElement, time: number): Promise<void> {
  return new Promise((resolve, reject) => {
    const done = () => {
      video.removeEventListener("error", failed);
      resolve();
    };
    const failed = () => {
      video.removeEventListener("seeked", done);
      reject(new Error(`The video could not be read at ${formatTime(time)}.`));
    };
    video.addEventListener("seeked", done, { once: true });
    video.addEventListener("error", failed, { once: true });
    video.currentTime = time;
  });
}

export const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** 75.25 -> "1:15.3" */
export function formatTime(seconds: number): string {
  const tenths = Math.round(seconds * 10); // round once, so 59.97 gives "1:00.0", not "0:60.0"
  const minutes = Math.floor(tenths / 600);
  return `${minutes}:${((tenths - minutes * 600) / 10).toFixed(1).padStart(4, "0")}`;
}
