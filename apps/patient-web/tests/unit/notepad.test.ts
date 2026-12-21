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

  it("the page ends up centred and large enough to read: the phone's width, a reading width on the kiosk", () => {
    const aspect = page.rect[2] / page.rect[3];
    const phone = pageTarget({ w: 390, h: 844 }, page);
    expect(phone.w).toBe(390 - 24);
    expect(phone.w / phone.h).toBeCloseTo(aspect, 5);
    expect(phone.x).toBeCloseTo(12, 5);
    const kiosk = pageTarget({ w: 1080, h: 1920 }, page);
    expect(kiosk.w).toBe(680);
    expect(kiosk.x + kiosk.w / 2).toBeCloseTo(540, 5);
    const land = pageTarget({ w: 1920, h: 1080 }, page);
    expect(land.y + land.h).toBeLessThanOrEqual(1080);
    expect(pageTarget({ w: 820, h: 1180 }, page).w).toBe(540);
  });

  it("the writing comes as the page turns flat; the camera moves in after it and arrives; the way back reverses", () => {
    expect(padAt("show", page, clip.from!)).toMatchObject({ camera: 0, ink: 0 });
    expect(padAt("show", page, page.shown + 0.1).ink).toBeGreaterThan(0);
    expect(padAt("show", page, page.shown + CAMERA_IN.after).camera).toBe(0);
    expect(padAt("show", page, arrivedAt(page))).toMatchObject({ camera: 1, ink: 1 });
    expect(padAt("hide", page, page.back[0])).toMatchObject({ camera: 1, ink: 1 });
    expect(padAt("hide", page, page.back[1])).toMatchObject({ camera: 0, ink: 0 });
    expect(padAt("still", page, 0)).toMatchObject({ camera: 1, ink: 1 });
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
