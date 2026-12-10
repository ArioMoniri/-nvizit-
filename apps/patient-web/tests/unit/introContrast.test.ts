import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * The intro's daypart sky is CSS only. Every colour stop it can paint (alone, and under the strongest
 * point of each `.pw-wash` blob) must keep the intro's text at WCAG 2.2 AA (4.5:1).
 */
const introCss = readFileSync(resolve(__dirname, "../../src/app/intro.css"), "utf8");
const tokensCss = readFileSync(resolve(__dirname, "../../../../packages/ui/src/tokens.css"), "utf8");
const boothCss = readFileSync(resolve(__dirname, "../../src/app/booth.css"), "utf8");

function block(css: string, selector: string): Record<string, string> {
  const i = css.indexOf(`${selector} {`);
  if (i < 0) throw new Error(`block ${selector} not found`);
  const open = css.indexOf("{", i);
  const close = css.indexOf("}", open);
  const vars: Record<string, string> = {};
  for (const m of css.slice(open + 1, close).matchAll(/--([\w-]+):\s*([^;]+);/g)) vars[m[1]!] = m[2]!.trim();
  return vars;
}

type RGB = [number, number, number];
const tokens = block(tokensCss, ':root,\n[data-theme="light"]');

function color(v: string): RGB {
  const ref = v.match(/^var\(--([\w-]+)\)$/);
  if (ref) {
    const t = tokens[ref[1]!];
    if (!t) throw new Error(`token --${ref[1]} missing`);
    return color(t);
  }
  const hex = v.match(/^#([0-9a-f]{6})$/i);
  if (!hex) throw new Error(`unparseable colour ${v}`);
  const n = parseInt(hex[1]!, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
const mix = (top: RGB, a: number, bottom: RGB): RGB => [0, 1, 2].map((i) => top[i]! * a + bottom[i]! * (1 - a)) as RGB;
const lum = (c: RGB) => {
  const ch = c.map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * ch[0]! + 0.7152 * ch[1]! + 0.0722 * ch[2]!;
};
const contrast = (a: RGB, b: RGB) => {
  const [x, y] = [lum(a), lum(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
};

/** The wash blobs' peak tints, read from booth.css (`color-mix(in srgb, var(--c-x) N%, transparent)`). */
const blobs = [...boothCss.matchAll(/\.pw-wash__blob--[abc] \{[^}]*color-mix\(in srgb, var\(--([\w-]+)\) (\d+)%/g)].map((m) => ({
  tint: color(`var(--${m[1]})`),
  alpha: Number(m[2]) / 100,
}));

const base = block(introCss, ".pw-intro");
const DAYPARTS = ["morning", "day", "evening", "night"] as const;
const palette = (part: (typeof DAYPARTS)[number]) => (part === "morning" ? base : { ...base, ...block(introCss, `.pw-intro[data-daypart="${part}"]`) });

describe("intro sky contrast (WCAG 2.2 AA)", () => {
  it("reads the three wash blobs from booth.css", () => {
    expect(blobs).toHaveLength(3);
    for (const b of blobs) expect(b.alpha).toBeLessThanOrEqual(0.25);
  });

  it.each(DAYPARTS)("%s: text, secondary text and the step label hold 4.5:1 on every stop", (part) => {
    const vars = palette(part);
    const stops = Object.entries(vars).filter(([k]) => k.startsWith("sky-"));
    expect(stops.length).toBeGreaterThanOrEqual(3);
    const fgs = { text: color(tokens["c-text"]!), "text-2": color(tokens["c-text-2"]!), eyebrow: color(vars.eyebrow!) };
    for (const [name, raw] of stops) {
      const bg = color(raw);
      for (const surface of [bg, ...blobs.map((b) => mix(b.tint, b.alpha, bg))]) {
        for (const [fgName, fg] of Object.entries(fgs)) {
          const ratio = contrast(fg, surface);
          expect(ratio, `${part} ${fgName} on --${name} ${raw}`).toBeGreaterThanOrEqual(4.5);
        }
      }
    }
  });

  it("the step label is indigo, never blue; the intro never uses the tertiary text colour", () => {
    for (const part of DAYPARTS) expect(palette(part).eyebrow, part).toBe("var(--c-indigo-fg)");
    expect(introCss).not.toMatch(/--c-blue-fg|--c-text-3/);
  });

  it("no dark night sky: every stop is a light tint", () => {
    for (const part of DAYPARTS) {
      for (const [k, v] of Object.entries(palette(part))) if (k.startsWith("sky-")) expect(lum(color(v)), `${part} --${k}`).toBeGreaterThan(0.6);
    }
  });
});
