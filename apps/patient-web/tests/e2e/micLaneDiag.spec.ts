import { expect, test } from "@playwright/test";
import { appendFileSync, mkdirSync } from "node:fs";
import { open, relay, verdict, voiceWav } from "./hearingKit";

/**
 * v1.0.1 (owner, demo bundle 12, item 3): the microphone's reason («Ses çok kısık geliyor; biraz yaklaşın»)
 * has its own lane, the island's under the top row: it never lies over the top row's controls, her words or a
 * banner, and her words step down under it while it shows. (Chromium: its fake microphone plays a low voice.)
 */
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav("lane", 0.004)}`] },
  permissions: ["microphone"],
});
const OUT = "test-results/proof";
const SIZES = [
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "laptop", width: 1440, height: 900 },
  { name: "phone", width: 390, height: 844 },
] as const;

for (const size of SIZES) {
  test.describe(size.name, () => {
    test.use({ viewport: { width: size.width, height: size.height } });
    test(`the microphone's reason in its own lane, over nothing (${size.name})`, async ({ page, browserName }) => {
      test.skip(browserName !== "chromium", "the fake microphone is Chromium's");
      await relay(page, "hıı", verdict("poor", "far", "quiet", -48, 9));
      await open(page);
      const tip = page.getByTestId("mic-reason");
      await expect(tip).toBeVisible({ timeout: 30_000 });
      await page.waitForTimeout(400); // her words step down
      mkdirSync(OUT, { recursive: true });
      await page.screenshot({ path: `${OUT}/${browserName}-${size.name}-b12-mic-lane.png` });
      const d = await page.evaluate(() => {
        const R = (el: Element) => { const b = el.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.top), Math.round(b.width), Math.round(b.height)]; };
        const top = document.querySelector(".sg-top")!;
        const kids = [...top.children].map((el) => (el as HTMLElement).className.split(" ").slice(0, 3).join(".") + "=" + R(el).join(","));
        const inn = document.querySelector(".sg-top > .sg-bar .sg-in");
        return { rem: getComputedStyle(document.documentElement).fontSize, top: R(top), kids, inMax: inn ? getComputedStyle(inn).maxWidth : null, vx: document.querySelector(".vx-corner") ? R(document.querySelector(".vx-corner")!) : null, tip: R(document.querySelector('[data-testid="mic-reason"]')!), say: document.querySelector(".sg-say") ? R(document.querySelector(".sg-say")!) : null, lang: document.documentElement.lang };
      });
      console.log("MLDIAG " + size.name + " " + JSON.stringify(d));
      const m = await page.evaluate(() => {
        const r = (el: Element | null) => (el ? el.getBoundingClientRect() : null);
        const tipR = r(document.querySelector('[data-testid="mic-reason"]'))!;
        const hit = (b: DOMRect | null) => !!b && b.width > 0 && b.height > 0 && tipR.left < b.right && tipR.right > b.left && tipR.top < b.bottom && tipR.bottom > b.top;
        const others: Record<string, boolean> = {};
        document.querySelectorAll(".sg-top > *").forEach((el, i) => (others[`top-${i}-${(el as HTMLElement).className.split(" ")[0]}`] = hit(r(el))));
        for (const sel of [".sg-line", ".sg-aside", ".sg-heard:not(.is-gone)", ".sg-micerr", ".sg-notice", ".sg-dock", ".sg-chip.sg-notch.is-on"]) others[sel] = hit(r(document.querySelector(sel)));
        return { lane: document.querySelector('[data-testid="mic-reason"]')?.classList.contains("sg-qmark-tip--lane"), tip: { x: Math.round(tipR.x), y: Math.round(tipR.y), w: Math.round(tipR.width), h: Math.round(tipR.height) }, stepped: document.querySelector(".stg")?.hasAttribute("data-tip"), others };
      });
      appendFileSync(`${OUT}/bundle12.jsonl`, JSON.stringify({ item: 3, size: size.name, ...m }) + "\n");
      console.log("B12 " + JSON.stringify({ item: 3, size: size.name, ...m }));
      expect(m.lane).toBe(true);
      expect(m.stepped).toBe(true);
      for (const [k, v] of Object.entries(m.others)) expect(v, `the reason never lies over ${k}`).toBe(false);
    });
  });
}
