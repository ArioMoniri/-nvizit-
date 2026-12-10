import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

type Entry = { id: string; type: string; title: string; name: string; tags?: string[] };
const index = JSON.parse(readFileSync(fileURLToPath(new URL("../../storybook-static/index.json", import.meta.url)), "utf8")) as { entries: Record<string, Entry> };
const stories = Object.values(index.entries).filter((e) => e.type === "story" && !(e.tags ?? []).includes("no-visual"));

// Fixed clock so relative ages ("2 dk. önce") stay stable.
const FIXED_NOW = new Date("2026-12-09T11:20:00Z").getTime();

for (const theme of ["light", "dark"] as const) {
  for (const s of stories) {
    test(`${s.id} [${theme}]`, async ({ page }) => {
      await page.clock.setFixedTime(FIXED_NOW);
      await page.goto(`/iframe.html?id=${s.id}&viewMode=story&globals=theme:${theme}`);
      await page.waitForSelector("#storybook-root > *", { state: "attached" });
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(150);
      await expect(page).toHaveScreenshot(`${s.id}--${theme}.png`, { fullPage: true });
    });
  }
}
