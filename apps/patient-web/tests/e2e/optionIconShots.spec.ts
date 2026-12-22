import { mkdirSync } from "node:fs";
import { expect, test, type Browser } from "@playwright/test";
import type { Lang } from "../../src/i18n";
import { ar } from "../../src/i18n/ar";
import { tr } from "../../src/i18n/tr";
import { FixtureApi } from "./fixtureApi";

/**
 * Review screenshots of the option tiles with their object icons (deviceScaleFactor 2). Runs only when
 * OPTION_ICON_SHOTS_DIR names a folder:  OPTION_ICON_SHOTS_DIR=/path pnpm e2e optionIconShots
 * With OPTION_ICON_PLACEHOLDER=1 every icon is one neutral placeholder object (a soft studio-lit sphere with
 * a contact shadow, drawn here as SVG), to review the tile itself before the renders exist; files get "v2-".
 * OPTION_ICON_SHOTS_PREFIX names the files otherwise (e.g. "v3-" for the first realistic renders).
 * OPTION_ICON_VIDEO=1 also records the tap movements on the key questions (stage.icon_animations on) as WebMs.
 *
 * The allergy list is free text in the packs (its question text is signed in tr and ar); its tiles here are
 * the signed recall words (SIGNOFF.md, "Allergen lexicon and allergy recall"), Turkish and Arabic, as a
 * many-choice set, to show the icons. The symptoms question is the signed `digestive_symptoms` of dahiliye.
 */
const DIR = process.env.OPTION_ICON_SHOTS_DIR;
const PLACEHOLDER = process.env.OPTION_ICON_PLACEHOLDER === "1";
const PREFIX = PLACEHOLDER ? "v2-" : (process.env.OPTION_ICON_SHOTS_PREFIX ?? "");
const PLACEHOLDER_SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><defs><radialGradient id="g" cx="36%" cy="30%" r="78%"><stop offset="0" stop-color="#fcfbf9"/><stop offset=".55" stop-color="#dcd9d3"/><stop offset="1" stop-color="#a8a49d"/></radialGradient><filter id="b" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="7"/></filter></defs><ellipse cx="134" cy="210" rx="66" ry="11" fill="#1d1d1f" opacity=".2" filter="url(#b)"/><ellipse cx="128" cy="128" rx="80" ry="78" fill="url(#g)"/></svg>`;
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

async function shoot(browser: Browser, name: string, language: Lang, question: Record<string, unknown>, sample: string, viewport = { width: 1080, height: 1920 }): Promise<void> {
  const api = new FixtureApi({ resumeAt: "question_1", language, firstQuestion: question, presentation: {} });
  const ctx = await browser.newContext({ viewport, deviceScaleFactor: 2, hasTouch: true, locale: language === "ar" ? "ar" : "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await api.install(page);
  if (PLACEHOLDER) await page.route("**/stage/icons/*.webp", (route) => route.fulfill({ contentType: "image/svg+xml", body: PLACEHOLDER_SVG }));
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible();
  await page.getByRole("button", { name: (language === "ar" ? ar : tr).stage.ready }).click({ timeout: 60_000 });
  const tile = page.getByRole("button", { name: sample });
  await expect(tile).toBeVisible({ timeout: 60_000 });
  await tile.click();
  await expect(page.locator(".sg-opt img.sg-gl--obj").first()).toBeVisible();
  await page.waitForFunction(() => [...document.querySelectorAll<HTMLImageElement>(".sg-opt img")].every((i) => i.complete && i.naturalWidth > 0));
  await page.waitForTimeout(1400);
  mkdirSync(DIR!, { recursive: true });
  await page.screenshot({ path: `${DIR}/${PREFIX}${name}.png`, animations: "disabled" });
  await ctx.close();
}

for (const lang of ["tr", "ar"] as const) {
  test(`allergy tiles with icons, ${lang}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const r = RECALL[lang];
    await shoot(browser, `allergy-${lang}`, lang, { ...base, item_id: "allergy_kinds", label_tr: "Alerjiler", text_tr: r.text, options: r.words.map(([code, text_tr]) => ({ code, text_tr })) }, r.words[0]![1]);
  });
}

test("allergy tiles with icons, tr, phone", async ({ browser }) => {
  test.setTimeout(120_000);
  const r = RECALL.tr;
  await shoot(browser, "allergy-tr-phone", "tr", { ...base, item_id: "allergy_kinds", label_tr: "Alerjiler", text_tr: r.text, options: r.words.map(([code, text_tr]) => ({ code, text_tr })) }, r.words[0]![1], { width: 390, height: 844 });
});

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

test("medicine tiles with icons, tr", async ({ browser }) => {
  test.setTimeout(120_000);
  const options = [
    ["diyet", "Yalnızca diyet"],
    ["hap", "Hap"],
    ["insulin", "İnsülin"],
    ["diger_igne", "İnsülin dışında bir iğne"],
  ].map(([code, text_tr]) => ({ code, text_tr }));
  await shoot(browser, "medicine-tr", "tr", { ...base, item_id: "diabetes_treatment", label_tr: "Şeker hastalığı için kullanılan", text_tr: "Şeker hastalığınız için bunlardan hangilerini kullanıyorsunuz? Birden fazlasını seçebilirsiniz.", options }, "Hap");
});

test("tap movements on the key questions (stage.icon_animations on), as WebMs", async ({ browser }) => {
  test.skip(process.env.OPTION_ICON_VIDEO !== "1", "set OPTION_ICON_VIDEO=1 to record the movements");
  test.setTimeout(240_000);
  // the signed options (content/packs); many-choice here only so the tiles stay after each tap
  const sets: { item: string; text: string; options: string[][] }[] = [
    { item: "alcohol_use", text: "Alkol kullanıyor musunuz?", options: [["hic", "Hiç kullanmıyorum"], ["ara_sira", "Ara sıra"], ["haftada_birkac", "Haftada birkaç kez"], ["her_gun", "Her gün ya da hemen her gün"]] },
    { item: "digestive_symptoms", text: "Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz.", options: [["nausea", "Bulantı"], ["vomiting", "Kusma"], ["diarrhoea", "İshal"], ["constipation", "Kabızlık"]] },
    { item: "smoking", text: "Sigara içiyor musunuz?", options: [["current", "Evet, içiyorum"], ["former", "Eskiden içerdim"], ["never", "Hiç içmedim"]] },
    { item: "back_pain_aggravating", text: "Bel ağrınız en çok ne zaman artıyor? Birden fazlasını seçebilirsiniz.", options: [["sitting", "Otururken"], ["standing", "Ayakta dururken"], ["walking", "Yürürken"]] },
  ];
  for (const set of sets) {
    const question = { ...base, item_id: set.item, label_tr: set.item, text_tr: set.text, options: set.options.map(([code, text_tr]) => ({ code, text_tr })) };
    const api = new FixtureApi({ resumeAt: "question_1", language: "tr", firstQuestion: question, presentation: { stage: { icon_animations: true } } });
    const size = { width: 540, height: 960 };
    const ctx = await browser.newContext({ viewport: size, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", recordVideo: { dir: `${DIR}/video-tmp`, size } });
    const page = await ctx.newPage();
    await api.install(page);
    await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
    await page.goto("/");
    await page.getByRole("button", { name: tr.stage.ready }).click({ timeout: 60_000 });
    await expect(page.getByRole("button", { name: set.options[0]![1] })).toBeVisible({ timeout: 60_000 });
    await page.waitForFunction(() => [...document.querySelectorAll<HTMLImageElement>(".sg-opt img")].every((i) => i.complete && i.naturalWidth > 0));
    await page.waitForTimeout(1200);
    for (const [, label] of set.options) {
      await page.getByRole("button", { name: label }).click();
      await page.waitForTimeout(800);
    }
    const video = page.video()!;
    await ctx.close();
    await video.saveAs(`${DIR}/${PREFIX}animations-${set.item}.webm`);
  }
});

test("prototype A: item-level movements (the wine pours, the paper unrolls), kiosk size, as WebMs", async ({ browser }) => {
  test.skip(process.env.OPTION_ICON_ITEM_VIDEO !== "1", "set OPTION_ICON_ITEM_VIDEO=1 to record prototype A");
  test.setTimeout(240_000);
  // the signed options (content/packs); many-choice here only so the tiles stay after each tap
  const sets: { item: string; text: string; options: string[][]; tap: string }[] = [
    { item: "alcohol_use", text: "Alkol kullanıyor musunuz?", options: [["hic", "Hiç kullanmıyorum"], ["ara_sira", "Ara sıra"], ["haftada_birkac", "Haftada birkaç kez"], ["her_gun", "Her gün ya da hemen her gün"]], tap: "Ara sıra" },
    { item: "digestive_symptoms", text: "Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz.", options: [["nausea", "Bulantı"], ["vomiting", "Kusma"], ["diarrhoea", "İshal"], ["constipation", "Kabızlık"]], tap: "İshal" },
  ];
  for (const set of sets) {
    const question = { ...base, item_id: set.item, label_tr: set.item, text_tr: set.text, options: set.options.map(([code, text_tr]) => ({ code, text_tr })) };
    // headless Chrome rasters in software: the stage's light mode (no glass blur, the mascot still) keeps the
    // recording near real frame rate, so the movements are seen at their real speed
    const api = new FixtureApi({ resumeAt: "question_1", language: "tr", firstQuestion: question, presentation: { stage: { icon_animations: true }, mascot: { enabled: true, clips_enabled: false } } });
    const size = { width: 1080, height: 1920 };
    const ctx = await browser.newContext({ viewport: size, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", recordVideo: { dir: `${DIR}/video-tmp`, size } });
    const page = await ctx.newPage();
    await api.install(page);
    await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
    await page.addInitScript(() => Object.defineProperty(navigator, "hardwareConcurrency", { get: () => 2 }));
    await page.goto("/");
    await page.getByRole("button", { name: tr.stage.ready }).click({ timeout: 60_000 });
    const tile = page.getByRole("button", { name: set.tap });
    await expect(tile.locator(".sg-layers")).toBeVisible({ timeout: 60_000 });
    await page.waitForFunction(() => [...document.querySelectorAll<HTMLImageElement>(".sg-opt img")].every((i) => i.complete && i.naturalWidth > 0));
    await page.waitForTimeout(1500);
    const box = async (sel: string) => tile.locator(sel).first().boundingBox();
    console.log(`[item-anim ${set.item}] well ${JSON.stringify(await box(".sg-well"))} pic ${JSON.stringify(await box(".sg-gl--obj"))}`);
    for (let n = 0; n < 3; n++) {
      await tile.click();
      await page.waitForTimeout(1500);
    }
    const video = page.video()!;
    await ctx.close();
    await video.saveAs(`${DIR}/item-anim-A-${set.item}.webm`);
  }
});
