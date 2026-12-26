import { expect, test, type Browser } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { FixtureApi, type Scenario } from "./fixtureApi";

/** PROOF ONLY (C-MED): the chat view's onset strip (chat-enhance.css also styles it) after the stretch change. */
const ONSET = {
  item_id: "onset",
  kind: "single_choice",
  label_tr: "Başlangıç zamanı",
  text_tr: "Şikâyetiniz ne zamandır var?",
  tier: "T1",
  allow_skip: false,
  allow_unknown: true,
  options: [
    { code: "today", text_tr: "Bugün" },
    { code: "yesterday", text_tr: "Dün" },
    { code: "few_days", text_tr: "Birkaç gün önce" },
    { code: "weeks", text_tr: "Birkaç hafta önce" },
    { code: "months", text_tr: "Birkaç ay önce ya da daha da önce" },
  ],
};
const SIZES = [
  { name: "landscape kiosk 1280x800", width: 1280, height: 800 },
  { name: "portrait kiosk 1080x1920", width: 1080, height: 1920 },
  { name: "laptop 1440x900", width: 1440, height: 900 },
  { name: "phone 390x844", width: 390, height: 844 },
];

async function open(browser: Browser, size: { width: number; height: number }) {
  const context = await browser.newContext({ viewport: { width: size.width, height: size.height } });
  const page = await context.newPage();
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: ONSET } as unknown as Scenario);
  await api.install(page);
  await page.goto("/");
  await expect(page.locator(".chatx-onset__cell").first()).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(1500);
  return page;
}

for (const size of SIZES) {
  test(`chat view onset strip: 5 codes in order, every row fills the strip: ${size.name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const page = await open(browser, size);
    await expect(page.locator(".sg-dock")).toHaveCount(0); // the chat view, not the stage
    const strip = page.locator(".chatx-onset").last();
    await strip.scrollIntoViewIfNeeded();
    const box = (await strip.boundingBox())!;
    const cells = await strip.locator(".chatx-onset__cell").evaluateAll((els) =>
      els.map((e) => ({ code: (e as HTMLElement).dataset.code, ...JSON.parse(JSON.stringify(e.getBoundingClientRect())) })),
    );
    expect(cells.map((c) => c.code)).toEqual(["today", "yesterday", "few_days", "weeks", "months"]);
    const rows = new Map<number, typeof cells>();
    for (const c of cells) {
      const key = [...rows.keys()].find((y) => Math.abs(y - c.y) < 4) ?? c.y;
      rows.set(key, [...(rows.get(key) ?? []), c]);
    }
    const pattern = [...rows.values()].map((r) => r.length).join(" + ");
    test.info().annotations.push({ type: `chat strip rows ${size.name}`, description: pattern });
    expect(box.width, "the strip keeps its width").toBeGreaterThan(280);
    expect(size.width < 600 ? ["2 + 2 + 1", "3 + 2"] : ["5", "3 + 2"], "balanced rows").toContain(pattern);
    for (const row of rows.values()) {
      expect(Math.min(...row.map((c) => c.x)) - box.x).toBeLessThan(2);
      expect(box.x + box.width - Math.max(...row.map((c) => c.x + c.width))).toBeLessThan(2);
      const w = row.map((c) => c.width);
      expect(Math.max(...w) - Math.min(...w)).toBeLessThan(2);
    }
    mkdirSync("onset-shots", { recursive: true });
    await page.screenshot({ path: `onset-shots/onset-chat-${size.width}x${size.height}.png` });
    await page.context().close();
  });
}
