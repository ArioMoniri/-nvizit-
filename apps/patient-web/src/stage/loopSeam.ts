/**
 * Kit 3f.1 (the pod's report from desktop Safari): her loops jumped at the loop point and her clips snapped
 * from one state to the next. No clip's last frame is its first (idle, notes, speaking: the step at the wrap
 * is four to five times a normal frame step), and the browser's own `loop` stalls on the wrap in Safari. So
 * the view (stage/Mascot.tsx) loops a clip itself: a second element of the same clip starts at the loop's
 * start `SEAM_MS` before the end and fades in over the ending frames, then the first element takes over at
 * the twin's time and the twin fades out (their frames are then the same, so nothing shows). A change of
 * state fades the new clip in over the one before for `SWITCH_MS`, once its first frame is painted.
 */

/** The loop's crossfade, in wall-clock milliseconds. */
export const SEAM_MS = 300;
/** The twin fades out once the first element has painted the same frame. */
export const SEAM_OUT_MS = 120;
/** The crossfade between the clips of two states (owner 2026-12-24: 120-200 ms, on a decoded frame). */
export const SWITCH_MS = 180;
/** How long the clip before stays up whole under the new one at least (the view waits for the fade's end; this is a third of its fallback). */
export const UNDER_MS = SWITCH_MS + 60;

/** Where a loop ends (seconds): its loop point, or the end of the file when that comes first. */
export function loopEnd(loop: readonly [number, number], duration: number): number {
  return Number.isFinite(duration) && duration > 0 ? Math.min(loop[1], duration) : loop[1];
}

/**
 * The media time at which the twin starts, so that its fade is over (with a frame to spare) before the
 * clip reaches its loop end at `rate`.
 */
export function seamStart(end: number, rate: number, start = 0): number {
  const lead = ((SEAM_MS + 60) / 1000) * (rate > 0 ? rate : 1);
  return Math.max(start, end - lead);
}

/** Whether a frame of an element is close enough to a time (seconds) to hand over without a step. */
export function inStep(a: number, b: number, fps = 25): boolean {
  return Math.abs(a - b) <= 2 / fps;
}
