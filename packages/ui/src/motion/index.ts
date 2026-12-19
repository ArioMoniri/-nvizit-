"use client";
import { useEffect, useState } from "react";

const QUERY = "(prefers-reduced-motion: reduce)";

function readReduced(): boolean {
  if (typeof window === "undefined") return false;
  if (document.documentElement.closest?.('[data-motion="reduce"]')) return true;
  return typeof window.matchMedia === "function" ? window.matchMedia(QUERY).matches : false;
}

/**
 * True when the user asked for less motion (OS setting) or the app set `data-motion="reduce"`
 * on <html>. Server render and first client render return false, then update after mount.
 */
export function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    setReduced(readReduced());
    if (typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia(QUERY);
    const onChange = () => setReduced(readReduced());
    mq.addEventListener?.("change", onChange);
    return () => mq.removeEventListener?.("change", onChange);
  }, []);
  return reduced;
}
