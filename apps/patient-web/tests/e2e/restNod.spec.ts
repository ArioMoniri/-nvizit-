import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Owner's rule: no nod without an event, anywhere. Her idle loop (`idle.mp4`) dips her head at about 4 s and
 * winks at 3.5 s every 6.16 s, so in the call her rest pose is her still, breathing a little (stage.css), and
 * the nod clip plays only as a reaction to a settled answer, once.
 */
const dock = (page: Page) => page.locator(".sg-dock");

async function probe(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const frames: { t: number; clip: string; rest: boolean }[] = [];
    (window as unknown as { __rest: typeof frames }).__rest = frames;
    const tick = () => {
      const fig = document.querySelector<HTMLElement>(".sg-viva");
      if (fig) frames.push({ t: performance.now(), clip: fig.querySelector<HTMLVideoElement>("video.is-on:not(.is-under)")?.dataset.src ?? "", rest: fig.dataset.rest !== undefined });
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
}

const frames = (page: Page) => page.evaluate(() => (window as unknown as { __rest: { t: number; clip: string; rest: boolean }[] }).__rest);

test.use({ viewport: { width: 1280, height: 800 } });

test("10 s of waiting in the call: no nod; one settled answer: at most one nod, then her rest pose", async ({ page }) => {
  test.setTimeout(120_000);
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true });
  await api.install(page);
  await probe(page);
  await page.goto("/");
  await expect(page.locator(".sg-line")).toContainText("kolunuza", { timeout: 30_000 });
  await expect(dock(page).getByRole("button", { name: "Evet" })).toBeVisible({ timeout: 30_000 });
  const from = (await frames(page)).length;
  await page.waitForTimeout(10_000);
  const waiting = (await frames(page)).slice(from);
  expect(waiting.length).toBeGreaterThan(10);
  expect(waiting.filter((f) => /\/(idle|nod)\.mp4$/.test(f.clip))).toEqual([]);
  expect(waiting.some((f) => f.rest)).toBe(true);

  const before = (await frames(page)).length;
  await dock(page).getByRole("button", { name: "Evet" }).click();
  await page.waitForTimeout(8_000);
  const after = (await frames(page)).slice(before);
  // Nod episodes: runs of frames painting the nod clip.
  const nods = after.filter((f, i) => /\/nod\.mp4$/.test(f.clip) && !/\/nod\.mp4$/.test(after[i - 1]?.clip ?? "")).length;
  expect(nods).toBeLessThanOrEqual(1);
  expect(after.filter((f) => /\/idle\.mp4$/.test(f.clip))).toEqual([]);
});
