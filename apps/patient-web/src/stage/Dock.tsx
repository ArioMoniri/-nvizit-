"use client";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import type { Lang } from "@/i18n";
import { useIconLevel, useTextLevel } from "@/lib/textSize";
import { CheckBadge, Glyph, Ico, glyphFor } from "./icons";
import { ICON_BOX } from "./iconBoxes";
import { PICTURE_STEP, STEP_TZ, cardCap, columnsFor, fitPicture, initialOf, pictureFloor, pictureShare, rowsBox, sizedRows, stepWells, wholeRows } from "./optionFit";
import { motionFor, playMotion } from "./iconMotion";
import { CLIP_MS, clipSrc, iconClip } from "./iconClips";
import { iconSrc, optionIcon } from "./optionIcons";
import { KeyGlass } from "./material";

const i = (n: number) => ({ "--i": n }) as CSSProperties;

/**
 * Evet / Hayır: the same size and weight, told apart by shape, icon and colour together (owner decision
 * 24): Evet is a green capsule with a round holder and a check, Hayır a crimson rounded rectangle with a
 * square holder and a cross. `pressed` rings the answer given before, when one is being corrected.
 */
export function YesNo({ yes, no, pressed, disabled, onPick }: { yes: string; no: string; pressed?: "yes" | "no" | null; disabled?: boolean; onPick: (v: "yes" | "no") => void }) {
  return (
    <div className="sg-row" role="group">
      <button type="button" className="sg-key sg-yes" style={i(0)} data-answer="yes" aria-pressed={pressed === "yes"} disabled={disabled} onClick={() => onPick("yes")}>
        <KeyGlass />
        <span className="d">
          <Ico name="check" />
        </span>
        {yes}
      </button>
      <button type="button" className="sg-key sg-no" style={i(1)} data-answer="no" aria-pressed={pressed === "no"} disabled={disabled} onClick={() => onPick("no")}>
        <KeyGlass />
        <span className="d">
          <Ico name="x" />
        </span>
        {no}
      </button>
    </div>
  );
}

export interface Option {
  code: string;
  label: string;
  /** The icon category; by default picked from the fixed set by the option's code. */
  glyph?: string;
  /** An optional quiet line under the name (signed text only, as the label). */
  note?: string;
}

/** How many cards lie outside the visible box of whole rows: the number the «Diğer seçenekler» bar names (hotfix
 * H2, owner decision 2026-12-26). A card counts by its centre, so an entrance's small lift never counts it hidden. */
export function cardsOutside(box: { top: number; bottom: number }, cards: { top: number; height: number }[]): number {
  return cards.filter((r) => {
    const mid = r.top + r.height / 2;
    return mid < box.top || mid > box.bottom;
  }).length;
}

/** Where «Bilmiyorum» (the quiet cards) sits: the end of the first row, never behind the bar (hotfix H2). The
 * options keep their order around it. Returns how many options come before it. */
export function quietLead(options: number, quiet: number, cols: number): number {
  return Math.max(0, Math.min(options, cols - quiet));
}

/**
 * Option cards (the owner's reference cards; RB-68 round 11, "the buttons' sizing and shapes"): every answer of a
 * question is the same card, the picture above and the name below INSIDE it, the whole card the button. One grid
 * holds them all, "Hiçbiri", "Bilmiyorum" and "Diğer" (`exclusive` too) as cards of the same shape with a neutral
 * mark at the pictures' size. The layout follows fixed rules (optionFit.ts): the columns from the screen alone (two
 * or three in portrait, four beside her on the landscape kiosk), one card height per screen and size step (sized from a
 * reference question, optionFit.ts `cardCap`), names on at most two balanced lines, every card of the grid as tall as the tallest. An odd count
 * leaves the end of the last row empty. Rows that do not fit: the pictures give way first (four answers or fewer
 * always show whole); past that a box of WHOLE rows (never half a card) with a labelled bar under it
 * ("Diğer seçenekler").
 * Under the grid, in one row of keys of the same shape: "Yazarak yanıtla" with its keyboard picture AND its name
 * (one form on every question), then what goes there (`trailing`: Devam, or the listening bar).
 * Chosen = a light accent tint, one accent border inside the card's own edge (the card keeps its size) and a
 * filled check in its top end corner, outside the picture's room.
 */
export function Options({
  options,
  exclusive = [],
  picked,
  disabled,
  onPick,
  label,
  animate = false,
  multi = false,
  item,
  typing,
  trailing,
}: {
  options: readonly Option[];
  exclusive?: readonly Option[];
  picked: readonly string[];
  disabled?: boolean;
  onPick: (o: Option) => void;
  label: string;
  /** `stage.icon_animations`: a tapped picture makes its short movement (optionIcons.ts), never with reduced motion. */
  animate?: boolean;
  /** A many-choice question: each tap counts at once (its tile moves alongside). */
  multi?: boolean;
  /** The question's item id: a series of pictures (the drinking days, the smoking answers) holds only there. */
  item?: string;
  /** "Yazarak yanıtla": a key with its picture and name in the row under the grid. */
  typing?: { label: string; onClick: () => void };
  /** What stands in the row under the grid after it (Devam, the listening bar). */
  trailing?: ReactNode;
}) {
  const { lang, t } = useI18n();
  const reduced = usePrefersReducedMotion();
  const textLv = useTextLevel();
  const iconLv = useIconLevel();
  // The tap movement (a clip, or a short motion) never costs a tap (v1.0.1): on a many-choice the tap counts at
  // once and its tile moves alongside (several may move together); on a one-choice the tapped tile shows as chosen
  // at once and the answer waits for its movement, a tap on another tile in that time takes over (the newest tap
  // wins, its own movement then plays), and a second tap on the same tile answers at once.
  const pending = useRef<{ code: string; o: Option; timer: ReturnType<typeof setTimeout>; pic: HTMLElement } | null>(null);
  const [pendingCode, setPendingCode] = useState<string | null>(null);
  useEffect(
    () => () => {
      if (pending.current) clearTimeout(pending.current.timer);
    },
    [],
  );
  const moving = animate && !reduced;
  const stop = (pic: HTMLElement) => {
    const video = pic.querySelector("video");
    if (video) {
      video.onended = null;
      try {
        video.pause();
      } catch {
        /* a video element that cannot pause (tests) */
      }
    }
    delete pic.dataset.anim;
  };
  /** Starts the tile's movement; returns how long it runs (ms). */
  const play = (o: Option, tile: HTMLElement, pic: HTMLElement, icon: string): number => {
    const video = pic.querySelector("video");
    const selected = tile.getAttribute("aria-pressed") === "true";
    if (video && !(selected && iconClip(icon)?.after)) {
      // the tap clip (iconClips.ts): over the still, from its first frame, gone when it ends on the still again
      video.currentTime = 0;
      pic.dataset.anim = "clip";
      void video.play()?.catch(() => undefined);
      // a clip that ends on its own still hides when done; one that ends elsewhere stays on its last frame
      video.onended = iconClip(icon)?.after ? null : () => delete pic.dataset.anim;
      return CLIP_MS;
    }
    if (video) {
      delete pic.dataset.anim;
      return 120; // deselecting a clip that ends elsewhere: the selected after-frame crossfades back to the still
    }
    return playMotion(pic, motionFor(o.code, icon));
  };
  const commit = () => {
    const p = pending.current;
    if (!p) return;
    clearTimeout(p.timer);
    pending.current = null;
    setPendingCode(null);
    onPick(p.o);
  };
  /** Drops a waiting one-choice answer (its movement stopped), without answering. */
  const drop = () => {
    const p = pending.current;
    if (!p) return;
    stop(p.pic);
    clearTimeout(p.timer);
    pending.current = null;
    setPendingCode(null);
  };
  // another question (or another set of answers) never receives the waiting answer of the last one
  const setKey = options.map((o) => o.code).join("|") + "/" + label;
  useEffect(() => drop, [setKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const pick = (o: Option, tile: HTMLElement, icon: string | null) => {
    const pic = icon ? tile.querySelector<HTMLElement>(".sg-gl--obj") : null;
    if (!moving || !pic || !icon) {
      drop(); // a tap on a tile without a movement while another waits: the newest tap wins
      return onPick(o);
    }
    if (multi) {
      // a many-choice: the tap counts now; the movement plays when the tile becomes chosen, and stops when unchosen
      const selected = tile.getAttribute("aria-pressed") === "true";
      if (selected && !iconClip(icon)?.after) stop(pic);
      else play(o, tile, pic, icon);
      return onPick(o);
    }
    const p = pending.current;
    if (p && p.code === o.code) return commit(); // the same tile again: answer now, the rest of the movement skipped
    drop();
    const ms = play(o, tile, pic, icon);
    pending.current = { code: o.code, o, pic, timer: setTimeout(commit, ms) };
    setPendingCode(o.code);
  };
  // An object picture where the code has an honest one (optionIcons.ts); a set that shows any picture gives
  // its other cards a neutral mark at the same size: "none", "other", "I do not know", else the name's first
  // letter (never a tiny dot that reads as a missing picture).
  const pics = options.map((o) => (o.glyph ? null : optionIcon(o.code, item)));
  const mixed = pics.some(Boolean);
  const count = options.length + exclusive.length;

  // ── the layout (optionFit.ts), measured in the page before paint ──
  const scroll = useRef<HTMLDivElement | null>(null);
  const grid = useRef<HTMLDivElement | null>(null);
  const foot = useRef<HTMLDivElement | null>(null);
  const [fit, setFit] = useState<Fit>(() => ({ cols: 2, ratio: 1.6, box: null, brk: false, lbs: 1, pf: 1 }));
  const [more, setMore] = useState<"down" | "up" | null>(null);
  // how many cards lie outside the box of whole rows (the bar names it: owner decision 2026-12-26, hotfix H2)
  const [hidden, setHidden] = useState(0);
  const last = useRef("");
  const hasTyping = !!typing;
  const hasTrailing = !!trailing;
  const keyOf = [options.map((o) => o.code + o.label).join("|"), exclusive.length, hasTyping, hasTrailing, textLv, iconLv, mixed, lang].join("/");
  const again = useRef<(force?: boolean) => void>(() => undefined);
  const outside = () => {
    const sc = scroll.current;
    const g = grid.current;
    if (!sc || !g || sc.scrollHeight <= sc.clientHeight + 4) return 0;
    return cardsOutside(sc.getBoundingClientRect(), Array.from(g.children).map((el) => el.getBoundingClientRect()));
  };
  const where = () => {
    const sc = scroll.current;
    if (!sc || sc.scrollHeight <= sc.clientHeight + 4) return null;
    return sc.scrollTop + sc.clientHeight < sc.scrollHeight - 4 ? "down" : "up";
  };
  useLayoutEffect(() => {
    const run = (force = false) => {
      const r = measureFit(scroll.current, grid.current, foot.current, { count, key: keyOf }, force ? null : last.current, last.current);
      if (!r) return;
      last.current = r.stamp;
      setFit((f) => (f.cols === r.fit.cols && f.ratio === r.fit.ratio && f.box === r.fit.box && f.brk === r.fit.brk && f.lbs === r.fit.lbs && f.pf === r.fit.pf ? f : r.fit));
      setMore(where());
      requestAnimationFrame(() => setHidden(outside()));
    };
    again.current = run;
    run(true);
  }, [keyOf, count]);
  useEffect(() => {
    const sc = scroll.current;
    if (!sc) return;
    const go = () => again.current();
    const stage = sc.closest(".stg");
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(go);
    ro?.observe(sc.parentElement?.parentElement ?? sc);
    stage?.addEventListener("sg:room", go);
    window.addEventListener("resize", go);
    void document.fonts?.ready.then(() => again.current(true));
    return () => {
      ro?.disconnect();
      stage?.removeEventListener("sg:room", go);
      window.removeEventListener("resize", go);
    };
  }, []);
  const onScroll = () => {
    setMore(where());
    setHidden(outside());
  };
  // the bar: one row further down; at the end, back to the first row
  const scrollOn = () => {
    const sc = scroll.current;
    if (!sc) return;
    const card = grid.current?.firstElementChild as HTMLElement | null;
    const gap = grid.current ? parseFloat(getComputedStyle(grid.current).rowGap) || 0 : 0;
    const behavior = reduced ? "auto" : "smooth";
    if (where() === "up") sc.scrollTo({ top: 0, behavior });
    else sc.scrollBy({ top: (card?.offsetHeight ?? 120) + gap, behavior });
  };

  const mark = (o: Option, quiet: boolean) => {
    const g = quiet ? (o.glyph ?? "unknown") : (o.glyph ?? glyphFor(o.code));
    const neutral = g === "none" || g === "other" || g === "unknown";
    // in a set with pictures only the neutral marks keep their glyph; any other card shows its first letter
    if (!neutral && (mixed || g === "dot"))
      return (
        <span className="sg-tok" data-glyph="letter" aria-hidden="true">
          <b>{initialOf(o.label, lang)}</b>
        </span>
      );
    return (
      <span className="sg-tok" data-glyph={g} aria-hidden="true">
        <Glyph name={g} />
      </span>
    );
  };
  const picture = (icon: string) => {
    const f = fitPicture(ICON_BOX[icon], fit.ratio);
    const style = {
      "--ps": f.scale,
      "--pdx": `${f.dx}%`,
      "--pdy": `${f.dy}%`,
    } as CSSProperties;
    return (
      <span className="sg-pic" style={style}>
        {moving && iconClip(icon) ? (
          <span className="sg-gl sg-gl--obj sg-clip" data-icon={icon} data-after={iconClip(icon)!.after ? "" : undefined}>
            {/* eslint-disable-next-line @next/next/no-img-element -- a bundled icon, decorative (the label names the tile) */}
            <img className="sg-still" src={iconSrc(icon)} alt="" width={128} height={128} draggable={false} decoding="async" />
            {iconClip(icon)!.after ? (
              // eslint-disable-next-line @next/next/no-img-element -- the selected tile keeps the clip's last frame
              <img className="sg-still sg-after" src={iconSrc(iconClip(icon)!.after!)} alt="" width={128} height={128} draggable={false} decoding="async" />
            ) : null}
            <video muted playsInline preload="auto" disablePictureInPicture aria-hidden="true" tabIndex={-1}>
              <source src={clipSrc(icon, "webm")} type='video/webm; codecs="vp9"' />
              <source src={clipSrc(icon, "mp4")} type="video/mp4" />
            </video>
          </span>
        ) : (
          // eslint-disable-next-line @next/next/no-img-element -- a bundled icon, decorative (the label names the tile)
          <img className="sg-gl sg-gl--obj" src={iconSrc(icon)} alt="" width={128} height={128} draggable={false} decoding="async" data-icon={icon} />
        )}
      </span>
    );
  };
  const card = (o: Option, n: number, icon: string | null, quiet: boolean) => (
    <button
      key={o.code}
      type="button"
      className={quiet ? "sg-opt sg-opt--quiet" : "sg-opt"}
      style={i(n)}
      aria-pressed={pendingCode !== null && !quiet ? pendingCode === o.code : picked.includes(o.code)}
      disabled={disabled}
      onClick={(e) => (quiet ? (drop(), onPick(o)) : pick(o, e.currentTarget, icon))}
    >
      <span className="sg-well">{icon ? picture(icon) : mark(o, quiet)}</span>
      <span className="sg-lb">
        {o.label}
        {o.note ? (
          <>
            {" "}
            <span className="sg-sub">{o.note}</span>
          </>
        ) : null}
      </span>
      <CheckBadge />
    </button>
  );
  // the box around the grid scrolls (tiles.css): a grid that scrolled itself would squeeze its equal rows
  return (
    <>
      <div className="sg-optwrap" data-more={more ?? undefined}>
        <div className="sg-scroll" ref={scroll} onScroll={onScroll} data-scrolls={fit.box !== null ? "" : undefined}>
          <div
            ref={grid}
            className="sg-grid"
            role="group"
            aria-label={label}
            data-n={count}
            data-cols={fit.cols}
            data-many={count >= 7 ? "" : undefined}
            data-pics={mixed ? "" : undefined}
            data-motion={moving ? "" : undefined}
            data-break={fit.brk ? "" : undefined}
            style={{ "--cols": fit.cols, "--lbs": fit.lbs, "--pf": fit.pf } as CSSProperties}
            onAnimationEnd={() => setHidden(outside())}
          >
            {/* «Bilmiyorum» (the quiet cards) always in the first row, at its end (owner decision 2026-12-26, hotfix
                H2): never behind the bar. The options keep their order around it. */}
            {(() => {
              const lead = quietLead(options.length, exclusive.length, fit.cols);
              return [
                ...options.slice(0, lead).map((o, n) => card(o, n, pics[n] ?? null, false)),
                ...exclusive.map((o, n) => card(o, lead + n, null, true)),
                ...options.slice(lead).map((o, n) => card(o, lead + exclusive.length + n, pics[lead + n] ?? null, false)),
              ];
            })()}
          </div>
        </div>
        {/* more below: a labelled bar of its own under the box of whole rows (never over a card, no card cut); it
            scrolls one row on, and at the end back to the first; the cards themselves scroll by touch too */}
        {fit.box !== null ? (
          <button type="button" className="sg-more" data-dir={more ?? "down"} onClick={scrollOn} tabIndex={-1} aria-hidden="true">
            <span>{hidden > 0 ? t.chat.moreCount(hidden) : t.chat.more}</span>
            <Ico name="down" />
          </button>
        ) : null}
      </div>
      {typing || trailing ? (
        <div className="sg-row sg-optfoot" ref={foot}>
          {typing ? (
            <Key kind="quiet" n={count} onClick={typing.onClick} disabled={disabled}>
              <Ico name="kbd" />
              {typing.label}
            </Key>
          ) : null}
          {trailing}
        </div>
      ) : null}
    </>
  );
}

interface Fit {
  cols: number;
  /** The picture area's free width (less the check's corner) over its height, for `fitPicture`. */
  ratio: number;
  /** The scrolling box's height, when not every row fits. */
  box: number | null;
  /** A word longer than the card even at the smaller names: it may break. */
  brk: boolean;
  /** The names' scale (1, or a little smaller where a name would take a third line). */
  lbs: number;
  /** The picture area's share of its height (`--pf`): below 1 only where the pictures give way so every card fits. */
  pf: number;
}

/** The smallest the names of one question are set (a name that would take a third line at 1). */
const MIN_LBS = 0.88;

/**
 * Applies optionFit.ts in the page (before paint): the columns from the grid's width and the screen, the names
 * kept to two lines, and the box: every row when they fit in the room the stage gives the cards (`--opt-room`,
 * useStageLayout.ts) less the row of keys under them, the pictures giving way first (`--pf`, at most to
 * `pictureFloor`), else whole rows only and the bar. Null when nothing changed
 * since `since` (the same cards, width and room).
 */
function measureFit(sc: HTMLDivElement | null, g: HTMLDivElement | null, foot: HTMLDivElement | null, p: { count: number; key: string }, since: string | null, prev: string = ""): { fit: Fit; more: boolean; stamp: string } | null {
  if (!sc || !g || typeof window === "undefined") return null;
  const landscape = window.matchMedia?.("(min-aspect-ratio: 1/1)").matches ?? window.innerWidth >= window.innerHeight;
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
  const own = getComputedStyle(sc);
  const tz = parseFloat(own.getPropertyValue("--tz")) || 1;
  const given = parseFloat(own.getPropertyValue("--opt-room"));
  const room = Number.isFinite(given) && given > 0 ? given : window.innerHeight * 0.5;
  // the room a question of the reference height leaves (useStageLayout.ts): the screen's one card comes from it
  const givenRef = parseFloat(own.getPropertyValue("--opt-ref"));
  const ref = Number.isFinite(givenRef) && givenRef > 0 ? givenRef : room;
  const width = Math.round(g.clientWidth);
  const steps = [0, 1, 2].map((n) => `${own.getPropertyValue(`--opt-ref${n}`)}:${own.getPropertyValue(`--opt-free${n}`)}`).join(",");
  const stamp = `${p.key}/${landscape}/${width}/${Math.round(room)}/${Math.round(ref)}/${steps}`;
  if (stamp === since) return null;
  // the same question measured again (the stage's room changed): the rows the patient scrolled to stay in
  // view; lifting the height limit to measure would clamp the box back to its first row
  const keep = prev.startsWith(`${p.key}/`) ? sc.scrollTop : 0;
  g.dataset.fit = "";
  sc.style.maxHeight = "none";
  const cols = columnsFor(landscape, g.clientWidth, rem, tz);
  g.style.setProperty("--cols", String(cols));
  // the names: at most two lines; a longer one sets this question's names a little smaller, never cut
  const labels = [...g.querySelectorAll<HTMLElement>(".sg-lb")];
  // the lines of the name itself (its text's height: the box keeps two lines' room at the full size, tiles.css)
  const lines = (lb: HTMLElement) => {
    const lh = parseFloat(getComputedStyle(lb).lineHeight) || 20;
    const sub = lb.querySelector<HTMLElement>(".sg-sub")?.offsetHeight ?? 0;
    const text = document.createRange();
    text.selectNodeContents(lb);
    const h = typeof text.getBoundingClientRect === "function" ? text.getBoundingClientRect().height : lb.offsetHeight;
    return Math.round((h - sub) / lh);
  };
  const wide = (lb: HTMLElement) => lb.scrollWidth > lb.clientWidth + 1;
  const setLbs = (v: number) => g.style.setProperty("--lbs", String(v));
  let lbs = 1;
  setLbs(1);
  while (lbs > MIN_LBS + 1e-6 && labels.some((lb) => lines(lb) > 2 || wide(lb))) {
    lbs = Math.round((lbs - 0.04) * 100) / 100;
    setLbs(lbs);
  }
  const brk = labels.some(wide);
  // the screen's card (below), then, for a question longer than the reference, four answers or fewer still all
  // shown (the pictures give way further, pictureFloor); else whole rows only, with the bar
  const gap = parseFloat(getComputedStyle(g).rowGap) || 0;
  const pad = (parseFloat(own.paddingTop) || 0) + (parseFloat(own.paddingBottom) || 0);
  const inner = sc.parentElement?.parentElement;
  const dockGap = inner ? parseFloat(getComputedStyle(inner).rowGap) || 0 : 0;
  const keys = foot ? foot.offsetHeight + dockGap : 0;
  const avail = room - keys - pad;
  // the bar under the box (tiles.css .sg-more: its height and its gap)
  const bar = 2.75 * rem * tz + 0.5 * rem;
  const first = () => g.firstElementChild as HTMLElement | null;
  const wellOf = () => g.querySelector<HTMLElement>(".sg-well");
  const cardAt = (v: number) => {
    g.style.setProperty("--pf", String(v));
    return { all: g.offsetHeight, card: first()?.offsetHeight ?? 0 };
  };
  let at = cardAt(1);
  const well1 = wellOf()?.offsetHeight ?? 0;
  const minWell = 3 * rem; // tiles.css .sg-well min-height
  // The picture area this step can have, and every larger step: four answers (sizedRows) in that step's reference
  // room (useStageLayout.ts --opt-ref0..2), the area never taller than wide nor taller than designed. The cards'
  // own measures at this step give the others: the names' room and the keys grow with the step's text factor, the
  // columns come from columnsFor. A larger step never shows a smaller picture (stepWells): the normal step comes
  // down to what the larger ones can match, and a larger one asks her figure to give way first (--opt-give).
  const s = Math.max(0, STEP_TZ.findIndex((z) => Math.abs(z - tz) < 0.01));
  const px = (v: string) => parseFloat(own.getPropertyValue(v));
  const colGap = parseFloat(getComputedStyle(g).columnGap) || 0;
  const gridW = g.clientWidth;
  const nameRoom = (z: number) => 1.0625 * z * rem * 1.06 * 1.12 * 1.2 * 2; // tiles.css .sg-lb min-height
  const keyRoom = (z: number) => Math.max(3.5, 3 * z) * rem; // tiles.css .sg-optfoot keys
  const overhead = at.card - well1;
  const refAt = (t: number) => {
    const r = px(`--opt-ref${t}`);
    return Number.isFinite(r) && r > 0 ? r : t === s ? ref : NaN;
  };
  const free = (t: number) => Math.max(0, px(`--opt-free${t}`) || 0);
  const wellAt = (t: number, give: number) => {
    const z = STEP_TZ[t]!;
    const r = refAt(t);
    const c = columnsFor(landscape, gridW, rem, z);
    const rowsT = sizedRows(c);
    const wide = (gridW - (c - 1) * colGap) / c - 1.2 * rem;
    const designed = (well1 / PICTURE_STEP[s]!) * PICTURE_STEP[t]!;
    if (!Number.isFinite(r)) return Math.min(wide, designed);
    const avail = r + give - (keys - keyRoom(tz) + keyRoom(z)) - pad;
    const cap = cardCap(avail, gap, rowsT, rowsT === 1 ? (2.75 * z + 0.5) * rem : 0) - (overhead - nameRoom(tz) + nameRoom(z));
    return Math.min(cap, wide, designed);
  };
  // another step's area is foreseen from this one's measures: a few pixels kept in hand for its rounding, below
  // for a larger step and more the further it is (so a step stays under every larger one however each foresees
  // the others), above for a smaller one (this one stays over it)
  const all = STEP_TZ.map((_, t) => t);
  const hand = (t: number) => (t > s ? -3 - 3 * (t - s) : t < s ? 4 : 0);
  const wells = stepWells(
    all.map((t) => wellAt(t, 0) + hand(t)),
    all.map((t) => wellAt(t, free(t)) + hand(t)),
  );
  const want = wells[s]!;
  // what her figure gives at this step: just enough for the rows to reach the step's picture
  const short = want - wellAt(s, 0);
  const giveNow = short > 0.5 ? Math.min(free(s), Math.ceil(short * sizedRows(cols))) : 0;
  const stage = sc.closest<HTMLElement>(".stg");
  if (stage && Math.round(parseFloat(stage.style.getPropertyValue("--opt-give")) || 0) !== giveNow) {
    stage.style.setProperty("--opt-give", `${giveNow}px`);
    stage.dispatchEvent(new Event("sg:give"));
  }
  let pf = well1 > 0 ? Math.max(Math.min(1, minWell / well1), Math.min(1, Math.floor((want / well1) * 2000) / 2000)) : 1;
  at = cardAt(pf);
  const rows = Math.ceil(p.count / Math.max(1, cols));
  if (at.all > avail + 1 && at.card > 0 && pictureFloor(p.count) < 1) {
    // a question longer than the reference: its rows still all show (four answers or fewer)
    const need = (avail - (rows - 1) * gap) / Math.max(1, rows);
    pf = Math.min(pf, pictureShare(at.card, wellOf()?.offsetHeight ?? 0, need, 0, minWell) * pf);
    pf = Math.max(pf, pictureFloor(p.count));
    at = cardAt(pf);
  }
  // the picture's free width: the area less the check's corner at each side
  const well = g.querySelector<HTMLElement>(".sg-well");
  const ratio = well && well.clientHeight > 0 ? Math.round(((well.clientWidth - 2.5 * rem) / well.clientHeight) * 100) / 100 : 1.6;
  let box: number | null = null;
  if (at.all > avail + 1 && at.card > 0) box = rowsBox(wholeRows(avail - bar, at.card, gap), at.card, gap, pad);
  delete g.dataset.fit;
  sc.style.maxHeight = box === null ? "none" : `${box}px`;
  if (keep > 0) sc.scrollTop = keep;
  const more = sc.scrollHeight > sc.clientHeight + 4 && sc.scrollTop + sc.clientHeight < sc.scrollHeight - 4;
  return { fit: { cols, ratio, box, brk, lbs, pf }, more, stamp };
}

/** The live voice meter of the listening bar: the level, whether a voice is heard, and the quality dot. */
export interface VoiceMeter {
  /** 0..1, the microphone's level now. */
  level: number;
  /** The voice activity detector hears speech (lib/vad.ts): the bars follow the voice, "Dinliyorum…". */
  speech: boolean;
  /** The last utterance's verdict (the server's, else the booth's own), or null before the first one. */
  quality: "good" | "poor" | null;
  /** Names the meter and the dot for assistive technology. */
  label: string;
  qualityLabel: string;
}

/** Each bar's share of the level (a voice rises in the middle first), seven rounded bars. */
const BAR_SHAPE = [0.45, 0.7, 0.9, 1, 0.9, 0.7, 0.45] as const;

/**
 * How well the last answer was heard (#473): a round mark that differs by shape as well as by colour (a tick
 * for good, an exclamation for poor), named for assistive technology with the signed words of the meter.
 * Nothing before the first answer.
 */
export function QualityMark({ q, label, className = "" }: { q: "good" | "poor" | null; label: string; className?: string }) {
  if (!q) return null;
  return (
    <i className={`sg-qmark ${className}`} data-q={q} role="img" aria-label={label}>
      <svg viewBox="0 0 20 20" aria-hidden="true" focusable="false">
        <circle cx="10" cy="10" r="9" />
        {q === "good" ? <path d="m6 10.4 2.7 2.7L14.2 7.4" /> : <path d="M10 5.6v5.4M10 14.3v.1" />}
      </svg>
    </i>
  );
}

/** How long the reason for the «!» mark stays in view on its own after it appears or changes. */
export const MIC_REASON_MS = 6000;
/** v1.0.1 (owner, demo bundle 12: "far too often"): the same reason opens on its own at most once in this
 * long; a tap on the mark still shows it at any time. */
export const MIC_REASON_GAP_MS = 60_000;
/** When each reason last opened on its own (the page's life: a booth runs one visit at a time). */
const reasonShownAt = new Map<string, number>();

/**
 * The reason's open state: it opens on its own when it appears or changes (MIC_REASON_MS), at most once per
 * MIC_REASON_GAP_MS for the same reason, and only while its slot is `free` (v1.0.1: the reason has its own
 * lane, the island's, and waits while the island is out); a tap toggles it.
 */
export function useMicReason(reason: string | null, free = true): { open: boolean; toggle: () => void } {
  const [open, setOpen] = useState(false);
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (!reason || !free) {
      setOpen(false);
      return;
    }
    const now = Date.now();
    if (now - (reasonShownAt.get(reason) ?? -Infinity) < MIC_REASON_GAP_MS) return;
    reasonShownAt.set(reason, now);
    setOpen(true);
    const id = setTimeout(() => setOpen(false), MIC_REASON_MS);
    return () => clearTimeout(id);
  }, [reason, free]);
  /* eslint-enable react-hooks/set-state-in-effect */
  return { open: open && !!reason, toggle: () => setOpen((x) => !x) };
}

/** The reason, in its own lane (the island's, under the top row: stage.css `.sg-qmark-tip--lane`). */
export function MicReasonTip({ reason, open }: { reason: string | null; open: boolean }) {
  const el = useRef<HTMLSpanElement>(null);
  const shown = open && !!reason;
  // While it stands in the lane, her words step down under it exactly as for the island (notch.css `data-tip`).
  useLayoutEffect(() => {
    const stage = el.current?.closest<HTMLElement>(".stg");
    if (!shown || !stage) return;
    stage.setAttribute("data-tip", "");
    return () => stage.removeAttribute("data-tip");
  }, [shown]);
  if (!shown) return null;
  return (
    <span ref={el} className="sg-qmark-tip sg-qmark-tip--lane" role="status" data-testid="mic-reason">
      {reason}
    </span>
  );
}

/**
 * The microphone's mark (owner request 2026-12-24): good, a quiet check; poor, the «!» never without its
 * reason. The reason shows when it appears or changes (MIC_REASON_MS, rate-limited), and again on a tap of the
 * mark (a 44 px target over the small dot); the mark is named by its reason for a screen reader. With `tip`
 * (v1.0.1) its open state is the caller's and the reason stands in its own lane (MicReasonTip), never at the mark.
 */
export function MicMark({
  q,
  goodLabel,
  reason,
  className = "",
  tip,
}: {
  q: "good" | "poor" | null;
  goodLabel: string;
  reason: string | null;
  className?: string;
  tip?: { open: boolean; toggle: () => void };
}) {
  const own = useMicReason(tip ? null : reason);
  const { open, toggle } = tip ?? own;
  if (!q) return null;
  if (q === "good" || !reason) return <QualityMark className={className} q={q} label={goodLabel} />;
  return (
    <>
      <button type="button" className={`sg-qmark sg-qmark--tap ${className}`} data-q="poor" data-testid="mic-mark" aria-label={reason} aria-expanded={open} title={reason} onClick={toggle}>
        <svg viewBox="0 0 20 20" aria-hidden="true" focusable="false">
          <circle cx="10" cy="10" r="9" />
          <path d="M10 5.6v5.4M10 14.3v.1" />
        </svg>
      </button>
      {open && !tip ? (
        <span className="sg-qmark-tip" role="status" data-testid="mic-reason">
          {reason}
        </span>
      ) : null}
    </>
  );
}

/**
 * The patient has the floor: "Dinliyorum" with its live level (#473): seven rounded bars in a soft pill, in
 * the stage's accent while a voice is heard (ink at rest), rising with the microphone (the stage's own --lv,
 * by transform: 60 fps on the kiosk). The word gets its ellipsis only while a voice is heard; the mark says
 * how well the last answer was heard; the label is the distance hint when there is one. It takes the old
 * row's place and size exactly, so nothing on the stage moves.
 */
export function Listening({ label, live, meter }: { label: string; live: boolean; meter?: VoiceMeter }) {
  const gain = meter && live ? (meter.speech ? 0.35 + 0.65 * Math.min(1, meter.level * 2.2) : 0.3) : 1;
  return (
    <div className="sg-live sg-grow" role="status" data-live={live || undefined} data-speech={(live && meter?.speech) || undefined}>
      <span className="sg-live__t">{label}</span>
      <span className="sg-bars" aria-hidden="true" data-testid="voice-meter">
        {BAR_SHAPE.map((k, n) => (
          <i key={n} style={{ "--k": live ? k * gain : 0 } as CSSProperties} />
        ))}
      </span>
      {meter && live ? <QualityMark q={meter.quality} label={meter.qualityLabel} /> : null}
    </div>
  );
}

const OSK: Record<Lang, readonly string[]> = {
  tr: ["1234567890", "qwertyuıopğü", "asdfghjklşi", "zxcvbnmöç"],
  en: ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"],
  ru: ["1234567890", "йцукенгшщзхъ", "фывапролджэ", "ячсмитьбю"],
  ar: ["١٢٣٤٥٦٧٨٩٠", "ضصثقفغعهخحجد", "شسيبلاتنمكط", "ئءؤرىةوزظ"],
};

/**
 * The on-screen keyboard of the kiosk (it has no hardware keys): one even sheet of flat, generous keys in
 * the session language, with the accent on nothing but the send key above it.
 */
export function Keyboard({ lang, onKey, onBackspace }: { lang: Lang; onKey: (ch: string) => void; onBackspace: () => void }) {
  const { t } = useI18n();
  const k = t.stage.keyboard;
  const [up, setUp] = useState(false);
  const rows = OSK[lang];
  const press = (ch: string) => {
    onKey(up ? ch.toLocaleUpperCase(lang) : ch);
    setUp(false);
  };
  return (
    <div className={up ? "sg-osk is-up" : "sg-osk"} role="group" aria-label={k.label} lang={lang}>
      {rows.map((row, j) => (
        <div className="r" key={j}>
          {j === 3 ? (
            <button type="button" className="sg-key sg-key--quiet w2" data-shift aria-label={k.shift} aria-pressed={up} onClick={() => setUp((u) => !u)}>
              <Ico name="up" />
            </button>
          ) : null}
          {[...row].map((ch) => (
            <button key={ch} type="button" className="sg-key" data-k={ch} onClick={() => press(ch)}>
              {ch}
            </button>
          ))}
          {j === 3 ? (
            <button type="button" className="sg-key sg-key--quiet w2" aria-label={k.backspace} onClick={onBackspace}>
              <Ico name="del" />
            </button>
          ) : null}
        </div>
      ))}
      <div className="r">
        <button type="button" className="sg-key sg-key--quiet w2" data-k="," onClick={() => onKey(",")}>
          ,
        </button>
        <button type="button" className="sg-key sp" aria-label={k.space} onClick={() => onKey(" ")} />
        <button type="button" className="sg-key sg-key--quiet w2" data-k="." onClick={() => onKey(".")}>
          .
        </button>
      </div>
    </div>
  );
}

/**
 * Typing: a microphone key (back to voice), the field and the one accent key that sends; Enter sends too.
 * With `osk` the same sheet carries the on-screen keyboard and the device's own keyboard stays closed.
 */
export function TypeTray({
  value,
  onChange,
  onSend,
  onVoice,
  osk,
  lang,
  busy,
  focusKey,
  sendLabel,
  voiceLabel,
  autoFocus = true,
  onFieldTap,
  review,
}: {
  value: string;
  onChange: (v: string) => void;
  onSend: () => void;
  /** Back to answering by voice; absent without voice consent. */
  onVoice?: () => void;
  osk: boolean;
  lang: Lang;
  busy?: boolean;
  /** Bumped to put the caret in the field (the patient asked to type). */
  focusKey?: number;
  /** The send and microphone keys' names when the field holds what was heard (RB-67). */
  sendLabel?: string;
  voiceLabel?: string;
  /** #429: false where the field stands under the options: no keyboard comes up until the field is touched. */
  autoFocus?: boolean;
  /** The patient touched the field (to type in it). */
  onFieldTap?: () => void;
  /** Owner request 2026-12-24: what was heard is shown, not edited: no field, no keyboard, the focus on this
   * key; only a tap on it opens the field (with the caret at the words' end). */
  review?: { label: string; onEdit: () => void };
}) {
  const { t } = useI18n();
  const s = t.stage;
  const own = useRef<HTMLInputElement | null>(null);
  const edit = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    if (review) {
      edit.current?.focus({ preventScroll: true });
      return;
    }
    const el = own.current;
    if (!el || !autoFocus) return;
    el.focus({ preventScroll: true });
    // Words already in the field (a correction): the caret goes to their end.
    const end = el.value.length;
    el.setSelectionRange(end, end);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- focus on a new key only
  }, [focusKey]);
  if (review)
    return (
      <div className="sg-row sg-held">
        {onVoice ? (
          <button type="button" className="sg-key sg-key--quiet sg-key--sq" aria-label={voiceLabel ?? s.speakAnswer} onClick={onVoice}>
            <KeyGlass />
            <Ico name="mic" />
          </button>
        ) : null}
        <p className="sg-field sg-field--held" data-testid="held-words">
          {value}
        </p>
        <button ref={edit} type="button" className="sg-key sg-key--quiet sg-held__edit" data-testid="held-edit" onClick={review.onEdit}>
          <KeyGlass />
          {review.label}
        </button>
        <button type="button" className="sg-key sg-key--pri sg-key--sq" aria-label={sendLabel ?? s.send} disabled={busy || !value.trim()} onClick={onSend}>
          <KeyGlass />
          <Ico name="up" />
        </button>
      </div>
    );
  return (
    <>
      <div className="sg-row">
        {onVoice ? (
          <button type="button" className="sg-key sg-key--quiet sg-key--sq" aria-label={voiceLabel ?? s.speakAnswer} onClick={onVoice}>
            <KeyGlass />
            <Ico name="mic" />
          </button>
        ) : null}
        <input
          ref={own}
          className="sg-field"
          type="text"
          value={value}
          aria-label={s.field}
          placeholder={s.fieldHint}
          autoComplete="off"
          inputMode={osk ? "none" : undefined}
          onPointerDown={onFieldTap}
          enterKeyHint="send"
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing && e.keyCode !== 229) {
              e.preventDefault();
              onSend();
            }
          }}
        />
        <button type="button" className="sg-key sg-key--pri sg-key--sq" aria-label={sendLabel ?? s.send} disabled={busy || !value.trim()} onClick={onSend}>
          <KeyGlass />
          <Ico name="up" />
        </button>
      </div>
      {osk ? (
        <Keyboard
          lang={lang}
          onKey={(ch) => {
            // A sentence starts with a capital, as a phone keyboard would do.
            onChange(value + (value ? ch : ch.toLocaleUpperCase(lang)));
            own.current?.focus({ preventScroll: true });
          }}
          onBackspace={() => onChange([...value].slice(0, -1).join(""))}
        />
      ) : null}
    </>
  );
}

/**
 * The T.C. keypad: flat keys on the page (no glass: there is nothing behind it to bend). A physical
 * keyboard works too (walkthrough item 9, for staff testing and accessibility): digits (the number row or
 * the numpad), Backspace erases, Enter sends. Enter on a focused key presses that key, as a button does.
 */
export function Keypad({ onDigit, onErase, onGo, canGo, busy }: { onDigit: (d: string) => void; onErase: () => void; onGo: () => void; canGo: boolean; busy?: boolean }) {
  const { t } = useI18n();
  const o = t.stage.onboarding;
  const live = useRef({ onDigit, onErase, onGo, canGo, busy });
  useEffect(() => {
    live.current = { onDigit, onErase, onGo, canGo, busy };
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.isComposing || e.altKey || e.ctrlKey || e.metaKey) return;
      const el = e.target instanceof HTMLElement ? e.target : null;
      // Another field or an open dialog owns the keys.
      if (el?.closest("input, textarea, select, [contenteditable='true'], dialog[open]")) return;
      const k = live.current;
      if (/^[0-9]$/.test(e.key)) k.onDigit(e.key);
      else if (e.key === "Backspace") k.onErase();
      else if (e.key === "Enter" && !el?.closest("button")) {
        if (k.canGo && !k.busy) k.onGo();
      } else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  // A tap or click never leaves the focus on a key: Enter on a physical keyboard then looks the number up,
  // rather than pressing the key last tapped (#429, verifier F2). Tab still reaches every key.
  const keepFocus = (e: React.MouseEvent) => e.preventDefault();
  return (
    <>
      {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d, n) => (
        <button key={d} type="button" onMouseDown={keepFocus} className="sg-key" style={i(n)} onClick={() => onDigit(d)}>
          <KeyGlass />
          {d}
        </button>
      ))}
      <button type="button" onMouseDown={keepFocus} className="sg-key sg-key--quiet" style={i(9)} aria-label={o.erase} onClick={onErase}>
        <KeyGlass />
        <Ico name="del" />
      </button>
      <button type="button" onMouseDown={keepFocus} className="sg-key" style={i(10)} onClick={() => onDigit("0")}>
        <KeyGlass />
        0
      </button>
      <button type="button" onMouseDown={keepFocus} className="sg-key sg-key--pri" style={i(11)} aria-label={o.go} disabled={!canGo || busy} onClick={onGo}>
        <KeyGlass />
        <Ico name="go" />
      </button>
    </>
  );
}

/** A plain key of the tray. */
export function Key({ kind, n = 0, grow, sq, wrap, children, ...rest }: { kind?: "pri" | "quiet"; n?: number; grow?: boolean; /** A square key that holds one icon. */ sq?: boolean; /** A long label may wrap. */ wrap?: boolean; children: ReactNode } & Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "className" | "style">) {
  const cls = ["sg-key", kind ? `sg-key--${kind}` : "", grow ? "sg-grow" : "", sq ? "sg-key--sq" : ""].filter(Boolean).join(" ");
  return (
    <button type="button" className={cls} style={wrap ? { ...i(n), whiteSpace: "normal" } : i(n)} {...rest}>
      <KeyGlass />
      {children}
    </button>
  );
}
