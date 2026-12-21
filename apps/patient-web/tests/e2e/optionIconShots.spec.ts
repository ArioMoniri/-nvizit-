import { mkdirSync } from "node:fs";
import { expect, test, type Browser } from "@playwright/test";
import type { Lang } from "../../src/i18n";
import { ar } from "../../src/i18n/ar";
import { tr } from "../../src/i18n/tr";
import { FixtureApi } from "./fixtureApi";

/**
 * Review screenshots of the option tiles with their soft 3D icons (deviceScaleFactor 2). Runs only when
 * OPTION_ICON_SHOTS_DIR names a folder:  OPTION_ICON_SHOTS_DIR=/path pnpm e2e optionIconShots
 *
 * The allergy list is free text in the packs (its question text is signed in tr and ar); its tiles here are
 * the signed recall words (SIGNOFF.md, "Allergen lexicon and allergy recall"), Turkish and Arabic, as a
 * many-choice set, to show the icons. The symptoms question is the signed `digestive_symptoms` of dahiliye.
 */
const DIR = process.env.OPTION_ICON_SHOTS_DIR;
test.skip(!DIR, "set OPTION_ICON_SHOTS_DIR to take the review screenshots");

const RECALL: Record<"tr" | "ar", { text: string; words: [string, string][] }> = {
  tr: {
    text: "Neye alerjiniz var? Aklınıza gelenleri söyleyebilir ya da yazabilirsiniz.",
    words: [
      ["penicillin", "Penisilin"],
      ["painkillers", "Ağrı kesici"],
      ["peanuts", "Yer fıstığı"],
      ["pollen", "Polen"],
      ["latex", "Lateks eldiven"],
      ["nickel", "Nikel (takı, kemer tokası)"],
      ["plaster", "Flaster"],
      ["detergent", "Çamaşır deterjanı"],
    ],
  },
  ar: {
    text: "ممّ لديكم حساسية؟ يمكنكم قول ما تتذكرونه أو كتابته.",
    words: [
      ["penicillin", "البنسلين"],
      ["painkillers", "المسكّنات"],
      ["peanuts", "الفول السوداني"],
      ["pollen", "حبوب اللقاح"],
      ["latex", "قفازات اللاتكس"],
      ["nickel", "النيكل (الحُليّ، إبزيم الحزام)"],
      ["plaster", "اللاصق الطبي"],
      ["detergent", "منظّف الغسيل"],
    ],
  },
};

const base = { kind: "multi_choice", tier: "T1", allow_skip: false, allow_unknown: false, unit: null, group_id: null, clip_url: null, help_tr: null };

async function shoot(browser: Browser, name: string, language: Lang, question: Record<string, unknown>, sample: string): Promise<void> {
  const api = new FixtureApi({ resumeAt: "question_1", language, firstQuestion: question, presentation: {} });
  const ctx = await browser.newContext({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 2, hasTouch: true, locale: language === "ar" ? "ar" : "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await api.install(page);
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible();
  await page.getByRole("button", { name: (language === "ar" ? ar : tr).stage.ready }).click({ timeout: 60_000 });
  const tile = page.getByRole("button", { name: sample });
  await expect(tile).toBeVisible({ timeout: 60_000 });
  await tile.click();
  await expect(page.locator(".sg-opt img.sg-gl--3d").first()).toBeVisible();
  await page.waitForFunction(() => [...document.querySelectorAll<HTMLImageElement>(".sg-opt img")].every((i) => i.complete && i.naturalWidth > 0));
  await page.waitForTimeout(1400);
  mkdirSync(DIR!, { recursive: true });
  await page.screenshot({ path: `${DIR}/${name}.png`, animations: "disabled" });
  await ctx.close();
}

for (const lang of ["tr", "ar"] as const) {
  test(`allergy tiles with icons, ${lang}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const r = RECALL[lang];
    await shoot(browser, `allergy-${lang}`, lang, { ...base, item_id: "allergy_kinds", label_tr: "Alerjiler", text_tr: r.text, options: r.words.map(([code, text_tr]) => ({ code, text_tr })) }, r.words[0]![1]);
  });
}

test("symptom tiles with icons, tr", async ({ browser }) => {
  test.setTimeout(120_000);
  const options = [
    ["nausea", "Bulantı"],
    ["vomiting", "Kusma"],
    ["diarrhoea", "İshal"],
    ["constipation", "Kabızlık"],
    ["none", "Hiçbiri"],
  ].map(([code, text_tr]) => ({ code, text_tr }));
  await shoot(browser, "symptoms-tr", "tr", { ...base, item_id: "digestive_symptoms", label_tr: "Sindirim yakınmaları", text_tr: "Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz.", options }, "Bulantı");
});
