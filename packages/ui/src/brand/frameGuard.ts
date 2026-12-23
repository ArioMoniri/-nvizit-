"use client";
import { useEffect, useState, useSyncExternalStore } from "react";

/**
 * How the orb, its halo and its wipe move on this screen:
 * - `full`: the designed motion;
 * - `still`: a still orb, a still halo and 120 ms cross-fades (the reduced-motion path).
 *
 * `still` when the person asked for less motion (`prefers-reduced-motion`, or `data-motion="reduce"` on
 * <html>), or when the frame guard found this screen too slow for it: p95 frame time over 20 ms in the
 * first second (a kiosk whose GPU compositing is off blends every layer on the CPU, docs/ops/kiosk-gpu.md).
 * The guard's verdict holds for the page (one patient's visit: the booth reloads `/` between patients).
 */
export type OrbMotion = "full" | "still";

export interface FrameGuardOptions {
  /** p95 frame time above this switches to still (ms). */
  budgetMs?: number;
  /** How long frames are sampled (ms). */
  windowMs?: number;
  raf?: (cb: (t: number) => void) => number;
  caf?: (id: number) => void;
}

export interface FrameGuardResult {
  p95: number;
  frames: number;
  slow: boolean;
}

export const FRAME_BUDGET_MS = 20;
export const FRAME_WINDOW_MS = 1000;

/** The 95th percentile (nearest rank) of frame times; 0 for none. */
export function p95(samples: readonly number[]): number {
  if (samples.length === 0) return 0;
  const sorted = [...samples].sort((a, b) => a - b);
  const rank = Math.ceil(0.95 * sorted.length) - 1;
  return sorted[Math.min(sorted.length - 1, Math.max(0, rank))]!;
}

/** The verdict on a set of frame times: slow when p95 is over the budget, or when the window saw almost no frames. */
export function judgeFrames(samples: readonly number[], budgetMs = FRAME_BUDGET_MS, windowMs = FRAME_WINDOW_MS): FrameGuardResult {
  const value = p95(samples);
  // Fewer frames than one per 4 budgets means the page could not draw at all: as slow as it gets.
  const starved = samples.length < Math.max(2, Math.floor(windowMs / (budgetMs * 4)));
  return { p95: value, frames: samples.length, slow: starved || value > budgetMs };
}

/**
 * Samples requestAnimationFrame for `windowMs` and resolves with the verdict. The first callback only
 * starts the clock (its delta includes the time before the first frame). `cancel` stops it unresolved.
 */
export function runFrameGuard(opts: FrameGuardOptions = {}): { done: Promise<FrameGuardResult>; cancel: () => void } {
  const budget = opts.budgetMs ?? FRAME_BUDGET_MS;
  const windowMs = opts.windowMs ?? FRAME_WINDOW_MS;
  const raf = opts.raf ?? ((cb) => window.requestAnimationFrame(cb));
  const caf = opts.caf ?? ((id) => window.cancelAnimationFrame(id));
  const samples: number[] = [];
  let id = 0;
  let cancelled = false;
  const done = new Promise<FrameGuardResult>((resolve) => {
    let start = -1;
    let last = -1;
    const tick = (t: number) => {
      if (cancelled) return;
      if (start < 0) {
        start = t;
        last = t;
      } else {
        samples.push(t - last);
        last = t;
      }
      if (t - start >= windowMs) resolve(judgeFrames(samples, budget, windowMs));
      else id = raf(tick);
    };
    id = raf(tick);
  });
  return {
    done,
    cancel: () => {
      cancelled = true;
      caf(id);
    },
  };
}

/* ---- The page's verdict (one store, read by every orb, halo and wipe) ---- */

/** A test seam: `window.__ONVIZIT_ORB__ = "full" | "still"` skips the guard (e2e and visual shots only). */
type Forced = OrbMotion | undefined;
declare global {
  interface Window {
    __ONVIZIT_ORB__?: OrbMotion;
  }
}

let guardSlow = false;
let guardStarted = false;
let waitingForLoad = false;
let lastResult: FrameGuardResult | null = null;
const listeners = new Set<() => void>();

function forced(): Forced {
  if (typeof window === "undefined") return undefined;
  const f = window.__ONVIZIT_ORB__;
  return f === "full" || f === "still" ? f : undefined;
}

function emit() {
  for (const l of listeners) l();
  if (typeof document !== "undefined") document.documentElement.dataset.orbMotion = guardSlow ? "still" : "full";
}

/** The last verdict of the frame guard on this page (null before it finished). */
export function frameGuardResult(): FrameGuardResult | null {
  return lastResult;
}

/**
 * Runs the frame guard once per page, after the page has loaded. Idempotent. Waits while the page is hidden
 * (no frames are drawn then; it runs when the page shows). A forced mode skips it.
 */
export function startFrameGuard(opts: FrameGuardOptions = {}): void {
  if (guardStarted || typeof window === "undefined" || typeof window.requestAnimationFrame !== "function") return;
  if (forced()) {
    guardStarted = true;
    guardSlow = forced() === "still";
    emit();
    return;
  }
  if (document.visibilityState === "hidden") {
    const onShow = () => {
      if (document.visibilityState === "hidden") return;
      document.removeEventListener("visibilitychange", onShow);
      startFrameGuard(opts);
    };
    document.addEventListener("visibilitychange", onShow);
    return;
  }
  if (document.readyState !== "complete") {
    // The page's own start (hydration, fonts, the first clips) is not the orb's cost: sample after load.
    if (!waitingForLoad) {
      waitingForLoad = true;
      window.addEventListener("load", () => startFrameGuard(opts), { once: true });
    }
    return;
  }
  guardStarted = true;
  void runFrameGuard(opts).done.then((r) => {
    lastResult = r;
    if (r.slow && !guardSlow) {
      guardSlow = true;
      emit();
    }
  });
}

/** For unit tests: forget the page's verdict. */
export function resetFrameGuard(): void {
  guardSlow = false;
  guardStarted = false;
  lastResult = null;
  emit();
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => listeners.delete(l);
};
const slowSnapshot = () => guardSlow || forced() === "still";
const serverSnapshot = () => false;

const REDUCE = "(prefers-reduced-motion: reduce)";
function reducedNow(): boolean {
  if (typeof window === "undefined") return false;
  if (document.documentElement.closest?.('[data-motion="reduce"]')) return true;
  return typeof window.matchMedia === "function" ? window.matchMedia(REDUCE).matches : false;
}

/** True while the person asks for less motion (follows the setting live). */
export function useReducedMotionLive(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    setReduced(reducedNow());
    if (typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia(REDUCE);
    const on = () => setReduced(reducedNow());
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, []);
  return reduced;
}

/**
 * The orb's motion on this screen. Starts the page's frame guard on first use. Server render and the first
 * client render say `full` (CSS already holds the orb still under `prefers-reduced-motion`).
 */
export function useOrbMotion(): OrbMotion {
  const reduced = useReducedMotionLive();
  const slow = useSyncExternalStore(subscribe, slowSnapshot, serverSnapshot);
  useEffect(() => startFrameGuard(), []);
  return reduced || slow ? "still" : "full";
}

/** Reads the motion once, outside React (for animations started from an effect). */
export function orbMotionNow(): OrbMotion {
  return reducedNow() || slowSnapshot() ? "still" : "full";
}

/** Calls `fn` when the frame guard turns the page still (for animations that are already running). */
export function onOrbStill(fn: () => void): () => void {
  const l = () => {
    if (slowSnapshot()) fn();
  };
  listeners.add(l);
  return () => listeners.delete(l);
}
