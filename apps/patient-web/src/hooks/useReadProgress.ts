"use client";
import { useEffect, useRef, useState, type RefObject } from "react";

/** Slow reading pace for the read-aloud estimate (characters per second). */
export const READ_CHARS_PER_S = 11;
/** Typed mode: a row counts as read once it has been at least this visible for this long. */
export const READ_VISIBLE_RATIO = 0.6;
export const READ_VISIBLE_MS = 700;

/** Seconds to read each row aloud, cumulative ("row i is read once this much time has passed"). */
export function readSchedule(rows: readonly string[]): number[] {
  let at = 0;
  return rows.map((r) => (at += r.length / READ_CHARS_PER_S));
}

/**
 * Reading aid for the readback checklist (motion2 P3): how many rows the patient has read so far.
 * Driven by real progress, never a timer of its own: in read-aloud mode the recording's elapsed time
 * against a slow estimate per row (and the rest once the upload is done); in typed mode, rows seen on
 * screen. It never moves backwards and never gates signing. `undefined` = no aid (static checklist).
 */
export function useReadProgress(
  rows: readonly string[],
  { aloud, recording, uploaded, list }: { aloud: boolean; recording: boolean; uploaded: boolean; list: RefObject<HTMLElement | null> },
): number | undefined {
  const [read, setRead] = useState(0);
  const total = rows.length;
  const key = rows.join("\u0000");
  const schedule = useRef<number[]>([]);
  useEffect(() => {
    schedule.current = readSchedule(key ? key.split("\u0000") : []);
  }, [key]);
  const [observable] = useState(() => typeof window !== "undefined" && "IntersectionObserver" in window);

  // Read aloud: follow the recording's elapsed time.
  useEffect(() => {
    if (!aloud || !recording) return;
    const from = performance.now();
    const id = window.setInterval(() => {
      const s = (performance.now() - from) / 1000;
      const n = schedule.current.filter((at) => at <= s).length;
      setRead((r) => Math.max(r, n));
    }, 250);
    return () => window.clearInterval(id);
  }, [aloud, recording]);

  // Read aloud, upload done: any rows left tick quickly, one at a time.
  useEffect(() => {
    if (!aloud || !uploaded) return;
    const id = window.setInterval(() => {
      setRead((r) => {
        if (r >= total) window.clearInterval(id);
        return Math.min(total, r + 1);
      });
    }, 40);
    return () => window.clearInterval(id);
  }, [aloud, uploaded, total]);

  // Typed: rows seen on screen (at least 60 % visible for 700 ms).
  useEffect(() => {
    const root = list.current;
    if (aloud || !observable || !root) return;
    const timers = new Map<Element, number>();
    const rowsEls = Array.from(root.children);
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          const i = rowsEls.indexOf(e.target);
          if (e.intersectionRatio >= READ_VISIBLE_RATIO && !timers.has(e.target)) {
            timers.set(e.target, window.setTimeout(() => setRead((r) => Math.max(r, i + 1)), READ_VISIBLE_MS));
          } else if (e.intersectionRatio < READ_VISIBLE_RATIO && timers.has(e.target)) {
            window.clearTimeout(timers.get(e.target));
            timers.delete(e.target);
          }
        }
      },
      { threshold: [0, READ_VISIBLE_RATIO, 1] },
    );
    rowsEls.forEach((el) => io.observe(el));
    return () => {
      io.disconnect();
      timers.forEach((t) => window.clearTimeout(t));
    };
  }, [aloud, observable, list, key]);

  if (!aloud && !observable) return undefined;
  return Math.min(read, total);
}
