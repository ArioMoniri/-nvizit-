import { describe, expect, it } from "vitest";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { BrandMark } from "../src/brand";

/**
 * The apps' icon files are the BrandMark orb, rendered (owner decision 156): `favicon.svg` is the
 * simplified still orb of favicon sizes, `brand/orb-icon.svg` the full one (the source of the PNG icons,
 * `node packages/ui/scripts/brand-icons.mjs`). `UPDATE_BRAND_ICONS=1 pnpm test` rewrites them.
 */
const ROOT = resolve(__dirname, "../../..");
const APPS = ["apps/patient-web/public", "apps/ops-web/public"];

/** A standalone SVG file of the orb alone, or of the Ö (xmlns, no React ids that change between renders). */
export function iconFile(size: number, variant: "icon" | "glyph" = "icon"): string {
  const inner = renderToStaticMarkup(<BrandMark variant={variant} size={size} />);
  const svg = inner.match(/<svg[\s\S]*<\/svg>/)![0];
  return (
    svg
      .replace(/ class="ob-(icon|glyph)"/, "")
      .replace(/ aria-hidden="true"/, "")
      .replace(/ focusable="false"/, "")
      .replace(/ (width|height)="[\d.]+"/g, "")
      .replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"')
      .replace(/ob[A-Za-z0-9]+-/g, "o-") + "\n"
  );
}

/** The admin sign-in of the cloud (Keycloak theme): its favicon and the Ö of its wordmark. */
const KEYCLOAK = "infra/keycloak/themes/onvizit/login";

function check(path: string, want: string) {
  if (process.env.UPDATE_BRAND_ICONS === "1") writeFileSync(path, want);
  expect(existsSync(path), `${path} missing: UPDATE_BRAND_ICONS=1 pnpm test`).toBe(true);
  expect(readFileSync(path, "utf8")).toBe(want);
}

describe("brand icon files", () => {
  const template = resolve(ROOT, KEYCLOAK, "template.ftl");
  if (existsSync(template) && readFileSync(template, "utf8").includes("onvizit-o.svg")) {
    it(`${KEYCLOAK}: the favicon is the orb, the wordmark's Ö is the BrandMark glyph`, () => {
      check(resolve(ROOT, KEYCLOAK, "resources/img/favicon.svg"), iconFile(32));
      check(resolve(ROOT, KEYCLOAK, "resources/img/onvizit-o.svg"), iconFile(96, "glyph"));
    });
  }
  for (const dir of APPS) {
    const here = resolve(ROOT, dir);
    // An app that uses the orb icons names /favicon.svg in its root layout.
    const layout = resolve(here, "../src/app/layout.tsx");
    if (!existsSync(layout) || !readFileSync(layout, "utf8").includes("/favicon.svg")) continue;
    for (const [file, size] of [
      ["favicon.svg", 32],
      ["brand/orb-icon.svg", 64],
    ] as const) {
      it(`${dir}/${file} is the BrandMark orb`, () => check(resolve(here, file), iconFile(size)));
    }
  }
});
