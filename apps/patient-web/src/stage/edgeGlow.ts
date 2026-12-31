import { useEffect, useRef } from "react";

/**
 * v1.0.1 (owner, through the orchestrator): the screen's four edges glow while the patient talks, the microphone's
 * live cue. The motion is C-MOTION's: driven by time, not by frames, so 12 and 60 fps look alike.
 * - The level (0..1) past a noise floor with a soft knee (room hum and silence stay at nothing), smoothed with
 *   α = 1 − exp(−dt/τ): attack 70 ms, release 300 ms; dt clamped to 100 ms so a stalled frame does not jump.
 * - The gate: open after 80 ms of speech above the floor, shut after 350 ms below it. Fade in over 220 ms, out over
 *   400 ms, both ease-out sine (a gentle start: no first-frame pop); the fade out holds the level factor where it
 *   stood when the fade began, so two falling curves never compound.
 * - The written opacity is slew-limited by time: it rises at most 1.2 and falls at most 1.3 per second (at 12 fps
 *   no step over 0.11; at 60 fps none over 0.03), so a cough is a soft swell, never a flash.
 * - Her voice: the moment one of her voices is asked for, the glow goes in 150 ms (not slew-limited, and never up
 *   first); while one is sounding it is out on every frame.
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
/** opacity per ms */
export const RISE = 1.2 / 1000;
export const FALL = 1.3 / 1000;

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
const easeOutSine = (p: number) => Math.sin((p * Math.PI) / 2);
const linear = (p: number) => p;

export type GlowInput = { level: number; speech: boolean; hush: boolean; sounding: boolean; live: boolean };
export type GlowState = {
  last: number;
  s: number;
  open: boolean;
  above: number;
  below: number;
  fade: { from: number; to: number; start: number; dur: number; ease: (p: number) => number };
  g: number;
  frozen: number;
  op: number;
};
export const glowState = (): GlowState => ({ last: 0, s: 0, open: false, above: 0, below: 0, fade: { from: 0, to: 0, start: 0, dur: 1, ease: linear }, g: 0, frozen: 0, op: 0 });

/** one frame at time t (ms): the layer's opacity (st.op) and whether the loop may rest */
export function glowStep(st: GlowState, inp: GlowInput, t: number, still: boolean): boolean {
  const dt = st.last ? Math.min(100, Math.max(0, t - st.last)) : 16;
  st.last = t;
  const { level, speech, hush, sounding, live } = inp;
  const y = live ? shapeLevel(level) : 0;
  st.s = smoothStep(st.s, y, dt);
  const f = st.fade;
  const to = (target: number, dur: number, ease: (p: number) => number) => {
    if (f.to === target) return;
    f.from = st.g;
    f.to = target;
    f.start = t;
    f.dur = dur;
    f.ease = ease;
    if (target === 0) st.frozen = st.s;
  };
  const hushed = !live || hush || sounding;
  if (hushed) {
    st.open = false;
    st.above = 0;
    st.below = 0;
    const cut = still ? STILL_MS : HUSH_MS;
    if (f.to === 0 && f.start + f.dur - t > cut) {
      f.from = st.g;
      f.start = t;
      f.dur = cut;
      f.ease = linear;
    } else to(0, cut, linear);
  } else {
    if (speech && y > 0) {
      st.above += dt;
      st.below = 0;
    } else {
      st.below += dt;
      st.above = 0;
    }
    if (!st.open && st.above >= OPEN_MS) st.open = true;
    else if (st.open && st.below >= SHUT_MS) st.open = false;
    if (st.open) to(1, still ? STILL_MS : IN_MS, still ? linear : easeOutSine);
    else to(0, still ? STILL_MS : OUT_MS, still ? linear : easeOutSine);
  }
  const p = Math.min(1, (t - f.start) / f.dur);
  st.g = f.from + (f.to - f.from) * f.ease(p);
  const lf = 0.35 + 0.65 * (f.to === 0 ? st.frozen : st.s);
  const target = still ? st.g * STILL_OP : st.g * lf;
  if (sounding) st.op = 0;
  // the cut only ever takes it down: a hush that comes while it is still rising does not first lift it to the target
  else if (hushed) st.op = Math.min(st.op, target);
  else if (still) st.op = target;
  else st.op = Math.min(st.op + RISE * dt, Math.max(st.op - FALL * dt, target));
  if (st.op < 0.002) st.op = 0;
  return st.g === 0 && f.to === 0 && p >= 1 && st.op === 0 && st.s < 0.001 && !(live && speech);
}

export function useEdgeGlow(input: GlowInput) {
  const now = useRef(input);
  const kick = useRef<() => void>(() => {});
  useEffect(() => {
    let raf = 0;
    const st = glowState();
    let el: HTMLElement | null = null;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const frame = (t: number) => {
      raf = 0;
      // the stage's own layer, found again if the stage was put back
      if (!el?.isConnected) el = document.querySelector<HTMLElement>(".stg > .sg-edge");
      const still = el?.parentElement?.dataset.power === "low" || !!reduce?.matches;
      const rest = glowStep(st, now.current, t, still);
      if (el) {
        el.style.opacity = st.op === 0 ? "0" : st.op.toFixed(3);
        el.style.setProperty("--mic-lv", (still ? 0 : st.s).toFixed(3));
      }
      // keep running while anything is moving or could start; rest once it is out and quiet
      if (!rest) raf = requestAnimationFrame(frame);
      else st.last = 0;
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
  const { level, speech, hush, sounding, live } = input;
  useEffect(() => {
    now.current = { level, speech, hush, sounding, live };
    kick.current();
  }, [level, speech, hush, sounding, live]);
}
