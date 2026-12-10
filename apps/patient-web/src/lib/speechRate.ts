/**
 * Playback speed of every booth voice clip. ElevenLabs' default pace felt slow on the booth, so clips
 * play a little faster with pitch kept; the stored audio is unchanged, so no clip is re-rendered.
 */
export const SPEECH_RATE = 1.15;

/** Call after setting `src`: loading a new source resets `playbackRate` to `defaultPlaybackRate`. */
export function applySpeechRate(a: HTMLMediaElement): void {
  a.defaultPlaybackRate = SPEECH_RATE;
  a.playbackRate = SPEECH_RATE;
  a.preservesPitch = true;
}
