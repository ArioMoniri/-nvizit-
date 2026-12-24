import { expect, test } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Owner report (24 Dec, Mac Safari 16.4+): the T.C. keypad shows, but clicking a digit makes the keypad vanish
 * and the digit is not entered. A Mac has a trackpad and no touch screen, so the number's hidden field takes the
 * focus at once; this drives the keypad with a mouse exactly so, at a laptop size and at the kiosk's sizes, and
 * prints every page error and console error so a failure names its cause. Runs in Chromium and, with
 * E2E_WEBKIT=1, in WebKit (Safari's engine).
 */
const SIZES = [
  { name: "laptop", width: 1440, height: 900 },
  { name: "kiosk-landscape", width: 1920, height: 1080 },
  { name: "kiosk-portrait", width: 1080, height: 1920 },
] as const;

for (const size of SIZES) {
  test.describe(size.name, () => {
    test.use({ viewport: { width: size.width, height: size.height }, hasTouch: false, isMobile: false });

    test(`mouse clicks on the keypad enter digits and the keypad stays (${size.name})`, async ({ page }, info) => {
      const errors: string[] = [];
      page.on("pageerror", (e) => errors.push(`pageerror: ${e.name}: ${e.message}\n${(e.stack ?? "").split("\n").slice(0, 8).join("\n")}`));
      page.on("console", (m) => {
        if (m.type() === "error" || m.type() === "warning") errors.push(`console.${m.type()}: ${m.text().slice(0, 600)}`);
      });
      page.on("crash", () => errors.push("page crashed"));
      await new FixtureApi({ presentation: {} }).install(page);
      await page.goto("/");
      const pad = page.locator('.sg-dock[data-d="keypad"]');
      await expect(pad).toBeVisible({ timeout: 30_000 });
      await page.waitForTimeout(1500);
      const report = () => {
        const text = errors.join("\n---\n");
        if (text) {
          console.log(`[tcKeypadMac ${info.project.name} ${size.name}]\n${text}`);
          info.annotations.push({ type: "errors", description: text.slice(0, 4000) });
        }
        return text;
      };
      const focused = await page.evaluate(() => document.activeElement?.className ?? "");
      console.log(`[tcKeypadMac ${info.project.name} ${size.name}] focused: ${focused}`);
      const digits = ["1", "0", "0", "0", "0"];
      for (let n = 0; n < digits.length; n += 1) {
        const key = pad.locator("button.sg-key", { hasText: new RegExp(`^${digits[n]}$`) });
        await key.click({ timeout: 5000 }).catch((e) => errors.push(`click ${n}: ${String(e).slice(0, 300)}`));
        await page.waitForTimeout(250);
        const state = await page.evaluate(() => ({
          dock: document.querySelector(".sg-dock")?.getAttribute("data-d") ?? "none",
          filled: document.querySelectorAll(".sg-tc i.is-f").length,
          error: !!document.querySelector(".pw-main .ov-inline-error"),
        }));
        console.log(`[tcKeypadMac ${info.project.name} ${size.name}] after ${n + 1}: ${JSON.stringify(state)}`);
        if (state.dock !== "keypad" || state.filled !== n + 1 || state.error) {
          report();
          expect(state, `after click ${n + 1}; errors:\n${errors.join("\n")}`).toEqual({ dock: "keypad", filled: n + 1, error: false });
        }
      }
      // Typing on the Mac's own keyboard too.
      await page.keyboard.type("123");
      await expect.poll(() => page.locator(".sg-tc i.is-f").count()).toBe(8);
      await expect(pad).toBeVisible();
      expect(report()).not.toMatch(/pageerror|page crashed/);
    });
  });
}
