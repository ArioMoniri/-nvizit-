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
  { name: "laptop-13", width: 1280, height: 800 },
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
      // The owner's tap: the keypad in view while the welcome's last moments still play (about 1.9–2.2 s in).
      await page.waitForFunction(() => {
        const w = document.querySelector(".ob-intro__wash");
        return !w || Number(getComputedStyle(w).opacity) < 0.05;
      }, null, { timeout: 10_000 });
      const report = () => {
        const text = errors.join("\n---\n");
        if (text) {
          console.log(`[tcKeypadMac ${info.project.name} ${size.name}]\n${text}`);
          info.annotations.push({ type: "errors", description: text.slice(0, 4000) });
        }
        return text;
      };
      // Where the tray and its "1" key are, every 100 ms for 2 s (a tray that never settles cannot be clicked).
      const track = await page.evaluate(async () => {
        const out: string[] = [];
        for (let k = 0; k < 20; k += 1) {
          const d = document.querySelector<HTMLElement>(".sg-dock");
          const key = [...document.querySelectorAll<HTMLElement>(".sg-dock button.sg-key")].find((b) => b.textContent === "1");
          const r = (e?: Element | null) => (e ? (({ x, y, width, height }) => [x, y, width, height].map((v) => Math.round(v)).join(","))(e.getBoundingClientRect()) : "-");
          const cs = d ? getComputedStyle(d) : null;
          out.push(`${k}: dock ${r(d)} style.w=${d?.style.width} h=${d?.style.height} op=${cs?.opacity} vis=${cs?.visibility} tr=${cs?.transform} | key1 ${r(key)} op=${key ? getComputedStyle(key).opacity : "-"} | top@key=${key ? (() => { const b = key.getBoundingClientRect(); const t = document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2); return t ? `${t.tagName}.${String(t.className).slice(0, 40)}` : "none"; })() : "-"}`);
          await new Promise((res) => setTimeout(res, 100));
        }
        return out;
      });
      console.log(`[tcKeypadMac ${info.project.name} ${size.name}] track:\n${track.join("\n")}`);
      await page.screenshot({ path: info.outputPath("before.png") });
      const focused = await page.evaluate(() => document.activeElement?.className ?? "");
      console.log(`[tcKeypadMac ${info.project.name} ${size.name}] focused: ${focused}`);
      const digits = ["1", "0", "0", "0", "0"];
      for (let n = 0; n < digits.length; n += 1) {
        const key = pad.locator("button.sg-key", { hasText: new RegExp(`^${digits[n]}$`) });
        // A real mouse click at the key's centre (as a person does: no waiting for the key to hold still).
        const box = await key.boundingBox();
        if (box) await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
        else errors.push(`click ${n}: the key has no box`);
        await page.waitForTimeout(250);
        if (n === 0) await page.screenshot({ path: info.outputPath("after-1.png") });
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
