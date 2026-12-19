import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * RB-31, "the square around the circle": a round control never gets a rectangular frame. The focus ring of
 * every round control is a box-shadow (it always follows the radius; `outline` is drawn as a rectangle by
 * older WebKit and Chromium), with a transparent outline so forced-colours mode still shows a ring, and
 * round or pill glass elements have no `backdrop-filter` (a software compositor blurs the whole box).
 * The pixel proof on a real engine is tests/e2e/shape.spec.ts.
 */
const APP = ["booth", "chat-enhance", "finish", "intro", "motion", "picker", "chat-glass", "collected"];
const read = (path: string) => readFileSync(resolve(process.cwd(), path), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const sheets: Record<string, string> = Object.fromEntries(APP.map((n) => [n, read(`src/app/${n}.css`)]));
sheets.ui = read("../../packages/ui/src/components.css");

/** Every `selector { body }` pair of a sheet (media and supports blocks are flattened). */
function rules(css: string): { selector: string; body: string }[] {
  return [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({ selector: (m[1] ?? "").trim().replace(/\s+/g, " "), body: m[2] ?? "" }));
}
const all = Object.entries(sheets).flatMap(([sheet, css]) => rules(css).map((r) => ({ sheet, ...r })));

/** The round, focusable controls of the booth. */
const ROUND = [".pw-mic", ".pw-stepper__btn", ".chatx-morph", ".chatx-capsule__cancel", ".chatx-capsule__stop", ".pw-plus", ".pw-latest", ".ov-orb__stage--button"];
const names = (sel: string) => new RegExp(`${sel.replace(/[.]/g, "\\.")}(?![\\w-])`);

describe("round controls keep a round focus ring", () => {
  const ring = all.find((r) => r.sheet === "booth" && r.selector.endsWith(":focus-visible") && r.selector.includes(".pw-mic") && r.body.includes("box-shadow"));

  it("one shared rule draws the ring as a box-shadow, with a transparent outline for forced colours", () => {
    expect(ring, "the shared round focus rule in booth.css").toBeDefined();
    for (const sel of ROUND) expect(ring?.selector, sel).toMatch(names(sel));
    expect(ring?.body).toMatch(/outline:\s*2px solid transparent/);
    expect(ring?.body).toMatch(/box-shadow:[^;]*var\(--c-focus\)/);
  });

  it("the ring keeps what the control already wears (pressed ring, glass edge) under it", () => {
    expect(ring?.body).toMatch(/box-shadow:\s*var\(--pw-round-rest/);
    const pressed = all.find((r) => r.selector === '.chatx-capsule__stop[aria-pressed="true"]' && r.body.includes("--pw-round-rest"));
    expect(pressed?.body).toMatch(/box-shadow:\s*var\(--pw-round-rest\)/);
    const latest = all.find((r) => r.selector === ".pw-latest" && r.body.includes("--pw-round-rest"));
    expect(latest?.body).toMatch(/box-shadow:\s*var\(--pw-round-rest\)/);
  });

  it("no other rule gives a round control a solid (rectangular on old engines) focus outline", () => {
    const square = all.filter((r) => r.selector.includes(":focus-visible") && /outline:\s*\d+px solid (?!transparent)/.test(r.body) && r.selector.split(",").some((part) => ROUND.some((sel) => names(sel).test(part))));
    expect(square.map((r) => `${r.sheet}: ${r.selector}`)).toEqual([]);
  });

  it("forced colours: the transparent outline is not switched off for a round control", () => {
    const off = all.filter((r) => /outline:\s*(none|0)\b/.test(r.body) && ROUND.some((sel) => names(sel).test(r.selector)));
    expect(off.map((r) => `${r.sheet}: ${r.selector}`)).toEqual([]);
  });
});

describe("no frosted square behind a round or pill control", () => {
  const declares = (selector: string, sheet: string) => all.filter((r) => r.sheet === sheet && r.selector === selector);

  it("the newest-message button is an opaque circle", () => {
    const base = declares(".pw-latest", "chat-glass")[0];
    expect(base?.body).not.toMatch(/backdrop-filter:\s*blur/);
    expect(base?.body).toMatch(/background:\s*var\(--c-surface\)/);
  });

  it("the voice pill that holds the orb is opaque (the shared glass blur is switched off on it)", () => {
    const pill = declares(".pw-orbdock__pill", "chat-glass").find((r) => r.body.includes("backdrop-filter"));
    expect(pill?.body).toMatch(/-webkit-backdrop-filter:\s*none/);
    expect(pill?.body).toMatch(/[^-]backdrop-filter:\s*none/);
    expect(pill?.body).toMatch(/background:\s*var\(--c-surface\)/);
  });
});
