import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Owner decision 2026-12-26 (revising decisions 78/79): adults get real colourful confetti at the finish, once,
 * within the 3 s finish; never after a red-flag fact or the RED core. Shot at kiosk size (1080x1920) in Chromium
 * and WebKit (`E2E_WEBKIT=1 … --project=booth-webkit`): screenshots mid-burst and a video of the finish go to
 * test-results/proof/ for review.
 */
const KIOSK = { width: 1080, height: 1920 };
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];

async function finish(browser: Browser, name: string, level: "subtle" | "full"): Promise<{ page: Page; close: () => Promise<void> }> {
  const ctx = await browser.newContext({
    viewport: KIOSK,
    hasTouch: true,
    locale: "tr-TR",
    serviceWorkers: "block",
    recordVideo: { dir: test.info().outputPath("video"), size: { width: 540, height: 960 } },
  });
  const page = await ctx.newPage();
  await new FixtureApi({ resumeAt: "done", presentation: { celebrations: { level } } }).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  // Warm-up: a cold browser (WebKit on CI) can take seconds to paint the first load, longer than the finish
  // itself; the finish is then watched on a reload, which mounts it afresh.
  await expect(page.getByRole("heading", { name: "Tamamlandı" })).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(3500);
  await page.reload();
  return {
    page,
    close: async () => {
      const video = page.video();
      await ctx.close();
      if (video) await video.saveAs(`test-results/proof/finish-${name}.webm`).catch(() => undefined);
    },
  };
}

for (const level of ["subtle", "full"] as const) {
  test(`the adult finish throws real confetti once, at kiosk size (${level})`, async ({ browser }, info) => {
    test.setTimeout(90_000);
    const tag = `${info.project.name}-${level}`;
    const { page, close } = await finish(browser, tag, level);
    await expect(page.getByRole("heading", { name: "Tamamlandı" })).toBeVisible({ timeout: 60_000 });
    const layer = page.locator('.sg-cele[data-effect="confetti"]');
    await expect(layer).toHaveCount(1, { timeout: 5000 });
    // Checked at once, in one read of the page (it flies for 1.55 s): the pieces, decorative, no touch, no room,
    // and colourful (at least five different colours).
    const seen = await page.evaluate(() => {
      const el = document.querySelector('.sg-cele[data-effect="confetti"]');
      if (!el) return null;
      const pieces = [...el.querySelectorAll("i")];
      return { n: pieces.length, hidden: el.getAttribute("aria-hidden"), pe: getComputedStyle(el).pointerEvents, w: el.getBoundingClientRect().width, colours: new Set(pieces.map((p) => getComputedStyle(p).backgroundColor)).size };
    });
    expect(seen).not.toBeNull();
    expect(seen).toMatchObject({ n: level === "full" ? 40 : 26, hidden: "true", pe: "none", w: 0 });
    expect(seen!.colours).toBeGreaterThanOrEqual(5);
    await expect(page.getByRole("button", { name: "Bitir" })).toBeEnabled();
    // Shot while it flies (a full kiosk screenshot can take a few hundred ms in WebKit).
    await page.screenshot({ path: `test-results/proof/finish-${tag}-1-burst.png` });
    if ((await layer.count()) === 1) await page.screenshot({ path: `test-results/proof/finish-${tag}-2-falling.png` });
    // Once, and gone within the finish's 3 s (it started 1.4 s in and lasts at most 1.55 s).
    await expect(layer).toHaveCount(0, { timeout: 2000 });
    await page.waitForTimeout(1500);
    await expect(page.locator(".sg-cele")).toHaveCount(0);
    await page.screenshot({ path: `test-results/proof/finish-${tag}-3-still.png` });
    await close();
  });
}

test("a visit with a red-flag fact or the RED core: the finish shows no confetti, at kiosk size", async ({ browser }, info) => {
  test.setTimeout(90_000);
  const tag = `${info.project.name}-red`;
  const { page, close } = await finish(browser, tag, "full");
  await expect(page.getByRole("heading", { name: "Tamamlandı" })).toBeVisible({ timeout: 60_000 });
  const session = JSON.parse(await page.evaluate(() => fetch("/bff/context").then((r) => r.text()))) as { session_id: string };
  await page.evaluate((id) => window.sessionStorage.setItem(`onvizit.stage.quiet.${id}`, "1"), session.session_id);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Tamamlandı" })).toBeVisible({ timeout: 60_000 });
  // Watched through the whole moment the confetti would have flown.
  for (let i = 0; i < 6; i += 1) {
    await expect(page.locator(".sg-cele")).toHaveCount(0);
    await page.waitForTimeout(500);
  }
  await expect(page.locator(".sg-fin")).toHaveAttribute("data-quiet", "true");
  await page.screenshot({ path: `test-results/proof/finish-${tag}.png` });
  await close();
});
