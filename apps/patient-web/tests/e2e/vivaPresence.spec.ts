import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Where Viva leaves the screen for her words (stage/place.ts wordsFirst), and nowhere else. Owner, 2026-12-26
 * (bundle12, v1.0.1): on the portrait kiosk's story screen the words take the whole room and she is not shown,
 * steadily (no flicker: C-PAPER's probe found her leaving and coming back 11 times in 3 s). Everywhere else she
 * stays on the screen as before. On each screen, at rest, her place (.stg data-peek) is sampled for 1.5 s: it
 * must not change, and it is "gone" only where GONE lists it.
 *
 * VIVA_PRESENCE_RECORD=1 only logs each screen's place (a "PRESENCE" line), to compare two builds.
 */
const SIZES = [
  { name: "1440x900", width: 1440, height: 900 },
  { name: "1280x800", width: 1280, height: 800 },
  { name: "1920x1080", width: 1920, height: 1080 },
  { name: "1080x1920", width: 1080, height: 1920 },
] as const;
type Size = (typeof SIZES)[number];
/** The owner's decision: the one screen and size where she is not shown. */
const GONE: Record<string, readonly string[]> = { "1080x1920": ["story"] };
const RECORD = !!process.env.VIVA_PRESENCE_RECORD;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];

test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

async function open(browser: Browser, size: Size, scenario: Scenario): Promise<Page> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await new FixtureApi(scenario).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  return page;
}

const dock = (page: Page) => page.locator(".sg-dock:not(.is-gone)");

/** Her place on this screen at rest: sampled every 100 ms for 1.5 s, after the screen has settled. */
async function presence(page: Page, size: Size, screen: string): Promise<void> {
  await page.waitForTimeout(900);
  const r = await page.evaluate(
    () =>
      new Promise<{ peeks: string[]; changes: number }>((res) => {
        const stg = document.querySelector<HTMLElement>(".stg");
        const peeks: string[] = [];
        let last = stg?.dataset.peek ?? "";
        let changes = 0;
        const t = setInterval(() => {
          const now = stg?.dataset.peek ?? "";
          if (now !== last) changes++;
          last = now;
          peeks.push(now);
        }, 100);
        setTimeout(() => {
          clearInterval(t);
          res({ peeks, changes });
        }, 1500);
      }),
  );
  const seen = [...new Set(r.peeks)];
  // her figure as seen (its on-screen width and opacity), logged to compare builds; not asserted
  const fig = await page.evaluate(() => {
    const f = document.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
    if (!f) return null;
    const b = f.getBoundingClientRect();
    return { x: Math.round(b.x + b.width / 2), w: Math.round(b.width), o: Number(getComputedStyle(f).opacity) };
  });
  console.log("PRESENCE " + JSON.stringify({ size: size.name, screen, seen, changes: r.changes, fig }));
  if (process.env.VIVA_STILLS) await page.screenshot({ path: `${process.env.VIVA_STILLS}/${size.name}-${screen}.png` });
  if (RECORD) return;
  expect.soft(r.changes, `${size.name} ${screen}: her place changed at rest (${seen.join(" ↔ ")})`).toBe(0);
  const gone = (GONE[size.name] ?? []).includes(screen);
  for (const p of seen) {
    if (gone) expect.soft(p, `${size.name} ${screen}: the words take the room, she is not shown (owner)`).toBe("gone");
    else expect.soft(p, `${size.name} ${screen}: she stays on the screen`).not.toBe("gone");
  }
}

for (const size of SIZES) {
  test.describe(`Viva's presence ${size.name}`, () => {
    test("department, narrative, anything else, facts, yes/no, number, options", async ({ browser }) => {
      test.setTimeout(300_000);
      const page = await open(browser, size, { resumeAt: "department", presentation: { host: { intro_lines: [] } }, collected: true, narrativeTurns: 2 });
      await expect(dock(page).locator(".sg-key").first()).toBeVisible({ timeout: 60_000 });
      await presence(page, size, "department");
      await dock(page).getByRole("button", { name: "Evet, buraya geldim" }).click();
      await expect(page.locator(".sg-field")).toBeVisible({ timeout: 60_000 });
      await page.locator(".sg-field").fill("İki gündür göğsümde baskı var");
      await presence(page, size, "narrative");
      await page.locator(".sg-field").press("Enter");
      await expect(dock(page).getByRole("button", { name: "Evet, anlatayım" })).toBeVisible({ timeout: 60_000 });
      await presence(page, size, "anything-else");
      await dock(page).getByRole("button", { name: "Bu kadar, başka yok" }).click();
      await expect(dock(page).locator(".sg-card")).toBeVisible({ timeout: 60_000 });
      await presence(page, size, "facts");
      await dock(page).locator(".sg-card .ov-btn--primary").click();
      await expect(dock(page).locator(".sg-yes")).toBeVisible({ timeout: 60_000 });
      await presence(page, size, "yes-no");
      await dock(page).locator(".sg-no").click();
      await expect(page.locator(".sg-field")).toBeVisible({ timeout: 60_000 });
      await page.locator(".sg-field").fill("100");
      await presence(page, size, "number");
      await page.locator(".sg-field").press("Enter");
      await expect(dock(page).locator(".sg-opt").first()).toBeVisible({ timeout: 60_000 });
      await presence(page, size, "options");
      await page.context().close();
    });

    test("read-back and story", async ({ browser }) => {
      test.setTimeout(180_000);
      const readback = await open(browser, size, { resumeAt: "readback", presentation: {} });
      await expect(readback.getByRole("heading", { level: 1 })).toBeVisible({ timeout: 60_000 });
      await presence(readback, size, "read-back");
      await readback.context().close();
      const story = await open(browser, size, { resumeAt: "story", presentation: {} });
      await expect(dock(story).locator(".sg-key--pri")).toBeEnabled({ timeout: 60_000 });
      await expect(story.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
      await presence(story, size, "story");
      await story.context().close();
    });
  });
}
