import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Kit 3f.2 (owner's visit on the pod, #271 item 2): the speaker label names who is heard, from the speaker the
 * api voiced the line with (the field that also picks the voice and her pose). Viva's own lines: no label. A
 * line of hers the api had Vela voice (no clip of the host's on that pod): Vela's name; "Vela soruyor" only
 * over a question Vela asks.
 */
async function visit(page: Page, velaSays: RegExp) {
  await new FixtureApi({ resumeAt: "department", collected: true, clips: true, presentation: {} }).install(page);
  await page.route("**/tts", async (route) => {
    const b = route.request().postDataJSON() as { text_tr?: string; speaker?: string };
    const vela = b.speaker === "vela" || velaSays.test(b.text_tr ?? "");
    await route.fulfill({ json: { clip_url: "/api/v1/clips/fixture.mp3", speaker: vela ? "vela" : "viva" } });
  });
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  const dock = page.locator(".sg-dock");
  await dock.locator(".sg-key--pri").click({ timeout: 60_000 });
  await page.waitForTimeout(800);
  // The booked department: "yes, I came here" (on the train a pair of plain keys, not a primary key).
  await page.getByRole("button", { name: "Evet, buraya geldim" }).click({ timeout: 30_000 });
}
/** What the label says over each line, sampled while the lines play. */
async function labels(page: Page, until: RegExp): Promise<Map<string, Set<string>>> {
  const seen = new Map<string, Set<string>>();
  for (let i = 0; i < 80; i++) {
    const s = await page.evaluate(() => ({
      line: document.querySelector(".sg-line")?.textContent ?? "",
      by: document.querySelector(".stg")?.getAttribute("data-by") ?? "",
      card: document.querySelector(".sg-say .sg-who .nm")?.textContent ?? "",
    }));
    if (s.line) {
      const set = seen.get(s.line) ?? new Set<string>();
      set.add(s.by === "col" ? s.card.trim() : "");
      seen.set(s.line, set);
    }
    if (until.test(s.line)) break;
    await page.waitForTimeout(250);
  }
  return seen;
}

test("Viva's lines carry no label; her line voiced by Vela names Vela, never 'Vela soruyor'", async ({ browser }) => {
  test.setTimeout(120_000);
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await visit(page, /acil yardım hattı/);
  const seen = await labels(page, /buraya ne getirdi/);
  const safety = [...seen].find(([l]) => /acil yardım hattı/.test(l));
  expect(safety, "the safety line was shown").toBeTruthy();
  expect([...safety![1]].filter(Boolean)).toEqual(["Vela"]);
  for (const [line, set] of seen) if (!/acil yardım hattı/.test(line)) expect([...set], line).toEqual([""]);
  await ctx.close();
});

// "Vela soruyor" over a pack question she asks is covered in tests/unit/stage.test.tsx.
test("Viva's opening prompt voiced by Vela is labelled with Vela's name alone", async ({ browser }) => {
  test.setTimeout(120_000);
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await visit(page, /buraya ne getirdi/);
  await expect(page.locator(".sg-line")).toContainText("buraya ne getirdi", { timeout: 30_000 });
  await expect(page.locator(".sg-say .sg-who .nm")).toHaveText("Vela", { timeout: 15_000 });
  await ctx.close();
});
