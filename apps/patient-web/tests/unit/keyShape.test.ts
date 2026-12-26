import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";

/**
 * Owner bug (bundle 4, pod photo of the read-back's «Evet, doğru»): "blue color exceeds outline of button in all of
 * the buttons". A key's fill drawn with squircle corners ran past its round outline, focus ring and shadow; the
 * error notice, fixed at the bottom, lay over the panel. Every key and button keeps round corners, its rings are
 * box-shadows on its own shape, and the notice on a booth page takes its own place in the flow.
 */
const strip = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, "");
const glass = strip(readFileSync("src/stage/glass-ui.css", "utf8"));
const booth = strip(readFileSync("src/app/booth.css", "utf8"));
const finish = strip(readFileSync("src/app/finish.css", "utf8"));
const rule = (css: string, sel: string) => [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter((m) => (m[1] ?? "").includes(sel)).map((m) => ({ sel: (m[1] ?? "").trim(), body: m[2] ?? "" }));

describe("every key keeps its fill inside its outline", () => {
  it("keys and buttons are round-cornered, never squircle", () => {
    const squircle = rule(glass, "corner-shape").length ? [...glass.matchAll(/([^{}]+)\{[^{}]*corner-shape:\s*var\(--gl-shape\)[^{}]*\}/g)].map((m) => m[1] ?? "") : [];
    for (const sel of squircle) for (const key of [".sg-key", ".sg-dock", ".sg-yes", ".sg-no", ".sg-alt", ".ov-btn", ".gl-btn"]) expect(sel, key).not.toContain(key);
    const round = rule(glass, ".sg-key").find((r) => /corner-shape:\s*round/.test(r.body));
    expect(round).toBeDefined();
    for (const key of [".gl-btn", ".stg .ov-btn", ".pw-shell .ov-btn", ".sg-dock", ".sg-yes", ".sg-no"]) expect(round!.sel, key).toContain(key);
  });

  it("the chosen answer's ring and the focus ring are box-shadows on the key's own shape", () => {
    const pressed = rule(finish, '.fin-confirm__choices .ov-btn[aria-pressed="true"]')[0];
    expect(pressed?.body).toMatch(/box-shadow:[^;]*var\(--c-green\)/);
    expect(pressed?.body).not.toMatch(/outline:\s*3px solid/);
    const focus = rule(glass, ".stg .ov-btn:focus-visible")[0];
    expect(focus?.body).toMatch(/box-shadow:[^;]*var\(--gl-accent\)/);
    expect(focus?.body).toMatch(/outline:\s*2px solid transparent/);
  });

  it("the error notice on a booth page is in the flow at the top, never over the panel", () => {
    const lane = rule(booth, ".pw-main > .pw-toast")[0];
    expect(lane?.body).toMatch(/position:\s*relative/);
    expect(lane?.body).toMatch(/order:\s*-1/);
    expect(lane?.body).toMatch(/transform:\s*none/);
  });
});
