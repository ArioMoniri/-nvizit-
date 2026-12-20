import { describe, expect, it } from "vitest";
import { MANIFEST } from "@/stage/mascot";
import { MARGIN, MIN_SIZE, captionRoom, crossesHer, faceBox, placeMascot, type Anchors, type Box, type Spot } from "@/stage/place";

const host = MANIFEST.characters.host;
const phone = { width: 390, height: 844 };
const rest: Spot = { x: 195, y: 288, size: 585 };
const header = 64;
const bottomSheet = (top: number, vp = phone): Box => ({ left: 8, right: vp.width - 8, top, bottom: vp.height - 8 });
const at = (cover: Box | null, ceiling = header, r = rest, a: Anchors = host, viewport = phone) => placeMascot({ rest: r, anchors: a, viewport, ceiling, cover });
const hit = (a: Box, b: Box) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;

describe("where a character stands", () => {
  it("the manifest gives each character its own proportions, in order from hair to hands", () => {
    for (const a of Object.values(MANIFEST.characters)) {
      expect(a.head).toBeLessThan(a.eyes);
      expect(a.eyes).toBeLessThan(a.chin);
      expect(a.chin).toBeLessThan(a.shoulders);
      expect(a.shoulders).toBeLessThan(a.hands);
      expect(a.hands).toBeLessThan(1);
      expect(a.half).toBeGreaterThan(0.1);
    }
    expect(MANIFEST.characters.colleague).not.toEqual(host);
  });

  it("nothing covers her, or only her lower body, or something beside her: she stands where the layout puts her", () => {
    expect(at(null)).toEqual({ ...rest, mode: "rest" });
    expect(at(bottomSheet(rest.y + host.shoulders * rest.size + 10)).mode).toBe("rest");
    expect(at({ left: 0, right: 40, top: 100, bottom: 800 }).mode).toBe("rest");
  });

  it("her words reach down to her hair: she hangs just under them, smaller only if she must", () => {
    const p = at(null, 400);
    expect(p.mode).toBe("under");
    expect(p.y + host.head * p.size).toBeGreaterThanOrEqual(400 - 1);
    expect(p.size).toBe(rest.size);
    // A tray below her shoulders leaves less room: head to shoulders still fit between the two.
    const q = at(bottomSheet(700), 500);
    expect(q.mode).toBe("under");
    expect(q.y + host.head * q.size).toBeGreaterThanOrEqual(500 - 1);
    expect(q.y + host.shoulders * q.size).toBeLessThanOrEqual(700);
    expect(q.size).toBeLessThan(rest.size);
  });

  it("a tray over her chest: she rises at full size until her hands rest on its edge", () => {
    const p = at(bottomSheet(600));
    expect(p).toMatchObject({ mode: "above", size: rest.size });
    expect(Math.abs(p.y + host.hands * p.size - (600 - MARGIN))).toBeLessThanOrEqual(1);
  });

  it("less room: shoulders on the edge, then chin, then only her eyes over it; smaller each time, never under the ceiling", () => {
    const shoulders = at(bottomSheet(330));
    expect(Math.abs(shoulders.y + host.shoulders * shoulders.size - (330 - MARGIN))).toBeLessThanOrEqual(1);
    const chin = at(bottomSheet(64 + 60));
    expect(chin.mode).toBe("above");
    expect(Math.abs(chin.y + host.chin * chin.size - (124 - MARGIN))).toBeLessThanOrEqual(1);
    const eyes = at(bottomSheet(64 + 44));
    expect(eyes.mode).toBe("above");
    expect(eyes.y + host.eyes * eyes.size).toBeLessThan(108 - MARGIN);
    for (const p of [shoulders, chin, eyes]) {
      expect(p.y + host.head * p.size).toBeGreaterThanOrEqual(header - 1);
      expect(p.size).toBeGreaterThanOrEqual(MIN_SIZE);
    }
    expect(chin.size).toBeLessThan(shoulders.size);
  });

  it("she follows the edge as it moves", () => {
    for (const top of [700, 600, 500, 400, 300, 200, 150]) {
      const p = at(bottomSheet(top));
      // Whatever the edge's height, her head stands above it and her eyes are clear of it.
      expect(top - MARGIN - (p.y + host.head * p.size)).toBeGreaterThan(30);
      expect(p.y + host.eyes * p.size).toBeLessThan(top);
      expect(p.y + host.head * p.size).toBeGreaterThanOrEqual(header - 1);
    }
    expect(at(bottomSheet(150)).size).toBeLessThan(at(bottomSheet(600)).size);
  });

  it("no room above: she peeks from beside the cover, her head whole in the free strip", () => {
    const kiosk = { width: 1366, height: 900 };
    const r: Spot = { x: 423, y: 36, size: 936 };
    const cover: Box = { left: 300, right: 1366, top: 70, bottom: 900 };
    const p = at(cover, 68, r, host, kiosk);
    expect(p.mode).toBe("side");
    const face = faceBox(p, host);
    expect(face.right).toBeLessThanOrEqual(cover.left);
    expect(face.left).toBeGreaterThanOrEqual(0);
    expect(face.top).toBeGreaterThanOrEqual(68 - 1);
  });

  it("no room above or beside: a small head in the nearest free corner", () => {
    const cover: Box = { left: 0, right: 390, top: 70, bottom: 700 };
    const p = at(cover, 68);
    expect(p).toMatchObject({ mode: "corner", size: MIN_SIZE });
    expect(hit(faceBox(p, host), cover)).toBe(false);
    expect(faceBox(p, host).bottom).toBeLessThanOrEqual(844);
  });

  it("mirrored screens give mirrored places (the Arabic layout)", () => {
    const cover = bottomSheet(300);
    const a = at(cover, header, { ...rest, x: 120 });
    const b = at(cover, header, { ...rest, x: phone.width - 120 });
    expect(b.x).toBe(phone.width - a.x);
    expect([b.y, b.size, b.mode]).toEqual([a.y, a.size, a.mode]);
  });

  it("any cover, any character: the face is whole, clear of the cover, under the header and on the screen", () => {
    // A small deterministic generator (no Math.random: the same cases every run).
    let seed = 20261219;
    const rnd = () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 2 ** 32;
    };
    const between = (lo: number, hi: number) => lo + rnd() * (hi - lo);
    const modes = { rest: 0, under: 0, above: 0, side: 0, corner: 0 };
    for (let i = 0; i < 4000; i += 1) {
      const vp = [phone, { width: 1080, height: 1920 }, { width: 1366, height: 900 }, { width: 820, height: 1180 }][i % 4]!;
      const a: Anchors = { head: between(0.02, 0.16), eyes: 0, chin: 0, shoulders: 0, hands: 0, half: between(0.12, 0.24) };
      a.eyes = a.head + between(0.15, 0.28);
      a.chin = a.eyes + between(0.1, 0.2);
      a.shoulders = a.chin + between(0.06, 0.14);
      a.hands = Math.min(0.96, a.shoulders + between(0.15, 0.3));
      const size = between(0.35, 1.2) * Math.min(vp.width * 1.5, vp.height);
      const r: Spot = { x: between(0.15, 0.85) * vp.width, y: between(-0.05, 0.6) * vp.height, size };
      const ceiling = between(40, 0.3 * vp.height);
      // Covers of every kind: pull-up sheets, side panels, floating boxes; some reach the screen's edges.
      const kind = i % 3;
      const left = kind === 0 ? between(0, 12) : between(0, vp.width * 0.7);
      const right = kind === 0 ? vp.width - between(0, 12) : Math.min(vp.width, left + between(80, vp.width));
      // Every fifth cover starts right under the ceiling: no room above, so beside it or a corner.
      const top = i % 5 === 0 ? ceiling + between(-10, 30) : between(ceiling - 20, vp.height - 40);
      const cover: Box = { left, right, top, bottom: kind === 2 ? Math.min(vp.height, top + between(60, vp.height)) : vp.height };
      // Somewhere a small head can go: skip the few covers that leave no such place at all.
      const minFaceW = 2 * a.half * MIN_SIZE + 2 * MARGIN;
      const minFaceH = (a.chin - a.head) * MIN_SIZE + 2 * MARGIN;
      const above = cover.top - ceiling >= minFaceH;
      const beside = cover.left >= minFaceW || vp.width - cover.right >= minFaceW;
      const below = vp.height - cover.bottom >= minFaceH;
      if (!above && !beside && !below) continue;
      const p = placeMascot({ rest: r, anchors: a, viewport: vp, ceiling, cover });
      modes[p.mode] += 1;
      if (p.mode === "rest") continue;
      if (p.mode === "under") {
        expect(p.y + a.head * p.size, `case ${i} under`).toBeGreaterThanOrEqual(ceiling - 1);
        continue;
      }
      // Over the cover's edge her eyes at least are clear (the chin may be behind it); beside it or in a
      // corner her whole face is.
      const whole = faceBox(p, a);
      const face = p.mode === "above" ? { ...whole, bottom: p.y + (a.eyes + 0.04) * p.size } : whole;
      const where = `case ${i} ${p.mode} ${JSON.stringify({ vp, cover, ceiling, p })}`;
      expect(hit(face, cover), where).toBe(false);
      expect(face.top, where).toBeGreaterThanOrEqual(ceiling - 1);
      expect(face.left, where).toBeGreaterThanOrEqual(-1);
      expect(face.right, where).toBeLessThanOrEqual(vp.width + 1);
      expect(whole.bottom, where).toBeLessThanOrEqual(vp.height + 1 + (p.mode === "above" ? vp.height : 0));
      expect(p.size, where).toBeGreaterThanOrEqual(MIN_SIZE);
      expect(p.size, where).toBeLessThanOrEqual(Math.round(r.size));
    }
    // Every way of standing was exercised.
    for (const [mode, n] of Object.entries(modes)) expect(n, mode).toBeGreaterThan(mode === "corner" ? 0 : 20);
  });

  it("a cover or a caption concerns her only when it crosses her column", () => {
    const land: Spot = { x: 423, y: 36, size: 936 };
    expect(crossesHer(land, 950, 1340)).toBe(false);
    expect(crossesHer(land, 300, 620)).toBe(true);
  });

  it("her words get the room down to what is under them, less her head and shoulders when she stands below", () => {
    expect(captionRoom(78, 400, null)).toBe(314);
    expect(captionRoom(78, 400, host)).toBeLessThan(314 - 70);
    expect(captionRoom(78, 90, host)).toBe(56);
  });
});
