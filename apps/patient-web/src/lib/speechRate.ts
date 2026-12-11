/**
 * Playback speed of every booth voice clip. The eleven_v4 voice (Derya) already speaks at the pace the
 * 1.15x speed-up gave the old voice (8.7 s for the same audition text), and time-stretching made the
 * delivery sound mechanical, so clips play at their natural speed.
 */
export const SPEECH_RATE = 1.0;

/** Call after setting `src`: loading a new source resets `playbackRate` to `defaultPlaybackRate`. */
export function applySpeechRate(a: HTMLMediaElement): void {
  a.defaultPlaybackRate = SPEECH_RATE;
  a.playbackRate = SPEECH_RATE;
  a.preservesPitch = true;
}
