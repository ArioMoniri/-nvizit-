"use client";
import { useEffect, useRef, useState } from "react";

/** Kiosk hardening: no context menu, no pinch/ctrl-wheel zoom, no drag-out of text or images. */
export function useKioskHardening(): void {
  useEffect(() => {
    const prevent = (e: Event) => e.preventDefault();
    const onWheel = (e: WheelEvent) => {
      if (e.ctrlKey) e.preventDefault();
    };
    const onTouch = (e: TouchEvent) => {
      if (e.touches.length > 1) e.preventDefault();
    };
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && ["+", "-", "=", "0", "p", "s", "o"].includes(e.key.toLowerCase())) e.preventDefault();
    };
    const opts = { passive: false } as const;
    document.addEventListener("contextmenu", prevent);
    document.addEventListener("dragstart", prevent);
    document.addEventListener("gesturestart", prevent, opts);
    document.addEventListener("wheel", onWheel, opts);
    document.addEventListener("touchmove", onTouch, opts);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("contextmenu", prevent);
      document.removeEventListener("dragstart", prevent);
      document.removeEventListener("gesturestart", prevent);
      document.removeEventListener("wheel", onWheel);
      document.removeEventListener("touchmove", onTouch);
      document.removeEventListener("keydown", onKey);
    };
  }, []);
}

export const IDLE_MS = 10 * 60 * 1000;
export const IDLE_WARN_MS = 30 * 1000;

/**
 * Idle timer: after `timeoutMs - warnMs` without input it reports a warning countdown,
 * after `timeoutMs` it calls `onTimeout`. Disabled when `enabled` is false.
 */
export function useIdle(enabled: boolean, onTimeout: () => void, timeoutMs = IDLE_MS, warnMs = IDLE_WARN_MS) {
  const [secondsLeft, setSecondsLeft] = useState<number | null>(null);
  const lastInput = useRef(0);
  const cb = useRef(onTimeout);
  useEffect(() => {
    cb.current = onTimeout;
  }, [onTimeout]);

  useEffect(() => {
    if (!enabled) return;
    lastInput.current = Date.now();
    const mark = () => {
      lastInput.current = Date.now();
      setSecondsLeft(null);
    };
    const events = ["pointerdown", "keydown", "touchstart", "input"] as const;
    events.forEach((e) => document.addEventListener(e, mark, { passive: true }));
    const timer = window.setInterval(() => {
      const idle = Date.now() - lastInput.current;
      if (idle >= timeoutMs) {
        window.clearInterval(timer);
        cb.current();
      } else if (idle >= timeoutMs - warnMs) {
        setSecondsLeft(Math.ceil((timeoutMs - idle) / 1000));
      }
    }, 1000);
    return () => {
      window.clearInterval(timer);
      events.forEach((e) => document.removeEventListener(e, mark));
    };
  }, [enabled, timeoutMs, warnMs]);

  return secondsLeft;
}
