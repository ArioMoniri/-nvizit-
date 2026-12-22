"use client";
import { useEffect, useLayoutEffect, useRef, type ReactNode, type RefObject } from "react";
import type { PageTrack } from "./mascot";
import { arrivedAt, cameraAt, padAt, pageTarget, type PadMode } from "./notepad";

/**
 * RB-62: Viva shows her notepad. Her own clip plays (the view swaps it in for her figure): she stops writing,
 * lifts the notepad with both hands and turns it to the screen. As the page faces the screen the summary is
 * written onto it (it multiplies into the page, so her fingers and the paper's shading stay), and the stage
 * camera moves in until the page fills the reading area; she holds it there while it is open. Closing, the
 * camera moves out and she lowers it again (the end of her clip). Everything follows the clip's own clock.
 *
 * `still` (reduced motion, a weak device, clips off or broken): the same close-up at once, with a short fade.
 * A tap during the motion skips it; once arrived, a tap beside the page or Escape closes it.
 */
export function Notepad({
  mode,
  page,
  clip,
  from,
  hold,
  rate,
  rootRef,
  labelledBy,
  onClose,
  onHidden,
  children,
}: {
  mode: PadMode;
  page: PageTrack;
  /** Her clip's address (the video the view plays in her figure). */
  clip: string;
  /** Where the lift starts and where she holds it (clip seconds), and the playback rate of each way. */
  from: number;
  hold: number;
  rate: { show: number; hide: number };
  rootRef: RefObject<HTMLDivElement | null>;
  labelledBy: string;
  onClose: () => void;
  /** The way down has ended: the view takes her figure back. */
  onHidden: () => void;
  children: ReactNode;
}) {
  const paper = useRef<HTMLDivElement>(null);
  const cb = useRef({ onClose, onHidden });
  useEffect(() => {
    cb.current = { onClose, onHidden };
  });
  /** The scene's clock, shared with the tap handler: skipping moves it on. */
  const clock = useRef({ arrived: false, skip: () => undefined as void });

  useLayoutEffect(() => {
    const root = rootRef.current;
    const sheet = paper.current;
    if (!root || !sheet) return;
    const figure = () => root.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
    const video = () => figure()?.querySelector<HTMLVideoElement>(`video[data-src="${clip}"]`) ?? null;
    const start = mode === "hide" ? page.back[0] : from;
    const end = mode === "hide" ? page.back[1] : hold;
    const speed = mode === "hide" ? rate.hide : rate.show;
    const t0 = performance.now();
    let offset = 0;
    let seen = false;
    /** The clip's last time once seen: a seek or a short stall holds the scene there, never the wall clock. */
    let at0 = start;
    let hidden = false;
    let raf = 0;
    const last = { fig: "", sheet: "", box: "", ink: "" };
    clock.current.arrived = mode === "still";
    clock.current.skip = () => {
      const v = video();
      const to = mode === "hide" ? end : arrivedAt(page);
      if (v && v.readyState >= 1) {
        try {
          v.currentTime = to;
        } catch {
          // not seekable yet: the wall clock below moves on instead
        }
        seen = true;
        at0 = to;
      }
      offset = Math.max(offset, (to - start) / speed - (performance.now() - t0) / 1000);
    };

    const tick = (now: number) => {
      const el = figure();
      // The clip's own time; until the clip has been moved to the start, the wall clock stands in.
      const wall = Math.min(end, start + ((now - t0) / 1000 + offset) * speed);
      const v = video();
      let t = wall;
      if (mode !== "still" && v) {
        if (v.readyState >= 2 && !seen && v.currentTime >= start - 0.05 && v.currentTime <= start + 0.7) seen = true;
        if (seen) {
          if (v.readyState >= 2) at0 = v.currentTime;
          t = at0;
        }
        // She holds it still: never on into the way down at the end of the file.
        if (mode === "show" && t >= hold && !v.paused) v.pause();
      }
      // A clip that never comes back: the way down ends by the clock, a little after it would have.
      const late = mode === "hide" && now - t0 > (((end - start) / speed) + 2.5) * 1000;
      const at = padAt(mode, page, t);
      const view = { w: root.clientWidth, h: root.clientHeight };
      const target = pageTarget(view, page);
      const box = `${target.x.toFixed(1)},${target.y.toFixed(1)},${target.w.toFixed(1)},${target.h.toFixed(1)}`;
      if (box !== last.box) {
        last.box = box;
        Object.assign(sheet.style, { left: `${target.x}px`, top: `${target.y}px`, width: `${target.w}px`, height: `${target.h}px` });
        sheet.style.setProperty("--tw", `${target.w}px`);
        sheet.style.setProperty("--th", `${target.h}px`);
      }
      if (el && el.offsetWidth > 0) {
        const cam = cameraAt({ x: el.offsetLeft, y: el.offsetTop, s: el.offsetWidth }, page, at.page, target, at.camera);
        if (cam.figure !== last.fig) {
          last.fig = cam.figure;
          el.style.transformOrigin = "0 0";
          el.style.transform = cam.figure;
        }
        if (cam.sheet !== last.sheet) {
          last.sheet = cam.sheet;
          sheet.style.transform = cam.sheet;
        }
      }
      const ink = at.ink.toFixed(3);
      if (ink !== last.ink) {
        last.ink = ink;
        sheet.style.opacity = ink;
      }
      sheet.dataset.ink = at.ink >= 1 ? "on" : at.ink > 0 ? "coming" : "off";
      if (mode === "show" && at.camera >= 1 && !clock.current.arrived) {
        clock.current.arrived = true;
        sheet.dataset.arrived = "";
        root.dataset.padHold = "";
        sheet.querySelector<HTMLElement>(".sg-x")?.focus({ preventScroll: true });
      }
      if (mode === "hide" && !hidden && (t >= end - 0.06 || v?.ended || late)) {
        hidden = true;
        cb.current.onHidden();
        return;
      }
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(tick);
    };
    // She holds it still: the sharper picture of the held pose is laid over her figure (never while she moves).
    if (mode === "hide") delete root.dataset.padHold;
    if (mode === "still") {
      root.dataset.padHold = "";
      sheet.dataset.arrived = "";
      sheet.querySelector<HTMLElement>(".sg-x")?.focus({ preventScroll: true });
    }
    // The first frame now (no blank frame before the page is placed); it schedules the next itself.
    tick(performance.now());
    return () => cancelAnimationFrame(raf);
  }, [mode, page, clip, from, hold, rate.show, rate.hide, rootRef]);

  // Her figure is hers again once the notepad has gone.
  useEffect(
    () => () => {
      if (rootRef.current) delete rootRef.current.dataset.padHold;
      const el = rootRef.current?.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
      if (el) {
        el.style.transform = "";
        el.style.transformOrigin = "";
      }
    },
    [rootRef],
  );

  useEffect(() => {
    if (mode === "hide") return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") cb.current.onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mode]);

  const tap = () => {
    if (mode === "hide" || !clock.current.arrived) clock.current.skip();
    else cb.current.onClose();
  };

  return (
    <>
      <div className="sg-note-scrim" data-testid="notepad-skip" aria-hidden="true" onPointerDown={tap} />
      <div ref={paper} className="sg-note" role="dialog" aria-modal="true" aria-labelledby={labelledBy} data-mode={mode} data-ink="off">
        <div className="sg-note__page">{children}</div>
      </div>
    </>
  );
}
