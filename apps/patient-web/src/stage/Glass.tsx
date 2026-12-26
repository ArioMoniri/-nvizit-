"use client";
import { useEffect, useLayoutEffect, useRef, type CSSProperties, type HTMLAttributes, type ReactNode } from "react";
import { MaterialLayer } from "./material";

/**
 * Liquid Glass for the floating layer: contact shadow, backdrop blur, an SVG displacement lens on the bezel
 * (regenerated while the shape morphs), a milky tint with a legibility plate, a specular rim and an inner
 * light (style in stage.css). Where the lens cannot run (no canvas, reduced transparency, low power, a
 * browser that ignores `url()` in backdrop-filter) the plain blur of the stylesheet stays.
 */

const SVGNS = "http://www.w3.org/2000/svg";
const DEFS_ID = "sg-lens-defs";
let seq = 0;

/** The hidden `<svg><defs>` that holds one displacement filter per glass shape. */
function lensDefs(): SVGDefsElement | null {
  if (typeof document === "undefined") return null;
  const found = document.getElementById(DEFS_ID);
  if (found) return found.querySelector("defs");
  const svg = document.createElementNS(SVGNS, "svg");
  svg.id = DEFS_ID;
  svg.setAttribute("width", "0");
  svg.setAttribute("height", "0");
  svg.setAttribute("aria-hidden", "true");
  svg.style.position = "absolute";
  const defs = document.createElementNS(SVGNS, "defs");
  svg.append(defs);
  document.body.append(svg);
  return defs;
}

/** A displacement map for a rounded rectangle: neutral in the middle, bending inward across the bezel band. */
function lensMap(canvas: HTMLCanvasElement, w: number, h: number, radius: number, band: number): string | null {
  const s = 0.5;
  const W = Math.max(2, Math.round(w * s));
  const H = Math.max(2, Math.round(h * s));
  canvas.width = W;
  canvas.height = H;
  let ctx: CanvasRenderingContext2D | null = null;
  try {
    ctx = canvas.getContext("2d");
  } catch {
    ctx = null;
  }
  if (!ctx) return null;
  const img = ctx.createImageData(W, H);
  const d = img.data;
  const r = Math.min(radius, w / 2, h / 2);
  const hx = w / 2;
  const hy = h / 2;
  const sdf = (x: number, y: number) => {
    const qx = Math.abs(x - hx) - (hx - r);
    const qy = Math.abs(y - hy) - (hy - r);
    return Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0) - r;
  };
  for (let j = 0; j < H; j += 1) {
    for (let i = 0; i < W; i += 1) {
      const x = (i + 0.5) / s;
      const y = (j + 0.5) / s;
      const dist = -sdf(x, y);
      let dx = 0;
      let dy = 0;
      if (dist < band) {
        const t = Math.min(1, Math.max(0, 1 - dist / band));
        const m = 1 - Math.sqrt(1 - t * t);
        const gx = sdf(x + 1, y) - sdf(x - 1, y);
        const gy = sdf(x, y + 1) - sdf(x, y - 1);
        const gl = Math.hypot(gx, gy) || 1;
        dx = -(gx / gl) * m;
        dy = -(gy / gl) * m;
      }
      const o = (j * W + i) * 4;
      d[o] = 128 + 127 * dx;
      d[o + 1] = 128 + 127 * dy;
      d[o + 2] = 128;
      d[o + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  return canvas.toDataURL("image/png");
}

/** Chromium takes `url(#filter)` in backdrop-filter; other engines drop the whole declaration. */
function lensCapable(): boolean {
  return typeof window !== "undefined" && "chrome" in window && typeof ResizeObserver !== "undefined";
}

function applyLens(el: HTMLElement & { _lensKey?: string; _lensId?: string }, canvas: HTMLCanvasElement): void {
  const w = el.offsetWidth;
  const h = el.offsetHeight;
  if (w < 8 || h < 8) return;
  const cs = getComputedStyle(el);
  const k = (parseFloat(getComputedStyle(document.documentElement).fontSize) || 16) / 16;
  const r = parseFloat(cs.borderTopLeftRadius) || 0;
  const band = (Number(cs.getPropertyValue("--lens-band")) || 20) * k;
  const scale = (Number(cs.getPropertyValue("--lens-scale")) || 64) * k;
  const key = [w, h, Math.round(r), band, scale].join();
  if (el._lensKey === key) return;
  const defs = lensDefs();
  if (!defs) return;
  const url = lensMap(canvas, w, h, r, Math.min(band, Math.min(w, h) / 2));
  if (!url) return;
  el._lensKey = key;
  const id = (el._lensId ??= `sg-lens-${++seq}`);
  let f = document.getElementById(id);
  if (!f) {
    f = document.createElementNS(SVGNS, "filter") as unknown as HTMLElement;
    f.id = id;
    f.setAttribute("filterUnits", "userSpaceOnUse");
    f.setAttribute("primitiveUnits", "userSpaceOnUse");
    f.setAttribute("color-interpolation-filters", "sRGB");
    defs.appendChild(f);
  }
  f.setAttribute("x", "0");
  f.setAttribute("y", "0");
  f.setAttribute("width", String(w));
  f.setAttribute("height", String(h));
  f.replaceChildren();
  const add = (tag: string, attrs: Record<string, string>) => {
    const n = document.createElementNS(SVGNS, tag);
    for (const [a, v] of Object.entries(attrs)) n.setAttribute(a, v);
    f.appendChild(n);
  };
  add("feImage", { href: url, x: "0", y: "0", width: String(w), height: String(h), preserveAspectRatio: "none", result: "map" });
  // Three passes at slightly different strengths: a thin chromatic fringe on the bezel only.
  const pass = (out: string, strength: number, matrix: string, ch: string) => {
    add("feDisplacementMap", { in: "SourceGraphic", in2: "map", scale: String(scale * strength), xChannelSelector: "R", yChannelSelector: "G", result: `d${ch}` });
    add("feColorMatrix", { in: `d${ch}`, type: "matrix", values: matrix, result: out });
  };
  pass("r", 1, "1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0", "r");
  pass("g", 0.96, "0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0", "g");
  pass("b", 0.92, "0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0", "b");
  add("feBlend", { in: "r", in2: "g", mode: "screen", result: "rg" });
  add("feBlend", { in: "rg", in2: "b", mode: "screen" });
  el.style.setProperty("--lens", `blur(var(--blur)) url(#${id}) saturate(1.35) brightness(var(--bright, 1))`);
}

export interface GlassSize {
  w: number;
  h: number;
}

export function Glass({
  as: Tag = "div",
  variant,
  fit = false,
  gone = false,
  lens = true,
  material,
  onSize,
  className = "",
  style,
  children,
  ...rest
}: {
  as?: "div" | "nav" | "aside";
  variant?: "tray" | "thick";
  /** The shape takes the size of its content, so a content change is a morph of the same element. */
  fit?: boolean;
  /** Parked: invisible, not focusable, not in the accessibility tree. */
  gone?: boolean;
  lens?: boolean;
  /**
   * v1.0.1 (owner's pick B): the Glisse material under this glass. "flat" frosts and lights the rim, "bend"
   * also bends where the frame-rate check allows. By default the tray (the key dock) is flat and the thick
   * sheet bends; the other glass keeps its own lens.
   */
  material?: "flat" | "bend" | "none";
  onSize?: (size: GlassSize) => void;
  className?: string;
  style?: CSSProperties;
  children: ReactNode;
} & Omit<HTMLAttributes<HTMLElement>, "className" | "style" | "children">) {
  const mt = material ?? (variant === "tray" ? "flat" : variant === "thick" ? "bend" : "none");
  const ownLens = lens && mt === "none";
  const outer = useRef<HTMLElement | null>(null);
  const inner = useRef<HTMLDivElement | null>(null);
  const canvas = useRef<HTMLCanvasElement | null>(null);
  const sized = useRef(onSize);
  useEffect(() => {
    sized.current = onSize;
  });

  // Fit: the outer follows the inner's size (width, height, capsule or sheet radius).
  useLayoutEffect(() => {
    const out = outer.current;
    const inn = inner.current;
    if (!fit || !out || !inn) return;
    // An empty shape (a tray with nothing in it yet) has no size to morph from: its first content takes its
    // size at once; a morph from the empty shape moved everything in it after first paint (decision 190).
    let wasEmpty = true;
    const apply = () => {
      const w = inn.offsetWidth;
      const h = inn.offsetHeight;
      const empty = inn.childElementCount === 0;
      const jump = wasEmpty && !empty;
      wasEmpty = empty;
      const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
      if (jump) out.style.transition = "none";
      out.style.width = `${w}px`;
      out.style.height = `${h}px`;
      out.style.borderRadius = `${h <= 5.6 * rem ? h / 2 : 2 * rem}px`;
      if (jump) {
        void out.offsetWidth; // the size lands without the transition
        out.style.removeProperty("transition");
      }
      out.style.setProperty("--w", `${w}px`);
      sized.current?.({ w, h });
    };
    apply();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(apply);
    ro.observe(inn);
    return () => ro.disconnect();
  }, [fit]);

  useEffect(() => {
    const el = outer.current;
    if (!el || !ownLens || !lensCapable()) {
      el?.style.removeProperty("--lens");
      return;
    }
    const c = (canvas.current ??= document.createElement("canvas"));
    const run = () => applyLens(el, c);
    run();
    const ro = new ResizeObserver(run);
    ro.observe(el);
    return () => {
      ro.disconnect();
      const id = (el as HTMLElement & { _lensId?: string })._lensId;
      if (id) document.getElementById(id)?.remove();
      (el as HTMLElement & { _lensKey?: string; _lensId?: string })._lensKey = undefined;
      (el as HTMLElement & { _lensId?: string })._lensId = undefined;
    };
  }, [ownLens]);

  /** A ripple of light through the glass from the touch point. */
  const ripple = (e: React.PointerEvent<HTMLElement>) => {
    const g = outer.current;
    if (!g) return;
    const b = g.getBoundingClientRect();
    if (b.width === 0 || b.height === 0) return;
    g.style.setProperty("--px", `${((e.clientX - b.left) / b.width) * 100}%`);
    g.style.setProperty("--py", `${((e.clientY - b.top) / b.height) * 100}%`);
    g.classList.remove("is-rip");
    void g.offsetWidth;
    g.classList.add("is-rip");
  };

  const cls = ["sg-glass", variant ? `sg-glass--${variant}` : "", gone ? "is-gone" : "", mt !== "none" ? `has-mt has-mt--${mt}` : "", className].filter(Boolean).join(" ");
  const T = Tag as "div";
  return (
    <T ref={outer as React.Ref<HTMLDivElement>} className={cls} style={style} onPointerDown={ripple} aria-hidden={gone || undefined} inert={gone || undefined} {...rest}>
      {mt !== "none" ? <MaterialLayer kind={mt} /> : null}
      <i className="sg-plate" aria-hidden="true" />
      {fit ? (
        <div className="sg-in" ref={inner}>
          {children}
        </div>
      ) : (
        children
      )}
    </T>
  );
}
