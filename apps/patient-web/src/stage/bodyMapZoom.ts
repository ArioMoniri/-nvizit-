/**
 * RB-59: the body map's camera. One state machine for zooming in (whole figure → a detail view, from the
 * tapped point), zooming out (back to the whole figure, the reverse motion) and turning the figure (front ↔
 * back). A move has two phases: `leaving` (the current shot animates away) and `entering` (the next one
 * animates in); `swap` and `settle` end them. A new move while one is running is ignored (input is never
 * blocked: a tap on a region works whatever the camera does). Pure: the component times the phases
 * (zero under reduced motion).
 */
import type { DrawnView, Face, Side } from "./bodyMapShapes";

export interface Camera {
  view: DrawnView;
  face: Face;
  side: Side | null;
}

export type Motion = "in" | "out" | "turn";

export interface ZoomState {
  cam: Camera;
  phase: "idle" | "leaving" | "entering";
  next: Camera | null;
  motion: Motion | null;
  /** Where the move starts, in fractions of the drawn figure (the tapped point; the middle when none). */
  origin: { x: number; y: number };
}

export type ZoomAction =
  | { type: "zoom"; to: Camera; origin?: { x: number; y: number } }
  | { type: "out" }
  | { type: "turn"; face: Face }
  | { type: "swap" }
  | { type: "settle" };

/** How long each phase lasts (ms), and none under reduced motion. */
export const PHASE_MS = { in: 200, out: 200, turn: 160 } as const;

export function initialZoom(view: DrawnView, face: Face = "front", side: Side | null = null): ZoomState {
  return { cam: { view, face, side }, phase: "idle", next: null, motion: null, origin: { x: 0.5, y: 0.5 } };
}

const MIDDLE = { x: 0.5, y: 0.5 };

export function zoomReducer(z: ZoomState, a: ZoomAction): ZoomState {
  switch (a.type) {
    case "zoom":
      if (z.phase !== "idle" || (a.to.view === z.cam.view && a.to.face === z.cam.face && a.to.side === z.cam.side)) return z;
      return { ...z, phase: "leaving", next: a.to, motion: a.to.view === "front" ? "out" : "in", origin: a.origin ?? MIDDLE };
    case "out":
      if (z.phase !== "idle" || z.cam.view === "front") return z;
      // Back to the whole figure, on the face the detail was seen from (the abdomen and the arms: the front).
      return { ...z, phase: "leaving", next: { view: "front", face: z.cam.face, side: null }, motion: "out" };
    case "turn":
      if (z.phase !== "idle" || a.face === z.cam.face) return z;
      return { ...z, phase: "leaving", next: { ...z.cam, face: a.face }, motion: "turn", origin: MIDDLE };
    case "swap":
      if (z.phase !== "leaving" || !z.next) return z;
      return { ...z, cam: z.next, next: null, phase: "entering" };
    case "settle":
      if (z.phase !== "entering") return z;
      return { ...z, phase: "idle", motion: null };
  }
}
