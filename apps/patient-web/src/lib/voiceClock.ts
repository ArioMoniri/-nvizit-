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
/** A Turkish line video lent to a line in another language (decision A; stage/lineVideos.ts `lentFor`). */
const LENT = /[?&]lent=1(?:[&#]|$)/;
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
/** The live playback level (0..1), 0 where there is no analyser (stage/MouthLayer.tsx, owner decision 202). */
export function voiceLevel(): number {
  return level?.() ?? 0;
}

/** The lips may be this far (seconds) from the voice; beyond half of it they play a little faster or slower. */
export const MAX_OFFSET_S = 0.08;
/** Beyond this offset the video jumps to the voice's time instead. */
export const SEEK_OFFSET_S = 0.3;
/** How much faster or slower the lips play while they catch up (8 %: not seen as a change of pace). */
const NUDGE = 0.08;
/** The line video must be ready to play within this time of the voice starting, else her calm loop plays (finding 6). */
export const LATE_MS = 350;

/**
 * Keeps a line video on the voice's time. `video` must hold the line's lips; `voice` the line's audio. Returns
 * the stop function. `onLate` is called once when the video cannot follow (its lips have not moved `LATE_MS`
 * after the voice started, or after a stall while the voice plays): the caller shows her calm loop (finding 6).
 */
/** Why the lips gave up (lib/lipReport): another voice than the video's clip, or the video too slow to follow. */
export type LateReason = "key_mismatch" | "late";

export function followVoice(video: HTMLVideoElement, voice: HTMLAudioElement, onLate: (why: LateReason) => void): () => void {
  let stopped = false;
  let late = false;
  let lateTimer: number | null = null;
  let frameId: number | null = null;
  const giveUp = (why: LateReason = "late") => {
    if (late || stopped) return;
    late = true;
    video.pause();
    onLate(why);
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
    if (!video.seeking && Math.abs(behind) > SEEK_OFFSET_S) {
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
    // The short silence that unlocks the player at a touch (lib/voiceUnlock) is not a line.
    if (stopped || late || isUnlockSound(voice)) return;
    // The lips were made for the line's own clip. Another voice for the line (live speech, because the clip
    // is missing on this pod) gets her calm loop: never lips that say other timings. A Turkish line video lent
    // to a line in another language (decision A, `?lent=1`) is the exception: it follows that line's voice.
    const src = video.currentSrc || video.src;
    const lips = keyOf(src);
    const said = keyOf(voice.currentSrc || voice.src);
    if (lips && said !== lips && !LENT.test(src)) return giveUp("key_mismatch");
    align();
    armLate();
    void (video.play() as Promise<void> | undefined)?.catch(() => undefined);
    if (frameId === null) tick();
  };
  const tick = () => {
    frameId = null;
    if (stopped || late) return;
    align();
    frameId = window.requestAnimationFrame(tick);
  };
  const pause = () => {
    if (stopped || late) return;
    video.pause();
    if (frameId !== null) window.cancelAnimationFrame(frameId);
    frameId = null;
  };
  const waiting = () => {
    if (voiceSounding(voice)) armLate();
  };
  // The lips start when the voice is asked to play: until it sounds they may lead by the output latency, the
  // direction of offset viewers tolerate best (ITU-R BT.1359: sound up to 125 ms after the picture); "playing"
  // starts them again after a pause.
  voice.addEventListener("play", start);
  voice.addEventListener("playing", start);
  voice.addEventListener("pause", pause);
  voice.addEventListener("ended", pause);
  // #425: a voice that fails to load (a pod answering its clip with 503) fires "play" first: the lips stop.
  voice.addEventListener("error", pause);
  video.addEventListener("waiting", waiting);
  video.addEventListener("stalled", waiting);
  video.pause();
  if (voiceSounding(voice)) start();
  else if (video.currentTime !== 0) {
    try {
      video.currentTime = 0;
    } catch {
      // not seekable yet
    }
  }
  return () => {
    stopped = true;
    voice.removeEventListener("play", start);
    voice.removeEventListener("playing", start);
    voice.removeEventListener("pause", pause);
    voice.removeEventListener("ended", pause);
    voice.removeEventListener("error", pause);
    video.removeEventListener("waiting", waiting);
    video.removeEventListener("stalled", waiting);
    if (lateTimer !== null) window.clearTimeout(lateTimer);
    if (frameId !== null) window.cancelAnimationFrame(frameId);
  };
}
