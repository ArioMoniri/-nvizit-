"use client";
import { useEffect, useRef } from "react";
import type { Note } from "./Panels";

/** The island's margin around the top row it encloses, and the padding around its words, in rem. */
const PAD_REM = 0.45;
const WORDS_PAD_REM = 1.9;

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

/** A size of the island, px. */
export interface IslandBox {
  w: number;
  h: number;
}

/**
 * The keyframes of one recorded answer (RB-53, #441 / decision 211), as fractions of the note's time: a real
 * Dynamic Island. It first takes the top row's own outline (it encloses the journey capsule and the round
 * controls, behind them), then morphs open downward and sideways around them to make room for the item's
 * label with a check under the row, holds, contracts back to the row's outline and fades. It never moves
 * over the row: its top and inline start stay where the row is, only its size and corners change, so it
 * never covers a control. With `hold` (a section's moment) it opens and stays open to the end. Pure, for
 * the unit test.
 */
export function notchKeyframes(rest: IslandBox, open: IslandBox, hold = false): Keyframe[] {
  const px = (n: number) => `${Math.round(n)}px`;
  const box = (b: IslandBox, o: number, radius: number, extra: Keyframe = {}): Keyframe => ({ opacity: o, width: px(b.w), height: px(b.h), borderRadius: px(radius), ...extra });
  const rr = rest.h / 2;
  const or = Math.min(open.h / 2, 28);
  const spring = "cubic-bezier(.3,1.25,.45,1)";
  if (hold)
    return [
      box(rest, 0, rr, { transform: "scale(0.98)", offset: 0 }),
      box(rest, 1, rr, { transform: "scale(1)", offset: 0.06, easing: spring }),
      box(open, 1, or, { transform: "scale(1)", offset: 0.18 }),
      box(open, 1, or, { transform: "scale(1)", offset: 0.9, easing: "cubic-bezier(.4,0,.2,1)" }),
      box(open, 0, or, { transform: "scale(1)", offset: 1 }),
    ];
  return [
    box(rest, 0, rr, { transform: "scale(0.98)", offset: 0 }),
    box(rest, 1, rr, { transform: "scale(1)", offset: 0.1, easing: spring }),
    box(open, 1, or, { transform: "scale(1)", offset: 0.3 }),
    box(open, 1, or, { transform: "scale(1)", offset: 0.76, easing: "cubic-bezier(.5,0,.2,1)" }),
    box(rest, 1, rr, { transform: "scale(1)", offset: 0.9 }),
    box(rest, 0, rr, { transform: "scale(1)", offset: 1 }),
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
    // #441: while the island is out, the stage lends it its lane under the row (notch.css): her words step down.
    const stage = c.closest<HTMLElement>(".stg");
    stage?.setAttribute("data-island", "");
    const lane = window.setTimeout(() => stage?.removeAttribute("data-island"), ms);
    const free = () => {
      window.clearTimeout(lane);
      stage?.removeAttribute("data-island");
    };
    if (!fly) {
      // State only: a plain fade (a transition, so reduced motion still shows it), then gone.
      void c.offsetWidth;
      c.classList.add("is-on");
      const id = window.setTimeout(() => c.classList.remove("is-on"), ms);
      return () => {
        window.clearTimeout(id);
        c.classList.remove("is-on");
        free();
      };
    }
    const rem = parseFloat(getComputedStyle(c).fontSize) || 16;
    // The row it encloses (the journey capsule and the round controls): its outline is the island's rest.
    const row = c.parentElement;
    const pad = PAD_REM * rem;
    const rowW = row?.offsetWidth ?? 0;
    const rowH = row?.offsetHeight ?? 0;
    const rest = { w: rowW + 2 * pad, h: rowH + 2 * pad };
    const nh = c.querySelector<HTMLElement>(".nh");
    const won = c.querySelector<HTMLElement>(".sg-won");
    const widest = Math.max(nh?.scrollWidth ?? 0, won?.scrollWidth ?? 0);
    const lineH = Math.max(nh?.offsetHeight ?? 0, won?.offsetHeight ?? 0);
    // It may grow sideways past the row, never past the screen's edge on the row's inline end.
    const r = row?.getBoundingClientRect();
    const room = r ? (getComputedStyle(row!).direction === "rtl" ? r.right : window.innerWidth - r.left) + pad - 8 : window.innerWidth - 16;
    const open = { w: Math.min(room, Math.max(rest.w, widest + WORDS_PAD_REM * rem)), h: rest.h + lineH + pad };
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
    return () => {
      runs.forEach((a) => a?.cancel());
      free();
    };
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
