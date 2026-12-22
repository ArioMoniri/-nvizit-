import { gsap } from "gsap";

/**
 * PROTOTYPE A (owner's choice to make): item-level tap movements, where the object itself acts instead of
 * the whole picture moving. A picture is drawn as stacked layers in the same render style (one
 * render each, aligned in one frame: `public/stage/icons/layers/`), and GSAP (bundled, nothing fetched)
 * animates the parts:
 *  - `glass-1` (Ara sıra): the empty glass stays; the wine rises inside it as a stream pours in from above,
 *    its surface sloshing a little before it settles; the stream thins and is gone;
 *  - `toilet-roll` (İshal): the sheet unfurls from under the roll across the floor, its end curling, and the
 *    roll gives a little as the paper comes off.
 * Only with `stage.icon_animations` on and never under reduced motion (the caller checks). At rest the layers
 * show the finished picture, so a tile looks the same whether it moves or not.
 */
export interface Layered {
  /** layer files under /stage/icons/layers/, bottom first */
  layers: readonly { file: string; part: string }[];
  /** a drawn part over the layers (the pour stream) */
  stream?: boolean;
  /** how long the tap's movement runs (the answer waits for it) */
  ms: number;
}

export const LAYERED: Readonly<Record<string, Layered>> = {
  "glass-1": { layers: [{ file: "glass-1-empty", part: "glass" }, { file: "glass-1-full", part: "wine" }], stream: true, ms: 640 },
  "toilet-roll": { layers: [{ file: "toilet-roll-sheet", part: "sheet" }, { file: "toilet-roll-roll", part: "roll" }], ms: 600 },
};

export const layerSrc = (file: string) => `/stage/icons/layers/${file}.webp`;

/** The wine level at rest (top of the surface) and the glass floor, as % of the picture's height. */
const WINE_TOP = 34;
const WINE_FLOOR = 97;

const running = new WeakMap<HTMLElement, gsap.core.Timeline>();

/** Where the loose sheet starts, under the roll (% of the picture's width). */
const SHEET_START = 26;

/** Play the item-level movement on a layered picture; returns its duration. */
export function playLayered(el: HTMLElement, icon: string): number {
  const spec = LAYERED[icon];
  if (!spec) return 0;
  const part = (p: string) => el.querySelector<HTMLElement>(`[data-part="${p}"]`);
  // a tap while one runs starts it again from the beginning, never stacks a second one on it
  running.get(el)?.progress(1).kill();
  el.dataset.anim = icon;
  const done = () => {
    delete el.dataset.anim;
    running.delete(el);
  };
  if (icon === "glass-1") {
    const wine = part("wine")!;
    const stream = part("stream")!;
    const s = { lvl: WINE_FLOOR, tilt: 0 };
    const clip = () => {
      wine.style.clipPath = `polygon(0% ${s.lvl - s.tilt}%, 100% ${s.lvl + s.tilt}%, 100% 100%, 0% 100%)`;
    };
    const rest = () => {
      wine.style.clipPath = "";
      gsap.set(stream, { opacity: 0, scaleX: 1, scaleY: 1 });
      done();
    };
    const tl = gsap.timeline({ onComplete: rest, onInterrupt: rest });
    // the stream falls in, the wine rises under it with a small slosh, the stream thins out and is gone
    tl.fromTo(stream, { opacity: 1, scaleY: 0, scaleX: 1, transformOrigin: "50% 0%" }, { scaleY: 1, duration: 0.12, ease: "power2.in" }, 0)
      .fromTo(s, { lvl: WINE_FLOOR, tilt: 0 }, { lvl: WINE_TOP + 2, duration: 0.38, ease: "power1.out", onUpdate: clip }, 0.08)
      .to(s, { tilt: 2.4, duration: 0.1, ease: "sine.out", onUpdate: clip }, 0.3)
      .to(s, { tilt: -1.6, lvl: WINE_TOP, duration: 0.12, ease: "sine.inOut", onUpdate: clip }, 0.4)
      .to(s, { tilt: 0, duration: 0.12, ease: "sine.inOut", onUpdate: clip }, 0.52)
      .fromTo(stream, { scaleX: 1, opacity: 1 }, { scaleX: 0.25, opacity: 0, duration: 0.16, ease: "power1.in", immediateRender: false }, 0.36);
    running.set(el, tl);
    clip();
    return spec.ms;
  }
  if (icon === "toilet-roll") {
    const sheet = part("sheet")!;
    const roll = part("roll")!;
    const s = { open: SHEET_START };
    const clip = () => {
      // unfurls away from the roll (the picture is the same in Arabic, so the paper runs the same way)
      sheet.style.clipPath = `inset(0 ${100 - s.open}% 0 0)`;
    };
    const rest = () => {
      sheet.style.clipPath = "";
      gsap.set([sheet, roll], { x: 0, rotation: 0 });
      done();
    };
    const tl = gsap.timeline({ onComplete: rest, onInterrupt: rest });
    tl.to(s, { open: 100, duration: 0.5, ease: "power2.out", onUpdate: clip }, 0)
      // the end curls up as it runs, then lies down
      .fromTo(sheet, { rotation: -5, transformOrigin: "28% 78%" }, { rotation: 0, duration: 0.55, ease: "back.out(2)" }, 0)
      // the roll gives a little as the paper comes off it
      .to(roll, { x: -4, rotation: -2.5, transformOrigin: "50% 100%", duration: 0.18, ease: "power2.out" }, 0)
      .to(roll, { x: 0, rotation: 0, duration: 0.32, ease: "back.out(2.4)" }, 0.18);
    running.set(el, tl);
    clip();
    return spec.ms;
  }
  done();
  return 0;
}
