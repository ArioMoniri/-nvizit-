"use client";
/**
 * The booth's one way to Glisse (v1.0.1, owner's pick B): Glisse is the material, our colours, sizes and flows
 * stay. Frost, tint and the lit rim everywhere it is used; the bend only on the Dynamic Island and the open
 * sheets, and only once a short frame-rate check says this screen keeps up (≥ 50 fps). A slow kiosk, reduced
 * motion or reduced transparency keeps the frost without the bend. The rest of the page never bends: the
 * root layout sets data-glisse-refraction="off" on <html>.
 *
 * Teams import from here, never from "glisse": FlatGlass (never bends), SheetGlass (bends where allowed),
 * MaterialLayer (a glass layer under an existing element's content), KeyGlass (the rim on a solid key).
 */
import { Glass as GlisseGlass } from "glisse";
import { useEffect, useSyncExternalStore, type ComponentProps } from "react";

declare global {
  interface Window {
    /** Tests: "on" or "off" skips the check (deterministic screenshots). */
    __ONVIZIT_BEND__?: "on" | "off";
    /** Tests: "on" or "off" skips the check for the keys' frost (deterministic screenshots). */
    __ONVIZIT_KEYFROST__?: "on" | "off";
  }
}

/** The fewest frames a second for the bend. */
export const BEND_FPS = 50;
/** The check waits for the welcome (OrbIntro, 2.2 s) to be over, then counts frames for this long. */
const WAIT_MS = 2600;
const PROBE_MS = 1000;

let bend: boolean | null = null;
let started = false;
const subs = new Set<() => void>();
const set = (v: boolean) => {
  bend = v;
  subs.forEach((f) => f());
};

/** Reduced motion or transparency (the OS, or the booth's own setting) keeps the frost without the bend. */
export function quietMaterial(): boolean {
  if (typeof window === "undefined") return true;
  const mq = (q: string) => typeof window.matchMedia === "function" && window.matchMedia(q).matches;
  return mq("(prefers-reduced-motion: reduce)") || mq("(prefers-reduced-transparency: reduce)") || document.documentElement.dataset.motion === "reduce";
}

/** Frames per second over `ms`, by requestAnimationFrame. */
export function countFrames(ms = PROBE_MS): Promise<number> {
  return new Promise((done) => {
    if (typeof requestAnimationFrame !== "function") return done(0);
    let n = 0;
    let t0 = 0;
    const tick = (t: number) => {
      if (!t0) t0 = t;
      else n += 1;
      if (t - t0 < ms) requestAnimationFrame(tick);
      else done((n * 1000) / Math.max(1, t - t0));
    };
    requestAnimationFrame(tick);
  });
}

/**
 * The keys' frost (owner, v1.0.1: "only on slow screens"): the backdrop filter (blur and saturation) behind every
 * stage key (.sg-key: keyboard, send and voice, number pad and Go, yes/no) stays wherever the screen keeps up, and
 * only a screen that fails the same frame-rate check (< BEND_FPS) drops it. So the probe now runs under reduced
 * motion too (it used to be skipped there); the bend still comes out off.
 * The keys keep their tint, rim and light; every other control keeps the full glass (glisse.css,
 * html[data-key-frost="off"]). Reduced motion alone does not drop it: only the frame rate does (reduced
 * transparency already drops every frost).
 */
function keyFrost(on: boolean) {
  if (on) delete document.documentElement.dataset.keyFrost;
  else document.documentElement.dataset.keyFrost = "off";
}

function start() {
  if (started || typeof window === "undefined") return;
  started = true;
  const forced = window.__ONVIZIT_BEND__;
  const frost = window.__ONVIZIT_KEYFROST__;
  if (frost) keyFrost(frost === "on");
  if (forced) set(forced === "on");
  else if (quietMaterial()) set(false);
  if ((forced || quietMaterial()) && frost) return;
  window.setTimeout(() => {
    void countFrames().then((fps) => {
      if (!frost) keyFrost(fps >= BEND_FPS);
      if (!forced) set(fps >= BEND_FPS && !quietMaterial());
    });
  }, WAIT_MS);
}

/** Tests only. */
export function resetMaterial(v: boolean | null = null) {
  if (typeof document !== "undefined") delete document.documentElement.dataset.keyFrost;
  bend = v;
  started = v !== null;
  subs.forEach((f) => f());
}

/** Whether the bend may run here: false until the check has passed. */
export function useBend(): boolean {
  const ok = useSyncExternalStore(
    (f) => {
      subs.add(f);
      return () => subs.delete(f);
    },
    () => bend === true,
    () => false,
  );
  useEffect(start, []);
  return ok;
}

type GlassProps = ComponentProps<typeof GlisseGlass>;

/** Glisse glass that never bends (keys, dock, tiles, paper's frame). */
export function FlatGlass(props: GlassProps) {
  return (
    <span className="mt-scope" data-glisse-refraction="off">
      <GlisseGlass {...props} />
    </span>
  );
}

/** Glisse glass that bends where the check allows (the Island, the open sheets). */
export function SheetGlass(props: GlassProps) {
  const ok = useBend();
  return (
    <span className="mt-scope" data-glisse-refraction={ok ? "on" : "off"}>
      <GlisseGlass {...props} />
    </span>
  );
}

/** A glass layer under an existing element's content: the element keeps its own markup and behaviour. */
export function MaterialLayer({ kind }: { kind: "flat" | "bend" }) {
  const ok = useBend();
  return (
    <span className="mt-layer" data-glisse-refraction={kind === "bend" && ok ? "on" : "off"} aria-hidden="true">
      <GlisseGlass className="mt-glass" />
    </span>
  );
}

/** The lit rim on a solid key: the key keeps its fill, the glass adds its edge light, never a bend. */
export function KeyGlass() {
  return (
    <span className="mt-layer mt-layer--key" data-glisse-refraction="off" aria-hidden="true">
      <GlisseGlass className="mt-glass" />
    </span>
  );
}
