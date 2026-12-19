"use client";
import { useSyncExternalStore } from "react";

/**
 * How fast the booth speaks. Every voice (stored clips, synthesised speech, the summary read aloud) plays at
 * 1.2x unless the patient picks a slower or faster stop; the pick lasts for this patient's session only
 * (sessionStorage, wiped by `resetBooth()`). It is applied as the media element's playback rate with the
 * pitch kept; clips are never rendered again for a rate. The stops are constants here until the booth reads
 * them from its configuration.
 */
export const SPEECH_RATE = 1.2;
export const RATE_STEPS = [0.8, 1.0, 1.2, 1.4, 1.6] as const;
export const SPEECH_RATE_KEY = "onvizit.speech_rate";
/** Set once the rate was lowered automatically or the patient picked one: no automatic change after that. */
const SETTLED_KEY = "onvizit.speech_rate_settled";
const EVENT = "onvizit:speech-rate";

/** The stops in force: the constants above until the booth's settings give a range and a step. */
let stops: readonly number[] = RATE_STEPS;

export function getRateStops(): readonly number[] {
  return stops;
}

/** The nearest stop inside the range; anything that is not a number is the default. */
function toStop(rate: number): number {
  if (!Number.isFinite(rate)) return base;
  return stops.reduce<number>((best, s) => (Math.abs(s - rate) < Math.abs(best - rate) ? s : best), stops[0] ?? SPEECH_RATE);
}

function stored(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function store(key: string, value: string): void {
  try {
    window.sessionStorage.setItem(key, value);
  } catch {
    // storage unavailable: the rate still applies to what is playing
  }
}

/** RB-47: the default for who is listening now (a child: `child.voice_rate`); null: the booth's default. */
let audienceRate: number | null = null;
/** The rate before the patient picks one: 1.2 unless the booth's settings say otherwise (`voice.rate_default`). */
let base: number = SPEECH_RATE;

export interface RateSettings {
  rate_default: number;
  rate_min: number;
  rate_max: number;
  rate_step: number;
}

/** Stops from `min` to `max` in steps of `step` (two decimals); null when the three do not make a range. */
function stopsOf(min: number, max: number, step: number): number[] | null {
  if (![min, max, step].every(Number.isFinite) || min <= 0 || max < min || step <= 0) return null;
  const n = Math.min(64, Math.floor((max - min) / step + 1e-9));
  const out = Array.from({ length: n + 1 }, (_, i) => Math.round((min + i * step) * 100) / 100);
  return out.length ? out : null;
}

/**
 * The speaking rate as the booth's settings give it (`GET /booth/presentation`, `voice.rate_*`): the range
 * and step the patient moves in, and the default as its nearest stop. A rate the patient already picked
 * stays (moved to the nearest stop); what is playing follows at once.
 */
export function configureSpeechRate(v: RateSettings): void {
  stops = stopsOf(v.rate_min, v.rate_max, v.rate_step) ?? RATE_STEPS;
  base = SPEECH_RATE;
  base = toStop(v.rate_default);
  if (typeof window === "undefined") return;
  for (const ref of live) {
    const a = ref.deref();
    if (a) setRate(a, bases.get(a) ?? 1);
    else live.delete(ref);
  }
  window.dispatchEvent(new Event(EVENT));
}

export function getSpeechRate(): number {
  if (typeof window === "undefined") return base;
  const raw = stored(SPEECH_RATE_KEY);
  return raw === null ? (audienceRate ?? base) : toStop(Number(raw));
}

type Pitched = HTMLMediaElement & { webkitPreservesPitch?: boolean; mozPreservesPitch?: boolean };

/** The elements that were given the rate (and the pace their clip was rendered at), so a change reaches them. */
const live = new Set<WeakRef<HTMLMediaElement>>();
const bases = new WeakMap<HTMLMediaElement, number>();

function setRate(a: HTMLMediaElement, base: number): void {
  const rate = getSpeechRate() / (Number.isFinite(base) && base > 0 ? base : 1);
  a.defaultPlaybackRate = rate;
  a.playbackRate = rate;
  const p = a as Pitched;
  p.preservesPitch = true;
  // Older WebKit and Gecko only know their own name for it.
  p.webkitPreservesPitch = true;
  p.mozPreservesPitch = true;
}

/**
 * Call after setting `src`: loading a new source resets `playbackRate` to `defaultPlaybackRate`.
 * `baseRate` is the pace the clip was rendered at (1.0 unless its manifest says otherwise).
 */
export function applySpeechRate(a: HTMLMediaElement, baseRate = 1): void {
  if (!bases.has(a) && typeof WeakRef === "function") live.add(new WeakRef(a));
  bases.set(a, baseRate);
  setRate(a, baseRate);
}

/**
 * Picks a rate (clamped to the stops). What is playing changes speed at once and is not restarted.
 * `chosen` marks the patient's own pick: the booth never changes the speed by itself after that.
 */
export function setSpeechRate(rate: number, opts: { chosen?: boolean } = {}): number {
  const next = toStop(rate);
  if (typeof window === "undefined") return next;
  store(SPEECH_RATE_KEY, String(next));
  if (opts.chosen) store(SETTLED_KEY, "1");
  for (const ref of live) {
    const a = ref.deref();
    if (a) setRate(a, bases.get(a) ?? 1);
    else live.delete(ref);
  }
  window.dispatchEvent(new Event(EVENT));
  return next;
}

/**
 * RB-47: the speaking rate for the audience the server names (`presentation.voice_rate`, a child: 1.0), used
 * while nobody picked a rate on screen; null goes back to the booth's default. Pitch is kept as always.
 */
export function setAudienceRate(rate: number | null): void {
  const next = rate === null ? null : toStop(rate);
  if (next === audienceRate) return;
  audienceRate = next;
  if (typeof window === "undefined") return;
  for (const ref of live) {
    const a = ref.deref();
    if (a) setRate(a, bases.get(a) ?? 1);
    else live.delete(ref);
  }
  window.dispatchEvent(new Event(EVENT));
}

/** One stop slower (-1) or faster (+1), as the patient's own pick. */
export function stepSpeechRate(dir: -1 | 1): number {
  const now = getSpeechRate();
  const at = stops.indexOf(toStop(now));
  const to = stops[Math.min(stops.length - 1, Math.max(0, at + dir))] ?? now;
  return setSpeechRate(to, { chosen: true });
}

/**
 * The patient asked to hear it again or did not understand: one stop slower, once per session, and never
 * after they picked a speed themselves. Returns whether the rate changed.
 */
export function slowDownOnce(): boolean {
  if (typeof window === "undefined" || stored(SETTLED_KEY) !== null) return false;
  store(SETTLED_KEY, "1");
  const now = getSpeechRate();
  // One stop of the default scale (0.2) slower, as the nearest stop of the range in force.
  const to = toStop(now - 0.2);
  if (to >= now) return false;
  setSpeechRate(to);
  return true;
}

function subscribe(fn: () => void): () => void {
  window.addEventListener(EVENT, fn);
  window.addEventListener("storage", fn);
  return () => {
    window.removeEventListener(EVENT, fn);
    window.removeEventListener("storage", fn);
  };
}

export function useSpeechRate(): number {
  return useSyncExternalStore(subscribe, getSpeechRate, () => base);
}
