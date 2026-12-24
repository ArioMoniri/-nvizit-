import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Kit 3f.2 (owner, Chrome on the pod: "the designed answer-option animations are not shown"). The answer keys'
 * entrance (sg-keyin: rise and scale in, staggered by --i) must play on EVERY question. Two causes on 3f.1:
 * 1. the dock was not keyed per question, so two yes/no questions in a row reused the same buttons and the
 *    entrance ran once per run of such questions;
 * 2. a weak device (≤2 cores or ≤2 GB, a kiosk VM) cut it to 120 ms with no stagger (data-power="low").
 * Reduced motion keeps its own short path (not tested here).
 */
const YES_NO_2 = { item_id: "cp_sweating", kind: "yes_no", text_tr: "Ağrıyla birlikte soğuk terleme oldu mu?", options: [], unit: null, allow_skip: false, allow_unknown: true };

async function keyin(page: Page) {
  return page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>(".sg-dock .sg-yes, .sg-dock .sg-no")].map((el) => {
      const a = el.getAnimations().find((x) => (x as CSSAnimation).animationName === "sg-keyin") as CSSAnimation | undefined;
      const t = a?.effect?.getTiming();
      return { tag: (el as HTMLElement & { __q?: string }).__q ?? null, anim: !!a, dur: Number(t?.duration ?? 0), delay: Number(t?.delay ?? 0) };
    }),
  );
}

for (const weak of [false, true]) {
  test(`the answer keys' entrance plays on each of two yes/no questions in a row${weak ? " (weak device)" : ""}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const ctx = await browser.newContext({ viewport: { width: 1080, height: 1920 }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    if (weak) await page.addInitScript(() => Object.defineProperty(navigator, "hardwareConcurrency", { get: () => 2 }));
    await new FixtureApi({ resumeAt: "question_1", secondQuestion: YES_NO_2, presentation: { host: { intro_lines: [] } } }).install(page);
    await page.goto("/");
    const yes = page.locator(".sg-dock .sg-yes");
    await expect(yes).toBeVisible({ timeout: 60_000 });
    // Catch the first question's keys as they come in, then tag them.
    const first = await keyin(page);
    await page.evaluate(() => document.querySelectorAll<HTMLElement & { __q?: string }>(".sg-dock .sg-yes, .sg-dock .sg-no").forEach((el) => (el.__q = "q1")));
    expect(first.every((k) => k.dur >= 300), `q1 entrance ${JSON.stringify(first)}`).toBe(true);
    await page.waitForTimeout(900);
    await page.getByRole("button", { name: "Hayır", exact: true }).click();
    await expect(page.locator(".sg-dock .sg-yes")).toBeVisible({ timeout: 60_000 });
    await expect.poll(async () => (await keyin(page)).every((k) => k.tag === null), { timeout: 30_000 }).toBe(true);
    const second = await keyin(page);
    // New keys (not the q1 buttons), with their own full entrance, the second key after the first.
    expect(second).toHaveLength(2);
    expect(second.every((k) => k.anim && k.dur >= 300), `q2 entrance ${JSON.stringify(second)}`).toBe(true);
    expect(second[1]!.delay).toBeGreaterThan(second[0]!.delay);
    await ctx.close();
  });
}
