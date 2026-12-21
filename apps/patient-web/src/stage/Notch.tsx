"use client";
import { useEffect, useRef } from "react";
import type { Note } from "./Panels";

/** The notch's resting height and the padding around its words, in rem (the measured width adds these). */
const REST_REM = 3;
const PAD_REM = 1.6;

/**
 * The keyframes of one recorded answer (RB-53), as fractions of the note's time: the notch drops in as a
 * small pill, opens to its words with a check, holds, then settles back to the pill and fades. It never
 * leaves the top of the screen: nothing travels across the page, so the same moment on every answer is
 * peripheral and calm. Pure, for the unit test.
 */
export function notchKeyframes(rest: number, open: number): Keyframe[] {
  const w = (px: number) => `${Math.round(px)}px`;
  return [
    { opacity: 0, width: w(rest), transform: "translate(-50%, -0.6rem) scale(0.7)", offset: 0 },
    { opacity: 1, width: w(rest), transform: "translate(-50%, 0) scale(1)", offset: 0.1, easing: "cubic-bezier(.22,1,.36,1)" },
    { opacity: 1, width: w(open), transform: "translate(-50%, 0) scale(1)", offset: 0.3, easing: "cubic-bezier(.3,.1,.1,1)" },
    { opacity: 1, width: w(open), transform: "translate(-50%, 0) scale(1)", offset: 0.76, easing: "cubic-bezier(.4,0,.2,1)" },
    { opacity: 1, width: w(rest), transform: "translate(-50%, 0) scale(1)", offset: 0.9 },
    { opacity: 0, width: w(rest), transform: "translate(-50%, -0.3rem) scale(0.92)", offset: 1 },
  ];
}

/**
 * The note she just took, as a compact Dynamic-Island-like notch at the top of the screen (RB-53; owner
 * decisions 78, 79): the item's short label and a check; at a milestone (the answer that completes a
 * section) the fuller form: taller, the check on green with one soft ring and one shine. Where nothing may
 * travel (reduced motion, after a red flag) it shows in place by a fade, in ink; a non-answer gets the quiet
 * form with a dash, never a tick or a cross. Decorative: the same words are announced through the live region.
 */
export function NoteNotch({ note, milestone }: { note: Note | null; milestone: boolean }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const c = el.current;
    if (!c || !note) return;
    c.classList.remove("is-on");
    if (note.mode !== "fly" || typeof c.animate !== "function") {
      // State only: a plain fade (a transition, so reduced motion still shows it), then gone.
      void c.offsetWidth;
      c.classList.add("is-on");
      const id = window.setTimeout(() => c.classList.remove("is-on"), note.ms);
      return () => {
        window.clearTimeout(id);
        c.classList.remove("is-on");
      };
    }
    const rem = parseFloat(getComputedStyle(c).fontSize) || 16;
    const words = c.querySelector<HTMLElement>(".nb");
    const rest = REST_REM * rem;
    const open = Math.min(window.innerWidth - 16, rest + PAD_REM * rem + (words?.scrollWidth ?? 0));
    const all = { duration: note.ms, fill: "both" as const };
    const runs = [
      c.animate(notchKeyframes(rest, open), all),
      words?.animate(
        [
          { opacity: 0, offset: 0 },
          { opacity: 0, offset: 0.2 },
          { opacity: 1, offset: 0.32 },
          { opacity: 1, offset: 0.72 },
          { opacity: 0, offset: 0.82 },
          { opacity: 0, offset: 1 },
        ],
        all,
      ),
      c.querySelector(".ck")?.animate(
        [
          { strokeDashoffset: 1, offset: 0 },
          { strokeDashoffset: 1, offset: 0.12 },
          { strokeDashoffset: 0, offset: 0.3, easing: "cubic-bezier(.22,1,.36,1)" },
          { strokeDashoffset: 0, offset: 1 },
        ],
        all,
      ),
    ];
    return () => runs.forEach((a) => a?.cancel());
  }, [note]);
  const mode = note?.mode;
  return (
    <div
      ref={el}
      className={mode === "skip" ? "sg-chip sg-notch sg-chip--skip" : "sg-chip sg-notch"}
      aria-hidden="true"
      data-note={mode}
      data-tier={mode === "fly" && milestone ? "milestone" : undefined}
    >
      <span className="nk">
        {mode === "skip" ? (
          <span className="dash" />
        ) : (
          <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
            <circle className="dc" cx="12" cy="12" r="11" />
            <path className="ck" d="m7.2 12.4 3.2 3.2 6.4-6.8" pathLength={1} />
          </svg>
        )}
      </span>
      <span className="nb">
        <b>{note?.title}</b>
        {note?.label ? <small>{note.label}</small> : null}
      </span>
    </div>
  );
}
