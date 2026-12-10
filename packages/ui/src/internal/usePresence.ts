"use client";
import { useEffect, useState } from "react";

/**
 * Keeps an element mounted for `exitMs` after `open` turns false so a CSS exit animation can run.
 * Returns whether to render and whether the element is in its closing phase.
 */
export function usePresence(open: boolean, exitMs: number) {
  const [rendered, setRendered] = useState(open);
  useEffect(() => {
    if (open) {
      setRendered(true);
      return;
    }
    if (exitMs <= 0) {
      setRendered(false);
      return;
    }
    const t = window.setTimeout(() => setRendered(false), exitMs);
    return () => window.clearTimeout(t);
  }, [open, exitMs]);
  return { rendered: open || rendered, closing: !open && rendered };
}
