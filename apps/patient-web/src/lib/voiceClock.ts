/**
 * The voice is the clock of a lip-synced line (owner: "no lag, no drift"). The speech hook registers the one
 * <audio> element that plays the line's voice clip. The host's line video does not run on its own clock: it
 * starts when the voice is heard, follows the voice's time, and pauses when the voice pauses. So the lips can
 * neither lead nor drift, whatever the network or the decoder does.
 */
import { isUnlockSound } from "./voiceUnlock";

let element: HTMLAudioElement | null = null;
const listeners = new Set<() => void>();

const KEY = /([0-9a-f]{64})\.(?:mp4|mp3)(?:[?#]|$)/;
/** The clip key in a line video's or a clip's address (sha256 of the spoken text), or null. */
export function keyOf(url: string | null | undefined): string | null {
  const m = url ? KEY.exec(url) : null;
  return m ? m[1]! : null;
}

/** Called by the speech hook when it makes its player. */
export function setVoiceElement(a: HTMLAudioElement | null): void {
  element = a;
  for (const f of listeners) f();
}

/** The voice player, when one exists. */
export function voiceElement(): HTMLAudioElement | null {
  return element;
}

/** Told when the voice player is made or dropped. Returns the unsubscribe. */
export function onVoiceElement(f: () => void): () => void {
  listeners.add(f);
  return () => listeners.delete(f);
}

/**
 * Line videos ready to be warmed up, by clip key (stage/Mascot.tsx offers each one it holds). Before the speech
 * hook plays a clip, it lets the clip's video show its first frame (decoded and presented), so the lips can
 * start together with the voice instead of a frame or two after it.
 */
const lips = new Map<string, () => Promise<void>>();
/** Offers the warm-up of a line video for its clip key. Returns the withdrawal. */
export function offerLips(key: string, warm: () => Promise<void>): () => void {
  lips.set(key, warm);
  return () => {
    if (lips.get(key) === warm) lips.delete(key);
  };
}
/** The longest a voice waits for its lips before it plays all the same (the lips are then put on its time). */
export const HOLD_VOICE_MS = 300;
/**
 * Waits, at most `HOLD_VOICE_MS`, until the clip's line video has its first frame on show and `voice` (its
 * source set) can play at once. Null where the clip has no line video here: it plays at once, no hold.
 */
export function lipsReady(url: string, voice: HTMLAudioElement, cap = HOLD_VOICE_MS): Promise<void> | null {
  const key = keyOf(url);
  const warm = key ? lips.get(key) : undefined;
  if (!warm) return null;
  const audible = new Promise<void>((done) => {
    if (voice.readyState >= 3 || typeof voice.addEventListener !== "function") return done();
    voice.addEventListener("canplay", () => done(), { once: true });
  });
  return Promise.race([Promise.all([warm().catch(() => undefined), audible]).then(() => undefined), new Promise<void>((done) => window.setTimeout(done, cap))]);
}

/** The voice is sounding now (started, not paused, not ended). */
export function voiceSounding(a: HTMLAudioElement | null = element): boolean {
  return !!a && !a.paused && !a.ended && a.currentTime > 0;
}

/** The voice should be playing but cannot go on (its data has not come): no mouth may move meanwhile. */
export function voiceStalled(a: HTMLAudioElement | null = element): boolean {
  return !!a && !a.paused && !a.ended && a.readyState < 3;
}

let level: (() => number) | null = null;
/** Called by the speech hook: the live playback level (0..1) of the voice player, its analyser. */
export function setVoiceLevel(f: (() => number) | null): void {
  level = f;
}
/** The live playback level (0..1), 0 where there is no analyser. */
export function voiceLevel(): number {
  return level?.() ?? 0;
}

/** The lips may be this far (seconds) from the voice; beyond half of it they play a little faster or slower. */
export const MAX_OFFSET_S = 0.08;
/**
 * Beyond this offset the video jumps to the voice's time instead (at most once per `SEEK_GAP_MS`). A jump
 * stalls the decoder for a moment, so smaller offsets are taken up by pace: measured on a loaded kiosk, a jump
 * at 80 ms made the lips fall behind again and again (p98 offset 304 ms against 19 ms).
 */
export const SEEK_OFFSET_S = 0.3;
/** Beyond the resync offset (80 ms) the lips catch up faster (16 %): back within it in about half a second. */
export const RESYNC_OFFSET_S = 0.08;
const CATCH_UP = 0.16;
const SEEK_GAP_MS = 400;
/** A voice stalled this long: the line video is taken off (the idle face with a closed mouth shows instead). */
export const HOLD_MS = 100;
/** How much faster or slower the lips play while they catch up (8 %: not seen as a change of pace). */
const NUDGE = 0.08;
/** The line video must be ready to play within this time of the voice starting, else the generic loop plays. */
export const LATE_MS = 350;

/**
 * Keeps a line video on the voice's time. `video` must hold the line's lips; `voice` the line's audio. Returns
 * the stop function. `onLate` is called once when the video cannot follow (its lips have not moved `LATE_MS`
 * after the voice started, or after a stall while the voice plays): the caller shows the generic speaking loop.
 */
export function followVoice(video: HTMLVideoElement, voice: HTMLAudioElement, onLate: () => void, onHold?: (held: boolean) => void): () => void {
  let stopped = false;
  let late = false;
  let seekedAt = -Infinity;
  /** When the voice stalled (performance.now), and whether the line video has been taken off for it. */
  let stallSince: number | null = null;
  let held = false;
  /** The voice has really started (its "playing" event) since it was last paused. */
  let sounded = false;
  let lateTimer: number | null = null;
  let frameId: number | null = null;
  const giveUp = () => {
    if (late || stopped) return;
    late = true;
    video.pause();
    onLate();
  };
  /** Late: `LATE_MS` on, the voice still sounds but the lips have not moved on (no frame shown since). */
  const armLate = () => {
    if (lateTimer !== null) window.clearTimeout(lateTimer);
    const at = video.currentTime;
    lateTimer = window.setTimeout(() => {
      lateTimer = null;
      if (voiceSounding(voice) && video.currentTime <= at + 0.01 && !video.ended) giveUp();
    }, LATE_MS);
  };
  const align = () => {
    if (stopped || late) return;
    const behind = voice.currentTime - video.currentTime;
    // A small offset is taken up by playing a little faster or slower (no seek: a seek can stall the decoder);
    // only a large one is jumped over. One correction at a time: a seek in flight is let finish.
    const now = performance.now();
    if (!video.seeking && Math.abs(behind) > SEEK_OFFSET_S && now - seekedAt >= SEEK_GAP_MS) {
      seekedAt = now;
      try {
        video.currentTime = Math.min(voice.currentTime, Number.isFinite(video.duration) ? video.duration : voice.currentTime);
      } catch {
        // not seekable yet: the next frame tries again
      }
    }
    const off = Math.abs(behind);
    const step = off > RESYNC_OFFSET_S ? CATCH_UP : off > MAX_OFFSET_S / 2 ? NUDGE : 0;
    const nudge = behind > 0 ? 1 + step : 1 - step;
    const rate = voice.playbackRate * nudge;
    if (Math.abs(video.playbackRate - rate) > 1e-6) video.playbackRate = rate;
  };
  const start = () => {
    // The short silence that unlocks the player at a touch (lib/voiceUnlock) is not a line.
    if (stopped || late || isUnlockSound(voice)) return;
    // The lips were made for the line's own clip. Another voice for the line (live speech, because the clip
    // is missing on this pod) gets the generic speaking loop: never lips that say other timings.
    const lips = keyOf(video.currentSrc || video.src);
    const said = keyOf(voice.currentSrc || voice.src);
    if (lips && said !== lips) return giveUp();
    align();
    armLate();
    void (video.play() as Promise<void> | undefined)?.catch(() => undefined);
    if (frameId === null) tick();
  };
  /** The voice is asked to play: the lips are put on its time, still, until it is really heard. */
  const prime = () => {
    if (stopped || late) return;
    const lips = keyOf(video.currentSrc || video.src);
    const said = keyOf(voice.currentSrc || voice.src);
    if (lips && said !== lips) return giveUp();
    if (Math.abs(video.currentTime - voice.currentTime) > 0.01) {
      try {
        video.currentTime = voice.currentTime;
      } catch {
        // not seekable yet
      }
    }
  };
  const heard = () => {
    sounded = true;
    start();
  };
  const tick = () => {
    frameId = null;
    if (stopped || late) return;
    // A stalled voice: the lips stop at once, and after HOLD_MS the line video is taken off (never a frozen
    // open mouth); they go on from the voice's time when it plays again.
    if (sounded && voiceStalled(voice)) {
      stallSince ??= performance.now();
      if (!video.paused) video.pause();
      if (!held && performance.now() - stallSince >= HOLD_MS) {
        held = true;
        onHold?.(true);
      }
    } else {
      // Back from a stall: the paused lips are put on the voice's time before they go on (a jump costs
      // nothing while they stand still).
      if (stallSince !== null && Math.abs(video.currentTime - voice.currentTime) > MAX_OFFSET_S / 2) {
        try {
          video.currentTime = voice.currentTime;
        } catch {
          // not seekable yet: pace takes it up
        }
      }
      stallSince = null;
      if (held) {
        held = false;
        onHold?.(false);
      }
      if (video.paused && voiceSounding(voice)) void (video.play() as Promise<void> | undefined)?.catch(() => undefined);
      align();
    }
    frameId = window.requestAnimationFrame(tick);
  };
  const pause = () => {
    if (stopped || late) return;
    if (held) {
      held = false;
      onHold?.(false);
    }
    stallSince = null;
    sounded = false;
    video.pause();
    if (frameId !== null) window.cancelAnimationFrame(frameId);
    frameId = null;
  };
  const waiting = () => {
    if (voiceSounding(voice)) armLate();
  };
  // The lips start when the voice is really heard ("playing": its time moves), on its time; "play" (asked to
  // play, still loading) only puts them on that time. A video started on "play" ran ahead of a voice that took
  // longer than the resync offset to load, and was jumped back.
  voice.addEventListener("play", prime);
  voice.addEventListener("playing", heard);
  voice.addEventListener("pause", pause);
  voice.addEventListener("ended", pause);
  // #425: a voice that fails to load (a pod answering its clip with 503) fires "play" first: the lips stop.
  voice.addEventListener("error", pause);
  video.addEventListener("waiting", waiting);
  video.addEventListener("stalled", waiting);
  video.pause();
  /**
   * The voice was already asked to play when this began: its "playing" may have come just before (with its
   * time still 0), and it comes only once. Seen at 1080x1920 in the booth: the lips then never started, the
   * line went by on a closed mouth. It counts as heard the frame its time moves.
   */
  let waitId: number | null = null;
  const awaitSound = (): void => {
    waitId = null;
    if (stopped || late || sounded || voice.paused || voice.ended) return;
    if (voiceSounding(voice)) return heard();
    waitId = window.requestAnimationFrame(awaitSound);
  };
  if (voiceSounding(voice)) heard();
  else if (!voice.paused && !voice.ended) {
    prime();
    awaitSound();
  } else if (video.currentTime !== 0) {
    try {
      video.currentTime = 0;
    } catch {
      // not seekable yet
    }
  }
  return () => {
    stopped = true;
    voice.removeEventListener("play", prime);
    voice.removeEventListener("playing", heard);
    voice.removeEventListener("pause", pause);
    voice.removeEventListener("ended", pause);
    voice.removeEventListener("error", pause);
    video.removeEventListener("waiting", waiting);
    video.removeEventListener("stalled", waiting);
    if (lateTimer !== null) window.clearTimeout(lateTimer);
    if (frameId !== null) window.cancelAnimationFrame(frameId);
    if (waitId !== null) window.cancelAnimationFrame(waitId);
  };
}
