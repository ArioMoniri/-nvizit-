"use client";
import { useCallback, useSyncExternalStore } from "react";

/**
 * The side menu's width, as the person chose it (owner report, v1.0.0): `open` (icons with their labels) or
 * `rail` (icons only, the label in a tooltip), remembered in this browser; `null` until a choice is made,
 * when the screen decides (src/layout/breakpoints.ts: labels from 1280 px, the rail from 768 px).
 */
export type NavPref = "open" | "rail" | null;
export const NAV_PREF_KEY = "onvizit.admin.nav";

const read = (): NavPref => {
  try {
    const v = window.localStorage.getItem(NAV_PREF_KEY);
    return v === "open" || v === "rail" ? v : null;
  } catch {
    return null;
  }
};

const EVENT = "onvizit:admin-nav";
const subscribe = (on: () => void) => {
  window.addEventListener(EVENT, on);
  window.addEventListener("storage", on);
  return () => {
    window.removeEventListener(EVENT, on);
    window.removeEventListener("storage", on);
  };
};

export function useNavPref(): [NavPref, (v: Exclude<NavPref, null>) => void] {
  // The server and the first render know no choice (the screen decides); the stored one follows at once.
  const pref = useSyncExternalStore(subscribe, read, () => null);
  const choose = useCallback((v: Exclude<NavPref, null>) => {
    try {
      window.localStorage.setItem(NAV_PREF_KEY, v);
    } catch {
      // private mode: not remembered
    }
    window.dispatchEvent(new Event(EVENT));
  }, []);
  return [pref, choose];
}

/** Whether the menu shows as the rail of icons: the screen's own rail unless opened, or a wide one closed. */
export const isRail = (mode: "full" | "rail" | "drawer", pref: NavPref): boolean => (mode === "rail" && pref !== "open") || (mode === "full" && pref === "rail");
