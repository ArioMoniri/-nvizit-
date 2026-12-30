"use client";
import { useEffect, useRef, useState } from "react";
import type { Note } from "./Panels";
import { MaterialLayer } from "./material";

/** The compact pill and the room around its words when open, in rem (notch.css keeps the same sizes). */
const COMPACT_W_REM = 5.75;
const COMPACT_H_REM = 2.375;
/** The smallest check (owner, v1.0.1, option (c); C-MED: 4 px clear): where not even the round check fits the gap with 8 px. */
const TIGHT_H_REM = 1.625;
const TIGHT_CLEAR = 4;
const OPEN_H_REM = 3.25;
const MOMENT_H_REM = 3.5;
const WORDS_PAD_REM = 2.4;
/** In the top row's free gap (v1.0.1): a little less room either side of the words (notch.css, 1rem each side). */
const ROW_PAD_REM = 2;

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
 * end. Pure, for the unit test. With `then` (in the top row's free gap, v1.0.1) a moment's pill fits each of its
 * lines in turn: open to the answer's words, then to the section's line at `turn` (a fraction of its time).
 */
export function notchKeyframes(rest: IslandBox, open: IslandBox, hold = false, then?: { box: IslandBox; turn: number }): Keyframe[] {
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
  if (hold && then)
    return [
      box(rest, 0, 0.72, 0, ISLAND_SPRING),
      box(rest, 1, 1, 0.06, ISLAND_SPRING),
      box(open, 1, 1, 0.2, settle),
      box(open, 1, 1, Math.max(0.21, then.turn - 0.04), settle),
      box(then.box, 1, 1, Math.min(0.89, then.turn + 0.06), settle),
      box(then.box, 1, 1, 0.9, settle),
      box(then.box, 0, 0.96, 1),
    ];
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
/** A box across the top row, px from the screen's left. */
export interface Span {
  l: number;
  r: number;
}

/** v1.0.1 (owner, option A): px the island keeps clear of every control in the top row and the Vivax mark. */
export const ROW_CLEAR = 8;

/**
 * The top row's free gap (owner, v1.0.1, option A "centre it in the free gap"): the widest stretch between two of
 * the row's boxes (the journey, the round buttons, the report flag, the Vivax mark), less ROW_CLEAR px each side.
 * Measured as laid out, so a right-to-left row (mirrored) and a long section name are taken as they are. Null
 * when no gap lies between two boxes. Pure, for the unit test.
 */
export function rowGap(boxes: readonly Span[], clear = ROW_CLEAR): Span | null {
  const iv = boxes.filter((b) => b.r > b.l).map((b) => [b.l, b.r] as const).sort((a, b) => a[0] - b[0]);
  let best: Span | null = null;
  let at = iv.length ? iv[0]![1] : 0;
  for (const [l, r] of iv.slice(1)) {
    if (l - at > (best ? best.r - best.l : 0)) best = { l: at, r: l };
    at = Math.max(at, r);
  }
  if (!best || best.r - best.l <= 2 * clear) return null;
  return { l: best.l + clear, r: best.r - clear };
}

/** Typing on a landscape screen: the keyboard sheet is up and the screen is wider than tall. */
/**
 * The width the open pill needs for one of its lines (the answer's words `.nh`, or the section's line `.sg-won`),
 * as laid out: a copy of the island, open, at its natural width, off screen, the other line out of it.
 */
function lineWidth(c: HTMLElement, part: ".nh" | ".sg-won"): number {
  const copy = c.cloneNode(true) as HTMLElement;
  copy.classList.remove("is-compact", "is-on");
  for (const o of copy.querySelectorAll<HTMLElement>(part === ".nh" ? ".sg-won" : ".nh")) o.style.display = "none";
  for (const n of copy.querySelectorAll<HTMLElement>(".nb")) n.style.maxWidth = "none";
  Object.assign(copy.style, { position: "fixed", left: "-9999px", top: "0", width: "max-content", maxWidth: "none", translate: "none", transform: "none", opacity: "0", pointerEvents: "none" });
  c.parentElement?.appendChild(copy);
  const w = copy.getBoundingClientRect().width;
  copy.remove();
  return w;
}

function typingLandscape(stage: HTMLElement | null) {
  return !!stage && stage.dataset.kb !== undefined && window.innerWidth > window.innerHeight;
}

/**
 * Typing on a landscape screen, the island stands in the top row's free gap, not in its lane under the row (owner,
 * v1.0.1, option A): the lane would step her words down under a keyboard sheet that does not move, and cut the
 * question (C-UI traces 52626474723, 52628942231). Sets the gap on the stage (notch.css [data-isl-row]) and returns
 * its width; elsewhere clears it and returns null (the lane, as before).
 */
function placeInRow(stage: HTMLElement | null, row: boolean): number | null {
  if (!stage) return null;
  const top = stage.querySelector<HTMLElement>(".sg-top");
  const boxes = row && top ? [...top.children, ...document.querySelectorAll(".vx-corner")].map((n) => n.getBoundingClientRect()).filter((b) => b.width > 0 && b.height > 0).map((b) => ({ l: b.left, r: b.right })) : [];
  const rem = parseFloat(getComputedStyle(stage).fontSize) || 16;
  let g = row && top ? rowGap(boxes) : null;
  let tight = false;
  // not even the round check fits with 8 px: the smallest check, 4 px clear (owner's pick (c), C-MED); and only
  // where not even that fits, the lane under the row, as before
  if (row && top && (!g || g.r - g.l < COMPACT_H_REM * rem)) {
    const t4 = rowGap(boxes, TIGHT_CLEAR);
    g = t4 && t4.r - t4.l >= TIGHT_H_REM * rem - 0.5 ? t4 : null;
    tight = !!g;
  }
  if (!g || !top) {
    stage.removeAttribute("data-isl-row");
    stage.removeAttribute("data-isl-tight");
    return null;
  }
  stage.toggleAttribute("data-isl-tight", tight);
  const t = top.getBoundingClientRect();
  const y = [...top.children].map((n) => n.getBoundingClientRect()).find((b) => b.height > 0);
  // centred on the gap's middle (an absolute box sized to its content is not centred by auto margins)
  stage.style.setProperty("--isl-c", `${Math.round((g.l + g.r) / 2)}px`);
  stage.style.setProperty("--isl-w", `${Math.floor(g.r - g.l)}px`);
  stage.style.setProperty("--isl-y", `${Math.round(y ? (y.top + y.bottom) / 2 : (t.top + t.bottom) / 2)}px`);
  stage.setAttribute("data-isl-row", "");
  return g.r - g.l;
}

/**
 * The ONE confirmation of an answer (RB-53; owner decisions 78, 79): a compact Dynamic-Island-like notch at
 * the top of the screen with the item's short label and a check. When the answer completes a section the
 * same notch is the section's moment too (its fuller form): it opens with "noted", then its words turn into
 * the section's line with the green disc (one ring), and it stays for the moment's time; nothing else on the
 * screen says it again. Where nothing may travel (reduced motion, after a red flag) it shows in place by a
 * fade, in ink, and a quiet section is only named; a non-answer gets the quiet form with a dash, never a tick
 * or a cross. Decorative: the same words are announced through the live region.
 *
 * v1.0.1 (owner, option A): typing on a landscape screen it stands centred in the top row's free gap, 8 px clear
 * of every control and the Vivax mark; its words show where they fit there, and where they do not it is the check
 * alone (`is-compact`), so it never covers a control and her words never move for it.
 */
export function NoteNotch({ note, moment }: { note: Note | null; moment: NotchMoment | null }) {
  const el = useRef<HTMLDivElement>(null);
  const momentN = moment?.n ?? 0;
  const momentMs = moment?.ms ?? 0;
  /** What was played last: a moment that ends (or is cut short) never replays the answer's notch. */
  const played = useRef<{ note: Note | null; n: number }>({ note: null, n: 0 });
  /** The show the effect last ran for, and when it ends (performance.now()): a change of `row` alone resumes it. */
  const shown = useRef<{ note: Note | null; n: number; ms: number }>({ note: null, n: 0, ms: 0 });
  const live = useRef(0);
  // Typing on a landscape screen (the keyboard sheet up), read from the stage as it changes.
  const [row, setRow] = useState(false);
  useEffect(() => {
    const stage = el.current?.closest<HTMLElement>(".stg") ?? null;
    if (!stage) return;
    const read = () => setRow(typingLandscape(stage));
    read();
    const mo = new MutationObserver(read);
    mo.observe(stage, { attributes: true, attributeFilter: ["data-kb"] });
    window.addEventListener("resize", read);
    return () => {
      mo.disconnect();
      window.removeEventListener("resize", read);
    };
  }, []);
  useEffect(() => {
    const c = el.current;
    const was = shown.current;
    const resume = was.note === note && was.n === momentN && was.ms === momentMs;
    shown.current = { note, n: momentN, ms: momentMs };
    const before = played.current;
    played.current = { note, n: momentN };
    if (!c || (!note && !momentN)) return;
    // Only `row` changed (the keyboard came up or went down mid-show): the rest of the show, in place, never a replay.
    const left = live.current - performance.now();
    if (resume && left <= 0) return;
    if (!resume && !momentN && before.n && before.note === note) return;
    c.classList.remove("is-on", "is-compact");
    const fly = !resume && note?.mode === "fly" && typeof c.animate === "function";
    const ms = resume ? left : momentN ? Math.max(momentMs, note?.ms ?? 0) : (note?.ms ?? 0);
    if (!resume) live.current = performance.now() + ms;
    // #441: while the island is out, the stage lends it its lane under the row (notch.css): her words step
    // down before it grows, so it never lies over them. Typing on a landscape screen it stands in the row's free
    // gap instead (v1.0.1, option A), and her words stay.
    const stage = c.closest<HTMLElement>(".stg");
    const gap = placeInRow(stage, row);
    stage?.setAttribute("data-island", "");
    const free = () => {
      window.clearTimeout(lane);
      stage?.removeAttribute("data-island");
      stage?.removeAttribute("data-isl-row");
      stage?.removeAttribute("data-isl-tight");
    };
    const lane = window.setTimeout(free, ms);
    // In the gap, the words only where the open pill fits it; otherwise the check alone.
    const fits = (w: number) => gap === null || w <= gap + 0.5;
    // In the gap, what it shows, as laid out: any of its words cut by the pill (the gap's width) means the check alone.
    // Read from the page, not added up: a section's moment shows its line, the answer's words step aside (notch.css).
    const overflows = () => {
      if (gap === null) return false;
      const part = c.querySelector<HTMLElement>(c.dataset.tier ? ".sg-won" : ".nh");
      const over = (n: Element | null | undefined) => !!n && n.scrollWidth > n.clientWidth + 1;
      // only the part that shows (the other shares its cell, faded out, and may be wider)
      return over(part) || [...(part?.children ?? [])].some(over) || [...(part?.querySelectorAll("b, small, span") ?? [])].some(over);
    };
    // In the gap, a row that changes while it is out (a longer section name in the capsule) is measured again: a
    // gap grown too narrow for the open pill turns it into the check alone, in place, for the rest of its time.
    const watchRow = (narrow: (g: number | null) => void) => {
      const top = gap !== null ? stage?.querySelector<HTMLElement>(".sg-top") : null;
      if (!top || typeof ResizeObserver !== "function") return null;
      const ro = new ResizeObserver(() => narrow(placeInRow(stage, true)));
      for (const n of top.children) ro.observe(n);
      return ro;
    };
    if (!fly) {
      // State only: a plain fade (a transition, so reduced motion still shows it), then gone.
      void c.offsetWidth;
      // in place, its one line only: the other shares its cell and would size the pill (a moment: the section's line)
      c.classList.add("is-on", "is-still");
      if (overflows()) c.classList.add("is-compact");
      const ro = watchRow((g) => {
        if (g !== null && !c.classList.contains("is-compact") && overflows()) c.classList.add("is-compact");
      });
      const id = window.setTimeout(() => c.classList.remove("is-on", "is-compact", "is-still"), ms);
      return () => {
        ro?.disconnect();
        window.clearTimeout(id);
        c.classList.remove("is-on", "is-compact", "is-still");
        free();
      };
    }
    const rem = parseFloat(getComputedStyle(c).fontSize) || 16;
    // Hotfix 1.0.0a: a native-style pill, centred under the top row (notch.css). Compact: the check alone;
    // open: the check and its words on one line, never wider than the screen's margins (in the gap: never wider
    // than the gap, else the check alone).
    const nb = c.querySelector<HTMLElement>(".nh .nb");
    const won = c.querySelector<HTMLElement>(".sg-won span");
    const icon = (c.querySelector<HTMLElement>(".nk")?.offsetWidth ?? 0) + 0.6 * rem;
    const pad = (gap !== null ? ROW_PAD_REM : WORDS_PAD_REM) * rem;
    const pill = { w: COMPACT_W_REM * rem, h: COMPACT_H_REM * rem };
    // each line's own width: in the gap the pill fits the one it shows (owner: a pill that fits its words);
    // elsewhere it keeps one width, the widest (v1.0.0)
    const own = (n: HTMLElement | null) => Math.max(pill.w, icon + (n?.scrollWidth ?? 0) + pad);
    // in the gap, each line measured as laid out (its words, gaps and padding); elsewhere as before
    const wNb = gap !== null ? Math.max(pill.w, lineWidth(c, ".nh")) : own(nb);
    const wWon = momentN ? (gap !== null ? Math.max(pill.w, lineWidth(c, ".sg-won")) : own(won)) : 0;
    const full = Math.max(wNb, wWon);
    const compact = !fits(full);
    if (compact) c.classList.add("is-compact");
    // in the gap, the check alone is a small round mark (notch.css .is-compact), narrower than the pill
    const ch = (stage?.hasAttribute("data-isl-tight") ? TIGHT_H_REM : COMPACT_H_REM) * rem;
    const rest = compact ? { w: ch, h: ch } : pill;
    const h = (momentN ? MOMENT_H_REM : OPEN_H_REM) * rem;
    const cap = (w: number) => Math.min(window.innerWidth - 1.5 * rem, w);
    const fitEach = gap !== null && !!momentN && !compact;
    const open = compact ? rest : { w: cap(fitEach ? wNb : full), h };
    const words = Math.max(0, open.w - pad - icon);
    const all = { duration: ms, fill: "both" as const };
    const fade = (on: [number, number], off: [number, number] | null): Keyframe[] => [
      { opacity: 0, offset: 0 },
      { opacity: 0, offset: on[0] },
      { opacity: 1, offset: on[1] },
      ...(off ? [{ opacity: 1, offset: off[0] }, { opacity: 0, offset: off[1] }] : []),
      { opacity: off ? 0 : 1, offset: 1 },
    ];
    // A section's moment: "noted" first, then its line in the same place (the check alone, in the gap's compact form).
    const turn = momentN && !compact ? 0.36 : null;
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
      c.animate(notchKeyframes(rest, open, !!momentN, fitEach && turn ? { box: { w: cap(wWon), h }, turn } : undefined), all),
      compact ? undefined : nb?.animate(turn ? room([0.12, 0.2], [turn - 0.06, turn]) : room([0.22, 0.3], [0.68, 0.8]), all),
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
    const ro = watchRow((g) => {
      if (compact || g === null || full <= g + 0.5 || c.classList.contains("is-compact")) return;
      runs.forEach((a) => a?.cancel());
      c.classList.add("is-compact", "is-on");
    });
    return () => {
      ro?.disconnect();
      runs.forEach((a) => a?.cancel());
      c.classList.remove("is-on", "is-compact");
      free();
    };
  }, [note, momentN, momentMs, row]);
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
