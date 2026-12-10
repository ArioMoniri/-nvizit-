"use client";
import { useEffect, useState } from "react";
import { motion as m } from "../tokens";

export { m as motionTokens };

/**
 * Structural equivalents of framer-motion's `Variants` / `Transition`, so these helpers can be passed
 * to `motion` / `m` components in an app without this package depending on the motion runtime.
 */
type Target = Record<string, unknown>;
export type Variants = Record<string, Target | ((custom: number) => Target)>;
export type Transition = Record<string, unknown>;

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

/** Question advance: outgoing card slides up-left and fades, incoming slides in from the right. */
export function questionVariants(reduced: boolean): Variants {
  if (reduced) {
    return {
      enter: { opacity: 0 },
      center: { opacity: 1, transition: { duration: m.dur1 } },
      exit: { opacity: 0, transition: { duration: m.dur1 } },
    };
  }
  return {
    enter: (dir: number) => ({ opacity: 0, x: dir >= 0 ? 48 : -48, scale: 0.98, filter: "blur(2px)" }),
    center: {
      opacity: 1,
      x: 0,
      scale: 1,
      filter: "blur(0px)",
      transition: { ...m.spring, opacity: { duration: m.dur2, ease: m.easeOut } },
    },
    exit: (dir: number) => ({
      opacity: 0,
      x: dir >= 0 ? -32 : 32,
      scale: 0.98,
      transition: { duration: m.dur2, ease: m.easeOut },
    }),
  };
}

/** Gentle confirm pulse for a selected answer (one 1.0 → 1.02 → 1.0 beat). */
export function confirmTransition(reduced: boolean): Transition {
  return reduced ? { duration: 0 } : { duration: m.dur2, ease: m.easeSpring };
}

/** Fade-and-rise used for list items, chat bubbles and summary rows. */
export function riseVariants(reduced: boolean, delayStep = 0.04): Variants {
  if (reduced) return { hidden: { opacity: 0 }, shown: { opacity: 1, transition: { duration: m.dur1 } } };
  return {
    hidden: { opacity: 0, y: 8 },
    shown: (i: number = 0) => ({ opacity: 1, y: 0, transition: { duration: m.dur2, ease: m.easeOut, delay: i * delayStep } }),
  };
}
