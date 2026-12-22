"use client";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import type { Lang } from "@/i18n";
import { useIconLevel, useTextLevel } from "@/lib/textSize";
import { CheckBadge, Glyph, Ico, glyphFor } from "./icons";
import { ICON_BOX } from "./iconBoxes";
import { MARK_RATIOS, PICTURE_RATIOS, SCROLL_RATIO, columnChoices, fitPicture, initialOf, keyboardInGrid, scrollBox } from "./optionFit";
import { motionFor, playMotion } from "./iconMotion";
import { CLIP_MS, clipSrc, iconClip } from "./iconClips";
import { iconSrc, optionIcon } from "./optionIcons";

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
        <span className="d">
          <Ico name="check" />
        </span>
        {yes}
      </button>
      <button type="button" className="sg-key sg-no" style={i(1)} data-answer="no" aria-pressed={pressed === "no"} disabled={disabled} onClick={() => onPick("no")}>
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

/**
 * Option cards (the owner's reference cards, RB-68 rounds 9 and 10): every answer of a question is the same
 * card, the picture above and the name below INSIDE it, the whole card the button. One grid holds them all,
 * the "I do not know" answers (`exclusive`) as cards of the same shape with a neutral mark. The grid fits the
 * room it has (optionFit.ts): the largest pictures that let every card show, else more columns, else whole
 * rows that scroll with a peek of the next, a fade and a "more" chevron. A last row one card short takes the
 * keyboard ("Yazarak yanıtla") as its last card, so no row has a hole; otherwise the keyboard stands in the
 * row under the grid with what goes there (`trailing`: Devam, or the listening bar).
 * Chosen = a light accent tint, one accent border inside the card's own edge (the card keeps its size) and a
 * filled check in its top end corner.
 */
export function Options({
  options,
  exclusive = [],
  picked,
  disabled,
  onPick,
  label,
  animate = false,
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
  /** The question's item id: a series of pictures (the drinking days, the smoking answers) holds only there. */
  item?: string;
  /** The keyboard: a card in the grid's one hole, else a key in the row under it. */
  typing?: { label: string; onClick: () => void };
  /** What stands in the row under the grid (Devam, the listening bar). */
  trailing?: ReactNode;
}) {
  const { lang } = useI18n();
  const reduced = usePrefersReducedMotion();
  const textLv = useTextLevel();
  const iconLv = useIconLevel();
  // the answer waits for the picture's movement (≤ 400 ms), so a one-choice answer still shows it
  const wait = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => void (wait.current && clearTimeout(wait.current)), []);
  const moving = animate && !reduced;
  const pick = (o: Option, tile: HTMLElement, icon: string | null) => {
    const pic = icon ? tile.querySelector<HTMLElement>(".sg-gl--obj") : null;
    if (!moving || !pic || !icon) return onPick(o);
    if (wait.current) return; // one movement at a time; a second tap while it runs is the same tap
    const video = pic.querySelector("video");
    const selected = tile.getAttribute("aria-pressed") === "true";
    let ms: number;
    if (video && !(selected && iconClip(icon)?.after)) {
      // the tap clip (iconClips.ts): over the still, from its first frame, gone when it ends on the still again
      video.currentTime = 0;
      pic.dataset.anim = "clip";
      void video.play()?.catch(() => undefined);
      // a clip that ends on its own still hides when done; one that ends elsewhere stays on its last frame
      video.onended = iconClip(icon)?.after ? null : () => delete pic.dataset.anim;
      ms = CLIP_MS;
    } else if (video) {
      delete pic.dataset.anim;
      ms = 120; // deselecting a clip that ends elsewhere: the selected after-frame crossfades back to the still
    } else {
      ms = playMotion(pic, motionFor(o.code, icon));
    }
    wait.current = setTimeout(() => {
      wait.current = null;
      onPick(o);
    }, ms);
  };
  // An object picture where the code has an honest one (optionIcons.ts); a set that shows any picture gives
  // its other cards a neutral mark at the same optical size: "none", "other", "I do not know", else the
  // name's first letter (never a tiny dot that reads as a missing picture).
  const pics = options.map((o) => (o.glyph ? null : optionIcon(o.code, item)));
  const mixed = pics.some(Boolean);
  const count = options.length + exclusive.length;

  // ── the fit (optionFit.ts), measured in the page before paint ──
  const scroll = useRef<HTMLDivElement | null>(null);
  const grid = useRef<HTMLDivElement | null>(null);
  const [fit, setFit] = useState<Fit>(() => ({
    cols: columnChoices(count, false)[0] ?? 2,
    ratio: mixed ? PICTURE_RATIOS[0] : MARK_RATIOS[0],
    box: null,
    brk: false,
    lbs: 1,
  }));
  const [more, setMore] = useState(false);
  const last = useRef("");
  const hasTyping = !!typing;
  const hasTrailing = !!trailing;
  const keyOf = [options.map((o) => o.code + o.label).join("|"), exclusive.length, hasTyping, hasTrailing, textLv, iconLv, mixed].join("/");
  const again = useRef<(force?: boolean) => void>(() => undefined);
  useLayoutEffect(() => {
    const run = (force = false) => {
      const r = measureFit(scroll.current, grid.current, { count, mixed, typing: hasTyping, trailing: hasTrailing, key: keyOf }, force ? null : last.current);
      if (!r) return;
      last.current = r.stamp;
      setFit((f) => (f.cols === r.fit.cols && f.ratio === r.fit.ratio && f.box === r.fit.box && f.brk === r.fit.brk && f.lbs === r.fit.lbs ? f : r.fit));
      setMore(r.more);
    };
    again.current = run;
    run(true);
  }, [keyOf, count, mixed, hasTyping, hasTrailing]);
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
    const sc = scroll.current;
    if (sc) setMore(sc.scrollTop + sc.clientHeight < sc.scrollHeight - 4);
  };
  const scrollOn = () => {
    const sc = scroll.current;
    const card = grid.current?.firstElementChild as HTMLElement | null;
    sc?.scrollBy({
      top: (card?.offsetHeight ?? 120) + 8,
      behavior: reduced ? "auto" : "smooth",
    });
  };

  const kbInGrid = keyboardInGrid(count, fit.cols, !!typing);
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
      aria-pressed={picked.includes(o.code)}
      disabled={disabled}
      onClick={(e) => (quiet ? onPick(o) : pick(o, e.currentTarget, icon))}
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
  const kbFooter = typing && !kbInGrid;
  // the box around the grid scrolls (tiles.css): a grid that scrolled itself would squeeze its equal rows
  return (
    <>
      <div className="sg-optwrap" data-more={more ? "" : undefined}>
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
            style={{ "--cols": fit.cols, "--wa": fit.ratio, "--lbs": fit.lbs } as CSSProperties}
          >
            {options.map((o, n) => card(o, n, pics[n] ?? null, false))}
            {exclusive.map((o, n) => card(o, options.length + n, null, true))}
            {typing && kbInGrid ? (
              <button type="button" className="sg-opt sg-opt--kb" style={i(count)} disabled={disabled} onClick={typing.onClick}>
                <span className="sg-well">
                  <span className="sg-tok" data-glyph="kbd" aria-hidden="true">
                    <Ico name="kbd" />
                  </span>
                </span>
                <span className="sg-lb">{typing.label}</span>
              </button>
            ) : null}
          </div>
        </div>
        {/* more below: the peeking row fades, and a chevron in a strip of its own under it (never over a card)
            scrolls one row; the cards themselves scroll by touch too */}
        {fit.box !== null ? (
          <span className="sg-more" aria-hidden="true" onClick={scrollOn}>
            <Ico name="down" />
          </span>
        ) : null}
      </div>
      {kbFooter || trailing ? (
        <div className="sg-row sg-optfoot">
          {kbFooter ? (
            trailing ? (
              <Key kind="quiet" sq n={count} aria-label={typing.label} onClick={typing.onClick}>
                <Ico name="kbd" />
              </Key>
            ) : (
              <Key kind="quiet" n={count} onClick={typing.onClick}>
                <Ico name="kbd" />
                {typing.label}
              </Key>
            )
          ) : null}
          {trailing}
        </div>
      ) : null}
    </>
  );
}

interface Fit {
  cols: number;
  ratio: number;
  /** The scrolling box's height, when not every card fits whole. */
  box: number | null;
  /** A word longer than any column even at the smaller names: it may break. */
  brk: boolean;
  /** The names' scale (1, or a little smaller for a word longer than the widest card). */
  lbs: number;
}

/**
 * Measures the candidates of optionFit.ts in the page (before paint) and keeps the first that fits: every
 * candidate is laid out by setting the grid's columns and picture ratio, its height read and compared with the
 * room the stage gives the cards (`--opt-room`, useStageLayout.ts) less the row of keys under them. Null when
 * nothing changed since `since` (the same cards, width and room).
 */
/** A picture area is never under this (CSS pixels), nor under 3.25 rem: the picture stays a picture, the card a ≥ 48 px target. */
const MIN_WELL = 48;

function measureFit(
  sc: HTMLDivElement | null,
  g: HTMLDivElement | null,
  p: { count: number; mixed: boolean; typing: boolean; trailing: boolean; key: string },
  since: string | null,
): { fit: Fit; more: boolean; stamp: string } | null {
  if (!sc || !g || typeof window === "undefined") return null;
  const landscape = window.matchMedia?.("(min-aspect-ratio: 1/1)").matches ?? window.innerWidth >= window.innerHeight;
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
  const own = getComputedStyle(sc);
  const given = parseFloat(own.getPropertyValue("--opt-room"));
  const base = Number.isFinite(given) && given > 0 ? given : window.innerHeight * 0.5;
  const most = Math.max(base, parseFloat(own.getPropertyValue("--opt-room-max")) || 0);
  let room = base;
  const stamp = `${p.key}/${landscape}/${Math.round(sc.clientWidth)}/${Math.round(base)}/${Math.round(most)}`;
  if (stamp === since) return null;
  const gap = parseFloat(getComputedStyle(sc.parentElement?.parentElement ?? sc).rowGap) || 0;
  const pad = (parseFloat(own.paddingTop) || 0) + (parseFloat(own.paddingBottom) || 0);
  const ratios: readonly number[] = p.mixed ? PICTURE_RATIOS : MARK_RATIOS;
  const set = (cols: number, ratio: number) => {
    g.style.setProperty("--cols", String(cols));
    g.style.setProperty("--wa", String(ratio));
  };
  const words = () => [...g.querySelectorAll<HTMLElement>(".sg-lb")].some((lb) => lb.scrollWidth > lb.clientWidth + 1);
  const minWell = Math.max(MIN_WELL, 3.25 * rem);
  const wellH = () => g.querySelector<HTMLElement>(".sg-well")?.offsetHeight ?? minWell;
  // the keys' row: Devam or the listening bar, or the keyboard when it is not the last card
  const roomFor = (cols: number) => room - (p.trailing || (p.typing && !keyboardInGrid(p.count, cols, p.typing)) ? 3.5 * rem + gap : 0) - pad;
  const choices = columnChoices(p.count, landscape);
  g.dataset.fit = "";
  // a word longer than the widest card at every column count: the names of this question are set a little
  // smaller (never below 0.8), so the word stays whole rather than broken
  const shrinkFor = (cols: number) => {
    set(cols, ratios[0]!);
    const k = Math.min(...[...g.querySelectorAll<HTMLElement>(".sg-lb")].map((lb) => (lb.scrollWidth > 0 ? lb.clientWidth / lb.scrollWidth : 1)));
    return Math.floor(k * 50) / 50 - 0.02;
  };
  const setLbs = (v: number) => g.style.setProperty("--lbs", String(v));
  let lbs = 1;
  setLbs(1);
  if (choices.every((c) => (set(c, ratios[0]!), words()))) {
    lbs = Math.max(0.8, shrinkFor(Math.min(...choices)));
    setLbs(lbs);
  }
  let whole: number | null = null;
  // of the layouts that show every card whole, the one with the largest pictures (the preferred column count on
  // a tie: the first of `choices`)
  const tryWhole = (): Fit | null => {
    let found: Fit | null = null;
    let top = 0;
    for (const cols of choices) {
      set(cols, ratios[0]!);
      if (words()) continue;
      whole ??= cols;
      for (const ratio of ratios) {
        set(cols, ratio);
        const well = wellH();
        if (well < minWell || g.offsetHeight > roomFor(cols) + 1) continue;
        if (well > top + 2) {
          top = well;
          found = { cols, ratio, box: null, brk: false, lbs };
        }
        break;
      }
    }
    return found;
  };
  let fit = tryWhole();
  // none: she stands at her smallest (the room the stage gives at most), before anything else gives
  if (!fit && most > base) {
    room = most;
    fit = tryWhole();
  }
  // still none: a little smaller names (down to 0.85) where that lets a longer word into more columns and every
  // card show, rather than a scrolling grid
  if (!fit && lbs === 1) {
    const k = shrinkFor(Math.max(...choices));
    if (k < 1 && k >= 0.85) {
      lbs = k;
      setLbs(lbs);
      fit = tryWhole();
      if (!fit) {
        lbs = 1;
        setLbs(1);
      }
    }
  }
  if (!fit) {
    // nothing fits whole: whole rows and a peek of the next, under a fade, with the "more" chevron; the column
    // count that shows the most whole cards (the fewer columns, so the larger cards, on a tie)
    const rowGap = parseFloat(getComputedStyle(g).rowGap) || 0;
    // the strip under the box that holds the "more" chevron (tiles.css .sg-more)
    const strip = 2.75 * rem;
    let best: { cols: number; ratio: number; box: number | null; shown: number; well: number } | null = null;
    for (const cols of choices) {
      set(cols, ratios[0]!);
      if (whole !== null && words()) continue;
      // the most whole cards in view; of those, the largest pictures (never a picture area under the minimum)
      for (const ratio of [...(p.mixed ? [SCROLL_RATIO] : []), ...[...ratios].reverse()]) {
        set(cols, ratio);
        const well = wellH();
        if (well < minWell) continue;
        const card = (g.firstElementChild as HTMLElement | null)?.offsetHeight ?? 0;
        const avail = roomFor(cols) + pad - strip;
        const box = card > 0 ? scrollBox(avail, card, rowGap, pad) : null;
        // a box taller than the room (one row and its peek do not fit) only when nothing else does
        const over = box !== null && box > avail + 1;
        const shown = box === null || over ? 0 : cols * Math.max(1, Math.floor((box - pad) / (card + rowGap)));
        const better = !best || shown > best.shown || (shown === best.shown && (shown > 0 ? well > best.well : (box ?? Infinity) < (best.box ?? Infinity)));
        if (better) best = { cols, ratio, box: over ? Math.floor(avail) : box, shown, well };
      }
    }
    const cols = best?.cols ?? choices[0] ?? 2;
    fit = { cols, ratio: best?.ratio ?? ratios[0]!, box: best?.box ?? null, brk: whole === null, lbs };
  }
  delete g.dataset.fit;
  set(fit.cols, fit.ratio);
  sc.style.maxHeight = `${Math.max(48, fit.box ?? roomFor(fit.cols) + pad)}px`;
  const more = sc.scrollHeight > sc.clientHeight + 4 && sc.scrollTop + sc.clientHeight < sc.scrollHeight - 4;
  return { fit, more, stamp };
}

/** The patient has the floor: "Dinliyorum" with level bars in ink (a real minimum height, never a dotted line). */
export function Listening({ label, live }: { label: string; live: boolean }) {
  return (
    <div className="sg-live sg-grow" role="status" data-live={live || undefined}>
      <span>{label}</span>
      <span className="sg-bars" aria-hidden="true">
        {Array.from({ length: 14 }, (_, n) => (
          <i
            key={n}
            style={
              {
                "--k": live ? 0.25 + 0.75 * Math.abs(Math.sin(n * 0.9) * Math.sin(n * 0.37 + 1)) : 0,
              } as CSSProperties
            }
          />
        ))}
      </span>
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
}) {
  const { t } = useI18n();
  const s = t.stage;
  const own = useRef<HTMLInputElement | null>(null);
  useEffect(() => {
    const el = own.current;
    if (!el) return;
    el.focus({ preventScroll: true });
    // Words already in the field (a correction): the caret goes to their end.
    const end = el.value.length;
    el.setSelectionRange(end, end);
  }, [focusKey]);
  return (
    <>
      <div className="sg-row">
        {onVoice ? (
          <button type="button" className="sg-key sg-key--quiet sg-key--sq" aria-label={voiceLabel ?? s.speakAnswer} onClick={onVoice}>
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

/** The T.C. keypad: flat keys on the page (no glass: there is nothing behind it to bend). */
export function Keypad({ onDigit, onErase, onGo, canGo, busy }: { onDigit: (d: string) => void; onErase: () => void; onGo: () => void; canGo: boolean; busy?: boolean }) {
  const { t } = useI18n();
  const o = t.stage.onboarding;
  return (
    <>
      {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d, n) => (
        <button key={d} type="button" className="sg-key" style={i(n)} onClick={() => onDigit(d)}>
          {d}
        </button>
      ))}
      <button type="button" className="sg-key sg-key--quiet" style={i(9)} aria-label={o.erase} onClick={onErase}>
        <Ico name="del" />
      </button>
      <button type="button" className="sg-key" style={i(10)} onClick={() => onDigit("0")}>
        0
      </button>
      <button type="button" className="sg-key sg-key--pri" style={i(11)} aria-label={o.go} disabled={!canGo || busy} onClick={onGo}>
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
      {children}
    </button>
  );
}
