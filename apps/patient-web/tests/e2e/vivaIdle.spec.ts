import { expect, test } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * The hospital's report (kit hotfix 3b): on the idle T.C. screen Viva kept nodding, as if she reacted to
 * something. Her idle loop (`idle.mp4`, the clip of the `idle` state the onboarding shows) dips her head
 * and winks every 6 s. Idle is now her still pose (breathing only): for 10 s nothing plays; a key press
 * brings at most one nod.
 */
const HEAD_MOVES = /\/stage\/clips\/(idle|nod|speaking|notes|check|lookaway|hold|lookback)\.mp4$/;

test("Viva does not nod on the idle T.C. screen; a key press brings at most one nod", async ({ page }) => {
  test.setTimeout(90_000);
  await page.addInitScript(() => {
    const plays: string[] = [];
    (window as unknown as { __plays: string[] }).__plays = plays;
    const play = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function (this: HTMLMediaElement) {
      plays.push(this.currentSrc || this.src);
      return play.call(this);
    };
  });
  await new FixtureApi({ presentation: {} }).install(page);
  await page.goto("/");
  const pad = page.locator('.sg-dock[data-d="keypad"]');
  await expect(pad).toBeVisible({ timeout: 60_000 });
  await expect(page.locator(".sg-viva")).toBeVisible();
  const plays = () => page.evaluate(() => (window as unknown as { __plays: string[] }).__plays.slice());

  await page.waitForTimeout(10_000);
  expect((await plays()).filter((s) => HEAD_MOVES.test(s)), "clips played while idle").toEqual([]);
  await expect(page.locator(".sg-viva")).toHaveAttribute("data-clip", "still");

  await pad.getByRole("button", { name: "1", exact: true }).click();
  await page.waitForTimeout(3_000);
  const after = await plays();
  expect(after.filter((s) => /\/nod\.mp4$/.test(s)).length, "nods after one key press").toBeLessThanOrEqual(1);
  expect(after.filter((s) => HEAD_MOVES.test(s) && !/\/nod\.mp4$/.test(s)), "loops after one key press").toEqual([]);
});
