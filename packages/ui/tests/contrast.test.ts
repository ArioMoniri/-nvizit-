import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { colorRoles, contrastPairs, palette, type ThemeName } from "../src/tokens";

const css = readFileSync(resolve(__dirname, "../src/tokens.css"), "utf8");

function block(selectorStart: string): Record<string, string> {
  const i = css.indexOf(selectorStart);
  if (i < 0) throw new Error(`block ${selectorStart} not found`);
  const open = css.indexOf("{", i);
  const close = css.indexOf("}", open);
  const body = css.slice(open + 1, close);
  const vars: Record<string, string> = {};
  for (const m of body.matchAll(/--([\w-]+):\s*([^;]+);/g)) vars[m[1]!] = m[2]!.trim();
  return vars;
}

const themes: Record<ThemeName, Record<string, string>> = {
  light: block(':root,\n[data-theme="light"]'),
  dark: block('[data-theme="dark"]'),
};
const systemDark = block(":root:not([data-theme])");

type RGBA = [number, number, number, number];
function parse(c: string): RGBA {
  const hex = c.match(/^#([0-9a-f]{6})$/i);
  if (hex) {
    const n = parseInt(hex[1]!, 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255, 1];
  }
  const rgba = c.match(/^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+))?\s*\)$/);
  if (rgba) return [Number(rgba[1]), Number(rgba[2]), Number(rgba[3]), rgba[4] === undefined ? 1 : Number(rgba[4])];
  throw new Error(`unparseable colour ${c}`);
}
const over = (top: RGBA, bottom: RGBA): RGBA => {
  const a = top[3];
  return [top[0] * a + bottom[0] * (1 - a), top[1] * a + bottom[1] * (1 - a), top[2] * a + bottom[2] * (1 - a), 1];
};
const lum = ([r, g, b]: RGBA) => {
  const ch = [r, g, b].map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * ch[0]! + 0.7152 * ch[1]! + 0.0722 * ch[2]!;
};
export function contrast(a: RGBA, b: RGBA) {
  const [x, y] = [lum(a), lum(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

function resolveVar(vars: Record<string, string>, name: string): RGBA {
  const v = vars[name];
  if (!v) throw new Error(`--${name} missing`);
  return parse(v);
}

describe("tokens.css mirrors tokens.ts", () => {
  for (const theme of ["light", "dark"] as const) {
    it(`${theme} values match`, () => {
      const vars = themes[theme];
      for (const r of colorRoles) {
        const set = palette[theme].roles[r];
        expect(vars[`c-${r}`]?.toUpperCase()).toBe(set.solid.toUpperCase());
        expect(vars[`c-${r}-fg`]?.toUpperCase()).toBe(set.fg.toUpperCase());
        expect(vars[`c-${r}-bg`]?.toUpperCase()).toBe(set.bg.toUpperCase());
        expect(vars[`c-${r}-on`]?.toUpperCase()).toBe(set.on.toUpperCase());
      }
      for (const [k, v] of Object.entries(palette[theme].neutrals)) expect(vars[`c-${k}`]?.toUpperCase()).toBe(v.toUpperCase());
    });
  }
  it("system dark (prefers-color-scheme) equals [data-theme=dark]", () => {
    for (const [k, v] of Object.entries(themes.dark)) {
      if (k.startsWith("c-")) expect(systemDark[k], `--${k}`).toBe(v);
    }
  });
});

describe("WCAG 2.2 AA for every declared pairing", () => {
  for (const theme of ["light", "dark"] as const) {
    for (const p of contrastPairs) {
      const need = p.kind === "text" ? 4.5 : 3;
      it(`${theme}: ${p.use} (--${p.fg} on --${p.bg}) ≥ ${need}:1`, () => {
        const vars = themes[theme];
        const base = p.over ? resolveVar(vars, p.over) : ([255, 255, 255, 1] as RGBA);
        let bg = resolveVar(vars, p.bg);
        if (bg[3] < 1) bg = over(bg, base);
        let fg = resolveVar(vars, p.fg);
        if (fg[3] < 1) fg = over(fg, bg);
        const ratio = contrast(fg, bg);
        expect(ratio, `${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(need);
      });
    }
  }

  it("declares pairings for every role", () => {
    for (const r of colorRoles) expect(contrastPairs.some((p) => p.fg === `c-${r}-on` && p.bg === `c-${r}`)).toBe(true);
  });
});

describe("glass, squircle and elevation tokens", () => {
  const glass = readFileSync(resolve(__dirname, "../src/glass.css"), "utf8");
  it("squircle radii mirror tokens.ts and the superellipse is behind @supports (plain radius fallback)", async () => {
    const { squircle } = await import("../src/tokens");
    const root = block(":root {\n  /* Shape */");
    expect(root["r-squircle-sm"]).toBe(`${squircle.sm}px`);
    expect(root["r-squircle-md"]).toBe(`${squircle.md}px`);
    expect(root["r-squircle-lg"]).toBe(`${squircle.lg}px`);
    expect(root["squircle-shape"]).toBe(squircle.shape);
    expect(glass).toMatch(/@supports \(corner-shape: squircle\) \{\s*\.squircle/);
  });
  it("elevation steps and the glass highlight exist for light, dark and system dark", () => {
    for (const name of ["elev-1", "elev-2", "elev-3", "glass-highlight", "glass-blur-soft", "glass-saturate-strong"]) {
      expect(glass.match(new RegExp(`--${name}:`, "g"))?.length, name).toBe(3);
    }
  });
});
