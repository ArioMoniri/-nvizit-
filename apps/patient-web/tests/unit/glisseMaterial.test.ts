import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * The shared Glisse control material (owner, 2026-12-26: liquid glass on every button, key, pill and chip, with
 * legibility ≥ 7:1). Its tints are read from the stylesheet and composited over the worst backdrop for their text
 * (white glass: black behind; coloured glass: white behind), then checked at 7:1 (WCAG AAA).
 */
const CSS = readFileSync(resolve(__dirname, "../../../../packages/ui/src/glisse-material.css"), "utf8");
const BOOTH = readFileSync(resolve(__dirname, "../../src/app/glisse.css"), "utf8");

type RGB = [number, number, number];
const rgba = (name: string): [RGB, number] => {
  const m = new RegExp(`--gm-${name}:\\s*rgba\\(([^)]+)\\)`).exec(CSS);
  if (!m) throw new Error(`--gm-${name} not found`);
  const [r, g, b, a] = m[1]!.split(",").map((x) => Number(x.trim()));
  return [[r!, g!, b!], a!];
};
const lin = (c: number) => {
  const x = c / 255;
  return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
};
const lum = ([r, g, b]: RGB) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
const contrast = (a: RGB, b: RGB) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi! + 0.05) / (lo! + 0.05);
};
const over = ([c, a]: [RGB, number], back: RGB): RGB => c.map((v, i) => v * a + back[i]! * (1 - a)) as RGB;
const WHITE: RGB = [255, 255, 255];
const BLACK: RGB = [0, 0, 0];
const INK: RGB = [29, 29, 31];

describe("Glisse control material", () => {
  it("white text on the coloured glass keeps 7:1 even with white behind it", () => {
    for (const name of ["pri", "yes", "no"]) expect(contrast(WHITE, over(rgba(name), WHITE)), name).toBeGreaterThanOrEqual(7);
  });
  it("the ink on the milky and quiet glass keeps 7:1 even with black behind it", () => {
    for (const name of ["milk", "quiet"]) expect(contrast(INK, over(rgba(name), BLACK)), name).toBeGreaterThanOrEqual(7);
  });
  it("has frost, a specular rim and an inner light, and no lens bend on controls", () => {
    expect(CSS).toMatch(/backdrop-filter:\s*blur\(var\(--gm-blur\)\)/);
    expect(CSS).toContain("--gm-rim:");
    expect(CSS).toContain("--gm-light:");
    expect(CSS).not.toMatch(/url\(#/);
  });
  it("the booth maps its buttons, keys, pills and chips onto it", () => {
    for (const sel of [".sg-key", ".sg-opt", ".sg-hist", ".rp-entry", ".sg-chip", ".sg-storyfix", ".pw-textsize", ".ov-btn--primary", ".ov-btn--secondary", ".sg-yes", ".sg-no"]) expect(BOOTH, sel).toContain(sel);
  });
});
