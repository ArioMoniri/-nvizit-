"use client";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from "react";
import { useI18n } from "@/i18n/context";
import { Ico } from "./icons";
import { filesFor, fit, type Rect, type TurnScene } from "./turnPad";

type Phase = "turn" | "page" | "closing";
/** The way out fades, never a snap (ms; the same in stage CSS). */
export const TURNPAD_OUT_MS = 280;

const box = (r: Rect): CSSProperties => ({ left: r.x, top: r.y, width: r.w, height: r.h });

/**
 * #440 (decision 210): her summary on the sharp notepad clips. She turns the notepad to the patient
 * (`notepad_turn`, one continuous camera move-in), then the sharp still (`notepad_full`) lies exactly over the
 * clip's last frame and the summary is written on its page: the notes fill the screen, on the page colour,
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
  // The clip fitted so its last page is whole on the screen; the still scaled and placed so its page lies
  // exactly on that one (the two frames differ a little), and the summary written inside it.
  const clipFit = view && files ? fit(view, files.size, files.lastPage) : null;
  const page = clipFit?.page ?? null;
  const stillBox: Rect | null =
    page && files
      ? (() => {
          const w = page.w / files.page[2];
          const h = page.h / files.page[3];
          return { x: page.x - files.page[0] * w, y: page.y - files.page[1] * h, w, h };
        })()
      : null;

  const tap = (e: React.PointerEvent) => {
    if ((e.target as HTMLElement).closest(".sg-note, .sg-note-x")) return;
    if (phase === "turn") setPhase("page");
    else if (phase === "page") close();
  };

  return (
    <div className="sg-turnpad" data-phase={phase} style={{ background: scene.background }} role="dialog" aria-modal="true" aria-labelledby={labelledBy} onPointerDown={tap} data-testid="notepad-skip">
      {files && clipFit && phase === "turn" ? (
        <video
          className="sg-turnpad__clip"
          src={files.clip}
          style={box(clipFit.frame)}
          muted
          playsInline
          autoPlay
          preload="auto"
          aria-hidden="true"
          onEnded={() => setPhase((p) => (p === "turn" ? "page" : p))}
          onError={() => setPhase((p) => (p === "turn" ? "page" : p))}
        />
      ) : null}
      {/* eslint-disable-next-line @next/next/no-img-element -- a bundled still, laid exactly over the clip's last frame */}
      {files && stillBox ? <img className="sg-turnpad__still" src={files.still} alt="" aria-hidden="true" style={box(stillBox)} data-on={phase !== "turn" ? "" : undefined} /> : null}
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
