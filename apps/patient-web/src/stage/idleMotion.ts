import { MANIFEST, REACTION_STANDIN, type Manifest, type OptionalClip } from "./mascot";

/**
 * Owner findings 11 and 12 (3f.2): Viva is never a frozen picture between lines. While she waits she rests
 * (`rest_wait`) and now and then does one small thing of her own (writes a word, shifts, smiles, tilts her
 * head, taps the pen); while she listens she rests attentively (`rest_listen`) and reacts to what the patient
 * does: she looks up when the floor opens, jots at a finished phrase, leans in to a long stretch of speech,
 * "hmm"s at a long silence, and says "I see" (a nod) at a pause after a phrase.
 *
 * Pure: the stage feeds events and the clock, this says which one-shot to ask of her (mascot.ts `react`).
 * Each clip may be missing from the bundle: the manifest stand-in plays (REACTION_STANDIN), else nothing.
 */

/** Her one-shots while she waits for the patient (no one is speaking). */
export const WAIT_SHOTS = ["w_write", "w_shift", "w_smile", "w_tilt", "w_tap"] as const satisfies readonly OptionalClip[];
/** Her one-shots while she listens. */
export const LISTEN_SHOTS = ["l_lean", "l_hmm", "l_jot", "l_look", "l_see"] as const satisfies readonly OptionalClip[];

/** Rest between two of her own moves while she waits (ms, from the end of the last one): never a metronome. */
export const WAIT_GAP: readonly [number, number] = [7000, 15000];
/** Two listening reactions are at least this far apart (ms). */
export const LISTEN_GAP = 3000;
/** Continuous speech this long (ms) earns a lean-in, at most once per stretch of this length. */
export const LEAN_AFTER = 6000;
/** Silence this long (ms) with the floor open, counted while she rests, earns a thoughtful "hmm", once per silence. */
export const HMM_AFTER = 7000;

/** A small seeded generator (mulberry32): the same session moves the same way, tests are exact. */
export function seeded(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** A seed from any string (the session id). */
export function seedOf(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return h >>> 0;
}

/** Whether the clip, or its stand-in, can play (bundled and not broken). */
export function playable(clip: OptionalClip, failed: readonly string[], manifest: Manifest = MANIFEST): boolean {
  if (!failed.includes(clip) && manifest.clips[clip]) return true;
  const standin = REACTION_STANDIN[clip];
  return !!standin && !failed.includes(standin) && !!manifest.clips[standin];
}

export interface IdleClock {
  /** Her last two one-shots: never one of these again next. */
  recent: OptionalClip[];
  /** When she may next move on her own while she waits (ms, the stage's clock). */
  nextWait: number;
  /** When she last reacted while listening. */
  lastListen: number;
  /** When the patient's current stretch of speech began (null: silent), and when it last earned a lean-in. */
  speechFrom: number | null;
  leanAt: number;
  /** When the floor opened or the last speech ended (silence since), and whether that silence had its "hmm". */
  quietFrom: number | null;
  hmmed: boolean;
}

export const initialIdle = (now: number, rnd: () => number): IdleClock => ({
  recent: [],
  nextWait: now + gap(rnd),
  lastListen: -Infinity,
  speechFrom: null,
  leanAt: -Infinity,
  quietFrom: null,
  hmmed: false,
});

function gap(rnd: () => number): number {
  const [lo, hi] = WAIT_GAP;
  return Math.round(lo + rnd() * (hi - lo));
}

export interface IdleContext {
  /** What she is doing (mascot.ts `playing`), and whether a one-shot is on already. */
  playing: string;
  busy: boolean;
  /** After a red-flag answer: no smile. */
  serious: boolean;
  failed: readonly string[];
  manifest?: Manifest;
}

export type IdleEvent =
  /** The clock moved on (the stage ticks about once a second, and on every change below). */
  | { type: "tick" }
  /** The floor opened to the patient (she asked and listens now). */
  | { type: "floor" }
  /** The patient's voice started or stopped (voice activity). */
  | { type: "speech"; on: boolean }
  /** A final piece of the transcript came in (a finished phrase). */
  | { type: "final" }
  /** A pause after a phrase, as the voice activity detector hears it (lib/vad.ts Backchannel). */
  | { type: "phrase" };

/** Picks a clip from `pool` that is playable and not one of her last two; null when none is. */
export function pickShot(pool: readonly OptionalClip[], clock: IdleClock, ctx: IdleContext, rnd: () => number): OptionalClip | null {
  const ok = pool.filter((c) => !clock.recent.includes(c) && !(ctx.serious && c === "w_smile") && playable(c, ctx.failed, ctx.manifest));
  if (ok.length === 0) return null;
  return ok[Math.min(ok.length - 1, Math.floor(rnd() * ok.length))]!;
}

const WAITING = new Set(["idle"]);
const LISTENING = new Set(["look_up", "listening_notes"]);

function remember(clock: IdleClock, clip: OptionalClip): OptionalClip[] {
  return [...clock.recent, clip].slice(-2);
}

/**
 * One step: the clock after the event, and the one-shot to ask of her now (or null). The mascot's own
 * reducer still decides whether she can (at rest, not serious for a smile, not mid-reaction).
 */
export function idleStep(clock: IdleClock, e: IdleEvent, now: number, ctx: IdleContext, rnd: () => number): { clock: IdleClock; clip: OptionalClip | null } {
  let c = clock;
  if (e.type === "floor") c = { ...c, quietFrom: now, hmmed: false, speechFrom: null };
  if (e.type === "speech") c = e.on ? { ...c, speechFrom: c.speechFrom ?? now, quietFrom: null } : { ...c, speechFrom: null, quietFrom: now, hmmed: false };

  // Waiting: her own small moves, on a seeded irregular clock. The rest between them counts from the end of the
  // last move, so her rest loop plays whole (and wraps) between two of them.
  if (WAITING.has(ctx.playing)) {
    if (ctx.busy) return { clock: { ...c, nextWait: Math.max(c.nextWait, now + WAIT_GAP[0]) }, clip: null };
    if (now < c.nextWait) return { clock: c, clip: null };
    const clip = pickShot(WAIT_SHOTS, c, ctx, rnd);
    c = { ...c, nextWait: now + gap(rnd) };
    return { clock: clip ? { ...c, recent: remember(c, clip) } : c, clip };
  }
  // Away from rest (speaking, checking, the colleague): nothing of her own; the wait starts over afterwards.
  if (!LISTENING.has(ctx.playing)) return { clock: { ...c, nextWait: now + gap(rnd) }, clip: null };

  // Listening: event-driven, never over another reaction, at least LISTEN_GAP apart. A silence counts only
  // while she rests (her look up when the floor opens is not part of it).
  if (ctx.busy && c.quietFrom !== null && !c.hmmed && e.type === "tick") c = { ...c, quietFrom: now };
  const want = ((): OptionalClip | null => {
    if (e.type === "floor") return "l_look";
    if (e.type === "phrase") return "l_see";
    if (e.type === "final") return "l_jot";
    if (c.speechFrom !== null && now - c.speechFrom >= LEAN_AFTER && now - c.leanAt >= LEAN_AFTER) return "l_lean";
    if (c.quietFrom !== null && !c.hmmed && now - c.quietFrom >= HMM_AFTER) return "l_hmm";
    return null;
  })();
  if (!want) return { clock: c, clip: null };
  // A lean-in or "hmm" that came due counts as had even when she cannot do it now (no stacking).
  if (want === "l_lean") c = { ...c, leanAt: now };
  if (want === "l_hmm") c = { ...c, hmmed: true };
  if (ctx.busy || now - c.lastListen < LISTEN_GAP || !playable(want, ctx.failed, ctx.manifest)) return { clock: c, clip: null };
  // Jotting at every finished phrase reads as a tic: never twice in a row ("I see" has its own gap, lib/vad.ts).
  if (want === "l_jot" && c.recent.at(-1) === "l_jot") return { clock: c, clip: null };
  return { clock: { ...c, lastListen: now, recent: remember(c, want) }, clip: want };
}
