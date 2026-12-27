"use client";
import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";
import { MANIFEST } from "./mascot";
import { captionRoom, crossesBody, crossesHer, figureReserve, placeMascot, wordsFirst, type Box } from "./place";

/** Her figure's height over the answer cards, as a share of the screen's, per size step (RB-68 round 11). */
const FIGURE_SHARE = [0.12, 0.11, 0.1] as const;
/** The text's factor per size step (stage.css --tz). */
const STEP_TZ = [1, 1.15, 1.3] as const;

/** How far the keyboard sheet can give way, in px, at --kbf 1 (stage.css: keys 49.6 → 48 px, the gaps, the padding and the
 *  bottom margin): the measured shortfall is turned into --kbf by this. */
const KB_GIVE = 60;
/** The fit aims for KB_AIM px to spare under her words; the sheet's room is given back only past KB_SLACK px spare: in between it
 *  holds still, so a pixel of text measure (Arabic lines move by one or two between passes) never sets it swinging. */
const KB_AIM = 4;
const KB_SLACK = 10;
/** The longest her words wait for the layout to stand still before they shrink to the room as it is read (C-MED: a room
 *  that never settles, a looping animation or a sheet that keeps resizing, never leaves the question too big for it). */
const KB_WAIT = 500;
/** The most her words shrink in one pass (of --say-fit). */
const KB_STEP = 0.05;
/** Her words' own size aims at KB_FIT_AIM px to spare (not KB_AIM: run 52062082174 settled Arabic 3% under the size that fits). */
const KB_FIT_AIM = 1;
/** Passes in a row that must read the same room and width before her words shrink. */
const KB_SAME = 3;

const union = (a: Box | null, b: Box): Box => (a ? { left: Math.min(a.left, b.left), top: Math.min(a.top, b.top), right: Math.max(a.right, b.right), bottom: Math.max(a.bottom, b.bottom) } : b);

/**
 * Measures the stage and places the character on it (stage/place.ts): the viewport, the header, the
 * character's resting place, her words, and the union outline of whatever covers her now. Nothing is
 * assumed about the size of a tray, a sheet or an answer control: it is measured, and measured again
 * when anything resizes, appears, grows or leaves (ResizeObserver, MutationObserver, the window, the end
 * of a transition), at most once per frame. The result is written as CSS variables on the root; the
 * stylesheet animates her to it with the sheet's own curve (reduced motion: at once).
 */
export function useStageLayout(character: "host" | "colleague", key: string): RefObject<HTMLDivElement | null> {
  const root = useRef<HTMLDivElement | null>(null);
  const who = useRef(character);
  useEffect(() => {
    who.current = character;
  });
  const measure = useRef<() => void>(() => undefined);
  const lastHair = useRef<number | null>(null);
  const lastRoom = useRef<number | null>(null);
  const lastRef = useRef<string | null>(null);
  // HF2-grid (owner 2026-12-26): with the keyboard sheet up on a landscape screen, how far the sheet has given way
  // (0..1, stage.css --kbf) and how far her words have shrunk (--say-fit), so the question is always whole above it.
  const kbf = useRef(0);
  const sayFit = useRef(1);
  // The last size of her words seen not to fit once the layout stood still, with the room and width it was read in:
  // the fit never grows back to it in that same room (so a pixel of text measure cannot swing it), and forgets it
  // when the room grows by a pixel or the width changes.
  const kbFail = useRef<{ fit: number; bare: number; w: number } | null>(null);
  // The room and width the previous pass read, and how many passes in a row read it: her words shrink only when
  // KB_SAME passes agree (the layout stands still; two agreeing mid-move shrank Arabic early in run 52101498158).
  const kbLast = useRef("");
  const kbSame = useRef(0);
  // When her words first lacked room with the sheet given way and the layout still moving (0: they do not).
  const kbShort = useRef(0);

  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const run = () => {
      const view = el.getBoundingClientRect();
      const W = view.width;
      const H = view.height;
      const probe = el.querySelector<HTMLElement>(".sg-rest");
      if (!probe || W === 0 || H === 0) return;
      const box = (n: Element): Box => {
        const r = n.getBoundingClientRect();
        return { left: r.left - view.left, top: r.top - view.top, right: r.right - view.left, bottom: r.bottom - view.top };
      };
      const pr = box(probe);
      const rest = { x: (pr.left + pr.right) / 2, y: pr.top, size: pr.right - pr.left };
      if (rest.size <= 0) return;
      const anchors = MANIFEST.characters[who.current];

      // The controls near her, at the size they are settling to (a morphing tray is taken at its final height).
      const covers: Box[] = [];
      const dock = el.querySelector<HTMLElement>(".sg-dock:not(.is-gone)");
      if (dock) {
        const d = box(dock);
        const inner = dock.querySelector<HTMLElement>(":scope > .sg-in");
        const h = inner?.offsetHeight ?? d.bottom - d.top;
        const w = Math.max(inner?.offsetWidth ?? 0, d.right - d.left);
        covers.push({ left: d.left, right: d.left + w, top: d.bottom - h, bottom: d.bottom });
      }
      for (const sel of [".sg-heard:not(.is-gone)", ".sg-alt:not(.sg-alt--inline)"]) {
        const n = el.querySelector<HTMLElement>(sel);
        if (n && getComputedStyle(n).visibility !== "hidden") covers.push(box(n));
      }
      const sheet = el.dataset.sheet ? el.querySelector<HTMLElement>(".sg-sheet") : null;
      // Owner decision 135: on a short screen she steps aside while the body map is up (stage.css): no room is kept for her.
      const figure = el.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
      const away = !!figure && getComputedStyle(figure).visibility === "hidden";
      // The sheet slides by a transform: its place once open is its layout box.
      const sheetBox: Box | null = sheet ? { left: sheet.offsetLeft, top: sheet.offsetTop, right: sheet.offsetLeft + sheet.offsetWidth, bottom: sheet.offsetTop + sheet.offsetHeight } : null;
      let cover: Box | null = null;
      if (sheetBox && crossesHer(rest, sheetBox.left, sheetBox.right) && sheetBox.top < H) cover = sheetBox;
      // While a sheet is open the tray, the tile and the way out have left (stage.css): only the sheet is there.
      let controls: Box | null = null;
      if (!sheet) for (const c of covers) if (crossesBody(rest, anchors, c.left, c.right) && c.top < H) controls = union(controls, c);

      // Her words: a region down to the nearest thing under them (and her head, when she stands below).
      const say = el.querySelector<HTMLElement>(".sg-say");
      let ceiling = 8;
      // What her words need, the room they have with her under them, and without her.
      let need = 0;
      let room = 0;
      let bare = 0;
      // 3f.2 (owner finding 7, #271): the island (the top row: the progress pill, the tools and the flag) never
      // lies over her video. Her frame starts below it wherever it crosses her, so a clip that frames her face
      // higher than her rest pose (her notepad held up to the screen) is never under it either.
      let frameTop = 0;
      for (const n of el.querySelectorAll<HTMLElement>(".sg-bar, .sg-hist, .sg-top")) {
        const b = box(n);
        if (getComputedStyle(n).visibility === "hidden" || !crossesHer(rest, b.left, b.right)) continue;
        ceiling = Math.max(ceiling, b.bottom + 4);
        frameTop = Math.max(frameTop, b.bottom + 4);
      }
      // the top band alone, before her words: where a question of the reference height starts its room
      const bandCeiling = ceiling;
      if (say) {
        const s0 = box(say);
        const under = crossesHer(rest, s0.left, s0.right);
        let below = H - 12;
        for (const c of sheetBox ? [...covers, sheetBox] : covers) if (c.left < s0.right && c.right > s0.left && c.top > s0.top) below = Math.min(below, c.top);
        // The patient's echoed answer stands above her words, in the same region (walkthrough item 10).
        const echo = say.querySelector<HTMLElement>(".sg-echo");
        const echoH = echo ? echo.offsetHeight + parseFloat(getComputedStyle(echo).marginBottom || "0") : 0;
        room = captionRoom(s0.top + echoH, below, under && !away ? anchors : null);
        bare = under ? captionRoom(s0.top + echoH, below, null) : room;
        const turn = say.querySelector<HTMLElement>(".sg-say__turn");
        need = turn ? turn.scrollHeight : 0;
        // Squeezed under her smallest figure, the words take the room and she leaves (wordsFirst).
        const squeezed = need > room + 1 && bare > room + 1;
        // Typing on a landscape screen she stands in the strip beside her words (stage.css [data-kb]), never under
        // them: their room is the room without her. Read with her, the moment after the tap (her words' column and
        // she still on their way to their places, crossing) cost her words a dozen pixels and sent the fit to its
        // floor for a second (C-VIVA run 52023237563: --say-fit 0.6, a 12 px scroll, then back).
        const kbLand = el.dataset.kb !== undefined && W > H;
        el.style.setProperty("--cap", `${squeezed || kbLand ? bare : room}px`);
        // Typing on a landscape screen: her words never lose a line to the keyboard sheet (owner 2026-12-26, H2).
        // What they lack, with the «Dinle» under them, is first taken from the sheet (shorter keys and gaps, down to
        // 48 px keys: stage.css --kbf, about KB_GIVE px in all), then from the words' own size (--say-fit). Both are
        // given back once there is room to spare (KB_SLACK). Each pass moves by what is measured, aiming at KB_AIM px
        // to spare, so it settles in a frame or two and then holds.
        if (kbLand) {
          const listen = say.querySelector<HTMLElement>(".sg-listen");
          const underL = listen ? listen.offsetHeight + (parseFloat(getComputedStyle(listen).marginTop) || 0) : 0;
          const fits = bare - underL;
          const spare = fits - need;
          const w = turn ? turn.clientWidth : 0;
          const read = `${Math.round(bare)}:${w}`;
          // The moment after the tap her words' column, the sheet and she are still on their way: what is read then
          // is not where they stand (run 52025530251: her Arabic words shrank to 0.88 in the first frames, then the
          // dead band kept them at 0.93-0.97 where 1.0 fits). Her words shrink only once KB_SAME passes read the same
          // room and width; until then only the sheet gives way, and the pass is read again next frame.
          // A room that never settles still gets fitted: past KB_WAIT ms of lacking room it is taken as it is read.
          const now = performance.now();
          if (spare >= 0 || kbf.current < 1) kbShort.current = 0;
          else if (!kbShort.current) kbShort.current = now;
          kbSame.current = read === kbLast.current ? kbSame.current + 1 : 1;
          kbLast.current = read;
          const still = kbSame.current >= KB_SAME || (kbShort.current > 0 && now - kbShort.current >= KB_WAIT);
          const fail = kbFail.current;
          const ceil = fail && fail.w === w && bare <= fail.bare ? fail.fit - 0.005 : 1;
          if (spare < 0) {
            if (kbf.current < 1) kbf.current = Math.min(1, kbf.current + (KB_AIM - spare) / KB_GIVE);
            else if (still) {
              kbFail.current = { fit: sayFit.current, bare, w };
              // never more than KB_STEP a pass: what one odd measure says never shrinks her words at once
              sayFit.current = Math.max(0.6, sayFit.current - KB_STEP, sayFit.current * ((fits - KB_FIT_AIM) / need));
            }
            if (!still || kbf.current < 1) schedule();
          } else if (sayFit.current < 1 && spare > KB_FIT_AIM) {
            // back up to the size that fits with KB_FIT_AIM px to spare, never to a size seen not to fit in this room
            const to = Math.min(1, ceil, sayFit.current * ((fits - KB_FIT_AIM) / Math.max(1, need)));
            if (to > sayFit.current + 0.001) sayFit.current = to;
          } else if (sayFit.current >= 1 && spare > KB_SLACK && kbf.current > 0) {
            kbf.current = Math.max(0, kbf.current - (spare - KB_AIM) / KB_GIVE);
          }
          el.style.setProperty("--kbf", kbf.current.toFixed(3));
          el.style.setProperty("--say-fit", sayFit.current.toFixed(3));
        } else if (kbf.current !== 0 || sayFit.current !== 1 || kbLast.current) {
          kbf.current = 0;
          sayFit.current = 1;
          kbFail.current = null;
          kbLast.current = "";
          kbSame.current = 0;
          kbShort.current = 0;
          el.style.removeProperty("--kbf");
          el.style.removeProperty("--say-fit");
        }
        const s1 = box(say);
        if (under && s1.bottom > s1.top) ceiling = Math.max(ceiling, s1.bottom + 8);
      }

      // The answer cards' room (RB-68 round 11): from the tray's fixed bottom up to her words as they are (not as
      // capped), a fixed gap under them, and, where the tray stands under her, ONE figure size per screen and size
      // step (a share of the height, smaller at a larger step, never under her smallest whole figure). The tray is
      // held at that full height, so she is the same size on every question and in every language; the cards sit
      // at its top (right under her, or right under the question beside her) and the keys at its bottom.
      // (the body map keeps its own fixed height, owner decision 135: it is not an answer-cards tray)
      const opts = dock?.dataset.d === "opts" && !dock.querySelector(".sg-bm") ? dock : null;
      const inner = dock?.querySelector<HTMLElement>(":scope > .sg-in") ?? null;
      if (opts && inner) {
        const d = box(opts);
        const st = getComputedStyle(inner);
        const pads = (parseFloat(st.paddingTop) || 0) + (parseFloat(st.paddingBottom) || 0);
        const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
        let top = ceiling;
        // The same room for a question of the reference height (a lead line and two lines of the question, the
        // probe .sg-sayref): the cards take their one size per screen and step from it, whatever this question's length.
        // It is given for every size step (--opt-ref0..2, the reference question scaled by the step), so the cards
        // can keep their pictures no smaller at a larger step (Dock.tsx); --opt-free0..2 is how far her figure may
        // still give way at that step (down to her smallest whole figure), and --opt-give what the cards ask of it now.
        const step = Math.max(0, Math.min(2, Number(el.dataset.tz) || 0));
        let refTops: number[] = [0, 1, 2].map(() => bandCeiling);
        if (say) {
          const s0 = box(say);
          const turn = say.querySelector<HTMLElement>(".sg-say__turn");
          const natural = s0.bottom - s0.top + (turn ? Math.max(0, turn.scrollHeight - turn.clientHeight) : 0);
          const ref = el.querySelector<HTMLElement>(".sg-sayref")?.offsetHeight ?? natural;
          if (d.left < s0.right && d.right > s0.left) {
            top = Math.max(top, s0.top + natural + 1.25 * rem);
            // the probe is a lead line's margin (0.9 rem) and lines that grow with the step
            const lines = Math.max(0, ref - 0.9 * rem) / STEP_TZ[step]!;
            refTops = STEP_TZ.map((z) => Math.max(bandCeiling, s0.top + 0.9 * rem + lines * z + 1.25 * rem));
          }
        }
        const under = crossesBody(rest, anchors, d.left, d.right);
        const least = under ? figureReserve(anchors) : 0;
        const figures = FIGURE_SHARE.map((share) => (under ? Math.max(least, share * H) : 0));
        const give = Math.max(0, Math.min(figures[step]! - least, parseFloat(el.style.getPropertyValue("--opt-give")) || 0));
        const figure = figures[step]! - give;
        // The tray stands at the reference question's room while her words fit it, so it does not move while they come
        // in (a lead line, then the question): the cards and she keep still; a longer question takes room from it.
        const room = Math.max(120, Math.floor(d.bottom - Math.max(top, refTops[step]!) - pads - figure));
        const refs = refTops.map((t, n) => Math.max(120, Math.floor(d.bottom - t - pads - figures[n]!)));
        const refRoom = refs[step]!;
        inner.style.minHeight = `${room + pads}px`;
        const stamp = `${refs.join(",")}/${figures.map((f) => Math.floor(f - least)).join(",")}`;
        if (room !== lastRoom.current || stamp !== lastRef.current) {
          lastRoom.current = room;
          lastRef.current = stamp;
          el.style.setProperty("--opt-room", `${room}px`);
          el.style.setProperty("--opt-ref", `${refRoom}px`);
          refs.forEach((r, n) => el.style.setProperty(`--opt-ref${n}`, `${r}px`));
          figures.forEach((f, n) => el.style.setProperty(`--opt-free${n}`, `${Math.floor(f - least)}px`));
          el.dispatchEvent(new Event("sg:room"));
        }
      } else {
        for (const n of el.querySelectorAll<HTMLElement>(".sg-dock > .sg-in")) n.style.removeProperty("min-height");
        if (lastRoom.current !== null) {
          lastRoom.current = null;
          lastRef.current = null;
          for (const v of ["--opt-room", "--opt-ref", "--opt-give", ...[0, 1, 2].flatMap((n) => [`--opt-ref${n}`, `--opt-free${n}`])]) el.style.removeProperty(v);
        }
      }

      const placed = placeMascot({ rest, anchors, viewport: { width: W, height: H }, ceiling, cover, controls });
      const p = placed.y < frameTop ? { ...placed, y: frameTop, mode: placed.mode === "rest" ? ("under" as const) : placed.mode } : placed;
      if (wordsFirst(p, anchors, ceiling, need, room, bare)) {
        el.dataset.peek = "gone";
        lastHair.current = null;
        return;
      }
      // Her words grew down toward her: she steps clear at once (no glide through the text), then glides again.
      const hair = p.y + anchors.head * p.size;
      if (lastHair.current !== null && hair > lastHair.current + 2 && p.mode !== "rest") {
        el.dataset.snap = "";
        window.requestAnimationFrame(() => window.requestAnimationFrame(() => delete el.dataset.snap));
      }
      lastHair.current = hair;
      if (p.mode === "rest") {
        for (const v of ["--pas", "--pax", "--pay"]) el.style.removeProperty(v);
      } else {
        el.style.setProperty("--pas", `${p.size}px`);
        el.style.setProperty("--pay", `${p.y}px`);
        // The stylesheet places her by the inline start: mirrored for right-to-left.
        el.style.setProperty("--pax", `${getComputedStyle(el).direction === "rtl" ? W - p.x : p.x}px`);
      }
      el.dataset.peek = p.mode;
    };
    let frame = 0;
    const schedule = () => {
      if (frame) return;
      frame = window.requestAnimationFrame(() => {
        frame = 0;
        run();
      });
    };
    measure.current = run;
    run();
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(schedule);
    ro?.observe(el);
    for (const n of el.querySelectorAll(".sg-say, .sg-dock > .sg-in, .sg-heard, .sg-sheet, .sg-rest")) ro?.observe(n);
    // Content that appears or grows after render (an answer control of any height): measured again.
    const mo = typeof MutationObserver === "undefined" ? null : new MutationObserver(schedule);
    mo?.observe(el, { childList: true, subtree: true, characterData: true });
    window.addEventListener("resize", schedule);
    window.addEventListener("orientationchange", schedule);
    el.addEventListener("transitionend", schedule);
    // the answer cards ask her figure to give way (Dock.tsx, --opt-give)
    el.addEventListener("sg:give", schedule);
    return () => {
      if (frame) window.cancelAnimationFrame(frame);
      ro?.disconnect();
      mo?.disconnect();
      window.removeEventListener("resize", schedule);
      window.removeEventListener("orientationchange", schedule);
      el.removeEventListener("transitionend", schedule);
      el.removeEventListener("sg:give", schedule);
      measure.current = () => undefined;
    };
  }, []);

  // A change of what is on screen (another tray, a sheet, another character): measured before paint.
  useLayoutEffect(() => {
    measure.current();
  }, [key, character]);
  return root;
}
