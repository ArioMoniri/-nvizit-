"use client";
import { useEffect } from "react";

export type PresenceState = "idle" | "listening" | "thinking" | "speaking";

export interface PresenceSignal {
  state: PresenceState;
  /** 0..1 mic level (listening) or playback level (speaking). */
  level: number;
  /** Short status line under the assistant name. */
  caption?: string;
}

export interface PresenceStore {
  get: () => PresenceSignal;
  set: (s: PresenceSignal) => void;
  subscribe: (fn: () => void) => () => void;
}

const IDLE: PresenceSignal = { state: "idle", level: 0 };

/**
 * A tiny external store for the assistant presence (speaking, listening, mic level). The composer
 * publishes it without re-rendering the page; the idle timer reads it to tell speech from silence.
 */
export function createPresenceStore(): PresenceStore {
  let value = IDLE;
  const subs = new Set<() => void>();
  return {
    get: () => value,
    set: (s) => {
      if (s.state === value.state && s.caption === value.caption && Math.abs(s.level - value.level) < 0.01) return;
      value = s;
      subs.forEach((fn) => fn());
    },
    subscribe: (fn) => {
      subs.add(fn);
      return () => subs.delete(fn);
    },
  };
}

/** Publishes this screen's presence; resets to idle when the screen goes away. */
export function usePublishPresence(store: PresenceStore | undefined, state: PresenceState, level: number, caption?: string): void {
  useEffect(() => {
    store?.set({ state, level, caption });
  }, [store, state, level, caption]);
  useEffect(() => () => store?.set(IDLE), [store]);
}
