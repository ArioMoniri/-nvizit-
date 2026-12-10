"use client";
import type { ReactNode } from "react";
import { LazyMotion } from "motion/react";

const loadFeatures = () => import("./motionFeatures").then((mod) => mod.default);

/**
 * Lazy motion boundary. Components render `m.*` elements (≈ 5 kB) and the `domAnimation`
 * feature bundle is fetched in a separate chunk after first paint. Until it arrives, elements
 * render in their final state, so nothing depends on it. Nesting is free; wrap an app once with
 * `MotionProvider` to start the fetch early.
 */
export function MotionScope({ children }: { children: ReactNode }) {
  return <LazyMotion features={loadFeatures}>{children}</LazyMotion>;
}

export { MotionScope as MotionProvider };
