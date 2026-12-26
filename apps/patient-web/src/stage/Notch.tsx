"use client";
import { useEffect, useRef } from "react";
import type { Note } from "./Panels";
import { MaterialLayer } from "./material";

/** The compact pill and the room around its words when open, in rem (notch.css keeps the same sizes). */
const COMPACT_W_REM = 5.75;
const COMPACT_H_REM = 2.375;
const OPEN_H_REM = 3.25;
const MOMENT_H_REM = 3.5;
const WORDS_PAD_REM = 2.4;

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

/** The spring of the native island: a quick overshoot that settles (shape and scale together). */
export const ISLAND_SPRING = "cubic-bezier(.32,1.42,.52,1)";

/**
 * The keyframes of one recorded answer (owner, hotfix 1.0.0a: "like native Apple"), as fractions of the
 * note's time: a black pill, centred under the top row, appears compact (the check alone), grows from itself
 * with a spring (width, height and scale together; it stays a pill: its radius is always half its height),
 * holds open while its words show, springs back to the compact pill and fades. Nothing translates, so
 * nothing jumps: it grows from its centre. With `hold` (a section's moment) it opens and stays open to the
 * end. Pure, for the unit test.
 */
export function notchKeyframes(rest: IslandBox, open: IslandBox, hold = false): Keyframe[] {
  const px = (n: number) => `${Math.round(n)}px`;
  const box = (b: IslandBox, o: number, scale: number, offset: number, easing?: string): Keyframe => ({
    opacity: o,
    width: px(b.w),
    height: px(b.h),
    borderRadius: px(b.h / 2),
    transform: `scale(${scale})`,
    offset,
    ...(easing ? { easing } : {}),
  });
  const settle = "cubic-bezier(.4,0,.2,1)";
  if (hold)
    return [
      box(rest, 0, 0.72, 0, ISLAND_SPRING),
      box(rest, 1, 1, 0.06, ISLAND_SPRING),
      box(open, 1, 1, 0.2, settle),
      box(open, 1, 1, 0.9, settle),
      box(open, 0, 0.96, 1),
    ];
  return [
    box(rest, 0, 0.72, 0, ISLAND_SPRING),
    box(rest, 1, 1, 0.08, ISLAND_SPRING),
    box(open, 1, 1, 0.26, settle),
    box(open, 1, 1, 0.72, ISLAND_SPRING),
    box(rest, 1, 1, 0.88, settle),
    box(rest, 0, 0.9, 1),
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
    // #441: while the island is out, the stage lends it its lane under the row (notch.css): her words step
    // down before it grows, so it never lies over them.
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
    // Hotfix 1.0.0a: a native-style pill, centred under the top row (notch.css). Compact: the check alone;
    // open: the check and its words on one line, never wider than the screen's margins.
    const nb = c.querySelector<HTMLElement>(".nh .nb");
    const won = c.querySelector<HTMLElement>(".sg-won span");
    const icon = (c.querySelector<HTMLElement>(".nk")?.offsetWidth ?? 0) + 0.6 * rem;
    const widest = icon + Math.max(nb?.scrollWidth ?? 0, won?.scrollWidth ?? 0);
    const rest = { w: COMPACT_W_REM * rem, h: COMPACT_H_REM * rem };
    const open = { w: Math.min(window.innerWidth - 1.5 * rem, Math.max(rest.w, widest + WORDS_PAD_REM * rem)), h: (momentN ? MOMENT_H_REM : OPEN_H_REM) * rem };
    const words = Math.max(0, open.w - WORDS_PAD_REM * rem - icon);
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
    // The words come in after the shape has opened (and leave before it closes); the compact pill is the
    // check alone, centred: the words' room grows with the pill.
    const room = (on: [number, number], off: [number, number] | null): Keyframe[] => [
      { maxWidth: "0px", opacity: 0, offset: 0 },
      { maxWidth: "0px", opacity: 0, offset: on[0] * 0.4 },
      { maxWidth: `${Math.round(words)}px`, opacity: 0, offset: on[0], easing: "linear" },
      { maxWidth: `${Math.round(words)}px`, opacity: 1, offset: on[1] },
      ...(off ? [{ maxWidth: `${Math.round(words)}px`, opacity: 1, offset: off[0] }, { maxWidth: "0px", opacity: 0, offset: off[1] }] : []),
      { maxWidth: off ? "0px" : `${Math.round(words)}px`, opacity: off ? 0 : 1, offset: 1 },
    ];
    const runs = [
      c.animate(notchKeyframes(rest, open, !!momentN), all),
      nb?.animate(turn ? room([0.12, 0.2], [turn - 0.06, turn]) : room([0.22, 0.3], [0.68, 0.8]), all),
      turn ? c.querySelector(".nh")?.animate(fade([0.04, 0.08], [turn - 0.06, turn]), all) : undefined,
      c.querySelector(".nh .ck")?.animate(
        [
          { strokeDashoffset: 1, offset: 0 },
          { strokeDashoffset: 1, offset: turn ? 0.05 : 0.08 },
          { strokeDashoffset: 0, offset: turn ? 0.14 : 0.2, easing: "cubic-bezier(.22,1,.36,1)" },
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
      className={mode === "skip" && !moment ? "sg-chip sg-notch sg-chip--skip has-mt" : "sg-chip sg-notch has-mt"}
      aria-hidden="true"
      data-note={mode}
      data-tier={tier}
    >
      {/* v1.0.1: the Island's material, dark glass that bends where the frame-rate check allows */}
      <MaterialLayer kind="bend" />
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
