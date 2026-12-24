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
    const m = await page.evaluate(() => {
      const box = document.querySelector<HTMLElement>(".sg-dock .sg-keys")!;
      const gap = parseFloat(getComputedStyle(box).columnGap) || 0;
      const keys = [...document.querySelectorAll<HTMLElement>(".sg-dock .sg-keys > .sg-key")].map((k) => {
        const r = k.getBoundingClientRect();
        const range = document.createRange();
        range.selectNodeContents(k);
        const lines = new Set([...range.getClientRects()].map((x) => Math.round(x.top))).size;
        return { l: r.left, t: r.top, w: r.width, lines };
      });
      const tray = document.querySelector<HTMLElement>(".sg-dock > .sg-in")!;
      const cs = getComputedStyle(tray);
      const content = tray.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
      return { inner: box.getBoundingClientRect().width, content, gap, keys };
    });
    expect(m.keys).toHaveLength(2);
    expect(m.inner, "the choice spans the tray").toBeGreaterThan(m.content - 2);
    for (const k of m.keys) expect(k.lines, "a label on one line").toBe(1);
    const [a, b] = m.keys;
    if (Math.abs(a!.t - b!.t) < 2) expect(a!.w + b!.w + m.gap, "side by side: the whole tray").toBeGreaterThan(m.inner - 4);
    else for (const k of m.keys) expect(k.w, "stacked: each on a full row").toBeGreaterThan(m.inner - 4);
    // The tray is not the narrow column it was: at least 300 px of keys.
    expect(Math.max(a!.l + a!.w, b!.l + b!.w) - Math.min(a!.l, b!.l)).toBeGreaterThan(300);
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
