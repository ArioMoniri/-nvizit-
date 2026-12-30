"use client";
import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";
import { MANIFEST } from "./mascot";
import { bmShort, figHoldInitial, figureHold, KB_STILL, kbInitial, kbStep } from "./kbFit";
import { captionRoom, crossesBody, crossesHer, figureReserve, placeMascot, stillBox, stillGone, wordsFirst, wordsSqueezed, type Box, type LeftFor, type StillBox } from "./place";

/** Her figure's height over the answer cards, as a share of the screen's, per size step (RB-68 round 11). */
const FIGURE_SHARE = [0.12, 0.11, 0.1] as const;
/** The text's factor per size step (stage.css --tz). */
const STEP_TZ = [1, 1.15, 1.3] as const;

const union = (a: Box | null, b: Box): Box => (a ? { left: Math.min(a.left, b.left), top: Math.min(a.top, b.top), right: Math.max(a.right, b.right), bottom: Math.max(a.bottom, b.bottom) } : b);

/** Her words' column's glides to a new width or place still running (stage.css .sg-say: inset-inline-start, width). */
export function sayReflowing(say: HTMLElement): Animation[] {
  if (typeof say.getAnimations !== "function" || typeof CSSTransition === "undefined") return [];
  return say.getAnimations().filter((a) => a instanceof CSSTransition && a.playState === "running" && (a.transitionProperty === "width" || a.transitionProperty === "inset-inline-start"));
}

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
  const kb = useRef(kbInitial());
  // px the body map gives up so its question is whole above it (kbFit.ts bmShort): only grows while the map is up
  const bm = useRef(0);
  // the map's tray top as first read with nothing given up (bmShort measures from it, never from a moved tray)
  const bmTop = useRef<number | null>(null);
  const bmAt = useRef(0);
  // her words' width when bmShort last measured: a column still sliding in wraps them into more lines than they keep
  const bmW = useRef(-1);
  /** Her figure's still layout box (left, top, size, measured in this viewport): see `glide` below. */
  const still = useRef<StillBox | null>(null);
  /** She left the screen for her words (wordsFirst) in this viewport and on this screen (`key`): see `gone` below. */
  const left = useRef<LeftFor | null>(null);
  const keyNow = useRef(key);
  /** The keyboard was up at the last pass, and she is held where it put her while her words' column widens back. */
  const figHold = useRef(figHoldInitial());
  // Before paint and before any measure a new screen schedules (layout effects run in order, ahead of the frame
  // callbacks): the first measure of a new question reads its own key, so she is decided afresh on it (C-UI review).
  useLayoutEffect(() => {
    keyNow.current = key;
  }, [key]);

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
      // Hidden by something else (the body map on a short screen), not by her own leaving for her words: that leaving
      // hides her too (stage.css [data-peek="gone"]), and reading it here would make room for the words, bring her back,
      // take the room again and send her out again, about every 270 ms at rest (bundle12, kiosk story screen, C-PAPER).
      const away = !!figure && getComputedStyle(figure).visibility === "hidden" && el.dataset.peek !== "gone";
      // She left for her words in this viewport and on this screen: she comes back only with room to spare (place.ts
      // RETURN_MARGIN). Another viewport or another screen (a new question, a new turn) decides afresh.
      const gone = stillGone(el.dataset.peek, left.current, W, H, keyNow.current);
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
        const squeezed = wordsSqueezed(need, room, bare, gone);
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
          const w = turn ? turn.clientWidth : 0;
          // kbFit.ts: the sheet gives way first, then her words' own size, once the layout stands still.
          if (kbStep(kb.current, { bare, underL, need, w, now: performance.now() })) schedule();
          // while the fit waits for the room to stand still, no line is cut: the box reaches into the margin over the sheet
          if (kb.current.lend) el.style.setProperty("--cap", `${bare + kb.current.lend}px`);
          el.style.setProperty("--kb-lend", String(kb.current.lend));
          el.style.setProperty("--kbf", kb.current.kbf.toFixed(3));
          el.style.setProperty("--say-fit", kb.current.sayFit.toFixed(3));
        } else if (kb.current.kbf !== 0 || kb.current.sayFit !== 1 || kb.current.last) {
          kb.current = kbInitial();
          el.style.removeProperty("--kbf");
          el.style.removeProperty("--say-fit");
          el.style.removeProperty("--kb-lend");
        }
        // The body map on a shorter screen (C-MED, designRegression 1280x800): its question is never cut by the map's
        // tray. The map gives up what the question lacks above the tray (--bm-short), and keeps it while the map is up,
        // so it never moves back and forth as the words come in.
        const map = dock?.querySelector<HTMLElement>(".sg-bm") ?? null;
        if (map && covers.length) {
          // nothing given up yet: the tray's top must stand still for KB_STILL ms (a tray still morphing in is not its
          // place; passes within one frame read one layout, kbFit.ts)
          // ... and her words' width too (map proof 52373201360: read while her column slid in narrow, they wrapped
          // into lines they do not keep, and the map gave up all 96 px). A width that changes after a step starts over.
          const top = covers[0]!.top;
          const tw = turn ? turn.clientWidth : 0;
          const now = performance.now();
          if (tw !== bmW.current) {
            bmW.current = tw;
            bmAt.current = now;
            if (bm.current) {
              bm.current = 0;
              el.style.removeProperty("--bm-short");
              delete el.dataset.bm;
              bmTop.current = null;
            }
          }
          if (bm.current === 0 && (bmTop.current === null || Math.abs(top - bmTop.current) >= 0.5)) {
            bmTop.current = top;
            bmAt.current = now;
          }
          const steady = bm.current > 0 || now - bmAt.current >= KB_STILL;
          const short = steady ? bmShort(bm.current, { trayTop0: bmTop.current!, wordsTop: s0.top + echoH, need }) : bm.current;
          if (!steady) schedule();
          else if (short !== bm.current) {
            bm.current = short;
            el.style.setProperty("--bm-short", `${short}px`);
            // read-out only (proofs): what the step was measured from
            el.dataset.bm = `${Math.round(bmTop.current!)} ${Math.round(s0.top + echoH)} ${Math.round(need)} ${tw}`;
            schedule();
          }
        } else if (bm.current || bmTop.current !== null) {
          bm.current = 0;
          bmTop.current = null;
          bmAt.current = 0;
          bmW.current = -1;
          el.style.removeProperty("--bm-short");
          delete el.dataset.bm;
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

      // The keyboard gone down: she stays at its size and place until her words' column has its new width, then takes
      // her place (kbFit.ts figureHold). Back up before that, she never moved.
      const gliding = say && W > H ? sayReflowing(say) : [];
      if (figureHold(figHold.current, el.dataset.kb !== undefined, W > H, gliding.length > 0)) {
        // measured again once the glide ends (or is cut short by the keyboard coming back), not every frame
        void Promise.allSettled(gliding.map((a) => a.finished)).then(() => schedule());
        return;
      }
      const placed = placeMascot({ rest, anchors, viewport: { width: W, height: H }, ceiling, cover, controls });
      const p = placed.y < frameTop ? { ...placed, y: frameTop, mode: placed.mode === "rest" ? ("under" as const) : placed.mode } : placed;
      if (wordsFirst(p, anchors, ceiling, need, room, bare, gone)) {
        el.dataset.peek = "gone";
        left.current = { W, H, key: keyNow.current };
        lastHair.current = null;
        return;
      }
      left.current = null;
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
      // No layout shift as she moves (owner, demo bundle 12, item 4): her layout box stays still, laid out once at the
      // largest place she takes in this layout (her rest: a peek is never larger, stage/place.ts), and every glide is a
      // translate and a scale (at most 1, so her clip is never enlarged) from it, with the stylesheet's own timings.
      // Another viewport, or a larger rest, lays the box out again. In the video hand-over she stands at the corner
      // (the .sg-rest--mini probe); he takes the place the peek gives.
      const size = pr.right - pr.left;
      // laid out again when the typing layout starts or ends, or her rest falls well below it (place.ts stillBox)
      still.current = stillBox(still.current, { left: pr.left, top: pr.top, size }, W, H, el.dataset.kb !== undefined);
      const b = still.current;
      const host = p.mode === "rest" ? { left: pr.left, top: pr.top, size } : { left: p.x - p.size / 2, top: p.y, size: p.size };
      const mini = el.dataset.stage === "hv" ? el.querySelector<HTMLElement>(".sg-rest--mini") : null;
      const m = mini ? box(mini) : null;
      const viva = m && m.right > m.left ? { left: m.left, top: m.top, size: m.right - m.left } : host;
      // the scale stands on the box's centre (the transform origin her scene animations also turn about)
      const put = (k: "v" | "c", t: { left: number; top: number; size: number }) => {
        const z = Math.min(1, t.size / b.size);
        const shrink = ((1 - z) * b.size) / 2;
        el.style.setProperty(`--${k}tx`, `${(t.left - b.left - shrink).toFixed(1)}px`);
        el.style.setProperty(`--${k}ty`, `${(t.top - b.top - shrink).toFixed(1)}px`);
        el.style.setProperty(`--${k}tk`, z.toFixed(4));
      };
      el.style.setProperty("--abx", `${(getComputedStyle(el).direction === "rtl" ? W - b.left - b.size : b.left).toFixed(1)}px`);
      el.style.setProperty("--aby", `${b.top.toFixed(1)}px`);
      el.style.setProperty("--abs", `${b.size.toFixed(1)}px`);
      put("v", viva);
      put("c", host);
      el.dataset.glide = "";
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
