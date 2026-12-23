import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { DICTS } from "../../src/i18n";
import { FixtureApi } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * The story read-back at the end of the pod's interview, in the language the patient spoke (English,
 * Russian, and Arabic right to left): the sheet, its keys and the speech are all in that language; the
 * approval names the story the patient read. The text is the api's, built from the signed template lines
 * in that language (fixtures generated from the signed packs).
 */
type Story = { text: string; story_sha256: string; sentences: { n: number; text: string; words: string[] }[] };
const story = (lang: string): Story => JSON.parse(readFileSync(fileURLToPath(new URL(`../fixtures/story_${lang}.json`, import.meta.url)), "utf8")) as Story;
const BASE = ["health_data_processing", "ai_processing_cross_border"];

async function htmlLangDir(page: Page) {
  return page.evaluate(() => [document.documentElement.lang, document.documentElement.dir]);
}

for (const lang of ["en", "ru", "ar"] as const) {
  test(`${lang}: the story is read back, heard and approved in the patient's language`, async ({ page }) => {
    const t = DICTS[lang];
    const told = story(lang);
    const api = new FixtureApi({ resumeAt: "story", language: lang });
    await api.install(page);
    await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), BASE);
    await page.goto("/");
    const sheet = page.getByTestId("story-sheet");
    // The printing scene is skipped by a tap; the sheet then holds every sentence of the story.
    await expect(page.getByTestId("scene-skip").or(sheet).first()).toBeVisible({ timeout: 15_000 });
    if (await page.getByTestId("scene-skip").isVisible()) await page.getByTestId("scene-skip").dispatchEvent("pointerdown");
    await expect(sheet).toBeVisible();
    for (const s of told.sentences) await expect(sheet).toContainText(s.text);
    expect(await htmlLangDir(page)).toEqual([lang, lang === "ar" ? "rtl" : "ltr"]);
    // Right to left for real in Arabic: the sheet's text runs from the right.
    expect(await sheet.evaluate((el) => getComputedStyle(el).direction)).toBe(lang === "ar" ? "rtl" : "ltr");
    // Read aloud sentence by sentence, each in the session language (the voice is chosen per language).
    await expect.poll(() => api.posts("/tts").length, { timeout: 10_000 }).toBeGreaterThan(0);
    expect(api.posts("/tts")[0]).toMatchObject({ text_tr: told.sentences[0]!.text, language: lang });
    // The keys are the session language's words, never Turkish.
    await expect(page.getByRole("button", { name: t.stage.story.listen })).toBeVisible();
    await expect(page.getByText(DICTS.tr.stage.story.approve)).toHaveCount(0);
    await expectNoAxeViolations(page, `Öykü (${lang})`);
    await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 15_000 });
    await expect(page.locator(".sg-dock .sg-key--pri")).toContainText(t.stage.story.approve);
    await page.locator(".sg-dock .sg-key--pri").click();
    await expect.poll(() => api.posts("/story/decision")).toEqual([{ decision: "approved", story_sha256: told.story_sha256 }]);
  });
}
