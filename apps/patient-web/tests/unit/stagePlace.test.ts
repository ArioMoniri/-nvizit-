import { describe, expect, it } from "vitest";
import { MANIFEST } from "@/stage/mascot";
import { FOOT, MARGIN, MIN_SIZE, bodyHalf, captionRoom, crossesHer, faceBox, figureBoxes, placeMascot, RETURN_MARGIN, STILL_SHRINK, stillBox, stillGone, wordsFirst, wordsSqueezed, type Anchors, type Box, type Spot } from "@/stage/place";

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
      // The torso is wider than the head and stays inside the frame.
      expect(bodyHalf(a)).toBeGreaterThan(a.half);
      expect(bodyHalf(a)).toBeLessThan(0.5);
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
    const modes = { rest: 0, under: 0, above: 0, side: 0, corner: 0, clear: 0, gone: 0 };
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
    // Every way of peeking was exercised (no control is passed here: never "clear").
    for (const mode of ["rest", "under", "above", "side", "corner"] as const) expect(modes[mode], mode).toBeGreaterThan(mode === "corner" ? 0 : 20);
    expect(modes.clear).toBe(0);
  });

  it("RB-49: a tray in her column never lies over her: she stands whole above it, as large as the room allows", () => {
    const tray: Box = { left: 12, right: 378, top: 640, bottom: 804 };
    const p = placeMascot({ rest, anchors: host, viewport: phone, ceiling: 170, cover: null, controls: tray });
    expect(p.mode).toBe("clear");
    for (const b of figureBoxes(p, host)) expect(hit(b, tray)).toBe(false);
    // Her figure ends just over the tray and her hair just under her words: no empty band, nothing cut.
    expect(Math.abs(p.y + FOOT * p.size - (640 - MARGIN))).toBeLessThanOrEqual(1);
    expect(p.y + host.head * p.size).toBeGreaterThanOrEqual(170 - 1);
    expect(p.size).toBeLessThanOrEqual(rest.size);
    expect(p.x - bodyHalf(host) * p.size).toBeGreaterThanOrEqual(0);
    // A taller tray: she is smaller, still whole; a tray beside her column leaves her where she rests.
    const taller = placeMascot({ rest, anchors: host, viewport: phone, ceiling: 170, cover: null, controls: { ...tray, top: 420 } });
    expect(taller.size).toBeLessThan(p.size);
    expect(taller.y + FOOT * taller.size).toBeLessThanOrEqual(420 - MARGIN + 1);
    const land: Spot = { x: 595, y: 43, size: 1123 };
    expect(placeMascot({ rest: land, anchors: host, viewport: { width: 1920, height: 1080 }, ceiling: 110, cover: null, controls: { left: 1037, right: 1800, top: 800, bottom: 1046 } }).mode).toBe("rest");
  });

  it("RB-49: any tray, any character: the whole figure is clear of it, under the ceiling, never larger than at rest", () => {
    let seed = 20261221;
    const rnd = () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 2 ** 32;
    };
    const between = (lo: number, hi: number) => lo + rnd() * (hi - lo);
    let checked = 0;
    for (let i = 0; i < 3000; i += 1) {
      const vp = [phone, { width: 1080, height: 1920 }, { width: 820, height: 1180 }][i % 3]!;
      const a = i % 2 ? host : MANIFEST.characters.colleague;
      const size = between(0.5, 1.2) * Math.min(vp.width * 1.5, vp.height);
      const r: Spot = { x: vp.width / 2 + between(-0.1, 0.1) * vp.width, y: vp.height - 0.95 * size, size };
      const ceiling = between(60, 0.3 * vp.height);
      const top = between(ceiling + MIN_SIZE + 2 * MARGIN, vp.height - 60);
      const controls: Box = { left: between(0, 0.2) * vp.width, right: vp.width - between(0, 0.2) * vp.width, top, bottom: vp.height - between(0, 40) };
      const p = placeMascot({ rest: r, anchors: a, viewport: vp, ceiling, cover: null, controls });
      const where = `case ${i} ${JSON.stringify({ vp, controls, ceiling, p })}`;
      for (const b of figureBoxes(p, a)) expect(hit(b, controls), where).toBe(false);
      expect(p.y + a.head * p.size, where).toBeGreaterThanOrEqual(ceiling - 1);
      expect(p.size, where).toBeGreaterThanOrEqual(MIN_SIZE);
      expect(p.size, where).toBeLessThanOrEqual(Math.round(r.size) + 1);
      checked += 1;
    }
    expect(checked).toBe(3000);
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

describe("the words come first (a short screen)", () => {
  const short = { width: 360, height: 640 };
  const r: Spot = { x: 180, y: 120, size: 300 };
  it("her smallest figure on the tray's edge would stand over the words: she leaves", () => {
    // The end screen at 360 × 640: the words end at 477, the key's tray starts at 540.
    const tray: Box = { left: 28, right: 332, top: 540, bottom: 600 };
    const p = placeMascot({ rest: r, anchors: host, viewport: short, ceiling: 477, cover: null, controls: tray });
    expect(p.size).toBe(MIN_SIZE);
    expect(wordsFirst(p, host, 477, 0, 0, 0)).toBe(true);
  });
  it("the words would be squeezed under her figure and fit better without her: she leaves", () => {
    const p = placeMascot({ rest: r, anchors: host, viewport: short, ceiling: 142, cover: null, controls: { left: 12, right: 348, top: 226, bottom: 600 } });
    // The body map's tray: 56 px left for the words with her under them, 140 without her; they need 171.
    expect(wordsFirst(p, host, 142, 171, 56, 140)).toBe(true);
  });
  it("room for both, or words that fit: she stays", () => {
    const tray: Box = { left: 28, right: 332, top: 540, bottom: 600 };
    const p = placeMascot({ rest: r, anchors: host, viewport: short, ceiling: 200, cover: null, controls: tray });
    expect(p.mode).toBe("clear");
    expect(wordsFirst(p, host, 200, 120, 160, 300)).toBe(false);
    expect(wordsFirst({ ...rest, mode: "rest" }, host, header, 0, 0, 0)).toBe(false);
  });
  // bundle12, the kiosk's story screen at rest (C-PAPER's probe): her leaving gave the words room, the next measure
  // brought her back, and she left again, 11 times in 3 s. Once gone she stays gone until the words fit with room to spare.
  it("gone stays gone while the words need the room; she comes back only with RETURN_MARGIN to spare", () => {
    const tray: Box = { left: 28, right: 332, top: 540, bottom: 600 };
    const p = placeMascot({ rest: r, anchors: host, viewport: short, ceiling: 200, cover: null, controls: tray });
    // the words 4 px over the room with her under them, 140 px without her: she leaves
    expect(wordsSqueezed(164, 160, 300)).toBe(true);
    expect(wordsFirst(p, host, 8, 164, 160, 300)).toBe(true);
    // gone: a measure a few pixels under the edge does not bring her back
    for (const need of [164, 160, 150, 160 - RETURN_MARGIN + 1]) expect(wordsFirst(p, host, 8, need, 160, 300, true)).toBe(true);
    // the words fit with the margin to spare: she comes back
    expect(wordsFirst(p, host, 8, 160 - RETURN_MARGIN, 160, 300, true)).toBe(false);
    // not under her (no less of them hidden without her): the margin never keeps her out
    expect(wordsFirst(p, host, 8, 164, 160, 160, true)).toBe(false);
  });
  it("a new question (another key) or viewport decides afresh: words between room − RETURN_MARGIN and room place her", () => {
    const tray: Box = { left: 28, right: 332, top: 540, bottom: 600 };
    const p = placeMascot({ rest: r, anchors: host, viewport: short, ceiling: 8, cover: null, controls: tray });
    const left = { W: 360, H: 640, key: "q1" };
    expect(stillGone("gone", left, 360, 640, "q1")).toBe(true);
    expect(wordsFirst(p, host, 8, 150, 160, 300, stillGone("gone", left, 360, 640, "q1"))).toBe(true);
    // the next question: not gone any more, so 150 of 160 fits and she is placed on its first measure
    expect(stillGone("gone", left, 360, 640, "q2")).toBe(false);
    expect(wordsFirst(p, host, 8, 150, 160, 300, stillGone("gone", left, 360, 640, "q2"))).toBe(false);
    // another viewport, or placed since (no record, or peek not gone): afresh too
    expect(stillGone("gone", left, 640, 360, "q1")).toBe(false);
    expect(stillGone("gone", null, 360, 640, "q1")).toBe(false);
    expect(stillGone("clear", left, 360, 640, "q1")).toBe(false);
  });
  it("gone: her figure's top a few pixels clear of the words does not bring her back either", () => {
    const tray: Box = { left: 28, right: 332, top: 540, bottom: 600 };
    const p = placeMascot({ rest: r, anchors: host, viewport: short, ceiling: 200, cover: null, controls: tray });
    const hair = p.y + host.head * p.size;
    // placed, her hair 1 px under the words' end: she stays; gone, the same place keeps her out until RETURN_MARGIN clears
    expect(wordsFirst(p, host, hair - 1, 0, 160, 160)).toBe(false);
    expect(wordsFirst(p, host, hair - 1, 0, 160, 160, true)).toBe(true);
    expect(wordsFirst(p, host, hair - RETURN_MARGIN - 1, 0, 160, 160, true)).toBe(false);
  });
});

describe("her still layout box (the no-shift glide)", () => {
  const rest = (size: number, left = 100, top = 50) => ({ left, top, size });
  it("is laid out at the first rest, and holds while she moves within the layout", () => {
    const b = stillBox(null, rest(400), 1440, 900, false);
    expect(b).toEqual({ left: 100, top: 50, size: 400, W: 1440, H: 900, kb: false });
    expect(stillBox(b, rest(350, 300, 200), 1440, 900, false)).toBe(b);
    expect(stillBox(b, rest(400.4, 120, 60), 1440, 900, false)).toBe(b);
  });
  it("grows with a larger rest, and is laid out again in another viewport", () => {
    const b = stillBox(null, rest(400), 1440, 900, false);
    expect(stillBox(b, rest(420), 1440, 900, false).size).toBe(420);
    expect(stillBox(b, rest(300), 1280, 800, false)).toEqual({ left: 100, top: 50, size: 300, W: 1280, H: 800, kb: false });
  });
  it("is laid out again when the typing layout starts or ends (936 px for her 362 px at 1440x900, entry trace 52444730612)", () => {
    const first = stillBox(null, rest(936, 526, 36), 1440, 900, false);
    const typing = stillBox(first, rest(362, 1135, 523), 1440, 900, true);
    expect(typing).toEqual({ left: 1135, top: 523, size: 362, W: 1440, H: 900, kb: true });
    expect(stillBox(typing, rest(936, 526, 36), 1440, 900, false).size).toBe(936);
  });
  it("is laid out again when her rest falls well below it, and never stays several times her size", () => {
    const b = stillBox(null, rest(800), 1920, 1080, false);
    expect(stillBox(b, rest(800 * STILL_SHRINK + 1), 1920, 1080, false)).toBe(b);
    expect(stillBox(b, rest(800 * STILL_SHRINK - 1), 1920, 1080, false).size).toBe(800 * STILL_SHRINK - 1);
    let s = stillBox(null, rest(1123), 1920, 1080, false);
    for (const z of [1000, 900, 800, 700, 594]) {
      s = stillBox(s, rest(z), 1920, 1080, false);
      expect(s.size).toBeLessThan(z / STILL_SHRINK);
    }
  });
});
