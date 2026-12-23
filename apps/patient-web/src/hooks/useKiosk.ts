"use client";
import { useCallback, useEffect, useRef, useState } from "react";

/** Kiosk hardening: no context menu, no pinch/ctrl-wheel zoom, no drag-out of text or images. */
export function useKioskHardening(): void {
  useEffect(() => {
    const prevent = (e: Event) => e.preventDefault();
    // Kit 3f.1: the context menu stays only on a field that takes a paste (the T.C. number's, `data-paste`).
    const onMenu = (e: Event) => {
      if (!(e.target as HTMLElement | null)?.closest?.("[data-paste]")) e.preventDefault();
    };
    const onWheel = (e: WheelEvent) => {
      if (e.ctrlKey) e.preventDefault();
    };
    const onTouch = (e: TouchEvent) => {
      if (e.touches.length > 1) e.preventDefault();
    };
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && ["+", "-", "=", "0", "p", "s", "o"].includes(e.key.toLowerCase())) e.preventDefault();
    };
    // Kit 3f.1 (owner, desktop Safari): WebKit scrolls the page with neither the wheel nor the trackpad while
    // the root element has any overscroll-behavior but auto (booth.css sets none, against Chromium's
    // pull-to-refresh and swipe-back). In WebKit the root goes back to auto (body keeps none); Chromium,
    // the kiosk's browser, keeps none on the root.
    const root = document.documentElement;
    const webkit = isWebKit(navigator.userAgent);
    if (webkit) root.style.setProperty("overscroll-behavior", "auto");
    const opts = { passive: false } as const;
    document.addEventListener("contextmenu", onMenu);
    document.addEventListener("dragstart", prevent);
    document.addEventListener("gesturestart", prevent, opts);
    document.addEventListener("wheel", onWheel, opts);
    document.addEventListener("touchmove", onTouch, opts);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("contextmenu", onMenu);
      document.removeEventListener("dragstart", prevent);
      document.removeEventListener("gesturestart", prevent);
      document.removeEventListener("wheel", onWheel);
      document.removeEventListener("touchmove", onTouch);
      document.removeEventListener("keydown", onKey);
      if (webkit) root.style.removeProperty("overscroll-behavior");
    };
  }, []);
}

/** Safari and every WebKit browser (all iOS browsers too, Chrome on iOS included), but not Chromium, which also says "AppleWebKit". */
export function isWebKit(ua: string): boolean {
  return /AppleWebKit/.test(ua) && !/(Chrome|Chromium|Edg|OPR|HeadlessChrome)\//.test(ua);
}

/** Patient phase: the "are you still here?" prompt appears after 90 s without input, the session ends 30 s later. */
export const PATIENT_IDLE_MS = 2 * 60 * 1000;
/** Staff identity screen: locks back to staff sign-in after about 2 min without input. */
export const STAFF_IDLE_MS = 2 * 60 * 1000;
export const IDLE_WARN_MS = 30 * 1000;

export type Idle = {
  /** Seconds until timeout while the warning is shown, else null. */
  secondsLeft: number | null;
  /** The explicit "I'm still here" action; the only way to leave the warning. */
  stay: () => void;
};

/**
 * Idle timer: after `timeoutMs - warnMs` without input it reports a warning countdown,
 * after `timeoutMs` it calls `onTimeout`. Disabled when `enabled` is false.
 * Once the warning is shown, stray taps or keys do NOT reset it (the next person at the booth
 * must not inherit the session by touching the screen): only `stay()` does.
 * `isActive` (checked every second) keeps the timer fresh while something is happening without
 * touch input, e.g. the patient is speaking or a clip is playing.
 */
export function useIdle(
  enabled: boolean,
  onTimeout: () => void,
  timeoutMs = PATIENT_IDLE_MS,
  warnMs = IDLE_WARN_MS,
  isActive?: () => boolean,
): Idle {
  const [secondsLeft, setSecondsLeft] = useState<number | null>(null);
  const lastInput = useRef(0);
  const warning = useRef(false);
  const cb = useRef(onTimeout);
  const active = useRef(isActive);
  useEffect(() => {
    cb.current = onTimeout;
    active.current = isActive;
  }, [onTimeout, isActive]);

  const stay = useCallback(() => {
    lastInput.current = Date.now();
    warning.current = false;
    setSecondsLeft(null);
  }, []);

  useEffect(() => {
    if (!enabled) return;
    lastInput.current = Date.now();
    const mark = () => {
      if (warning.current) return;
      lastInput.current = Date.now();
    };
    const events = ["pointerdown", "keydown", "touchstart", "input"] as const;
    events.forEach((e) => document.addEventListener(e, mark, { passive: true }));
    const timer = window.setInterval(() => {
      if (!warning.current && active.current?.()) lastInput.current = Date.now();
      const idle = Date.now() - lastInput.current;
      if (idle >= timeoutMs) {
        window.clearInterval(timer);
        cb.current();
      } else if (idle >= timeoutMs - warnMs) {
        warning.current = true;
        setSecondsLeft(Math.ceil((timeoutMs - idle) / 1000));
      }
    }, 1000);
    return () => {
      window.clearInterval(timer);
      events.forEach((e) => document.removeEventListener(e, mark));
      warning.current = false;
      setSecondsLeft(null);
    };
  }, [enabled, timeoutMs, warnMs]);

  return { secondsLeft: enabled ? secondsLeft : null, stay };
}
