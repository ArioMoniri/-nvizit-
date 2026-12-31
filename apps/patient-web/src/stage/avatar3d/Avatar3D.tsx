"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { onVoiceElement, voiceElement } from "@/lib/voiceClock";
import type { AvatarScene, AvatarState, AvatarStats, Emotion, Framing, Gesture } from "./scene";

/**
 * 3D Viva demo (`presentation.mascot.renderer: "3d"`, off by default): the host as a real-time 3D figure in the
 * stage's actor slot. Her video host (`fallback`) stays on screen until the 3D figure has drawn, and takes over
 * for good where 3D would be worse: reduced motion, no WebGL, a software renderer (no GPU), or too slow here.
 * The mouth follows the voice player's clock (lib/voiceClock), like the line videos do; nothing is drawn over
 * her face.
 */
export type Avatar3DStatus = "loading" | "ready" | "fallback";

declare global {
  interface Window {
    /** Read by the demo's e2e checks: the scene's numbers (fps, triangles, viseme now). */
    __avatar3d?: () => AvatarStats | null;
  }
}

export function Avatar3D({
  state,
  text,
  className,
  fallback,
  listenLevel,
  glb = null,
  force = false,
  background = null,
  emotion = "neutral",
  gesture = null,
  framing = "bust",
  kind = "3d",
  lips = "text",
  maxFps,
  onStatus,
}: {
  state: AvatarState;
  /** The line she is saying now (its text gives the mouth shapes), or null. */
  text: string | null;
  className: string;
  /** Her video host, shown while the 3D figure loads and wherever it cannot run well. */
  fallback: ReactNode;
  /** The patient's voice level (0..1) while she listens. */
  listenLevel?: () => number;
  /** A rigged Viva GLB; without one, the stand-in figure built in code. */
  glb?: string | null;
  /** Demo only: run even on a software renderer or when slow (to measure it there). */
  force?: boolean;
  /** Demo recording only: an opaque background. */
  background?: string | null;
  /** Her face's emotion (full-body figure). */
  emotion?: Emotion;
  /** A gesture to make now; a new `n` makes it again. */
  gesture?: { name: Gesture; n: number } | null;
  /** Head and shoulders (the stage slot) or her whole figure. */
  framing?: Framing;
  /** The 3D figure, or the 2.5D one (her own picture in layers, `renderer: "2.5d"`). */
  kind?: "3d" | "2.5d";
  /** Mouth shapes from the line's text on the voice's clock, or (live speech) from the voice's sound. */
  lips?: "text" | "live";
  /** Demo only: draw at most this many frames a second (a slow kiosk's rate). */
  maxFps?: number;
  onStatus?: (s: Avatar3DStatus, why?: string) => void;
}) {
  const reduced = usePrefersReducedMotion();
  const canvas = useRef<HTMLCanvasElement>(null);
  const sceneRef = useRef<AvatarScene | null>(null);
  const [state3d, setState3d] = useState<{ s: Avatar3DStatus; why?: string }>({ s: "loading" });
  // Reduced motion: her video host, which holds still poses there (the 3D figure is never started).
  const status: Avatar3DStatus = reduced ? "fallback" : state3d.s;
  const why = reduced ? "reduced motion" : state3d.why;
  const statusCb = useRef(onStatus);
  useEffect(() => {
    statusCb.current = onStatus;
  });
  useEffect(() => {
    statusCb.current?.(status, why);
  }, [status, why]);

  useEffect(() => {
    if (reduced) return;
    const give = (s: Avatar3DStatus, w?: string) => setState3d({ s, why: w });
    const el = canvas.current;
    if (!el) return;
    let off = false;
    let made: AvatarScene | null = null;
    (async () => {
      try {
        const { createAvatarScene, gpuInfo } = await import("./scene");
        const flat = kind === "2.5d" ? await import("../avatar25d/scene25") : null;
        if (off) return;
        const probe = document.createElement("canvas").getContext("webgl2");
        if (!probe) return give("fallback", "no WebGL 2");
        const soft = gpuInfo(probe).software;
        probe.getExtension("WEBGL_lose_context")?.loseContext();
        // The 2.5D figure is two pictures: light enough for a software renderer (it still falls back if too slow).
        if (!force && soft && !flat) return give("fallback", "software renderer");
        const onSlow = (fps: number) => !force && give("fallback", `slow (${fps} fps)`);
        made = flat ? await flat.createAvatarScene25(el, { background, reducedMotion: false, onSlow }) : await createAvatarScene(el, { glb, background, reducedMotion: false, onSlow, maxFps });
        if (off) return made.dispose();
        sceneRef.current = made;
        window.__avatar3d = () => made?.stats() ?? null;
        // Drawn once before it is shown: never a blank frame over her video.
        requestAnimationFrame(() => requestAnimationFrame(() => !off && give("ready")));
      } catch (e) {
        give("fallback", e instanceof Error ? e.message : "WebGL failed");
      }
    })();
    return () => {
      off = true;
      made?.dispose();
      sceneRef.current = null;
      window.__avatar3d = undefined;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- one scene per asset and mode
  }, [reduced, glb, force, background, kind, maxFps]);

  useEffect(() => {
    sceneRef.current?.setState(state);
  }, [state, status]);

  useEffect(() => {
    sceneRef.current?.setListenLevel(listenLevel ?? null);
  }, [listenLevel, status]);

  useEffect(() => {
    sceneRef.current?.setEmotion(emotion);
  }, [emotion, status]);

  useEffect(() => {
    sceneRef.current?.setFraming(framing);
  }, [framing, status]);

  useEffect(() => {
    if (gesture) sceneRef.current?.gesture(gesture.name);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per request (its n), not per status change
  }, [gesture?.n]);

  // The line and the voice player that says it (the player may be made after the line starts).
  useEffect(() => {
    const s = sceneRef.current;
    if (!s) return;
    const bind = () => {
      const audio = voiceElement();
      s.speak(text && audio ? { text, audio, live: lips === "live" } : null);
    };
    bind();
    const off = onVoiceElement(bind);
    return () => {
      off();
      s.speak(null);
    };
  }, [text, status, lips]);

  return (
    <>
      {status !== "ready" ? fallback : null}
      {status !== "fallback" ? (
        <div className={`sg-actor sg-3d ${className}`} aria-hidden="true" data-avatar3d={status} data-kind={kind} data-mascot={state} style={status === "ready" ? undefined : { opacity: 0 }}>
          <canvas ref={canvas} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", display: "block" }} />
        </div>
      ) : null}
    </>
  );
}
