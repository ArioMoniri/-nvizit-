import { expect, test } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Kit 3f.2d (C-SIM finding 5, #271 8023214132): the patient's question for the doctor (the closing question dq-1,
 * owner decision 106) is posted to /answers with the patient's own words, never sent to /interpret (which serves
 * only the engine's own question and refuses dq-1 with 409, so the question was lost). The api keeps what
 * /answers receives for the summary board and the pre-visit record (services/api test_closing_question).
 */
const ASKED = "Bu ilaçları birlikte kullanabilir miyim?";

test("the doctor question typed on the booth reaches /answers whole, never /interpret", async ({ browser }) => {
  test.setTimeout(120_000);
  const ctx = await browser.newContext({ viewport: { width: 1080, height: 1920 }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi({
    resumeAt: "question_1",
    presentation: { host: { intro_lines: [] } },
    firstQuestion: {
      item_id: "dq-1",
      kind: "free_text",
      text_tr: "Doktorunuza sormak istediğiniz bir soru var mı? Varsa söyleyin, not alayım.",
      options: [],
      help_tr: null,
      allow_unknown: false,
    },
  });
  await api.install(page);
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  const start = page.getByRole("button", { name: "Hazırım" });
  if (await start.isVisible({ timeout: 15_000 }).catch(() => false)) await start.click();
  await expect(page.locator(".sg-say")).toContainText("Doktorunuza sormak", { timeout: 60_000 });
  const type = page.getByRole("button", { name: "Yazarak yanıtla" });
  if (await type.isVisible().catch(() => false)) await type.click();
  await page.locator(".sg-field").fill(ASKED);
  await page.locator(".sg-field").press("Enter");
  await expect.poll(() => api.posts("/answers")[0], { timeout: 30_000 }).toMatchObject({ item_id: "dq-1", value: ASKED, text: ASKED, skipped: false });
  expect(api.posts("/interpret")).toHaveLength(0);
  await ctx.close();
});
