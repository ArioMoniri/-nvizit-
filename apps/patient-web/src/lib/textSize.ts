"use client";
import { useCallback, useSyncExternalStore } from "react";

/**
 * The patient's own sizes, kept for this patient's session only (sessionStorage, wiped by `resetBooth()`,
 * RB-66): the TEXT size ("Yazıyı büyüt" / "Yazıyı küçült") in three stops, and the size of the answer
 * pictures. Until the patient picks, the booth's defaults apply (`stage.text_size_default`,
 * `stage.icon_size_default`). The pictures follow the text unless the booth also shows the separate picture
 * control (`stage.icon_size_control`) and the patient used it.
 *
 * Stops: 0 as designed, 1 large, 2 larger. The chat view knows only on / off (`useLargeText`: stop ≥ 1).
 */
export const TEXT_SIZE_KEY = "onvizit.text_size";
export const ICON_SIZE_KEY = "onvizit.icon_size";
const EVENT = "onvizit:text-size";
export const SIZE_STOPS = ["normal", "large", "larger"] as const;
export type SizeName = (typeof SIZE_STOPS)[number];
export type SizeLevel = 0 | 1 | 2;
const MAX: SizeLevel = 2;

let textDefault: SizeLevel = 0;
let iconDefault: SizeLevel = 0;

const clamp = (n: number): SizeLevel => (n <= 0 ? 0 : n >= MAX ? MAX : 1) as SizeLevel;
const levelOf = (v: string | null | undefined): SizeLevel | null => {
  const i = SIZE_STOPS.indexOf((v ?? "") as SizeName);
  return i < 0 ? null : (i as SizeLevel);
};

function stored(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function store(key: string, level: SizeLevel | null): void {
  try {
    if (level === null) window.sessionStorage.removeItem(key);
    else window.sessionStorage.setItem(key, SIZE_STOPS[level]);
  } catch {
    // storage unavailable: the size still applies to this page
  }
  window.dispatchEvent(new Event(EVENT));
}

function subscribe(fn: () => void): () => void {
  window.addEventListener(EVENT, fn);
  window.addEventListener("storage", fn);
  return () => {
    window.removeEventListener(EVENT, fn);
    window.removeEventListener("storage", fn);
  };
}

/** The booth's defaults (`GET /booth/presentation`, `stage.*_size_default`); a pick of the patient stays. */
export function configureSizes(v: { text_size_default?: string; icon_size_default?: string }): void {
  textDefault = levelOf(v.text_size_default) ?? 0;
  iconDefault = levelOf(v.icon_size_default) ?? 0;
  if (typeof window !== "undefined") window.dispatchEvent(new Event(EVENT));
}

export function textLevel(): SizeLevel {
  return levelOf(stored(TEXT_SIZE_KEY)) ?? textDefault;
}

/** The pictures: the patient's own pick, else they follow the text, never below the booth's picture default. */
export function iconLevel(): SizeLevel {
  return levelOf(stored(ICON_SIZE_KEY)) ?? (Math.max(iconDefault, textLevel()) as SizeLevel);
}

/** One stop smaller or larger; the text control moves the pictures with it unless they were set on their own. */
export function stepTextLevel(d: -1 | 1): void {
  storeText(clamp(textLevel() + d));
}

/** Back at the booth's default the pick is dropped (nothing of the patient is kept that says nothing). */
function storeText(level: SizeLevel): void {
  store(TEXT_SIZE_KEY, level === textDefault ? null : level);
}

export function stepIconLevel(d: -1 | 1): void {
  store(ICON_SIZE_KEY, clamp(iconLevel() + d));
}

export function setLargeText(large: boolean): void {
  storeText(large ? 1 : 0);
}

export function useTextLevel(): SizeLevel {
  return useSyncExternalStore(subscribe, textLevel, () => 0);
}

export function useIconLevel(): SizeLevel {
  return useSyncExternalStore(subscribe, iconLevel, () => 0);
}

export function useLargeText(): [boolean, (large: boolean) => void] {
  const large = useTextLevel() > 0;
  return [large, useCallback((v: boolean) => setLargeText(v), [])];
}
