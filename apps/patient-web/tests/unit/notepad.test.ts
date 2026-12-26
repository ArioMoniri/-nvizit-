import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { HOST_CLIPS, MANIFEST } from "@/stage/mascot";
import { CAMERA_IN, CLIP_PX, FRAME, INK_IN, ZOOM_CAP, ZOOM_CAP_LARGE, arrivedAt, cameraAt, figureFrame, framing, padAt, pageAt, pageTarget, zoomCap } from "@/stage/notepad";
import { sceneClip } from "@/stage/scene";

const pub = (path: string) => resolve(__dirname, "../../public", `.${path}`);

describe("RB-62: Viva shows her notepad", () => {
  const clip = sceneClip("notepad_show")!;
  const page = clip.page!;

  it("her notepad clip and its still are bundled (nothing is fetched at run time) and loaded ahead", () => {
    expect(clip).toMatchObject({ file: "/stage/clips/notepad-show.mp4", loop: null });
    expect(existsSync(pub(clip.file))).toBe(true);
    expect(existsSync(pub(page.still))).toBe(true);
    expect(HOST_CLIPS).toContain(clip.file);
    // The lift starts before the page faces the screen; she holds it before the way down begins.
    expect(clip.from!).toBeLessThan(page.shown);
    expect(page.shown).toBeLessThan(page.flat);
    expect(clip.to!).toBeLessThan(page.back[0]);
    expect(page.back[1]).toBeCloseTo(clip.duration, 2);
    expect(MANIFEST.scenes?.notepad_show).toBe(clip);
  });

  it("the page follows the tracked samples, then holds still", () => {
    const [x, y, w, h] = page.rect;
    expect(pageAt(page, page.flat + 1)).toEqual({ x, y, w, h });
    const first = page.track[0]!;
    expect(pageAt(page, 0)).toEqual({ x: first[1], y: first[2], w: first[3], h: first[4] });
    const a = page.track[1]!;
    const b = page.track[2]!;
    const mid = pageAt(page, (a[0] + b[0]) / 2);
    expect(mid.y).toBeCloseTo((a[2] + b[2]) / 2, 5);
  });

  it("her face stays in the picture over the notepad, and the clip is never shown past its cap (round 3; round 4 on a large screen)", () => {
    const aspect = page.rect[2] / page.rect[3];
    for (const view of [
      { w: 390, h: 844, reserve: 68 },
      { w: 820, h: 1180, reserve: 80 },
      { w: 1080, h: 1920, reserve: 96 },
      { w: 1920, h: 1080, reserve: 80 },
    ]) {
      const f = framing(view, view.reserve);
      const target = pageTarget(view, page, view.reserve);
      // Never past the cap: on a large screen her scarf and fingers stay as sharp as the type over them.
      expect(f.s).toBeLessThanOrEqual(zoomCap(view) * CLIP_PX + 1e-6);
      // Her eyes (0.30 of her frame) in the picture, below the top edge.
      expect(f.y + FRAME.eyesTop * f.s).toBeGreaterThanOrEqual(-0.5);
      // The page at its own shape, centred across, and the notepad's foot above the tools.
      expect(target.w / target.h).toBeCloseTo(aspect, 5);
      expect(target.x + target.w / 2).toBeCloseTo(view.w / 2, 5);
      expect(f.y + FRAME.padFoot * f.s).toBeLessThanOrEqual(view.h - view.reserve + 0.5);
      expect(target.w).toBeCloseTo(page.rect[2] * f.s, 5);
    }
    // A phone: about the framing of her lift at 2.95 s (page about 220 px wide), at most 1.35 times the clip.
    const phone = pageTarget({ w: 390, h: 844 }, page, 68);
    expect(phone.w).toBeGreaterThan(205);
    expect(phone.w).toBeLessThan(240);
    expect(zoomCap({ w: 390 })).toBe(ZOOM_CAP);
    // Round 4: on the portrait kiosk the notepad is read at arm's length: the page about half the screen
    // wide (the sharper picture of the held pose lies over her while she holds it), her eyes still in view.
    const kiosk = pageTarget({ w: 1080, h: 1920 }, page, 96);
    expect(kiosk.w).toBeGreaterThan(480);
    expect(framing({ w: 1080, h: 1920 }, 96).s).toBeLessThanOrEqual(ZOOM_CAP_LARGE * CLIP_PX + 1e-6);
  });

  it("the camera moves over the whole lift in one even ease, the writing comes only once the page is square, and the way back reverses", () => {
    const start = page.shown - CAMERA_IN.lead;
    expect(clip.from!).toBeLessThanOrEqual(start + 1e-9);
    expect(padAt("show", page, clip.from!)).toMatchObject({ camera: 0, ink: 0 });
    // Even: half way through the raise, half way in; no step anywhere (small moves between near times).
    expect(padAt("show", page, start + CAMERA_IN.length / 2).camera).toBeCloseTo(0.5, 5);
    for (let t = start; t < start + CAMERA_IN.length; t += 0.04) {
      expect(padAt("show", page, t + 0.04).camera - padAt("show", page, t).camera).toBeLessThan(0.04);
    }
    // Nothing written while the notepad is still angled: only from just before it holds flat.
    expect(padAt("show", page, page.shown + 0.2).ink).toBe(0);
    expect(padAt("show", page, page.flat - INK_IN.lead - 0.01).ink).toBe(0);
    expect(padAt("show", page, page.flat).ink).toBeGreaterThan(0.5);
    expect(arrivedAt(page)).toBeGreaterThan(page.flat);
    expect(arrivedAt(page)).toBeLessThan(clip.to!);
    expect(padAt("show", page, arrivedAt(page))).toMatchObject({ camera: 1, ink: 1 });
    expect(padAt("hide", page, page.back[0])).toMatchObject({ camera: 1, ink: 1 });
    expect(padAt("hide", page, page.back[1])).toMatchObject({ camera: 0, ink: 0 });
    expect(padAt("still", page, 0)).toMatchObject({ camera: 1, ink: 1 });
  });

  it("a sharper picture of the held pose is bundled and lies inside the frame, above her figure's fade", () => {
    const d = page.detail!;
    expect(existsSync(pub(d.src))).toBe(true);
    const [x, y, w, h] = d.box;
    // It covers the page and her hands...
    expect(x).toBeLessThan(page.rect[0]);
    expect(y).toBeLessThan(page.rect[1]);
    expect(x + w).toBeGreaterThan(page.rect[0] + page.rect[2]);
    expect(y + h).toBeGreaterThan(page.rect[1] + page.rect[3]);
    // ...and ends above the soft fade at the foot of her figure (86% of the frame).
    expect(y + h).toBeLessThan(0.86);
  });

  it("at rest the camera puts the page exactly on its target and the sheet stands untransformed", () => {
    const box = { x: -95, y: 89, s: 581 };
    const target = pageTarget({ w: 390, h: 844 }, page, 68);
    const flat = pageAt(page, page.flat);
    const on = cameraAt(box, page, flat, target, 1);
    expect(on.sheet).toBe("none");
    // The page's resting corner, through her figure's transform, lands on the target's corner.
    const m = /translate\((-?[\d.]+)px, (-?[\d.]+)px\) scale\(([\d.]+)\)/.exec(on.figure)!;
    const [dx, dy, c] = [Number(m[1]), Number(m[2]), Number(m[3])];
    expect(box.x + dx + c * (page.rect[0] * box.s)).toBeCloseTo(target.x, 0);
    expect(box.y + dy + c * (page.rect[1] * box.s)).toBeCloseTo(target.y, 0);
    expect(on.scale).toBeCloseTo(target.w / (page.rect[2] * box.s), 3);
    const off = cameraAt(box, page, flat, target, 0);
    expect(off.figure).toBe("translate(0.00px, 0.00px) scale(1.0000)");
    expect(off.sheet).not.toBe("none");
  });
});

describe("#440: the whole page", () => {
  it("fills the screen inside its margin, centred, at most FULL_MAX_W wide, above any reserved row", async () => {
    const { fullTarget, FULL_MAX_W } = await import("../../src/stage/notepad");
    expect(fullTarget({ w: 1080, h: 1920 })).toEqual({ x: 24, y: 24, w: 1032, h: 1872 });
    const wide = fullTarget({ w: 1920, h: 1080 });
    expect(wide.w).toBe(FULL_MAX_W);
    expect(wide.x).toBe((1920 - FULL_MAX_W) / 2);
    expect(fullTarget({ w: 390, h: 844 })).toEqual({ x: 8, y: 8, w: 374, h: 828 });
    expect(fullTarget({ w: 390, h: 844 }, 72).h).toBe(828 - 72);
  });
});

describe("#440 (decision 210): the sharp notepad clips", () => {
  it("reads notepad_turn and notepad_full from the stage manifest, both orientations, on the page colour", async () => {
    const { turnScene } = await import("../../src/stage/turnPad");
    const s = turnScene();
    expect(s).not.toBeNull();
    expect(s!.background.toLowerCase()).toBe("#f5f5f3");
    for (const f of [s!.portrait, s!.landscape]) {
      expect(existsSync(resolve("public", `.${f.clip}`))).toBe(true);
      expect(existsSync(resolve("public", `.${f.still}`))).toBe(true);
    }
    expect(s!.landscape.size[0]).toBeGreaterThan(s!.landscape.size[1]);
    expect(turnScene({})).toBeNull();
  });
  it("fits the frame so the whole page is on the screen: cover when it fits, else contain", async () => {
    const { fit } = await import("../../src/stage/turnPad");
    const portrait = fit({ w: 1080, h: 1920 }, [2160, 3840], [0.1403, 0.2, 0.7194, 0.6076]);
    expect(portrait.frame).toEqual({ x: 0, y: 0, w: 1080, h: 1920 });
    const phone = fit({ w: 390, h: 844 }, [2160, 3840], [0.1403, 0.2, 0.7194, 0.6076]);
    expect(phone.page.x).toBeGreaterThanOrEqual(8);
    expect(phone.page.x + phone.page.w).toBeLessThanOrEqual(390 - 8);
    expect(phone.page.y + phone.page.h).toBeLessThanOrEqual(844 - 8);
  });
});

describe("kit 3f.1: the camera move from the turn onto the still", () => {
  it("lays the clip's last page onto the still's page: one scale, the tops and the centres together", async () => {
    const { zoomOnto } = await import("../../src/stage/turnPad");
    const frame = { x: 0, y: 0, w: 1920, h: 1080 };
    const from = { x: 577, y: 133, w: 785, h: 947 };
    const to = { x: 660, y: 51, w: 600, h: 882 };
    const z = zoomOnto(frame, from, to);
    const map = (x: number, y: number) => ({ x: frame.x + z.s * (x - frame.x) + z.tx, y: frame.y + z.s * (y - frame.y) + z.ty });
    expect(z.s).toBeCloseTo(600 / 785, 6);
    const top = map(from.x + from.w / 2, from.y);
    expect(top.x).toBeCloseTo(to.x + to.w / 2, 6);
    expect(top.y).toBeCloseTo(to.y, 6);
    expect(map(from.x, from.y).x).toBeCloseTo(to.x, 6);
    expect(map(from.x + from.w, from.y).x).toBeCloseTo(to.x + to.w, 6);
  });
});

describe("kit 3f.1: the still at its largest, its page whole on the screen", () => {
  it("keeps the still's own proportions, centres the page and keeps it inside the margin", async () => {
    const { fitPage } = await import("../../src/stage/turnPad");
    for (const [view, size, page] of [
      [{ w: 1080, h: 1920 }, [2160, 3840], [0.1403, 0.2, 0.7194, 0.6076]],
      [{ w: 1920, h: 1080 }, [3840, 2160], [0.3438, 0.0949, 0.3128, 0.8171]],
      [{ w: 390, h: 844 }, [2160, 3840], [0.1403, 0.2, 0.7194, 0.6076]],
    ] as const) {
      const f = fitPage(view, [size[0], size[1]], [page[0], page[1], page[2], page[3]], 8);
      expect(f.frame.w / f.frame.h).toBeCloseTo(size[0] / size[1], 6);
      expect(f.page.x).toBeGreaterThanOrEqual(7.99);
      expect(f.page.y).toBeGreaterThanOrEqual(7.99);
      expect(f.page.x + f.page.w).toBeLessThanOrEqual(view.w - 7.99);
      expect(f.page.y + f.page.h).toBeLessThanOrEqual(view.h - 7.99);
      expect(f.page.x + f.page.w / 2).toBeCloseTo(view.w / 2, 6);
      // the frame covers the screen (no edge of the still)
      expect(f.frame.x).toBeLessThanOrEqual(0.01);
      expect(f.frame.y).toBeLessThanOrEqual(0.01);
      expect(f.frame.x + f.frame.w).toBeGreaterThanOrEqual(view.w - 0.01);
      expect(f.frame.y + f.frame.h).toBeGreaterThanOrEqual(view.h - 0.01);
    }
  });
});

describe("bundle 12, item 4: the notepad camera starts from where she is seen", () => {
  it("a peek at a smaller size (her still layout box moved and scaled about its centre) is the camera's frame", () => {
    // her layout box at rest (800 px at 100, 50); the stage glides her to a 400 px peek whose top left is at (500, 300)
    const box = { x: 100, y: 50, s: 800 };
    const k = 0.5;
    const glide = { tx: 500 - 100 - ((1 - k) * 800) / 2, ty: 300 - 50 - ((1 - k) * 800) / 2, k };
    expect(figureFrame(box, glide)).toEqual({ x: 500, y: 300, s: 400 });
    // at rest (no glide, or none on the stage) the layout box is the frame
    expect(figureFrame(box, { tx: 0, ty: 0, k: 1 })).toEqual(box);
    expect(figureFrame(box, null)).toEqual(box);
  });
});
