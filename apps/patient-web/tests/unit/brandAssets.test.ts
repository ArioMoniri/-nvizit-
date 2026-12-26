import { describe, expect, it } from "vitest";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, resolve } from "node:path";

/**
 * Owner decision 156: the Ö-orb is Önvizit's only mark. No earlier Önvizit logo (the squircle with a
 * speech bubble and a check, its BrandMark component) is left in the booth, and the booth's icons are the
 * orb. The Vivax mark is the company's: it is kept exactly as it is and is outside this check.
 */
const APP = resolve(__dirname, "../..");
const ROOT = resolve(APP, "../..");
const SCAN = ["apps/patient-web/src", "apps/patient-web/public", "packages/ui/src"];

/** Vivax's own assets and uses, never changed by the Önvizit logo work. */
const VIVAX = ["apps/patient-web/public/stage/logo.png", "packages/protocols/src/onvizit_protocols/card_assets/vivax-mark.png"];

/** Fingerprints of the old Önvizit mark: its squircle outline and its speech bubble, in both spellings. */
const OLD = [/M20 1\.5c10\.6 0 18\.5 2\.9 18\.5 18\.5/, /M12\.5(00)? 11\.5(00)?h15/, /squircle logo/i, /components\/BrandMark/, /speech bubble with a check/i];

function files(dir: string): string[] {
  if (!existsSync(dir)) return [];
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? files(p) : [p];
  });
}

describe("brand assets", () => {
  const all = SCAN.flatMap((d) => files(resolve(ROOT, d))).filter((p) => !VIVAX.includes(relative(ROOT, p)));

  it("no file or reference of the old Önvizit logo remains", () => {
    expect(existsSync(resolve(APP, "src/components/BrandMark.tsx"))).toBe(false);
    const hits = all
      .filter((p) => /\.(tsx?|css|svg|json|md|html)$/.test(p))
      .flatMap((p) => {
        const text = readFileSync(p, "utf8");
        return OLD.filter((re) => re.test(text)).map((re) => `${relative(ROOT, p)}: ${re}`);
      });
    expect(hits).toEqual([]);
    // No logo-like image of its own besides the orb's (the stage's photos and clips are not logos).
    const logos = all.filter((p) => /(logo|brandmark|squircle)[^/]*\.(png|svg|jpe?g|webp|ico)$/i.test(p));
    expect(logos.map((p) => relative(ROOT, p))).toEqual([]);
  });

  it("the booth's icons are the orb", () => {
    for (const f of ["favicon.svg", "favicon.ico", "apple-touch-icon.png", "brand/orb-icon.svg", "brand/orb-loop.webm"]) expect(existsSync(resolve(APP, "public", f)), f).toBe(true);
    const layout = readFileSync(resolve(APP, "src/app/layout.tsx"), "utf8");
    expect(layout).toContain('"/favicon.svg"');
    expect(layout).toContain('"/apple-touch-icon.png"');
    expect(readFileSync(resolve(APP, "public/favicon.svg"), "utf8")).toContain("#A8EBDD");
  });

  it("the Vivax mark and name are left as they are", () => {
    for (const f of VIVAX) expect(existsSync(resolve(ROOT, f)), f).toBe(true);
    // owner decision 2026-12-26: one mark, at the page's upper-right corner, in the root layout
    const layout = readFileSync(resolve(APP, "src/app/layout.tsx"), "utf8");
    expect(layout).toContain('src="/stage/logo.png"');
    expect(layout).toContain("<span>Vivax</span>");
    for (const lang of ["tr", "en", "ru", "ar"]) expect(readFileSync(resolve(APP, `src/i18n/${lang}.ts`), "utf8")).toContain('brand: "Vivax"');
  });
});
