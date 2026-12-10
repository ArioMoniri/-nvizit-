"use client";
/*
 * Scrolling bar waveform for the recording capsule.
 * Technique ported from Kokonut UI `ai-voice` (https://github.com/kokonut-labs/kokonutui, MIT,
 * Copyright (c) 2025 kokonutUI): one extra bar off the edge, the row slides one bar pitch per step before
 * the samples shift (nothing pops in), a calm resting level, and a rAF loop writing `transform` straight
 * to the bars so React never re-renders per frame. Fed by our own `readLevel(AnalyserNode)`.
 */
import { useEffect, useRef, type RefObject } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { readLevel } from "@/hooks/audioLevel";

export const BARS = 28;
/** Bar width + gap in px (matches `.chatx-wave__bar` in chat-enhance.css). */
const PITCH = 8;
const STEP_MS = 70;
/** Silence still shows a calm baseline. */
const REST = 0.12;

/** Still bars (reduced motion): a soft sine, no scrolling. */
const still = (i: number) => (REST + 0.5 * (0.5 + 0.5 * Math.sin(i * 0.7))).toFixed(3);

export function Waveform({ source }: { source: RefObject<AnalyserNode | null> }) {
  const reduced = usePrefersReducedMotion();
  const row = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const el = row.current;
    if (reduced || !el || typeof requestAnimationFrame !== "function") return;
    const bars = Array.from(el.children) as HTMLElement[];
    const levels = bars.map(() => REST);
    const rtl = getComputedStyle(el).direction === "rtl";
    let buf: Uint8Array<ArrayBuffer> | null = null;
    let peak = REST;
    let last = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const a = source.current;
      if (a) {
        if (!buf || buf.length !== a.frequencyBinCount) buf = new Uint8Array(a.frequencyBinCount);
        peak = Math.max(peak, readLevel(a, buf));
      }
      if (now - last >= STEP_MS) {
        levels.shift();
        levels.push(Math.min(1, Math.max(REST, peak)));
        peak = REST;
        last = now;
      }
      const phase = Math.min(1, (now - last) / STEP_MS);
      el.style.transform = `translateX(${(rtl ? 1 : -1) * phase * PITCH}px)`;
      for (let i = 0; i < bars.length; i++) bars[i]!.style.transform = `scaleY(${levels[i]!.toFixed(3)})`;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [reduced, source]);

  return (
    <span className="chatx-wave" aria-hidden="true">
      <span ref={row} className="chatx-wave__row">
        {Array.from({ length: BARS + 1 }, (_, i) => (
          <span key={i} className="chatx-wave__bar" style={{ transform: `scaleY(${reduced ? still(i) : REST})` }} />
        ))}
      </span>
    </span>
  );
}
