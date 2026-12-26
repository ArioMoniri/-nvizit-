import { afterEach, describe, expect, it, vi } from "vitest";
import type { SignatureValue } from "@onvizit/ui";
import { exportSignature, isPngDataUrl, signaturePng } from "@/lib/signature";

/**
 * Real Safari (CI Mac) returned "data:," from the pad's canvas after a drawn stroke, so «İmzala» did nothing.
 * The export now rebuilds the strokes on a smaller dpr-1 canvas (typed: retries on a smaller canvas) and, if no
 * canvas can be read, reports `unreadable` so the button stays off and the pad says so.
 * jsdom has no real canvas: getContext/toDataURL are mocked.
 */

const B64 = "iVBORw0KGgo".padEnd(200, "A");
const PNG = `data:image/png;base64,${B64}`;
const SMALL_B64 = "iVBORw0KGgoSMALL".padEnd(150, "B");
const SMALL_PNG = `data:image/png;base64,${SMALL_B64}`;

type Ctx = CanvasRenderingContext2D & { calls: string[] };
function stubContext(): Ctx {
  const calls: string[] = [];
  return new Proxy({ calls } as unknown as Ctx, {
    get: (t, k) => (k === "calls" ? calls : (...args: unknown[]) => void calls.push(`${String(k)}(${args.join(",")})`)),
    set: () => true,
  });
}

/** Each fresh canvas answers toDataURL from `byWidth` (by its width), or throws when the entry is an Error. */
function stubCanvas(byWidth: Record<number, string | Error>, ctx: Ctx | null = stubContext()) {
  const widths: number[] = [];
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation((() => ctx) as unknown as HTMLCanvasElement["getContext"]);
  vi.spyOn(HTMLCanvasElement.prototype, "toDataURL").mockImplementation(function (this: HTMLCanvasElement) {
    widths.push(this.width);
    const r = byWidth[this.width] ?? "data:,";
    if (r instanceof Error) throw r;
    return r;
  });
  return { widths, ctx };
}

const strokes = [
  [
    { x: 0.1, y: 0.5, t: 0 },
    { x: 0.5, y: 0.4, t: 16 },
    { x: 0.9, y: 0.6, t: 32 },
  ],
  [{ x: 0.3, y: 0.3, t: 50 }],
];
const drawn = (dataUrl: string | null): SignatureValue => ({ kind: "drawn", strokes, dataUrl });

afterEach(() => vi.restoreAllMocks());

describe("isPngDataUrl", () => {
  it("accepts a real PNG data URL and refuses Safari's 'data:,', stubs and other types", () => {
    expect(isPngDataUrl(PNG)).toBe(true);
    expect(isPngDataUrl("data:,")).toBe(false);
    expect(isPngDataUrl("data:image/png;base64,iVBORw0KGgo=")).toBe(false);
    expect(isPngDataUrl(`data:image/jpeg;base64,${B64}`)).toBe(false);
    expect(isPngDataUrl(null)).toBe(false);
    expect(isPngDataUrl(undefined)).toBe(false);
  });
});

describe("exportSignature: drawn", () => {
  it("normal export: the pad's own PNG is used as is, no fallback canvas", () => {
    const { widths } = stubCanvas({});
    expect(exportSignature(drawn(PNG))).toEqual({ png: B64, unreadable: false });
    expect(signaturePng(drawn(PNG))).toBe(B64);
    expect(widths).toEqual([]);
  });

  it("primary export 'data:,': the strokes are rebuilt on a 600 px dpr-1 canvas and that PNG is sent", () => {
    const { widths, ctx } = stubCanvas({ 600: PNG });
    expect(exportSignature(drawn("data:,"))).toEqual({ png: B64, unreadable: false });
    expect(widths).toEqual([600]);
    // Every stroke is drawn, scaled to the 600x200 canvas.
    expect(ctx!.calls).toContain("moveTo(60,100)");
    expect(ctx!.calls).toContain("lineTo(540,120)");
    expect(ctx!.calls).toContain("moveTo(180,60)");
    expect(ctx!.calls.filter((c) => c === "stroke()")).toHaveLength(2);
  });

  it("no pad export at all (null): the same fallback", () => {
    stubCanvas({ 600: PNG });
    expect(exportSignature(drawn(null)).png).toBe(B64);
  });

  it("the 600 px canvas fails too (throws): a 300 px canvas is tried", () => {
    const { widths } = stubCanvas({ 600: new Error("The object is in an invalid state."), 300: SMALL_PNG });
    expect(exportSignature(drawn("data:,"))).toEqual({ png: SMALL_B64, unreadable: false });
    expect(widths).toEqual([600, 300]);
  });

  it("every export fails: null and the unreadable flag", () => {
    const { widths } = stubCanvas({});
    expect(exportSignature(drawn("data:,"))).toEqual({ png: null, unreadable: true });
    expect(widths).toEqual([600, 300]);
    expect(signaturePng(drawn("data:,"))).toBeNull();
  });

  it("getContext throws or gives nothing: unreadable, never an exception", () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(() => {
      throw new Error("The object is in an invalid state.");
    });
    expect(exportSignature(drawn("data:,"))).toEqual({ png: null, unreadable: true });
    vi.restoreAllMocks();
    stubCanvas({ 600: PNG }, null);
    expect(exportSignature(drawn("data:,"))).toEqual({ png: null, unreadable: true });
  });
});

describe("exportSignature: typed", () => {
  it("normal: the name on a 600x160 canvas", () => {
    const { widths, ctx } = stubCanvas({ 600: PNG });
    expect(exportSignature({ kind: "typed", text: "Ayşe Yılmaz" })).toEqual({ png: B64, unreadable: false });
    expect(widths).toEqual([600]);
    expect(ctx!.calls).toContain("fillText(Ayşe Yılmaz,24,80,552)");
  });

  it("the 600 px canvas gives 'data:,': retried on a smaller canvas", () => {
    const { widths } = stubCanvas({ 600: "data:,", 300: SMALL_PNG });
    expect(exportSignature({ kind: "typed", text: "Ayşe Yılmaz" })).toEqual({ png: SMALL_B64, unreadable: false });
    expect(widths).toEqual([600, 300]);
  });

  it("both fail: null and the unreadable flag", () => {
    stubCanvas({});
    expect(exportSignature({ kind: "typed", text: "Ayşe Yılmaz" })).toEqual({ png: null, unreadable: true });
  });
});

describe("exportSignature: nothing signed", () => {
  it("no signature is not an error", () => {
    expect(exportSignature(null)).toEqual({ png: null, unreadable: false });
  });
});
