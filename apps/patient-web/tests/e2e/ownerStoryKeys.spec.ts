import { expect, test, type Locator, type Page } from "@playwright/test";
import { DICTS } from "../../src/i18n";
import { FixtureApi } from "./fixtureApi";

/**
 * v1.0.1 (owner, pod screenshot 2026-12-24): the read-back's two keys. In both states (the decision, and a line
 * open for its correction) the blue key and the outlined one stand apart, stacked with a gap, the same height and
 * width, each label readable; nothing is faded while Viva reads. Frames: test-results/owner-story-keys-*.png.
 */
const t = DICTS.tr.stage.story;
const BASE = ["health_data_processing", "ai_processing_cross_border"];
const SIZES = [
  { width: 360, height: 780 },
  { width: 768, height: 1024 },
  { width: 1280, height: 900 },
  { width: 1920, height: 1080 },
];

async function box(l: Locator) {
  const b = await l.boundingBox();
  expect(b).not.toBeNull();
  return b!;
}

async function keysApart(page: Page, pri: string, alt: string) {
  const p = page.locator(".sg-dock .sg-key--pri");
  const a = page.locator(".sg-alt");
  await expect(p).toHaveText(pri);
  await expect(a).toHaveText(alt);
  const pb = await box(p);
  const ab = await box(a);
  // stacked with a gap, never one over the other
  expect(ab.y - (pb.y + pb.height)).toBeGreaterThanOrEqual(8);
  expect(Math.abs(pb.height - ab.height)).toBeLessThanOrEqual(1);
  expect(Math.abs(pb.width - ab.width)).toBeLessThanOrEqual(2);
  // the labels are drawn: white on the accent, accent on white; neither faded
  for (const k of [p, a]) {
    const st = await k.evaluate((el) => {
      const c = getComputedStyle(el);
      return { opacity: Number(c.opacity), color: c.color, bg: c.backgroundColor };
    });
    expect(st.opacity).toBe(1);
    expect(st.color).not.toBe(st.bg);
  }
  // the topmost element at each key's centre is that key
  for (const [k, b] of [[p, pb], [a, ab]] as const) {
    const hit = await page.evaluate(([x, y]) => document.elementFromPoint(x!, y!)?.closest("button")?.textContent ?? "", [b.x + b.width / 2, b.y + b.height / 2]);
    expect(hit).toBe(await k.textContent());
  }
}

for (const size of SIZES) {
  test(`read-back keys at ${size.width}×${size.height}: decision and correction`, async ({ page }) => {
    await page.setViewportSize(size);
    const api = new FixtureApi({ resumeAt: "story" });
    await api.install(page);
    await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), BASE);
    await page.goto("/");
    const sheet = page.getByTestId("story-sheet");
    await expect(page.getByTestId("scene-skip").or(sheet).first()).toBeVisible({ timeout: 15_000 });
    if (await page.getByTestId("scene-skip").isVisible()) await page.getByTestId("scene-skip").dispatchEvent("pointerdown");
    await expect(sheet).toBeVisible();
    await page.waitForTimeout(600);
    await keysApart(page, t.approve, t.notApprove);
    await page.screenshot({ path: `test-results/owner-story-keys-${test.info().project.name}-${size.width}-decision.png` });
    // the last line's «Düzelt» (in view under the list's top fade)
    const chip = page.locator(".sg-storyfix").last();
    await chip.scrollIntoViewIfNeeded();
    await chip.click();
    await expect(page.locator(".sg-fix textarea")).toBeVisible();
    await page.waitForTimeout(600);
    await keysApart(page, t.save, t.cancel);
    await page.screenshot({ path: `test-results/owner-story-keys-${test.info().project.name}-${size.width}-fix.png` });
    await page.getByTestId("story-fix-cancel").click();
    await expect(page.locator(".sg-fix")).toHaveCount(0);
  });
}
