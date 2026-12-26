import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { BREAKPOINTS, CHECK_VIEWPORTS, LAYOUT, MEDIA, shellModeFor } from "@/layout/breakpoints";

const css = readFileSync(join(process.cwd(), "src/layout/shell.css"), "utf8");

describe("the app shell's layout tokens", () => {
  it("picks the drawer, the rail and the full sidebar by width (360 px to 2560 px)", () => {
    expect(shellModeFor(BREAKPOINTS.min)).toBe("drawer");
    expect(shellModeFor(BREAKPOINTS.drawer - 1)).toBe("drawer");
    expect(shellModeFor(BREAKPOINTS.drawer)).toBe("rail");
    expect(shellModeFor(BREAKPOINTS.rail - 1)).toBe("rail");
    expect(shellModeFor(BREAKPOINTS.rail)).toBe("full");
    expect(shellModeFor(BREAKPOINTS.max)).toBe("full");
    expect(CHECK_VIEWPORTS.map((v) => shellModeFor(v.width))).toEqual(["drawer", "rail", "full", "full"]);
    expect(MEDIA.rail).toBe("(min-width: 768px) and (max-width: 1279px)");
  });

  it("keeps shell.css on the same numbers as breakpoints.ts", () => {
    expect(css).toContain(`@media ${MEDIA.rail}`);
    expect(css).toContain(`@media ${MEDIA.drawer}`);
    expect(css).toContain(`--onp-sidebar-w: ${LAYOUT.sidebarWidth}px`);
    expect(css).toContain(`--onp-rail-w: ${LAYOUT.railWidth}px`);
    expect(css).toContain(`--onp-drawer-w: ${LAYOUT.drawerWidth}px`);
    expect(css).toContain(`--onp-topbar-h: ${LAYOUT.topbarHeight}px`);
    expect(css).toContain(`--onp-touch: ${LAYOUT.touchTarget}px`);
    expect(css).toContain(`max-width: ${LAYOUT.contentMax}px`);
    for (const [mode, px] of Object.entries(LAYOUT.padX)) expect(css, mode).toContain(`--ops-pad-x: ${px}px`);
  });
});
