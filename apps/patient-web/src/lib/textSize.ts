"use client";
import { useCallback, useSyncExternalStore } from "react";

/** "Yazıyı büyüt": kept for this patient's session only (sessionStorage is wiped at reset). */
export const TEXT_SIZE_KEY = "onvizit.text_size";
const EVENT = "onvizit:text-size";

function read(): boolean {
  try {
    return window.sessionStorage.getItem(TEXT_SIZE_KEY) === "large";
  } catch {
    return false;
  }
}

function subscribe(fn: () => void): () => void {
  window.addEventListener(EVENT, fn);
  window.addEventListener("storage", fn);
  return () => {
    window.removeEventListener(EVENT, fn);
    window.removeEventListener("storage", fn);
  };
}

export function setLargeText(large: boolean): void {
  try {
    if (large) window.sessionStorage.setItem(TEXT_SIZE_KEY, "large");
    else window.sessionStorage.removeItem(TEXT_SIZE_KEY);
  } catch {
    // storage unavailable: the toggle still works for this page
  }
  window.dispatchEvent(new Event(EVENT));
}

export function useLargeText(): [boolean, (large: boolean) => void] {
  const large = useSyncExternalStore(subscribe, read, () => false);
  return [large, useCallback((v: boolean) => setLargeText(v), [])];
}
