import { expect, test } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Kit 3f.2 (on-site finding 16, #271 8016307671): on the 0–10 scale a first tap at a key's visual centre missed
 * once. Every key's centre is the key itself (nothing invisible over it), every key is at least 44 px, and a
 * tap at a key's centre, the moment the scale appears, picks that key.
 */
const SCALE = { item_id: "pain_severity", kind: "scale", text_tr: "Ağrınız 0 ile 10 arasında kaç?", label_tr: "Ağrı şiddeti", options: [] };
const SIZES = [
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "landscape", width: 1280, height: 800 },
  { name: "phone", width: 390, height: 844 },
] as const;

for (const size of SIZES) {
  for (const n of [0, 7, 10]) {
    test(`0–10: a tap at the centre of ${n} picks ${n}, at once (${size.name})`, async ({ browser }) => {
      test.setTimeout(90_000);
      const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
      const page = await ctx.newPage();
      const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: SCALE, presentation: { host: { intro_lines: [] } } });
      await api.install(page);
      await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
      await page.goto("/");
      const key = page.locator(`.sg-dock .pw-scale__key[data-n="${n}"]`);
      await expect(key).toBeVisible({ timeout: 60_000 });
      if (n === 0) {
        // Once settled: every key's centre is that key, and each is at least 44 px.
        await page.waitForTimeout(1000);
        const bad = await page.evaluate(() =>
          [...document.querySelectorAll<HTMLElement>(".sg-dock .pw-scale__key")].flatMap((k) => {
            const r = k.getBoundingClientRect();
            const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            const out: string[] = [];
            if (hit?.closest(".pw-scale__key") !== k) out.push(`${k.dataset.n}: centre hits ${hit?.className}`);
            if (r.width < 44 || r.height < 44) out.push(`${k.dataset.n}: ${Math.round(r.width)}×${Math.round(r.height)}`);
            // The digit is drawn at the key's centre (the stage's button reset had left it at the key's start).
            const range = document.createRange();
            range.selectNodeContents(k);
            const d = range.getBoundingClientRect();
            if (Math.abs(d.left + d.width / 2 - (r.left + r.width / 2)) > r.width * 0.15) out.push(`${k.dataset.n}: digit off centre`);
            if (getComputedStyle(k).borderTopWidth === "0px") out.push(`${k.dataset.n}: no key shape`);
            return out;
          }),
        );
        expect(bad).toEqual([]);
      }
      // A tap the moment it is seen, at the centre as it is drawn then.
      const box = (await key.boundingBox())!;
      await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
      await expect.poll(() => api.posts("/answers")[0], { timeout: 10_000 }).toMatchObject({ item_id: "pain_severity", value: n });
      await ctx.close();
    });
  }
}
