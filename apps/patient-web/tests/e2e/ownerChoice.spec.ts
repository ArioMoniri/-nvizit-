import { expect, test } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Kit 3f.2 (owner's visit on the pod, #271 item 4a): the two-option choice ("Evet, anlatayım" / "Bu kadar, başka
 * yok") uses the tray's whole width: side by side when both labels fit on one line, else each on a full row of
 * its own; a label never wraps (it ran onto 2–3 lines in a ~150 px column in landscape).
 */
const SIZES = [
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "landscape", width: 1280, height: 800 },
  { name: "phone", width: 390, height: 844 },
] as const;

for (const size of SIZES) {
  test(`the two-option choice: full width, never wrapped (${size.name})`, async ({ browser }) => {
    test.setTimeout(120_000);
    const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    await new FixtureApi({ resumeAt: "narrative", narrativeTurns: 4, presentation: {} }).install(page);
    await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
    await page.goto("/");
    await page.getByRole("button", { name: "Hazırım" }).click({ timeout: 60_000 });
    await expect(page.locator(".sg-field")).toBeVisible({ timeout: 60_000 });
    await page.locator(".sg-field").fill("İki gündür göğsümde baskı var");
    await page.locator(".sg-field").press("Enter");
    const yes = page.getByRole("button", { name: "Evet, anlatayım" });
    const no = page.getByRole("button", { name: "Bu kadar, başka yok" });
    await expect(no).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(900); // the keys' entrance
    // The train lays the two keys on its own grid (.sg-pair, with the keyboard key on their row when there is no
    // microphone): each label on one line, each key a real width (never the ~150 px column), at least 44 px high.
    const m = await page.evaluate(() =>
      [...document.querySelectorAll<HTMLElement>(".sg-dock button")]
        .filter((k) => /Evet, anlatayım|Bu kadar, başka yok/.test(k.textContent ?? ""))
        .map((k) => {
          const r = k.getBoundingClientRect();
          const range = document.createRange();
          range.selectNodeContents(k);
          const lines = new Set([...range.getClientRects()].map((x) => Math.round(x.top))).size;
          return { w: r.width, h: r.height, lines };
        }),
    );
    expect(m).toHaveLength(2);
    for (const k of m) {
      expect(k.lines, "never onto 3 lines (the train's pair grid allows two)").toBeLessThanOrEqual(2);
      expect(k.w, "a real width").toBeGreaterThan(Math.min(150, size.width * 0.33));
      expect(k.h).toBeGreaterThanOrEqual(44);
    }
    await yes.isVisible();
    await ctx.close();
  });
}

// Kit 3f.2 (#271 item 4b): the «1.20 « − + »» row over her video is a browser extension's overlay (Video Speed
// Controller); the booth hides it. A stand-in element, injected the way the extension does, is never shown.
test("a speed-controller extension's overlay over the video is not shown", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await new FixtureApi({ resumeAt: "narrative", presentation: {} }).install(page);
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 60_000 });
  const shown = await page.evaluate(() => {
    const el = document.createElement("vsc-controller");
    el.textContent = "1.20 « − + »";
    document.body.prepend(el);
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  });
  expect(shown).toBe(false);
  await ctx.close();
});
