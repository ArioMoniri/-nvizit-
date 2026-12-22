import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { HOST_CLIPS, MANIFEST } from "@/stage/mascot";
import { CAMERA_IN, arrivedAt, cameraAt, padAt, pageAt, pageTarget } from "@/stage/notepad";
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

  it("the page ends up large enough to read: her hands and smile kept on a phone, four fifths of the portrait kiosk", () => {
    const aspect = page.rect[2] / page.rect[3];
    const phone = pageTarget({ w: 390, h: 844 }, page);
    // A phone: about three quarters of the width (both hands hold it in view), low enough that her smile
    // stays above it.
    expect(phone.w).toBeCloseTo(390 * 0.78, 5);
    expect(phone.w / phone.h).toBeCloseTo(aspect, 5);
    expect(phone.x + phone.w / 2).toBeCloseTo(195, 5);
    const smileAbove = ((page.rect[1] - 0.395) / page.rect[2]) * phone.w;
    expect(phone.y - smileAbove).toBeGreaterThan(0);
    expect(phone.y + phone.h).toBeLessThanOrEqual(844);
    // A portrait kiosk: four fifths of the width, centred top to bottom (never in the upper half alone).
    const kiosk = pageTarget({ w: 1080, h: 1920 }, page);
    expect(kiosk.w).toBeCloseTo(864, 5);
    expect(kiosk.x + kiosk.w / 2).toBeCloseTo(540, 5);
    expect(kiosk.y + kiosk.h / 2).toBeCloseTo(960, 0);
    const land = pageTarget({ w: 1920, h: 1080 }, page);
    expect(land.y + land.h).toBeLessThanOrEqual(1080);
    expect(pageTarget({ w: 820, h: 1180 }, page).w).toBeCloseTo(574, 5);
  });

  it("the camera moves with the lift itself, the writing comes as the page turns flat, and the way back reverses", () => {
    const start = page.shown - CAMERA_IN.lead;
    expect(clip.from!).toBeLessThanOrEqual(start);
    expect(padAt("show", page, clip.from!)).toMatchObject({ camera: 0, ink: 0 });
    // Half way through the raise the camera is already moving in (no empty screen while her hands lift).
    const mid = padAt("show", page, start + CAMERA_IN.length / 2);
    expect(mid.camera).toBeGreaterThan(0.5);
    // Under way at once: a fifth of the way through the raise, the camera has covered about a quarter.
    expect(padAt("show", page, start + CAMERA_IN.length * 0.2).camera).toBeGreaterThan(0.2);
    expect(mid.ink).toBeGreaterThan(0);
    expect(padAt("show", page, page.shown - 0.01).ink).toBe(0);
    expect(padAt("show", page, page.shown + 0.1).ink).toBeGreaterThan(0);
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
    const target = pageTarget({ w: 390, h: 844 }, page);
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
