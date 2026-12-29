import type { SignaturePoint, SignatureValue } from "@onvizit/ui";

const PNG_PREFIX = "data:image/png;base64,";
/** Shorter than this is no real PNG (Safari has been seen to return "data:," from a drawn canvas). */
const MIN_PNG_DATA_URL = 100;
const INK = "#1C1C1E";

type Size = readonly [width: number, height: number];
type Paint = (g: CanvasRenderingContext2D, w: number, h: number) => void;

/** Fallback canvases, largest first: dpr 1 and at most 600 px wide, a backing store small enough to read back. */
const STROKE_SIZES: readonly Size[] = [
  [600, 200],
  [300, 100],
];
const TYPED_SIZES: readonly Size[] = [
  [600, 160],
  [300, 80],
];

export type SignatureExport = {
  /** Base64 PNG (no data: prefix) for POST /signature, or null. */
  png: string | null;
  /** A signature is there but no canvas gave a readable PNG: «İmzala» stays off and the pad says so. */
  unreadable: boolean;
};

/** A data URL that really carries a PNG (not "data:," or a stub). */
export function isPngDataUrl(dataUrl: string | null | undefined): dataUrl is string {
  return typeof dataUrl === "string" && dataUrl.startsWith(PNG_PREFIX) && dataUrl.length >= MIN_PNG_DATA_URL;
}

/** Paints a fresh canvas and exports it; null when getContext/toDataURL throw or the result is no PNG. */
function render([width, height]: Size, paint: Paint): string | null {
  try {
    const c = document.createElement("canvas");
    c.width = width;
    c.height = height;
    const g = c.getContext("2d");
    if (!g) return null;
    paint(g, width, height);
    const dataUrl = c.toDataURL("image/png");
    return isPngDataUrl(dataUrl) ? dataUrl : null;
  } catch {
    return null;
  }
}

function firstReadable(sizes: readonly Size[], paint: Paint): string | null {
  for (const size of sizes) {
    const dataUrl = render(size, paint);
    if (dataUrl) return dataUrl;
  }
  return null;
}

/** The pad's normalised (0..1) strokes as round-capped polylines. */
const paintStrokes =
  (strokes: SignaturePoint[][]): Paint =>
  (g, w, h) => {
    g.lineCap = "round";
    g.lineJoin = "round";
    g.strokeStyle = INK;
    g.lineWidth = Math.max(1.5, w / 200);
    for (const s of strokes) {
      const first = s[0];
      if (!first) continue;
      g.beginPath();
      g.moveTo(first.x * w, first.y * h);
      if (s.length === 1) g.lineTo(first.x * w + 0.1, first.y * h);
      for (const p of s.slice(1)) g.lineTo(p.x * w, p.y * h);
      g.stroke();
    }
  };

/** The typed name (at 600x160: the original 48px italic Manrope with 24px margins; smaller sizes scale it). */
const paintTyped =
  (text: string): Paint =>
  (g, w, h) => {
    g.fillStyle = "#FFFFFF";
    g.fillRect(0, 0, w, h);
    g.fillStyle = INK;
    g.font = `italic 600 ${Math.round(h * 0.3)}px Manrope, system-ui, sans-serif`;
    g.textBaseline = "middle";
    g.fillText(text, w * 0.04, h / 2, w * 0.92);
  };

/**
 * The signature as a PNG. Drawn: the pad's own export, else the strokes rebuilt on a smaller dpr-1 canvas
 * (Safari can return "data:," for the pad's canvas). Typed: the name on a 600x160 canvas, else a smaller one.
 */
export function exportSignature(v: SignatureValue | null): SignatureExport {
  if (!v) return { png: null, unreadable: false };
  let dataUrl: string | null;
  if (v.kind === "drawn") {
    dataUrl = isPngDataUrl(v.dataUrl) ? v.dataUrl : v.strokes.length ? firstReadable(STROKE_SIZES, paintStrokes(v.strokes)) : null;
  } else {
    dataUrl = firstReadable(TYPED_SIZES, paintTyped(v.text));
  }
  return dataUrl ? { png: dataUrl.slice(PNG_PREFIX.length), unreadable: false } : { png: null, unreadable: true };
}

/** Base64 PNG (no data: prefix) for POST /signature, or null when there is none or it cannot be read. */
export function signaturePng(v: SignatureValue | null): string | null {
  return exportSignature(v).png;
}
