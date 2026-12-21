import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Lang, type Scenario } from "./fixtureApi";

/**
 * RB-61 and RB-62, the booth's last scenes: Viva walks to the printer and the story prints; approved, the
 * sheet folds into a paper plane (no research) or drifts onto the table for the read-aloud (research);
 * during the visit the summary comes out of her notepad. Each ends in the resting layout, is skipped by a
 * tap and is a plain fade under reduced motion. With SCENE_SHOTS set, frames of each are saved there
 * (device scale 2).
 */
const SHOTS = process.env.SCENE_SHOTS;
const BASE = ["health_data_processing", "ai_processing_cross_border"];

async function open(browser: Browser, scenario: Scenario, opts: { research?: boolean; reduced?: boolean; size?: { width: number; height: number }; scale?: number } = {}): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({
    viewport: opts.size ?? { width: 1920, height: 1080 },
    deviceScaleFactor: opts.scale ?? 1,
    hasTouch: true,
    locale: "tr-TR",
    serviceWorkers: "block",
    reducedMotion: opts.reduced ? "reduce" : "no-preference",
  });
  const page = await ctx.newPage();
  // Frames hold the scene's clock still while they are taken (stage/useScene.ts runs on timers).
  if (SHOTS) await page.clock.install();
  const api = new FixtureApi(scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), opts.research ? [...BASE, "research"] : BASE);
  await page.goto("/");
  return { page, api };
}

const story = (lang: Lang = "tr", research = false): Scenario => ({ resumeAt: "story", language: lang, research, presentation: { research: { enabled: research } } });
const root = (page: Page) => page.locator(".stg");

/**
 * A frame of the scene: its clock and animations held still for the picture, then let go. With `at`, the
 * animations running now are first set to that many ms after their start (the frame is the same on a
 * slow machine).
 */
async function frame(page: Page, name: string, at?: number) {
  if (!SHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  const now = await page.evaluate((t) => {
    // Only what is running is held (play() on a finished animation would start it again).
    const held = document.getAnimations().filter((a) => a.playState === "running");
    held.forEach((a) => {
      a.pause();
      if (t !== null) {
        const end = a.effect?.getComputedTiming().endTime;
        a.currentTime = Math.min(t, typeof end === "number" ? end - 1 : t);
      }
    });
    (window as unknown as { __held: Animation[] }).__held = held;
    return Date.now();
  }, at ?? null);
  // The fake clock may run a little behind the page's own reading of it: step a little ahead.
  for (const ahead of [40, 120, 300, 800]) {
    try {
      await page.clock.pauseAt(now + ahead);
      break;
    } catch {
      // too close to its present: try a little further on
    }
  }
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
  await page.evaluate(() => (window as unknown as { __held: Animation[] }).__held.forEach((a) => a.play()));
  await page.clock.resume();
}

test("print: she gathers her notes, walks to the printer, the story prints, then the keys", async ({ browser }) => {
  const { page } = await open(browser, story(), { scale: SHOTS ? 2 : 1 });
  await expect(root(page)).toHaveAttribute("data-scene", "walk", { timeout: 10_000 });
  await frame(page, "print-1-walk", 520);
  await expect(root(page)).toHaveAttribute("data-scene", "print", { timeout: 5000 });
  await frame(page, "print-2-printing", 620);
  await expect(root(page)).toHaveAttribute("data-scene", "settle", { timeout: 5000 });
  await frame(page, "print-3-settle", 200);
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 5000 });
  await expect(page.getByTestId("story")).toBeVisible();
  await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled();
  await expect(page.locator(".sg-printer")).toHaveCount(0);
  await page.waitForTimeout(400);
  await frame(page, "print-4-rest");
  await page.context().close();
});

test("print: a tap skips to the sheet at once", async ({ browser }) => {
  const { page } = await open(browser, story());
  await expect(root(page)).toHaveAttribute("data-scene", /gather|walk/, { timeout: 10_000 });
  await page.getByTestId("scene-skip").dispatchEvent("pointerdown");
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/);
  await expect(page.getByTestId("story-sheet")).toBeVisible();
  await expect(page.locator(".sg-dock .sg-key--pri")).toBeVisible();
  await page.context().close();
});

for (const lang of ["tr", "ar"] as const) {
  test(`plane: approved without research, the sheet folds and flies to the doctor, then the finish (${lang})`, async ({ browser }) => {
    const { page, api } = await open(browser, story(lang), { scale: SHOTS ? 2 : 1 });
    await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 15_000 });
    await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 8000 });
    const started = Date.now();
    await page.locator(".sg-dock .sg-key--pri").click();
    await expect(page.locator(".sg-plane")).toBeVisible();
    await frame(page, `plane-${lang}-1-lift`, 240);
    await frame(page, `plane-${lang}-2-fold`, 560);
    await frame(page, `plane-${lang}-3-fly`, 1250);
    await expect(page.locator(".sg-fin h1")).toBeVisible({ timeout: 5000 });
    // Fold and flight within 2 s (the frames above hold the motion while they are taken).
    if (!SHOTS) expect(Date.now() - started).toBeLessThan(3500);
    expect(api.posts("/story/decision")).toEqual([{ decision: "approved", story_sha256: expect.stringMatching(/^[0-9a-f]{64}$/) }]);
    await page.waitForTimeout(1600);
    await frame(page, `plane-${lang}-4-confirmation`);
    await page.context().close();
  });
}

test("plane: a tap ends the flight at once", async ({ browser }) => {
  const { page } = await open(browser, story());
  await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 15_000 });
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 8000 });
  await page.locator(".sg-dock .sg-key--pri").click();
  await expect(page.locator(".sg-plane")).toBeVisible();
  const at = Date.now();
  await page.getByTestId("scene-skip").dispatchEvent("pointerdown");
  await expect(page.locator(".sg-fin h1")).toBeVisible({ timeout: 3000 });
  expect(Date.now() - at).toBeLessThan(1200);
  await page.context().close();
});

test("drift: approved with research, the sheet drifts onto the table, the read-aloud there, then the research screen", async ({ browser }) => {
  const { page, api } = await open(browser, story("tr", true), { research: true, scale: SHOTS ? 2 : 1 });
  await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 15_000 });
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 8000 });
  // Before the approval there is nothing to record: the read-aloud is at the table.
  await expect(page.getByTestId("read-aloud")).toHaveCount(0);
  await page.locator(".sg-dock .sg-key--pri").click();
  await expect(root(page)).toHaveAttribute("data-table", "");
  await expect(root(page)).toHaveAttribute("data-scene", "drift");
  await frame(page, "drift-1-wind", 420);
  await frame(page, "drift-2-down", 1250);
  await expect(root(page)).toHaveAttribute("data-scene", "zoom", { timeout: 3000 });
  await frame(page, "drift-3-zoom", 1950);
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 3000 });
  await expect(page.getByTestId("read-aloud")).toBeAttached();
  await expect(page.locator(".sg-story li[data-on]")).toHaveCount(1);
  await page.waitForTimeout(300);
  await frame(page, "drift-4-table");
  expect(api.posts("/story/decision")).toHaveLength(1);
  await page.locator(".sg-alt").click();
  // The research screen as before (its consent and withdrawal code).
  await expect(page.getByRole("checkbox").first()).toBeVisible({ timeout: 10_000 });
  await page.context().close();
});

test("reduced motion: no walk, no plane, only fades", async ({ browser }) => {
  const { page } = await open(browser, story(), { reduced: true });
  await expect(page.getByTestId("story")).toBeVisible({ timeout: 15_000 });
  await expect(page.locator(".sg-printer")).toHaveCount(0);
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 3000 });
  await page.locator(".sg-dock .sg-key--pri").click();
  await expect(page.locator(".sg-fin h1")).toBeVisible({ timeout: 3000 });
  await expect(page.locator(".sg-plane")).toHaveCount(0);
  await page.context().close();
});

test("notepad: the summary comes out of her notepad and goes back into it (RB-62)", async ({ browser }) => {
  const { page } = await open(browser, { resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true }, { scale: SHOTS ? 2 : 1 });
  await expect(page.locator(".sg-dock .sg-yes")).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(800);
  await page.locator(".sg-bar button").click();
  await expect(page.locator(".sg-sheet[data-pad='in']")).toBeVisible();
  await frame(page, "notepad-1-turn", 150);
  await frame(page, "notepad-2-open", 330);
  await expect(page.locator(".sg-sheet h2")).toBeVisible();
  await page.waitForTimeout(700);
  await frame(page, "notepad-3-sheet");
  await page.locator(".sg-x").click();
  await expect(page.locator(".sg-sheet[data-pad='out']")).toBeAttached();
  await frame(page, "notepad-4-back", 300);
  await expect(page.locator(".sg-sheet")).toBeHidden({ timeout: 3000 });
  await page.context().close();
});
