import { fileURLToPath } from "node:url";
import { defineConfig, devices } from "@playwright/test";
import base from "../../playwright.config";

/**
 * Safari proof harness (CI only): the existing Playwright WebKit project ("booth-webkit") on macOS, over the
 * specs that walk T.C. → appointment → consent → story → questions → done, to compare with real Safari.
 * Reuses the main config (fixtures, web server); only the project's testMatch and the outputs differ.
 */
const app = fileURLToPath(new URL("../..", import.meta.url));

export default defineConfig({
  ...base,
  testDir: "../e2e",
  outputDir: "../../test-results/pw-webkit",
  reporter: [["list"], ["json", { outputFile: "../../test-results/pw-webkit.json" }]],
  use: { ...base.use, screenshot: "on", trace: "off" },
  projects: [
    {
      name: "booth-webkit",
      testMatch: /(walkthrough|keyboardVisit|stage|storyLanguages|visitOnce|tcScreen)\.spec\.ts$/,
      retries: 0,
      use: { ...devices["Desktop Safari"], viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1, hasTouch: true },
    },
  ],
  webServer: { ...(base.webServer as object), cwd: app } as never,
});
