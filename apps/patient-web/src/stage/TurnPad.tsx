"use client";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from "react";
import { useI18n } from "@/i18n/context";
import { Ico } from "./icons";
import { CROSSFADE_MS, ZOOM_MS, filesFor, fit, fitPage, zoomOnto, type Rect, type TurnScene } from "./turnPad";

type Phase = "turn" | "zoom" | "page" | "closing";
/** The way out fades, never a snap (ms; the same in stage CSS). */
export const TURNPAD_OUT_MS = 280;

const box = (r: Rect): CSSProperties => ({ left: r.x, top: r.y, width: r.w, height: r.h });

/**
 * #440 (decision 210): her summary on the sharp notepad clips. She turns the notepad to the patient
 * (`notepad_turn`, one continuous camera move-in); from its last frame the camera moves on (kit 3f.1: a zoom of
 * the clip, ZOOM_MS, ease-out) until her pad lies on the sharp still's pad (`notepad_full`, fitted to the
 * screen as it was drawn), the still comes over it, and the summary is written on its page: the notes fill the screen, on the page colour,
 * with no video edge. A tap during the turn skips to the page; reduced motion (`still`) shows the page at
 * once; a clip that does not play hands over to the still. The close button stands outside the page, seen in
 * every state from the first frame; Escape, a tap beside the page or the button closes it (a short fade).
 */
export function TurnPad({
  scene,
  still,
  rootRef,
  labelledBy,
  onDone,
  children,
}: {
  scene: TurnScene;
  still: boolean;
  rootRef: RefObject<HTMLDivElement | null>;
  labelledBy: string;
  /** Closed (its fade has ended): the view takes the stage back. */
  onDone: () => void;
  children: ReactNode;
}) {
  const { t } = useI18n();
  const [phase, setPhase] = useState<Phase>(still ? "page" : "turn");
  const [view, setView] = useState<{ w: number; h: number } | null>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  });

  useLayoutEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    // The screen itself (the overlay is fixed to it), not the stage, which may be taller than the screen.
    const read = () => setView({ w: window.innerWidth, h: window.innerHeight });
    read();
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(read);
    ro?.observe(root);
    window.addEventListener("resize", read);
    // The whole screen is the notepad: nothing of the stage is seen behind it.
    root.dataset.padFull = "";
    return () => {
      ro?.disconnect();
      window.removeEventListener("resize", read);
      delete root.dataset.padFull;
    };
  }, [rootRef]);

  useEffect(() => {
    closeRef.current?.focus({ preventScroll: true });
  }, []);

  // A clip that never ends (or never starts) gives the still, a little after it would have ended.
  useEffect(() => {
    if (phase !== "turn") return;
    const id = window.setTimeout(() => setPhase((p) => (p === "turn" ? "page" : p)), (scene.duration + 2.5) * 1000);
    return () => window.clearTimeout(id);
  }, [phase, scene.duration]);

  // The camera move, then the still and the writing.
  useEffect(() => {
    if (phase !== "zoom") return;
    const id = window.setTimeout(() => setPhase((p) => (p === "zoom" ? "page" : p)), ZOOM_MS);
    return () => window.clearTimeout(id);
  }, [phase]);
  /** From the turn on to the page, always through the camera move (a tap freezes her clip where it is). */
  const toZoom = () => {
    videoRef.current?.pause();
    setPhase((p) => (p === "turn" ? "zoom" : p));
  };

  const close = () => setPhase("closing");
  useEffect(() => {
    if (phase !== "closing") return;
    const id = window.setTimeout(() => done.current(), TURNPAD_OUT_MS);
    return () => window.clearTimeout(id);
  }, [phase]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setPhase("closing");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const files = view ? filesFor(scene, view) : null;
  // The still fitted to the screen as it was drawn (its page whole on the screen, never stretched); the clip
  // fitted so its last page is whole; the camera move lays the one page onto the other.
  const stillFit = view && files ? fitPage(view, files.size, files.page, view.w < 600 ? 8 : 24) : null;
  const clipFit = view && files ? fit(view, files.size, files.lastPage) : null;
  const page = stillFit?.page ?? null;
  const zoom = clipFit && page ? zoomOnto(clipFit.frame, clipFit.page, page) : null;
  const zoomed = phase !== "turn";
  // Where the camera has to move out a little (landscape: the still's pad is smaller than the clip's last one),
  // the still comes over the clip during the move, so the clip's own edges are never seen.
  const stillEarly = !!zoom && zoom.s < 1;
  const clipStyle: CSSProperties | undefined = clipFit
    ? {
        ...box(clipFit.frame),
        transformOrigin: "0 0",
        transform: zoomed && zoom ? `translate(${zoom.tx.toFixed(2)}px, ${zoom.ty.toFixed(2)}px) scale(${zoom.s.toFixed(5)})` : "none",
        transition: `transform ${ZOOM_MS}ms cubic-bezier(0.16, 0.84, 0.3, 1)`,
      }
    : undefined;

  const tap = (e: React.PointerEvent) => {
    if ((e.target as HTMLElement).closest(".sg-note, .sg-note-x")) return;
    if (phase === "turn") toZoom();
    else if (phase === "page") close();
  };

  return (
    <div className="sg-turnpad" data-phase={phase} style={{ background: scene.background }} role="dialog" aria-modal="true" aria-labelledby={labelledBy} onPointerDown={tap} data-testid="notepad-skip">
      {files && clipFit && !still ? (
        <video
          ref={videoRef}
          className="sg-turnpad__clip"
          src={files.clip}
          style={clipStyle}
          data-zoom={zoomed ? "" : undefined}
          muted
          playsInline
          autoPlay
          preload="auto"
          aria-hidden="true"
          onEnded={toZoom}
          onError={() => setPhase((p) => (p === "turn" ? "page" : p))}
        />
      ) : null}
      {files && stillFit ? (
        // eslint-disable-next-line @next/next/no-img-element -- a bundled still, laid over the zoomed clip
        <img className="sg-turnpad__still" src={files.still} alt="" aria-hidden="true" style={{ ...box(stillFit.frame), transitionDuration: `${stillEarly ? ZOOM_MS : CROSSFADE_MS}ms` }} data-on={phase === "page" || phase === "closing" || (phase === "zoom" && stillEarly) ? "" : undefined} />
      ) : null}
      {page ? (
        <div className="sg-note" data-mode="turn" data-full="" data-arrived={phase === "page" ? "" : undefined} data-ink={phase === "page" ? "on" : "off"} style={{ ...box(page), "--tw": `${page.w}px`, "--th": `${page.h}px` } as CSSProperties}>
          <div className="sg-note__page">{children}</div>
        </div>
      ) : null}
      {phase !== "closing" ? (
        <button ref={closeRef} type="button" className="sg-note-x" aria-label={t.stage.close} onClick={close}>
          <Ico name="x" />
        </button>
      ) : null}
    </div>
  );
}
