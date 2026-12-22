import { gsap } from "gsap";

/**
 * PROTOTYPE A+ (head-to-head with image-to-video clips): item-level tap movements, where the object itself
 * acts. A picture is stacked layers in the v5 render style, aligned in one 320 x 320 frame
 * (`public/stage/icons/layers/`), plus a small drawn overlay, and GSAP (bundled, nothing fetched) moves them:
 *  - `glass-1` (Ara sıra): a stream falls in, thinning and wobbling (an SVG turbulence field stepped every
 *    frame), a few droplets fall with it, the wine rises with a lit meniscus and a ripple ring, a highlight
 *    slides over the surface, then the stream breaks off and the surface settles into the still;
 *  - `toilet-roll` (İshal): the sheet unfurls from under the roll, a soft curl and a soft shadow riding its
 *    leading edge, the roll giving a little as the paper comes off.
 * Only with `stage.icon_animations` on and never under reduced motion (the caller checks). At rest the layers
 * show the finished still, so a tile looks the same whether it moves or not.
 */
export interface Layered {
  /** layer files under /stage/icons/layers/, bottom first */
  layers: readonly { file: string; part: string }[];
  /** the drawn overlay over the layers */
  overlay: "pour" | "unroll";
  /** how long the tap's movement runs (the answer waits for it) */
  ms: number;
}

export const LAYERED: Readonly<Record<string, Layered>> = {
  "glass-1": { layers: [{ file: "glass-1-empty", part: "glass" }, { file: "glass-1-full", part: "wine" }], overlay: "pour", ms: 900 },
  "toilet-roll": { layers: [{ file: "toilet-roll-sheet", part: "sheet" }, { file: "toilet-roll-roll", part: "roll" }], overlay: "unroll", ms: 700 },
};

export const layerSrc = (file: string) => `/stage/icons/layers/${file}.webp`;

// geometry of the 320 x 320 layer frame (measured on the renders)
const CX = 156;
const WINE_TOP_Y = 120;
const FLOOR_Y = 312;
/** the glass's inner half-width at a height (outer silhouette less the wall) */
const WALL: [number, number][] = [
  [100, 108],
  [120, 111],
  [160, 116],
  [200, 115],
  [240, 104],
  [280, 78],
  [300, 60],
  [312, 44],
];
const innerHalf = (y: number) => {
  for (let n = 1; n < WALL.length; n++) {
    const [y0, w0] = WALL[n - 1]!;
    const [y1, w1] = WALL[n]!;
    if (y <= y1) return w0 + ((w1 - w0) * (Math.max(y, y0) - y0)) / (y1 - y0);
  }
  return WALL.at(-1)![1];
};
/** where the loose sheet starts (under the roll) and ends, and its floor line */
const SHEET_X0 = 78;
const SHEET_X1 = 320;

/** The drawn parts over the layers; hidden at rest. */
export function LayerOverlay({ kind }: { kind: Layered["overlay"] }) {
  if (kind === "pour")
    return (
      <svg className="sg-ov" viewBox="0 0 320 320" aria-hidden="true" focusable="false">
        <defs>
          <filter id="sg-wob" x="-200%" y="0" width="500%" height="100%">
            <feTurbulence type="fractalNoise" baseFrequency="0.015 0.06" numOctaves="1" seed="1" data-part="noise" />
            <feDisplacementMap in="SourceGraphic" scale="6" xChannelSelector="R" yChannelSelector="G" />
          </filter>
          <linearGradient id="sg-strm" x1="0" x2="1">
            <stop offset="0" stopColor="#4a0a15" />
            <stop offset="0.42" stopColor="#a3283b" />
            <stop offset="0.58" stopColor="#d9707d" />
            <stop offset="1" stopColor="#5a0e1b" />
          </linearGradient>
          <radialGradient id="sg-surf" cx="0.42" cy="0.4" r="0.7">
            <stop offset="0" stopColor="#b8505c" />
            <stop offset="0.6" stopColor="#8a2030" />
            <stop offset="1" stopColor="#5e1120" />
          </radialGradient>
        </defs>
        <g data-part="stream" opacity="0">
          <rect data-part="jet" x={CX - 3.5} y="-12" width="7" height="140" rx="3.5" fill="url(#sg-strm)" filter="url(#sg-wob)" />
        </g>
        <g fill="#8e1d2e" data-part="drops" opacity="0">
          <circle cx={CX - 9} cy="0" r="2.6" />
          <circle cx={CX + 8} cy="0" r="2" />
          <circle cx={CX + 2} cy="0" r="1.6" />
        </g>
        <g data-part="surface" opacity="0">
          <ellipse data-part="menis" cx={CX} cy={WINE_TOP_Y} rx="110" ry="9" fill="url(#sg-surf)" />
          <ellipse data-part="spec" cx={CX - 40} cy={WINE_TOP_Y - 2} rx="26" ry="2.6" fill="#fff" opacity="0.45" />
          <ellipse data-part="ring" cx={CX} cy={WINE_TOP_Y} rx="8" ry="1.5" fill="none" stroke="#f3c3c9" strokeWidth="1.4" opacity="0" />
        </g>
      </svg>
    );
  return (
    <svg className="sg-ov" viewBox="0 0 320 320" aria-hidden="true" focusable="false">
      <defs>
        <filter id="sg-soft" x="-50%" y="-200%" width="200%" height="500%">
          <feGaussianBlur stdDeviation="3" />
        </filter>
        <linearGradient id="sg-curl" x1="0" x2="1">
          <stop offset="0" stopColor="#d9d6cf" />
          <stop offset="0.45" stopColor="#ffffff" />
          <stop offset="1" stopColor="#e6e3dc" />
        </linearGradient>
      </defs>
      <ellipse data-part="shadow" cx={SHEET_X0} cy="270" rx="16" ry="4" fill="#1d1d1f" opacity="0" filter="url(#sg-soft)" />
      <g data-part="curl" opacity="0">
        <ellipse cx="0" cy="238" rx="7" ry="26" fill="url(#sg-curl)" />
        <path d="M -5 214 Q 4 238 -5 262" fill="none" stroke="#cfcac1" strokeWidth="1" strokeDasharray="2 3" />
      </g>
    </svg>
  );
}

const running = new WeakMap<HTMLElement, gsap.core.Timeline>();

/** Play the item-level movement on a layered picture; returns its duration. */
export function playLayered(el: HTMLElement, icon: string): number {
  const spec = LAYERED[icon];
  if (!spec) return 0;
  const q = <T extends Element = HTMLElement>(p: string) => el.querySelector<T>(`[data-part="${p}"]`)!;
  // a tap while one runs starts it again from the beginning, never stacks a second one on it
  running.get(el)?.progress(1).kill();
  el.dataset.anim = icon;
  const done = () => {
    delete el.dataset.anim;
    running.delete(el);
  };
  if (icon === "glass-1") {
    const wine = q("wine");
    const stream = q<SVGGElement>("stream");
    const jet = q<SVGRectElement>("jet");
    const noise = q<SVGElement>("noise");
    const drops = q<SVGGElement>("drops");
    const surface = q<SVGGElement>("surface");
    const menis = q<SVGEllipseElement>("menis");
    const spec_ = q<SVGEllipseElement>("spec");
    const ring = q<SVGEllipseElement>("ring");
    const s = { y: FLOOR_Y, tilt: 0, w: 7, seed: 1 };
    const draw = () => {
      const pctY = (s.y / 320) * 100;
      const t = (s.tilt / 320) * 100;
      wine.style.clipPath = `polygon(0% ${pctY - t}%, 100% ${pctY + t}%, 100% 100%, 0% 100%)`;
      const rx = innerHalf(s.y);
      menis.setAttribute("cy", String(s.y));
      menis.setAttribute("rx", String(rx));
      menis.setAttribute("ry", String(Math.max(3, rx * 0.08)));
      menis.setAttribute("transform", `rotate(${(s.tilt / rx) * 57} ${CX} ${s.y})`);
      spec_.setAttribute("cy", String(s.y - 2));
      ring.setAttribute("cy", String(s.y));
      jet.setAttribute("height", String(Math.max(0, s.y + 12)));
      jet.setAttribute("width", String(s.w));
      jet.setAttribute("x", String(CX - s.w / 2));
      noise.setAttribute("seed", String(Math.round(s.seed)));
    };
    const rest = () => {
      wine.style.clipPath = "";
      gsap.set([stream, drops, surface], { opacity: 0 });
      done();
    };
    const tl = gsap.timeline({ onComplete: rest, onInterrupt: rest, onUpdate: draw });
    tl.set(stream, { opacity: 1 }, 0)
      .set(surface, { opacity: 1 }, 0)
      // the stream wobbles all the way (a new turbulence seed every few frames)
      .fromTo(s, { seed: 1 }, { seed: 40, duration: 0.8, ease: "none" }, 0)
      // the stream reaches the floor, then the wine rises fast, slower as it fills
      .fromTo(s, { y: FLOOR_Y }, { y: WINE_TOP_Y + 3, duration: 0.52, ease: "power2.out" }, 0.08)
      // droplets fall beside the stream
      .fromTo(drops, { opacity: 1, y: 0 }, { y: 200, duration: 0.3, ease: "power2.in", stagger: 0.05 }, 0.1)
      .to(drops, { opacity: 0, duration: 0.05 }, 0.38)
      // the stream thins and breaks off; the surface sloshes once and settles at its level
      .to(s, { w: 2.2, duration: 0.2, ease: "power1.in" }, 0.42)
      .to(stream, { opacity: 0, duration: 0.08 }, 0.6)
      .to(s, { tilt: 5, duration: 0.12, ease: "sine.out" }, 0.55)
      .to(s, { tilt: -3, y: WINE_TOP_Y, duration: 0.14, ease: "sine.inOut" }, 0.67)
      .to(s, { tilt: 0, duration: 0.12, ease: "sine.inOut" }, 0.81)
      // a ripple ring spreads where the stream hit; a highlight slides over the surface
      .fromTo(ring, { attr: { rx: 6, ry: 1.2 }, opacity: 0.9 }, { attr: { rx: 70, ry: 6 }, opacity: 0, duration: 0.45, ease: "power1.out" }, 0.3)
      .fromTo(spec_, { attr: { cx: CX - 60 }, opacity: 0.5 }, { attr: { cx: CX + 30 }, opacity: 0.15, duration: 0.6, ease: "sine.inOut" }, 0.25)
      // the drawn surface hands over to the still's own
      .to(surface, { opacity: 0, duration: 0.12 }, 0.78);
    running.set(el, tl);
    draw();
    return spec.ms;
  }
  if (icon === "toilet-roll") {
    const sheet = q("sheet");
    const roll = q("roll");
    const shadow = q<SVGEllipseElement>("shadow");
    const curl = q<SVGGElement>("curl");
    const s = { x: SHEET_X0 };
    const draw = () => {
      sheet.style.clipPath = `inset(0 ${100 - (s.x / 320) * 100}% 0 0)`;
      shadow.setAttribute("cx", String(s.x - 6));
      curl.setAttribute("transform", `translate(${s.x - 2} 0)`);
    };
    const rest = () => {
      sheet.style.clipPath = "";
      gsap.set(roll, { x: 0, rotation: 0 });
      gsap.set([shadow, curl], { opacity: 0 });
      done();
    };
    const tl = gsap.timeline({ onComplete: rest, onInterrupt: rest, onUpdate: draw });
    tl.fromTo(s, { x: SHEET_X0 }, { x: SHEET_X1, duration: 0.58, ease: "power2.out" }, 0)
      // the curl rides the leading edge and lays down as the sheet comes to rest
      .fromTo(curl, { opacity: 1, scaleX: 1 }, { opacity: 0, duration: 0.2, ease: "power1.in" }, 0.48)
      .fromTo(shadow, { opacity: 0.28 }, { opacity: 0, duration: 0.2 }, 0.48)
      // the roll gives a little as the paper comes off it
      .to(roll, { x: -4, rotation: -2.5, transformOrigin: "50% 100%", duration: 0.18, ease: "power2.out" }, 0)
      .to(roll, { x: 0, rotation: 0, duration: 0.34, ease: "back.out(2.4)" }, 0.18);
    running.set(el, tl);
    draw();
    return spec.ms;
  }
  done();
  return 0;
}
