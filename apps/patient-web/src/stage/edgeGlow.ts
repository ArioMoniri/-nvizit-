import { useEffect, useRef } from "react";

/**
 * v1.0.1 (owner, through the orchestrator): the screen's four edges glow while the patient talks, the microphone's
 * live cue. The motion is C-MOTION's: driven by time, not by frames, so 12 and 60 fps look alike.
 * - The level (0..1) past a noise floor with a soft knee (room hum and silence stay at nothing), smoothed with
 *   α = 1 − exp(−dt/τ): attack 70 ms, release 300 ms; dt clamped to 100 ms so a stalled frame does not jump.
 * - The gate: open after 80 ms of speech above the floor, shut after 350 ms below it. Fade in over 220 ms
 *   (ease-out), out over 400 ms (ease-in-out) from wherever it stands.
 * - Her voice: the moment one of her voices sounds or is asked for, the glow goes in 150 ms and stays off.
 * - Only the layer's opacity and one var (--mic-lv) are written, from rAF, on the element itself (no React state
 *   per frame), so a slow screen (the key frost off) pays for one composited opacity and nothing else: it keeps
 *   the same motion, by time. Reduced motion or low power: a steady low glow while they talk, in and out over
 *   150 ms, with no level following. Nothing is ever turned off.
 */
const FLOOR = 0.06;
const KNEE = 0.08;
const ATTACK = 70;
const RELEASE = 300;
const OPEN_MS = 80;
const SHUT_MS = 350;
const IN_MS = 220;
const OUT_MS = 400;
const HUSH_MS = 150;
const STILL_MS = 150;
const STILL_OP = 0.5;

/** the level past the floor, with a soft knee, back to 0..1 */
export function shapeLevel(x: number): number {
  const y = Math.max(0, Math.min(1, x) - FLOOR) / (1 - FLOOR);
  const k = y < KNEE ? (y * y) / (2 * KNEE) : y - KNEE / 2;
  return Math.min(1, k / (1 - KNEE / 2));
}
/** one step of the attack/release smoother over dt ms (clamped to 100) */
export function smoothStep(s: number, y: number, dt: number): number {
  const d = Math.min(100, Math.max(0, dt));
  const a = 1 - Math.exp(-d / (y > s ? ATTACK : RELEASE));
  return s + (y - s) * a;
}
const easeOut = (p: number) => 1 - (1 - p) * (1 - p) * (1 - p);
const easeInOut = (p: number) => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2);
const linear = (p: number) => p;

export function useEdgeGlow(input: { level: number; speech: boolean; hush: boolean; live: boolean }) {
  const now = useRef(input);
  const kick = useRef<() => void>(() => {});
  useEffect(() => {
    let raf = 0;
    let last = 0;
    let s = 0;
    let open = false;
    let above = 0;
    let below = 0;
    const fade = { from: 0, to: 0, start: 0, dur: 1, ease: linear as (p: number) => number };
    let g = 0;
    let el: HTMLElement | null = null;
    const slow = () => {
      const root = el?.closest<HTMLElement>(".stg");
      return root?.dataset.power === "low" || matchMedia("(prefers-reduced-motion: reduce)").matches;
    };
    const to = (target: number, t: number, dur: number, ease: (p: number) => number) => {
      if (fade.to === target) return;
      fade.from = g;
      fade.to = target;
      fade.start = t;
      fade.dur = dur;
      fade.ease = ease;
    };
    const frame = (t: number) => {
      raf = 0;
      el ??= document.querySelector<HTMLElement>(".stg .sg-edge");
      const dt = last ? Math.min(100, t - last) : 16;
      last = t;
      const { level, speech, hush, live } = now.current;
      const still = slow();
      const y = live ? shapeLevel(level) : 0;
      s = smoothStep(s, y, dt);
      if (!live || hush) {
        open = false;
        above = 0;
        below = 0;
        const cut = still ? STILL_MS : HUSH_MS;
        if (fade.to === 0 && fade.start + fade.dur - t > cut) {
          fade.from = g;
          fade.start = t;
          fade.dur = cut;
          fade.ease = linear;
        } else to(0, t, cut, linear);
      } else {
        if (speech && y > 0) {
          above += dt;
          below = 0;
        } else {
          below += dt;
          above = 0;
        }
        if (!open && above >= OPEN_MS) open = true;
        else if (open && below >= SHUT_MS) open = false;
        if (open) to(1, t, still ? STILL_MS : IN_MS, still ? linear : easeOut);
        else to(0, t, still ? STILL_MS : OUT_MS, still ? linear : easeInOut);
      }
      const p = Math.min(1, (t - fade.start) / fade.dur);
      g = fade.from + (fade.to - fade.from) * fade.ease(p);
      const op = still ? g * STILL_OP : g * (0.35 + 0.65 * s);
      if (el) {
        el.style.opacity = op < 0.002 ? "0" : op.toFixed(3);
        el.style.setProperty("--mic-lv", (still ? 0 : s).toFixed(3));
      }
      // keep running while anything is moving or could start; rest once it is out and quiet
      const resting = g === 0 && fade.to === 0 && p >= 1 && s < 0.001 && !(live && speech);
      if (!resting) raf = requestAnimationFrame(frame);
      else last = 0;
    };
    kick.current = () => {
      if (!raf) raf = requestAnimationFrame(frame);
    };
    kick.current();
    return () => {
      if (raf) cancelAnimationFrame(raf);
      kick.current = () => {};
    };
  }, []);
  // a new level or state: the loop reads it next frame, and wakes if it rested
  const { level, speech, hush, live } = input;
  useEffect(() => {
    now.current = { level, speech, hush, live };
    kick.current();
  }, [level, speech, hush, live]);
}
