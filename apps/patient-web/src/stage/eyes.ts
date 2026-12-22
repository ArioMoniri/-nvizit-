import { MANIFEST, type Frame, type Manifest } from "./mascot";

/**
 * While the patient types the T.C. number, Viva looks away and covers her eyes with her hand: a privacy
 * gesture that says she is not watching the number. A pure state machine; the hook (stage/useEyes.ts)
 * owns the timers, and the view plays what `eyesFrame()` names and reports when a one-shot clip ended.
 *
 * - `open`: she faces the patient (the idle loop).
 * - `covering`: the turn-away clip plays; it ends on a holdable frame.
 * - `covered`: she holds it while keys keep coming.
 * - `uncovering`: the turn-back clip plays; when it ends she is `open` again.
 *
 * Under reduced motion (or with no clip to play) the pose swaps without the turn: press goes straight to
 * `covered`, release straight to `open`.
 */
export type EyesPhase = "open" | "covering" | "covered" | "uncovering";

export type EyesEvent =
  /** A key of the T.C. keypad was pressed. */
  | { type: "press"; instant: boolean }
  /** No key for a while, the number is complete, or the screen changed. */
  | { type: "release"; instant: boolean }
  /** The one-shot clip in progress ended. */
  | { type: "ended" };

/** The turn away should read within this (the fallback clip's head turn is cut to about this length). */
export const EYES_COVER_MS = 250;
/** She looks back this long after the last key press. */
export const EYES_RETURN_MS = 1200;

export function eyesReducer(phase: EyesPhase, e: EyesEvent): EyesPhase {
  switch (e.type) {
    case "press":
      if (phase === "covering" || phase === "covered") return phase;
      return e.instant ? "covered" : "covering";
    case "release":
      if (phase === "open") return phase;
      if (e.instant) return "open";
      return phase === "uncovering" ? phase : "uncovering";
    case "ended":
      return phase === "covering" ? "covered" : phase === "uncovering" ? "open" : phase;
  }
}

/** The dedicated clips of the gesture, by manifest key (magi_2 renders from the master frame, 2026-12-22). */
export type EyesClip = "cover_eyes" | "uncover_eyes";

/** The state names the view reports (`data-mascot`) while the dedicated clips play or hold. */
export type EyesName = "eyes_away" | "eyes_back";

/**
 * Where the gesture comes from: `clips` while `cover_eyes`, `uncover_eyes` and the held still
 * (`still.covered`) are in the clip manifest (she lifts her hand over her eyes); else `pack`, her existing
 * look-away footage (`lookaway`, `hold`, `lookback`: she turns her head away and back, no hand). Either way
 * the view code is the same: the source is a manifest matter only.
 */
export function eyesSource(manifest: Manifest = MANIFEST): "clips" | "pack" {
  const c = manifest.clips;
  return c.cover_eyes && c.uncover_eyes && manifest.still.covered ? "clips" : "pack";
}

/** The clip files of the gesture, to load ahead on the T.C. screen (a key press never waits for the network). */
export function eyesPreload(manifest: Manifest = MANIFEST): string[] {
  const c = manifest.clips;
  if (eyesSource(manifest) === "clips") return [c.cover_eyes!.file, c.uncover_eyes!.file];
  return [c.lookaway.file, c.hold.file, c.lookback.file];
}

/** The pack's look-away footage, cut so the head turn reads in about `EYES_COVER_MS` (measured on the r27 clips). */
const PACK = {
  /** The head turn of `lookaway.mp4` runs from about 0.3 s to 0.6 s. */
  away: { from: 0.25, rate: 1.25 },
  /** In `lookback.mp4` the head comes back to the front between about 2.3 s and 2.9 s. */
  back: { from: 2.2, to: 2.9 },
} as const;

/** The manifest keys a phase plays (for the failure check). */
function needs(phase: EyesPhase, source: "clips" | "pack"): string[] {
  if (source === "clips") return phase === "uncovering" ? ["uncover_eyes"] : ["cover_eyes"];
  return phase === "covering" ? ["lookaway"] : phase === "covered" ? ["hold"] : ["lookback"];
}

/**
 * What to show for a phase, over `base` (her frame on the T.C. screen, the idle loop). `still` is true under
 * reduced motion: the held pose shows without the turn. Clips off, or a clip that would not play: the
 * dedicated still when there is one, else she simply stays as she is (never a broken video).
 */
export function eyesFrame(base: Frame, phase: EyesPhase, opts: { clips: boolean; still: boolean; failed: readonly string[] }, manifest: Manifest = MANIFEST): Frame {
  if (phase === "open") return base;
  const source = eyesSource(manifest);
  const away = phase === "covering" || phase === "covered";
  const covered = manifest.still.covered;
  const quiet = { clip: null, src: null, loop: false, from: 0, to: undefined, fit: undefined, rate: 1, volume: 0 };
  if (!opts.clips || opts.still || needs(phase, source).some((k) => opts.failed.includes(k))) {
    if (away && covered) return { ...base, ...quiet, state: "eyes_away", still: covered };
    // Reduced motion with the pack: the held look-away loop, no turn (the idle loop plays there too).
    if (away && opts.clips && opts.still && source === "pack" && !opts.failed.includes("hold")) return { ...base, ...packFrame("covered", manifest) };
    return base;
  }
  if (source === "clips") {
    const info = manifest.clips[phase === "uncovering" ? "uncover_eyes" : "cover_eyes"]!;
    // `covering` and `covered` name the same frame on purpose: the clip holds its last frame, never restarts.
    return { ...base, state: away ? "eyes_away" : "eyes_back", clip: away ? "cover_eyes" : "uncover_eyes", src: info.file, loop: false, from: info.from ?? 0, to: info.to, fit: info.fit, rate: info.rate ?? 1, volume: 0 };
  }
  return { ...base, ...packFrame(phase, manifest) };
}

function packFrame(phase: Exclude<EyesPhase, "open">, manifest: Manifest): Omit<Frame, "still"> {
  const c = manifest.clips;
  if (phase === "covering") return { state: "lookaway", clip: "lookaway", src: c.lookaway.file, loop: false, from: PACK.away.from, to: undefined, rate: PACK.away.rate, volume: 0 };
  if (phase === "covered") return { state: "hold", clip: "hold", src: c.hold.file, loop: true, from: 0, to: undefined, rate: 1, volume: 0 };
  return { state: "lookback", clip: "lookback", src: c.lookback.file, loop: false, from: PACK.back.from, to: PACK.back.to, rate: 1, volume: 0 };
}
