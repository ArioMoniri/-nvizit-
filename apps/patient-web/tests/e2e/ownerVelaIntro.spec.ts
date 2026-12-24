import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Kit 3f.2 (owner's visit on the pod, #271 item 3): Vela is never heard before her signed introduction
 * (`vela_intro`, owner decision 162) in a visit. A booth without opening lines, a resumed visit, or an opening
 * skipped before her line: her introduction is said, in her voice, right before the first line that is hers; once.
 */
const INTRO = /^Ben de Vela\. Beni ekranda görmezsiniz/;
const VELA_ASKS = {
  item_id: "smoking",
  kind: "yes_no",
  text_tr: "Sigara içiyor musunuz?",
  label_tr: "Sigara",
  speaker: "vela",
};

async function open(page: Page, scenario: Scenario) {
  const asked: { text: string; speaker: string | null }[] = [];
  await new FixtureApi(scenario).install(page);
  await page.route("**/tts", async (route) => {
    const b = route.request().postDataJSON() as { text_tr?: string; speaker?: string };
    asked.push({ text: b.text_tr ?? "", speaker: b.speaker ?? null });
    await route.fulfill({ json: { clip_url: "/api/v1/clips/fixture.mp3", ...(b.speaker === "vela" ? { speaker: "vela" } : {}) } });
  });
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  return asked;
}
const context = (browser: import("@playwright/test").Browser) =>
  browser.newContext({ viewport: { width: 1280, height: 800 }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
/** What Vela is asked to say, in order. */
const hers = (asked: { text: string; speaker: string | null }[]) => asked.filter((a) => a.speaker === "vela").map((a) => a.text);

test("a resumed visit on a booth with no opening: her introduction comes before her question, once", async ({ browser }) => {
  test.setTimeout(120_000);
  const ctx = await context(browser);
  const page = await ctx.newPage();
  const asked = await open(page, { resumeAt: "question_1", firstQuestion: VELA_ASKS, presentation: { host: { intro_lines: [] } } });
  await expect.poll(() => hers(asked).length, { timeout: 60_000 }).toBeGreaterThan(0);
  expect(hers(asked)[0]).toMatch(INTRO);
  // What the patient sees, line by line (a request may be made ahead of time: the lines shown are what counts).
  const shown: string[] = [];
  for (const end = Date.now() + 8000; Date.now() < end; ) {
    const l = (await page.locator(".sg-line").textContent().catch(() => "")) ?? "";
    if (l && shown.at(-1) !== l) shown.push(l);
    if (/Sigara içiyor musunuz\?/.test(l)) break;
    await page.waitForTimeout(100);
  }
  expect(shown.at(-1)).toContain("Sigara içiyor musunuz?");
  expect(shown.filter((x) => INTRO.test(x))).toHaveLength(1);
  await ctx.close();
});

test("with the opening said, her introduction is not said again before her question", async ({ browser }) => {
  test.setTimeout(120_000);
  const ctx = await context(browser);
  const page = await ctx.newPage();
  await open(page, { resumeAt: "question_1", firstQuestion: VELA_ASKS, presentation: {} });
  // What the patient sees, line by line (her introduction shown twice would be said twice).
  const shown: string[] = [];
  const watch = async (ms: number) => {
    for (const end = Date.now() + ms; Date.now() < end; ) {
      const l = (await page.locator(".sg-line").textContent().catch(() => "")) ?? "";
      if (l && shown.at(-1) !== l) shown.push(l);
      await page.waitForTimeout(100);
    }
  };
  await expect(page.locator(".sg-line")).toHaveText(INTRO, { timeout: 60_000 });
  await watch(1500);
  await page.locator(".sg-dock .sg-key--pri").first().click({ timeout: 30_000 });
  await watch(4000);
  console.log("SHOWN", JSON.stringify(shown.map((x) => x.slice(0, 25))));
  expect(shown.filter((x) => INTRO.test(x))).toHaveLength(1);
  expect(shown.at(-1)).toContain("Sigara içiyor musunuz?");
  await ctx.close();
});

test("an opening skipped before her line: her introduction still comes before her question", async ({ browser }) => {
  test.setTimeout(120_000);
  const ctx = await context(browser);
  const page = await ctx.newPage();
  const asked = await open(page, { resumeAt: "question_1", firstQuestion: VELA_ASKS, presentation: {} });
  // "Hazırım" at once: the opening stops before Vela's line.
  await page.locator(".sg-dock .sg-key--pri").first().click({ timeout: 60_000 });
  await expect(page.locator(".sg-line")).toContainText("Sigara içiyor musunuz?", { timeout: 30_000 });
  const mine = hers(asked);
  expect(mine.findIndex((x) => INTRO.test(x)), "her introduction is asked of her voice").toBeGreaterThanOrEqual(0);
  expect(mine.findIndex((x) => INTRO.test(x))).toBeLessThan(Math.max(0, mine.findIndex((x) => /Sigara/.test(x))) + (mine.some((x) => /Sigara/.test(x)) ? 0 : 1));
  await ctx.close();
});
