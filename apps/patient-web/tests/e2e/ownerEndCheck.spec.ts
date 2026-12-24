import { expect, test } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Kit 3f.2, C-SIM finding 3 (#271): after a told-then-denied answer the end check «Anlattıklarınızı şöyle not
 * aldım» held only answers read with a check (origin answer_check, no spans, id check:event:<seq>). The booth
 * filtered them out: no rows, only «Dinle», «Evet, hepsi doğru» posted no decision and the visit never ended.
 * Now they are rows, and confirming sends a decision for each.
 */
const CHECKS = [
  { fact_id: "check:event:15", item_id: "headache_present", label_tr: "Baş ağrısı", value_tr: "Hayır", value: "no", spans: [], source_text_ref: "event:15", origin: "answer_check" },
  { fact_id: "check:event:17", item_id: "recent_injury", label_tr: "Yakın zamanda yaralanma", value_tr: "Hayır", value: "no", spans: [], source_text_ref: "event:17", origin: "answer_check" },
];

test("the end check with only answers read with a check: rows, and a decision for each", async ({ browser }) => {
  test.setTimeout(120_000);
  const ctx = await browser.newContext({ viewport: { width: 1080, height: 1920 }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await new FixtureApi({ resumeAt: "confirm", confirmFacts: CHECKS, presentation: { host: { intro_lines: [] } } }).install(page);
  await page.goto("/");
  const yes = page.getByRole("button", { name: "Evet, hepsi doğru" });
  await expect(yes).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("Baş ağrısı").first()).toBeVisible();
  await expect(page.getByText("Yakın zamanda yaralanma").first()).toBeVisible();
  const sent = page.waitForRequest((r) => r.method() === "POST" && r.url().endsWith("/confirmations"));
  await yes.click();
  const body = (await sent).postDataJSON() as { decisions: { fact_id: string; decision: string }[] };
  expect(body.decisions.map((d) => d.fact_id).sort()).toEqual(["check:event:15", "check:event:17"]);
  expect(body.decisions.every((d) => d.decision === "confirm")).toBe(true);
  await ctx.close();
});
