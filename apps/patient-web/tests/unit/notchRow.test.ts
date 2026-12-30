import { describe, expect, it } from "vitest";
import { chooseRow, notchKeyframes, ROW_CLEAR, rowGap } from "../../src/stage/Notch";

// v1.0.1 (owner, option A): typing on a landscape screen the island stands centred in the top row's free gap.
// Boxes as measured in run 52630255091 (keyboard up, centred test, demo fixture).
describe("rowGap: the top row's free gap", () => {
  it("takes the widest stretch between two boxes, 8 px clear each side (TR 1280x800)", () => {
    const g = rowGap([
      { l: 23, r: 294 },
      { l: 303, r: 362 },
      { l: 371, r: 431 },
      { l: 874, r: 1171 },
      { l: 1190, r: 1262 },
    ]);
    expect(g).toEqual({ l: 431 + ROW_CLEAR, r: 874 - ROW_CLEAR });
  });

  it("reads a mirrored row as laid out (AR 1920x1080: a long section name past the centre)", () => {
    const g = rowGap([
      { l: 1174, r: 1748 },
      { l: 1082, r: 1162 },
      { l: 989, r: 1070 },
      { l: 147, r: 559 },
      { l: 1790, r: 1880 },
    ]);
    expect(g).toEqual({ l: 559 + ROW_CLEAR, r: 989 - ROW_CLEAR });
  });

  it("never counts the screen's edges as a gap", () => {
    expect(rowGap([{ l: 400, r: 800 }])).toBeNull();
    expect(rowGap([])).toBeNull();
  });

  it("overlapping boxes leave no gap between them", () => {
    expect(rowGap([
      { l: 100, r: 500 },
      { l: 300, r: 700 },
    ])).toBeNull();
  });

  it("a gap no wider than its two margins is none", () => {
    expect(rowGap([
      { l: 0, r: 100 },
      { l: 116, r: 300 },
    ])).toBeNull();
    expect(rowGap([
      { l: 0, r: 100 },
      { l: 117, r: 300 },
    ])).toEqual({ l: 108, r: 109 });
  });

  it("skips empty boxes (a control laid out with no width)", () => {
    expect(rowGap([
      { l: 0, r: 100 },
      { l: 500, r: 500 },
      { l: 900, r: 1000 },
    ])).toEqual({ l: 108, r: 892 });
  });
});

describe("the moment's pill in the gap fits each of its lines (orchestrator, v1.0.1)", () => {
  it("opens to the answer's words, then turns to the section's line, and closes from there", () => {
    const k = notchKeyframes({ w: 38, h: 38 }, { w: 240, h: 56 }, true, { box: { w: 170, h: 56 }, turn: 0.36 });
    const offs = k.map((f) => f.offset as number);
    expect([...offs].sort((a, b) => a - b)).toEqual(offs);
    expect(k.map((f) => f.width)).toEqual(["38px", "38px", "240px", "240px", "170px", "170px", "170px"]);
    expect(k.every((f) => f.borderRadius === `${Math.round(parseFloat(String(f.height)) / 2)}px`)).toBe(true);
  });
  it("without a second line, the moment keeps one width (v1.0.0)", () => {
    expect(notchKeyframes({ w: 92, h: 38 }, { w: 380, h: 56 }, true).map((f) => f.width)).toEqual(["92px", "92px", "380px", "380px", "380px"]);
  });
});

// The smallest check (owner's pick (c), C-MED: 4 px clear, only where no 8 px form fits). Boxes as measured in run
// 52645005848 at RU 1280x900 with the longest section (the text unit there is 20.4 px: the round check is 48 px).
describe("the island's form in the row", () => {
  const ru1280x900 = [[24, 545], [555, 617], [627, 689], [718, 1146], [1180, 1256]].map(([l, r]) => ({ l: l!, r: r! }));
  it("the round check with 8 px where it fits", () => {
    const a = chooseRow(ru1280x900, 16, 288);
    expect(a?.tight).toBe(false);
    expect(a?.form).toBe("check");
  });
  it("only where no 8 px form fits: the smallest check, 4 px clear, between the report flag and the Vivax mark", () => {
    const a = chooseRow(ru1280x900, 48, 288);
    expect(a).toEqual({ gap: { l: 1150, r: 1176 }, tight: true, form: "small" });
  });
  // the owner's option A: the full line where it fits, else the check (TR 1440x900 longest section: 279 in 281)
  const tr1440 = [{ l: 24, r: 600 }, { l: 897, r: 1416 }];
  it("the full line first, where its open pill fits the gap", () => {
    expect(chooseRow(tr1440, 48, 279)).toEqual({ gap: { l: 608, r: 889 }, tight: false, form: "full" });
  });
  it("the check where the full line does not fit", () => {
    expect(chooseRow(tr1440, 48, 283)?.form).toBe("check");
  });
  it("where not even that fits: none (the lane, which C-MED's sweep pins is never reached)", () => {
    expect(chooseRow([{ l: 0, r: 500 }, { l: 520, r: 900 }], 48)).toBeNull();
  });
});
