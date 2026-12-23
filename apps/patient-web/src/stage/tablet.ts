"use client";
import { useEffect, useRef } from "react";

/**
 * RB-54: Vida takes his notes on a tablet, so while the patient answers HIS question there is no paper and
 * pencil sound; a soft tablet tap now and then instead. Viva (and Vela's questions, which Viva notes in her
 * notepad, owner decision 103) keep the pen.
 */
export type NoteSound = "pen" | "tablet";

export function noteSound(vidaAsked: boolean): NoteSound {
  return vidaAsked ? "tablet" : "pen";
}

/**
 * Gaps between taps (ms), the same every time: mostly single touches, now and then a quick double, never
 * a rhythm. One pass is about six seconds, then it repeats.
 */
export const TAP_GAPS = [700, 1100, 140, 1500, 900, 160, 1300] as const;

/** The tap is quieter than the pen at the same setting: a fingertip on glass. */
export const TAP_SHARE = 0.6;

/** One soft tap: a very short band-passed noise click with a faint low body, synthesised (no file). */
function tap(ctx: AudioContext, volume: number) {
  const now = ctx.currentTime;
  const len = Math.max(1, Math.floor(ctx.sampleRate * 0.03));
  const buf = ctx.createBuffer(1, len, ctx.sampleRate);
  const data = buf.getChannelData(0);
  for (let i = 0; i < len; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / len) ** 3;
  const noise = ctx.createBufferSource();
  noise.buffer = buf;
  const band = ctx.createBiquadFilter();
  band.type = "bandpass";
  band.frequency.value = 2100;
  band.Q.value = 0.9;
  const g = ctx.createGain();
  g.gain.setValueAtTime(0, now);
  g.gain.linearRampToValueAtTime(volume, now + 0.002);
  g.gain.exponentialRampToValueAtTime(0.0001, now + 0.045);
  noise.connect(band).connect(g).connect(ctx.destination);
  const body = ctx.createOscillator();
  body.frequency.value = 260;
  const bg = ctx.createGain();
  bg.gain.setValueAtTime(0, now);
  bg.gain.linearRampToValueAtTime(volume * 0.35, now + 0.003);
  bg.gain.exponentialRampToValueAtTime(0.0001, now + 0.05);
  body.connect(bg).connect(ctx.destination);
  noise.start(now);
  body.start(now);
  noise.stop(now + 0.06);
  body.stop(now + 0.06);
}

/**
 * Soft tablet taps while `on` (the patient answers Vida), at `volume` (0..1, the pen-sound setting). Best
 * effort and silent wherever Web Audio is missing or the browser has not allowed sound yet.
 */
export function useTabletTaps(on: boolean, volume: number) {
  const ctx = useRef<AudioContext | null>(null);
  useEffect(() => {
    if (!on || volume <= 0 || typeof window === "undefined" || typeof window.AudioContext !== "function") return;
    let c: AudioContext;
    try {
      c = ctx.current ??= new window.AudioContext();
    } catch {
      return;
    }
    if (c.state === "suspended") void c.resume().catch(() => undefined);
    let n = 0;
    let id = 0;
    const next = () => {
      id = window.setTimeout(() => {
        if (c.state === "running") tap(c, Math.min(1, volume * TAP_SHARE));
        n += 1;
        next();
      }, TAP_GAPS[n % TAP_GAPS.length]);
    };
    next();
    return () => window.clearTimeout(id);
  }, [on, volume]);
  useEffect(
    () => () => {
      void ctx.current?.close().catch(() => undefined);
      ctx.current = null;
    },
    [],
  );
}
