"use client";
import { useEffect, useRef } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { envelopeFor, levelAt } from "@/lib/mouthEnvelope";
import { voiceElement, voiceLevel, voiceSounding, voiceStalled } from "@/lib/voiceClock";
import type { MouthTrack } from "./mascot";

/**
 * A level of the voice (0..9) as one of her open mouths: -1 closed (her own idle lips show), 0 slightly, 1 half,
 * 2 wide open. With reduced motion two shapes only (closed, half open): the lips still say when she speaks.
 */
export function mouthShape(level: number, reduced: boolean): number {
  if (level <= 1) return -1;
  if (reduced) return level >= 3 ? 1 : -1;
  return level <= 4 ? 0 : level <= 7 ? 1 : 2;
}

/** How long a shape holds before the mouth moves again (ms): no flapping at 50 levels a second (owner 2026-12-24). */
export const HOLD_SHAPE_MS = 70;
/** How long the voice must stay quiet before the mouth closes (ms): the short gaps inside a word keep it open. */
export const CLOSE_AFTER_MS = 60;

/**
 * The shape she shows, eased from the shape the voice asks for (owner 2026-12-24: "the lips just oscillate").
 * It opens on the first sound at once (never late against the voice) but no wider than half; then it moves one
 * shape at a time (never closed to wide in one frame), at most every `HOLD_SHAPE_MS`; it closes only after the
 * voice has been quiet for `CLOSE_AFTER_MS`. The envelope itself is unchanged (it matches the pod's mouth.py).
 */
export class MouthEase {
  shape = -1;
  private since = -Infinity;
  private quiet: number | null = null;
  step(target: number, now: number): number {
    if (target < 0) {
      if (this.shape < 0) return this.shape;
      this.quiet ??= now;
      if (now - this.quiet >= CLOSE_AFTER_MS) {
        this.shape = -1;
        this.since = now;
        this.quiet = null;
      }
      return this.shape;
    }
    this.quiet = null;
    if (this.shape < 0) {
      this.shape = Math.min(target, 1);
      this.since = now;
    } else if (target !== this.shape && now - this.since >= HOLD_SHAPE_MS) {
      this.shape += target > this.shape ? 1 : -1;
      this.since = now;
    }
    return this.shape;
  }
}

/** The voice's level now (0..9): its envelope on its own clock, else its live level; 0 when it does not sound. */
export function voiceMouthLevel(voice: HTMLAudioElement | null): number {
  if (!voice || !voiceSounding(voice) || voiceStalled(voice)) return 0;
  const env = envelopeFor(voice.currentSrc || voice.src);
  if (env) return levelAt(env, voice.currentTime);
  return Math.round(Math.min(1, voiceLevel() * 2.2) * 9);
}

/** The head's place in the loop at `t` seconds: the track's frame. */
export function trackAt(track: MouthTrack, t: number): number[] {
  const n = track.track.length;
  const i = ((Math.round(t * track.fps) % n) + n) % n;
  return track.track[i] ?? [1, 0, 0, 1, 0, 0];
}

/**
 * Her mouth over her idle loop while a line with no lip-synced video is said. Each frame (requestAnimationFrame)
 * it reads the voice's time and the loop's time: the shape from the voice's envelope (lib/mouthEnvelope), the
 * place from the head's track, so it opens with the first sound, closes in the pauses and at the end, and
 * never moves while the voice is paused, stalled or over. `base` gives the idle loop's video element.
 */
export function MouthLayer({ track, base, on }: { track: MouthTrack; base: () => HTMLVideoElement | null; on: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const reduced = usePrefersReducedMotion();
  useEffect(() => {
    let id = 0;
    const ease = new MouthEase();
    const tick = () => {
      const el = ref.current;
      if (el) {
        const voice = voiceElement();
        const level = on ? voiceMouthLevel(voice) : 0;
        // Where the level came from (tests and diagnostics): the clip's envelope, or the live level.
        const source = voice && envelopeFor(voice.currentSrc || voice.src) ? "envelope" : "live";
        if (el.dataset.source !== source) el.dataset.source = source;
        const raw = mouthShape(level, reduced);
        const shape = String(reduced ? raw : ease.step(raw, performance.now()));
        if (el.dataset.v !== shape) el.dataset.v = shape;
        if (el.dataset.level !== String(level)) el.dataset.level = String(level);
        // The voice's time this shape was drawn for: the frame painted next shows it (tests measure on it).
        el.dataset.at = voice && on ? voice.currentTime.toFixed(3) : "";
        const v = base();
        // Over a clip: where her head is in it; over her still (the track's first frame): where it starts.
        const [a, b, c, d, tx, ty] = v ? trackAt(track, v.currentTime) : (track.track[0] ?? [1, 0, 0, 1, 0, 0]);
        const transform = `translate(${tx! * 100}%, ${ty! * 100}%) matrix(${a}, ${b}, ${c}, ${d}, 0, 0)`;
        if (el.style.transform !== transform) el.style.transform = transform;
      }
      id = window.requestAnimationFrame(tick);
    };
    id = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(id);
  }, [track, base, on, reduced]);
  const [x, y, w, h] = track.box;
  return (
    <div ref={ref} className="sg-mouth" data-v="-1" data-level="0" aria-hidden="true">
      {track.sprites.map((src, i) => (
        // eslint-disable-next-line @next/next/no-img-element -- a bundled sprite, composited with the clip
        <img key={src} src={src} alt="" draggable={false} data-i={i} style={{ left: `${x * 100}%`, top: `${y * 100}%`, width: `${w * 100}%`, height: `${h * 100}%` }} />
      ))}
    </div>
  );
}
