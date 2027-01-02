import { glowState, glowStep, type GlowInput, type GlowState } from "./edgeGlow";

/**
 * v1.0.1 option (owner, through the orchestrator: "a ui like this for the parts the user is speaking"; off until the
 * owner picks a variant): while the patient speaks, a low mound of glyphs (or a dot matrix) rises from the foot of the
 * heard tile with their voice, and each word the on-prem speech-to-text hears leaves the mound as a short stream of
 * particles and lands in its place in the line. Re-implemented from the idea's description (no third-party code).
 * The motion is C-MOTION's, the same as the edge glow's, and from the same source:
 * - the mound's presence is the glow's own gate and fade (edgeGlow.ts glowStep: the floor, the knee, the 70/300 ms
 *   smoother, open after 80 ms, shut after 350 ms, in 220 ms and out 400 ms ease-out sine, the level frozen on the way
 *   out), so the two rise and fall together; its height follows the smoothed level, slew-limited by time (dt clamped
 *   to 100 ms), so 12 and 60 fps look alike;
 * - her voice: the moment one of her lines is asked for the mound goes down only, to nothing in 150 ms, and every word
 *   still on its way is in its place within the same 150 ms; while one of her voices sounds nothing of it shows;
 * - a word's flight has a fixed length in ms and an ease; every particle's place is worked out from the time since the
 *   flight began (never counted in frames); a slow screen gets fewer particles, not faster ones, and no streaks or glow;
 * - a word has its room in the line before it lands (it is there, transparent), so the line never moves (CLS 0);
 * - whole words fly, never letters (Arabic stays joined); the target is where the word really is in the line, so in a
 *   right-to-left language they land from the right;
 * - reduced motion or low power: a still mound at a fixed low height, in and out over 150 ms, and the words appear in
 *   place with a 150 ms fade.
 */
export type MoundVariant = "glyph" | "dots";
export const FLIGHT_MS = 540;
export const RESOLVE_MS = 300;
export const FADE_MS = 150;
export const HUSH_MS = 150;
/** a word every 0.3 s while they speak; a backlog (a burst from the speech service) goes out faster */
export const WORD_GAP_MS = 300;
export const BURST_GAP_MS = 60;
/** the mound's height (0..1 of its box) per ms: at 12 fps no step over 0.13, at 60 fps none over 0.03 */
export const H_RISE = 1.6 / 1000;
export const H_FALL = 1.8 / 1000;
export const STILL_H = 0.3;
/** particles in flight at once, over every word */
export const MAX_PARTICLES = 96;
const PER_WORD_FAST = 14;
const PER_WORD_SLOW = 5;
/** a frame longer than this on average (about 22 fps) is a slow screen: no streaks, no glow, fewer particles */
const SLOW_MS = 45;

/** 0 waiting its turn · 1 flying · 2 landed (resolving) · 3 in place (a fade, no flight) */
export type MWord = { text: string; phase: 0 | 1 | 2 | 3; at: number; n: number };
export type MoundState = {
  glow: GlowState;
  h: number;
  hushAt: number;
  hushFrom: number;
  ema: number;
  last: number;
  words: MWord[];
  nextAt: number;
};
export const moundState = (): MoundState => ({ glow: glowState(), h: 0, hushAt: 0, hushFrom: 0, ema: 16, last: 0, words: [], nextAt: 0 });

const easeOutCubic = (p: number) => 1 - (1 - p) ** 3;
export const wordsOf = (text: string) => text.trim().split(/\s+/).filter(Boolean);

/** every word now in its place at once (her voice, a sheet, a new question): no flight left over */
function land(st: MoundState, t: number) {
  for (const w of st.words) if (w.phase === 0 || w.phase === 1) Object.assign(w, { phase: 2, at: t - RESOLVE_MS });
}

/**
 * The line heard so far (final and interim words): the words already there keep their place and state; a word the
 * speech service revised changes in place (no second flight); new words wait their turn to fly; words it took back go.
 */
export function moundText(st: MoundState, text: string, t: number, still: boolean) {
  const next = wordsOf(text);
  const out: MWord[] = [];
  for (let i = 0; i < next.length; i++) {
    const had = st.words[i];
    if (had) out.push(had.text === next[i] ? had : { ...had, text: next[i]! });
    else out.push(still ? { text: next[i]!, phase: 3, at: t, n: 0 } : { text: next[i]!, phase: 0, at: 0, n: 0 });
  }
  st.words = out;
}

/**
 * One frame at time t (ms). Returns the mound's presence (0..1, its opacity), its height (0..1) and whether the screen
 * is slow; whether the loop may rest.
 */
export function moundStep(st: MoundState, inp: GlowInput, t: number, still: boolean): { alpha: number; h: number; slow: boolean; rest: boolean } {
  const dt = st.last ? Math.min(100, Math.max(0, t - st.last)) : 16;
  st.last = t;
  st.ema += (dt - st.ema) * 0.1;
  const slow = st.ema > SLOW_MS;
  const glowRest = glowStep(st.glow, inp, t, still);
  const hushed = !inp.live || inp.hush || inp.sounding;
  // her voice asked for or sounding: every word in its place now
  if (inp.hush || inp.sounding) land(st, t);
  // the microphone stopped (their stop, the answer's end) without her: the words still waiting go out in a burst
  const burst = !inp.live && !inp.hush && !inp.sounding;
  if (!still) {
    const backlog = st.words.filter((w) => w.phase === 0).length;
    for (const w of st.words) {
      if (w.phase !== 0) continue;
      const gap = burst || backlog > 3 ? BURST_GAP_MS : WORD_GAP_MS;
      const at = Math.max(t, st.nextAt);
      if (at > t) break;
      const inFlight = st.words.reduce((n, x) => n + (x.phase === 1 ? x.n : 0), 0);
      const n = Math.max(0, Math.min(slow ? PER_WORD_SLOW : PER_WORD_FAST, MAX_PARTICLES - inFlight));
      Object.assign(w, { phase: 1, at: t, n });
      st.nextAt = t + gap;
    }
  } else {
    for (const w of st.words) if (w.phase === 0 || w.phase === 1) Object.assign(w, { phase: 3, at: t, n: 0 });
  }
  for (const w of st.words) if (w.phase === 1 && t - w.at >= FLIGHT_MS) Object.assign(w, { phase: 2, at: t });
  // the height: the level while they speak; down only, to nothing in 150 ms, under her voice
  const lvl = inp.live ? st.glow.s : 0;
  const target = still ? STILL_H : (0.22 + 0.78 * lvl) * Math.min(1, st.glow.g * 1.25);
  if (inp.sounding) {
    st.h = 0;
    st.hushAt = 0;
  } else if (hushed) {
    if (!st.hushAt) {
      st.hushAt = t;
      st.hushFrom = st.h;
    }
    const cut = inp.hush ? HUSH_MS : 400;
    st.h = Math.max(0, Math.min(st.h, st.hushFrom * (1 - (t - st.hushAt) / cut)));
  } else {
    st.hushAt = 0;
    st.h = still ? target * st.glow.g : Math.min(st.h + H_RISE * dt, Math.max(st.h - H_FALL * dt, target));
  }
  if (st.h < 0.002) st.h = 0;
  const alpha = inp.sounding ? 0 : st.glow.g;
  const moving = st.words.some((w) => w.phase === 0 || w.phase === 1 || (w.phase >= 2 && t - w.at < Math.max(RESOLVE_MS, FADE_MS)));
  return { alpha, h: st.h, slow, rest: glowRest && st.h === 0 && !moving };
}

/** a word's opacity in the line: nothing before it lands, then resolving in (or a plain fade, in the still version) */
export function wordOpacity(w: MWord, t: number): number {
  if (w.phase === 0) return 0;
  if (w.phase === 1) return Math.max(0, ((t - w.at) / FLIGHT_MS - 0.82) / 0.18) * 0.35;
  const ms = w.phase === 3 ? FADE_MS : RESOLVE_MS;
  return Math.min(1, 0.35 + 0.65 * Math.max(0, (t - w.at) / ms));
}

export type Pt = { x: number; y: number };
/**
 * Particle j of a flying word at time t: from the mound's crest under the word (its x pulled towards the middle, so
 * the stream leaves the mound) along an arc to the word's place. Its start is staggered over the first third of the
 * flight; each travels the rest with an ease-out. It fades in at birth and out as it lands. Null: not yet born, or
 * landed.
 */
export function particle(w: MWord, j: number, t: number, from: Pt, to: Pt): { x: number; y: number; a: number; px: number; py: number } | null {
  if (w.phase !== 1 || j >= w.n) return null;
  const spread = FLIGHT_MS / 3;
  const life = FLIGHT_MS - spread;
  const d = (j / Math.max(1, w.n - 1)) * spread;
  const e = t - w.at - d;
  if (e < 0 || e > life) return null;
  const at = (p: number) => {
    const q = easeOutCubic(p);
    // a small fixed jitter per particle, the same every frame (time-based, no state)
    const jx = (((j * 7919) % 13) - 6) * 0.9;
    const cx = (from.x + to.x) / 2 + jx;
    const cy = Math.min(from.y, to.y) - 24 - (j % 3) * 6;
    const x = (1 - q) * (1 - q) * (from.x + jx) + 2 * (1 - q) * q * cx + q * q * to.x;
    const y = (1 - q) * (1 - q) * from.y + 2 * (1 - q) * q * cy + q * q * to.y;
    return { x, y };
  };
  const p = e / life;
  const now = at(p);
  const prev = at(Math.max(0, p - 0.06));
  const a = Math.min(1, p / 0.15) * Math.min(1, (1 - p) / 0.2);
  return { x: now.x, y: now.y, a, px: prev.x, py: prev.y };
}

/** the mound's profile at x (0..1 across its box): a soft hill, highest in the middle, with a ripple that moves with
 * their voice; symmetric, so it needs no mirroring (the ripple runs the reading way: dir -1 in a right-to-left line) */
export function crest(x: number, h: number, t: number, lvl: number, dir: 1 | -1): number {
  const hill = Math.cos((x - 0.5) * Math.PI) ** 2;
  const ripple = 0.1 * lvl * Math.sin(x * 18 - dir * t * 0.006) + 0.05 * lvl * Math.sin(x * 41 + dir * t * 0.011);
  return Math.max(0, Math.min(1, h * (0.18 + 0.82 * hill) * (1 + ripple)));
}
