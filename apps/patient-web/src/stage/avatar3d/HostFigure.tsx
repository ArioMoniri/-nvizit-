"use client";
import type { ReactNode } from "react";
import type { Phase } from "../turn";
import { Avatar3D } from "./Avatar3D";
import type { AvatarState } from "./scene";

/** The 3D figure's state from the voice turn's phase (stage/turn.ts) and the microphone. */
export function avatarStateOf(phase: Phase, sounding: boolean, micLive: boolean): AvatarState {
  if (phase === "speaking" && sounding) return "speaking";
  if (phase === "thinking" || phase === "checking") return "thinking";
  if (phase === "colleague" || phase === "lookaway") return "away";
  if (micLive || phase === "listening" || phase === "hearing") return "listening";
  return "idle";
}

/**
 * Demo builds only (`NEXT_PUBLIC_ONVIZIT_AVATAR3D_DEMO=1`): CI has no GPU, so its booth check asks for the 3D
 * figure even on a software renderer (`onvizit.avatar3d.force` in session storage). Ignored in every other build.
 */
function demoForce(): boolean {
  if (process.env.NEXT_PUBLIC_ONVIZIT_AVATAR3D_DEMO !== "1" || typeof window === "undefined") return false;
  try {
    return window.sessionStorage.getItem("onvizit.avatar3d.force") === "1";
  } catch {
    return false;
  }
}

/**
 * The host in the actor slot: her video host as today (`renderer: "video"`, the default), or the 3D demo figure
 * with her video host as its stand-in (`renderer: "3d"`), or the 2.5D demo figure, her own picture in layers
 * (`renderer: "2.5d"`); either only once the owner approves its demo.
 */
export function HostFigure({ renderer, state, text, listenLevel, children }: { renderer: "video" | "3d" | "2.5d"; state: AvatarState; text: string | null; listenLevel?: () => number; children: ReactNode }) {
  if (renderer === "2.5d") return <Avatar3D kind="2.5d" className="sg-viva" state={state} text={text} listenLevel={listenLevel} fallback={children} force={demoForce()} />;
  if (renderer !== "3d") return <>{children}</>;
  return <Avatar3D className="sg-viva" state={state} text={text} listenLevel={listenLevel} fallback={children} force={demoForce()} glb="/stage/avatar3d/viva.glb" />;
}
