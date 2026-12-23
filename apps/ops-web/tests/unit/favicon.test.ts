import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { FAVICON_DATA_URL, FAVICON_SVG } from "../../src/app/favicon";

describe("#444: the inline orb icon", () => {
  it("is the same orb as public/favicon.svg", () => {
    expect(FAVICON_SVG).toBe(readFileSync(`${process.cwd()}/public/favicon.svg`, "utf8").trim());
  });
  it("is a data: svg icon (no fetch, shown behind a self-signed certificate too)", () => {
    expect(FAVICON_DATA_URL.startsWith("data:image/svg+xml,")).toBe(true);
    expect(decodeURIComponent(FAVICON_DATA_URL.slice("data:image/svg+xml,".length))).toBe(FAVICON_SVG);
  });
});
