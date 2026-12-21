"use client";
import { useEffect, useRef } from "react";
import type { Note } from "./Panels";

/** The notch's resting height and the padding around its words, in rem (the measured width adds these). */
const REST_REM = 3;
const PAD_REM = 1.6;

/** A section completed (the moment): its line ("Şikâyetiniz tamam"), and whether it may celebrate. */
export interface NotchMoment {
  n: number;
  text: string;
  /** The green disc with its check (and its one ripple when `ripple`); otherwise the name only, in ink. */
  rewarded: boolean;
  ripple: boolean;
  /** How long the moment stays, ms. */
  ms: number;
}

/**
 * The keyframes of one recorded answer (RB-53), as fractions of the note's time: the notch drops in as a
 * small pill, opens to its words with a check, holds, then settles back to the pill and fades. It never
 * leaves the top of the screen: nothing travels across the page, so the same moment on every answer is
 * peripheral and calm. With `hold` (a section's moment) it opens and stays open to the end. Pure, for the
 * unit test.
 */
export function notchKeyframes(rest: number, open: number, hold = false): Keyframe[] {
  const w = (px: number) => `${Math.round(px)}px`;
  const at = (y: string, s: number) => `translate(-50%, ${y}) scale(${s})`;
  if (hold)
    return [
      { opacity: 0, width: w(rest), transform: at("-0.6rem", 0.7), offset: 0 },
      { opacity: 1, width: w(rest), transform: at("0", 1), offset: 0.06, easing: "cubic-bezier(.22,1,.36,1)" },
      { opacity: 1, width: w(open), transform: at("0", 1), offset: 0.18, easing: "cubic-bezier(.3,.1,.1,1)" },
      { opacity: 1, width: w(open), transform: at("0", 1), offset: 0.9, easing: "cubic-bezier(.4,0,.2,1)" },
      { opacity: 0, width: w(open), transform: at("-0.3rem", 0.96), offset: 1 },
    ];
  return [
    { opacity: 0, width: w(rest), transform: at("-0.6rem", 0.7), offset: 0 },
    { opacity: 1, width: w(rest), transform: at("0", 1), offset: 0.1, easing: "cubic-bezier(.22,1,.36,1)" },
    { opacity: 1, width: w(open), transform: at("0", 1), offset: 0.3, easing: "cubic-bezier(.3,.1,.1,1)" },
    { opacity: 1, width: w(open), transform: at("0", 1), offset: 0.76, easing: "cubic-bezier(.4,0,.2,1)" },
    { opacity: 1, width: w(rest), transform: at("0", 1), offset: 0.9 },
    { opacity: 0, width: w(rest), transform: at("-0.3rem", 0.92), offset: 1 },
  ];
}

/**
 * The ONE confirmation of an answer (RB-53; owner decisions 78, 79): a compact Dynamic-Island-like notch at
 * the top of the screen with the item's short label and a check. When the answer completes a section the
 * same notch is the section's moment too (its fuller form): it opens with "noted", then its words turn into
 * the section's line with the green disc (one ring), and it stays for the moment's time; nothing else on the
 * screen says it again. Where nothing may travel (reduced motion, after a red flag) it shows in place by a
 * fade, in ink, and a quiet section is only named; a non-answer gets the quiet form with a dash, never a tick
 * or a cross. Decorative: the same words are announced through the live region.
 */
export function NoteNotch({ note, moment }: { note: Note | null; moment: NotchMoment | null }) {
  const el = useRef<HTMLDivElement>(null);
  const momentN = moment?.n ?? 0;
  const momentMs = moment?.ms ?? 0;
  /** What was played last: a moment that ends (or is cut short) never replays the answer's notch. */
  const played = useRef<{ note: Note | null; n: number }>({ note: null, n: 0 });
  useEffect(() => {
    const c = el.current;
    const before = played.current;
    played.current = { note, n: momentN };
    if (!c || (!note && !momentN)) return;
    if (!momentN && before.n && before.note === note) return;
    c.classList.remove("is-on");
    const fly = note?.mode === "fly" && typeof c.animate === "function";
    const ms = momentN ? Math.max(momentMs, note?.ms ?? 0) : (note?.ms ?? 0);
    if (!fly) {
      // State only: a plain fade (a transition, so reduced motion still shows it), then gone.
      void c.offsetWidth;
      c.classList.add("is-on");
      const id = window.setTimeout(() => c.classList.remove("is-on"), ms);
      return () => {
        window.clearTimeout(id);
        c.classList.remove("is-on");
      };
    }
    const rem = parseFloat(getComputedStyle(c).fontSize) || 16;
    const words = c.querySelector<HTMLElement>(".nb");
    const won = c.querySelector<HTMLElement>(".sg-won span");
    const rest = REST_REM * rem;
    const widest = Math.max(words?.scrollWidth ?? 0, won?.scrollWidth ?? 0);
    const open = Math.min(window.innerWidth - 16, rest + PAD_REM * rem + widest);
    const all = { duration: ms, fill: "both" as const };
    const fade = (on: [number, number], off: [number, number] | null): Keyframe[] => [
      { opacity: 0, offset: 0 },
      { opacity: 0, offset: on[0] },
      { opacity: 1, offset: on[1] },
      ...(off ? [{ opacity: 1, offset: off[0] }, { opacity: 0, offset: off[1] }] : []),
      { opacity: off ? 0 : 1, offset: 1 },
    ];
    // A section's moment: "noted" first, then its line in the same place.
    const turn = momentN ? 0.36 : null;
    const runs = [
      c.animate(notchKeyframes(rest, open, !!momentN), all),
      c.querySelector(".nh")?.animate(turn ? fade([0.08, 0.16], [turn - 0.06, turn]) : fade([0.2, 0.32], [0.72, 0.82]), all),
      c.querySelector(".nh .ck")?.animate(
        [
          { strokeDashoffset: 1, offset: 0 },
          { strokeDashoffset: 1, offset: turn ? 0.06 : 0.12 },
          { strokeDashoffset: 0, offset: turn ? 0.16 : 0.3, easing: "cubic-bezier(.22,1,.36,1)" },
          { strokeDashoffset: 0, offset: 1 },
        ],
        all,
      ),
      turn ? c.querySelector(".sg-won")?.animate(fade([turn, turn + 0.08], null), all) : undefined,
    ];
    return () => runs.forEach((a) => a?.cancel());
  }, [note, momentN, momentMs]);
  const mode = note?.mode;
  const tier = moment ? (moment.rewarded && mode === "fly" ? "milestone" : "section") : undefined;
  return (
    <div
      ref={el}
      className={mode === "skip" && !moment ? "sg-chip sg-notch sg-chip--skip" : "sg-chip sg-notch"}
      aria-hidden="true"
      data-note={mode}
      data-tier={tier}
    >
      {/* the answer: its check (or a pass's dash) and its words */}
      <span className="nh">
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
      </span>
      {/* the section's moment, in the same notch (it takes the answer's place) */}
      {moment ? (
        <p className="sg-won" data-quiet={!moment.rewarded || undefined} data-ripple={moment.ripple ? undefined : "off"} key={moment.n}>
          {moment.rewarded ? (
            <svg viewBox="0 0 48 48" aria-hidden="true">
              <circle className="hl" cx="24" cy="24" r="22" />
              <circle className="dc" cx="24" cy="24" r="20" />
              <path className="ck" d="m15 24.6 6 6 12.2-12.8" pathLength={1} />
            </svg>
          ) : null}
          <span>{moment.text}</span>
        </p>
      ) : null}
    </div>
  );
}
