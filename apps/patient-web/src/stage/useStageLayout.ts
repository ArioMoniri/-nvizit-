"use client";
import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";
import { MANIFEST } from "./mascot";
import { captionRoom, crossesBody, crossesHer, placeMascot, type Box } from "./place";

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
      if (say) {
        const s0 = box(say);
        const under = crossesHer(rest, s0.left, s0.right);
        let below = H - 12;
        for (const c of sheetBox ? [...covers, sheetBox] : covers) if (c.left < s0.right && c.right > s0.left && c.top > s0.top) below = Math.min(below, c.top);
        el.style.setProperty("--cap", `${captionRoom(s0.top, below, under ? anchors : null)}px`);
        const s1 = box(say);
        if (under && s1.bottom > s1.top) ceiling = Math.max(ceiling, s1.bottom + 8);
      }

      const placed = placeMascot({ rest, anchors, viewport: { width: W, height: H }, ceiling, cover, controls });
      const p = placed.y < frameTop ? { ...placed, y: frameTop, mode: placed.mode === "rest" ? ("under" as const) : placed.mode } : placed;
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
    return () => {
      if (frame) window.cancelAnimationFrame(frame);
      ro?.disconnect();
      mo?.disconnect();
      window.removeEventListener("resize", schedule);
      window.removeEventListener("orientationchange", schedule);
      el.removeEventListener("transitionend", schedule);
      measure.current = () => undefined;
    };
  }, []);

  // A change of what is on screen (another tray, a sheet, another character): measured before paint.
  useLayoutEffect(() => {
    measure.current();
  }, [key, character]);
  return root;
}
