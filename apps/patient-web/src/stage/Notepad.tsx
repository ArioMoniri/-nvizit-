"use client";
import { useEffect, useLayoutEffect, useRef, type ReactNode, type RefObject } from "react";
import type { PageTrack } from "./mascot";
import { arrivedAt, cameraAt, figureFrame, fullTarget, GROW_MS, padAt, pageTarget, type PadMode } from "./notepad";
import { useI18n } from "@/i18n/context";
import { Ico } from "./icons";

/**
 * RB-62: Viva shows her notepad. Her own clip plays (the view swaps it in for her figure): she stops writing,
 * lifts the notepad with both hands and turns it to the screen. Once the page is square to the screen the
 * summary is written onto it (it multiplies into the page, so her fingers and the paper's shading stay),
 * and the stage camera moves in, over the whole lift, until her face and the notepad fill the screen
 * (never past ZOOM_CAP times the clip's resolution, her eyes always in the picture); she holds it there
 * while it is open. The reading speed and "Yoruldum, burada bitirelim" stand under the notepad, on the
 * stage. Closing, the camera moves out and she lowers it again (the end of her clip).
 *
 * Everything follows the clip's own clock, and only while her notepad clip is the picture on screen: until
 * it has painted (it may still be loading, or the clip before it may still show) nothing is written and
 * the camera waits, so the summary is never seen over her writing pose (round 3, the floating card); a
 * clip that does not paint in time hands over to `onStall` (the view then shows the still).
 *
 * #440: once arrived, the page grows from her hands to the whole page (a GROW_MS transition, never a
 * snap) over a backdrop of the stage's page colour: her notes fill the screen, sharp type, with neither
 * her enlarged clip nor its edge behind them. The close button stands outside the page (whose opacity
 * follows the writing), seen in every state from the first frame; the question-page tools are not here.
 *
 * `still` (reduced motion, a weak device, clips off or broken): the same close-up at once, with a short fade,
 * once her still of the held pose is the picture. A tap during the motion skips it; once arrived, a tap
 * beside the page or Escape closes it.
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
  onStall,
  tools,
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
  /** Her clip did not come on screen in time: the view shows her still instead. */
  onStall?: () => void;
  /** The reading speed and "Yoruldum, burada bitirelim": under the notepad, on the stage. */
  tools?: ReactNode;
  children: ReactNode;
}) {
  const { t } = useI18n();
  const paper = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const toolsRef = useRef<HTMLDivElement>(null);
  const cb = useRef({ onClose, onHidden, onStall });
  useEffect(() => {
    cb.current = { onClose, onHidden, onStall };
  });
  /** The scene's clock, shared with the tap handler: skipping moves it on. */
  const clock = useRef({ arrived: false, skip: () => undefined as void });

  useLayoutEffect(() => {
    const root = rootRef.current;
    const sheet = paper.current;
    if (!root || !sheet) return;
    const figure = () => root.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
    const video = () => figure()?.querySelector<HTMLVideoElement>(`video[data-src="${clip}"]`) ?? null;
    /** Her clip has been the picture at least once (a seek's short gap later is no stall, and no blank page). */
    let came = false;
    /** Her notepad (the clip, or the still of the held pose) is the picture on screen now. */
    const onScreen = (v: HTMLVideoElement | null) => {
      if (mode === "still") {
        const img = figure()?.querySelector<HTMLImageElement>("img.is-on");
        return !!img && img.complete && img.naturalWidth > 0 && img.getAttribute("src") === page.still;
      }
      // Painted once, it stays the picture through a seek (the video keeps its last frame meanwhile).
      return !!v && (v.readyState >= 2 || came) && v.classList.contains("is-on") && !v.classList.contains("is-under");
    };
    const start = mode === "hide" ? page.back[0] : from;
    const end = mode === "hide" ? page.back[1] : hold;
    const speed = mode === "hide" ? rate.hide : rate.show;
    const t0 = performance.now();
    let offset = 0;
    let seen = false;
    /** The clip's last time once seen: a seek or a short stall holds the scene there, never the wall clock. */
    let at0 = start;
    let hidden = false;
    let stalled = false;
    /** A tap before her clip was on screen: it skips as soon as it is. */
    let wantSkip = false;
    /** #440: the page is the whole page (from arrival; kept while it fades out on close, never shrunk back). */
    let full = mode === "hide" && sheet.dataset.full !== undefined;
    if (mode !== "hide") delete sheet.dataset.full;
    const grow = () => {
      sheet.style.transition = ["left", "top", "width", "height"].map((p) => `${p} ${GROW_MS}ms cubic-bezier(0.22, 0.8, 0.24, 1)`).join(", ");
    };
    let raf = 0;
    const last = { fig: "", sheet: "", box: "", ink: "" };
    clock.current.arrived = false;
    const seek = (v: HTMLVideoElement, to: number) => {
      try {
        v.currentTime = to;
      } catch {
        // not seekable yet: the clip's own clock moves on instead
      }
      seen = true;
      at0 = to;
    };
    clock.current.skip = () => {
      const v = video();
      const to = mode === "hide" ? end : arrivedAt(page);
      if (mode === "still") return;
      if (v && onScreen(v)) seek(v, to);
      else wantSkip = true;
      offset = Math.max(offset, (to - start) / speed - (performance.now() - t0) / 1000);
    };

    const tick = (now: number) => {
      const el = figure();
      const v = mode === "still" ? null : video();
      const vis = onScreen(v);
      if (vis) came = true;
      // The wall clock stands in only on the way down (the clip was on screen already) and for a clip that never comes back.
      const wall = Math.min(end, start + ((now - t0) / 1000 + offset) * speed);
      let t = mode === "show" ? start : wall;
      if (mode !== "still" && v && vis) {
        if (wantSkip) {
          wantSkip = false;
          seek(v, mode === "hide" ? end : arrivedAt(page));
        }
        // Her clip's own time once it is this showing's (not a time left from the showing before, at or past
        // the hold, nor one still seeking). A busy screen may first see it on screen well into the lift: it
        // was only taken within 0.7 s of the start, so the page stood at the start for good (the combined
        // e2e run on the portrait kiosk).
        if (!seen && !v.seeking && v.currentTime >= start - 0.05 && v.currentTime < hold - 0.02) seen = true;
        if (seen) at0 = v.currentTime;
        // On screen and never read as this showing's (a clip that does not report its time): the wall clock.
        t = seen ? at0 : mode === "show" ? (now - t0 > 3500 ? wall : start) : wall;
        // She holds it still: never on into the way down at the end of the file.
        if (mode === "show" && t >= hold && !v.paused) v.pause();
      }
      // Her clip not on screen in time: the still stands in (the view switches to it).
      if (mode === "show" && !came && !stalled && now - t0 > 3000) {
        stalled = true;
        cb.current.onStall?.();
      }
      // A clip that never comes back: the way down ends by the clock, a little after it would have.
      const late = mode === "hide" && now - t0 > (((end - start) / speed) + 2.5) * 1000;
      const at = padAt(mode, page, t);
      // Nothing is written on a page that is not on screen (the still's own fade, a missing still: after 1.5 s).
      const shown = vis || (mode === "still" && now - t0 > 1500);
      const ink = shown ? at.ink : 0;
      const view = { w: root.clientWidth, h: root.clientHeight };
      const reserve = toolsRef.current?.offsetHeight ? toolsRef.current.offsetHeight + (view.w < 600 ? 8 : 16) : 0;
      // Her figure keeps the page's own framing (never past the zoom cap); only the sheet grows to the whole page.
      const framed = pageTarget(view, page, reserve);
      const target = full ? fullTarget(view, reserve) : framed;
      const box = `${target.x.toFixed(1)},${target.y.toFixed(1)},${target.w.toFixed(1)},${target.h.toFixed(1)}`;
      if (box !== last.box) {
        last.box = box;
        Object.assign(sheet.style, { left: `${target.x}px`, top: `${target.y}px`, width: `${target.w}px`, height: `${target.h}px` });
        sheet.style.setProperty("--tw", `${target.w}px`);
        sheet.style.setProperty("--th", `${target.h}px`);
      }
      if (el && el.offsetWidth > 0) {
        // The stage glides her by a translate and a scale from a still layout box (useStageLayout.ts): the camera
        // starts from where she is seen, and owns her whole transform while the notepad is up.
        const num = (k: string) => parseFloat(root.style.getPropertyValue(k));
        const k = num("--vtk");
        const glide = root.dataset.glide !== undefined && Number.isFinite(k) ? { tx: num("--vtx") || 0, ty: num("--vty") || 0, k } : null;
        const cam = cameraAt(figureFrame({ x: el.offsetLeft, y: el.offsetTop, s: el.offsetWidth }, glide), page, at.page, framed, at.camera);
        if (el.style.translate !== "none") {
          el.style.translate = "none";
          el.style.scale = "none";
        }
        if (cam.figure !== last.fig) {
          last.fig = cam.figure;
          el.style.transformOrigin = "0 0";
          el.style.transform = cam.figure;
        }
        const sheetT = full ? "none" : cam.sheet;
        if (sheetT !== last.sheet) {
          last.sheet = sheetT;
          sheet.style.transform = sheetT;
        }
      }
      const inkS = ink.toFixed(3);
      if (inkS !== last.ink) {
        last.ink = inkS;
        sheet.style.opacity = inkS;
      }
      sheet.dataset.ink = ink >= 1 ? "on" : ink > 0 ? "coming" : "off";
      if (mode !== "hide" && shown && at.camera >= 1 && ink >= 1 && !clock.current.arrived) {
        clock.current.arrived = true;
        sheet.dataset.arrived = "";
        root.dataset.padHold = "";
        if (toolsRef.current) toolsRef.current.dataset.on = "";
        full = true;
        grow();
        sheet.dataset.full = "";
        root.dataset.padFull = "";
        closeRef.current?.focus({ preventScroll: true });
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
    if (mode === "hide") {
      delete root.dataset.padFull;
      delete root.dataset.padHold;
      if (toolsRef.current) delete toolsRef.current.dataset.on;
    }
    // The first frame now (no blank frame before the page is placed); it schedules the next itself.
    tick(performance.now());
    return () => cancelAnimationFrame(raf);
  }, [mode, page, clip, from, hold, rate.show, rate.hide, rootRef]);

  // Her figure is hers again once the notepad has gone.
  useEffect(
    () => () => {
      if (rootRef.current) {
        delete rootRef.current.dataset.padHold;
        delete rootRef.current.dataset.padFull;
      }
      const el = rootRef.current?.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
      if (el) {
        el.style.transform = "";
        el.style.transformOrigin = "";
        el.style.translate = "";
        el.style.scale = "";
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
      <div className="sg-note-dlg" role="dialog" aria-modal="true" aria-labelledby={labelledBy}>
        {/* #440: outside the page (whose opacity follows the writing): seen in every state, from the first frame. */}
        {mode !== "hide" ? (
          <button ref={closeRef} type="button" className="sg-note-x" aria-label={t.stage.close} onClick={() => cb.current.onClose()}>
            <Ico name="x" />
          </button>
        ) : null}
        <div ref={paper} className="sg-note" data-mode={mode} data-ink="off">
          <div className="sg-note__page">{children}</div>
        </div>
        {tools ? (
          <div ref={toolsRef} className="sg-note-tools" data-mode={mode}>
            {tools}
          </div>
        ) : null}
      </div>
    </>
  );
}
