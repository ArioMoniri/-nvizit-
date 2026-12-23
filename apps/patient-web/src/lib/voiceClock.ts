/**
 * The voice is the clock of a lip-synced line (owner: "no lag, no drift"). The speech hook registers the one
 * <audio> element that plays the line's voice clip. The host's line video does not run on its own clock: it
 * starts when the voice is heard, follows the voice's time, and pauses when the voice pauses. So the lips can
 * neither lead nor drift, whatever the network or the decoder does.
 */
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
/** Beyond this offset the video jumps to the voice's time instead (at most once per `SEEK_GAP_MS`). */
export const SEEK_OFFSET_S = 0.08;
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
    const nudge = behind > MAX_OFFSET_S / 2 ? 1 + NUDGE : behind < -MAX_OFFSET_S / 2 ? 1 - NUDGE : 1;
    const rate = voice.playbackRate * nudge;
    if (Math.abs(video.playbackRate - rate) > 1e-6) video.playbackRate = rate;
  };
  const start = () => {
    if (stopped || late) return;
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
  video.addEventListener("waiting", waiting);
  video.addEventListener("stalled", waiting);
  video.pause();
  if (voiceSounding(voice)) heard();
  else if (video.currentTime !== 0) {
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
    video.removeEventListener("waiting", waiting);
    video.removeEventListener("stalled", waiting);
    if (lateTimer !== null) window.clearTimeout(lateTimer);
    if (frameId !== null) window.cancelAnimationFrame(frameId);
  };
}
