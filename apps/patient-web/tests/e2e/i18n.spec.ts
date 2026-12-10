import { copyFileSync, mkdirSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { ar } from "../../src/i18n/ar";
import { en } from "../../src/i18n/en";
import { ru } from "../../src/i18n/ru";
import { FixtureApi, narrativeText, type Lang } from "./fixtureApi";
import { expectNoAxeViolations, shot } from "./helpers";

/** Design review copies (deviceScaleFactor 1, from the booth project). */
const DESIGN_DIR = process.env.I18N_DESIGN_DIR ?? "/tmp/claude-0/s/659214042554/scratchpad/design";

async function designShot(page: Page, name: string) {
  await shot(page, name);
  try {
    mkdirSync(DESIGN_DIR, { recursive: true });
    copyFileSync(`tests/screenshots/${name}.png`, `${DESIGN_DIR}/${name}.png`);
  } catch {
    // review copy only
  }
}

async function htmlLangDir(page: Page) {
  return page.evaluate(() => [document.documentElement.lang, document.documentElement.dir]);
}

async function signInAndStart(page: Page, api: FixtureApi, language: string) {
  await page.goto("/");
  await page.getByRole("link", { name: "Görevli girişi" }).click();
  await expect(page.getByRole("heading", { name: "Hasta bilgileri" })).toBeVisible();
  await page.getByLabel("Ad", { exact: true }).fill("Deniz");
  await page.getByLabel("Soyad").fill("Kaya");
  await page.getByLabel("Protokol numarası").fill("20261210");
  await page.getByRole("radiogroup", { name: "Hastanın dili" }).getByRole("radio", { name: new RegExp(`^${language}`) }).click();
  await page.getByRole("button", { name: "Oturumu başlat" }).click();
  await expect.poll(() => (api.calls.find((c) => c.path === "/api/v1/booth/sessions")?.body as { language?: string } | undefined)?.language).toBeDefined();
}

test("Arabic session: staff screens Turkish, patient screens Arabic and right-to-left", async ({ page }) => {
  const api = new FixtureApi();
  await api.install(page);

  // P1 staff sign-in: Turkish, no language control any more.
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Hoş geldiniz" })).toBeVisible();
  await expect(page.getByRole("radiogroup")).toHaveCount(0);
  expect(await htmlLangDir(page)).toEqual(["tr", "ltr"]);
  await page.getByRole("link", { name: "Görevli girişi" }).click();

  // P2 identity (staff): the patient's language, Turkish by default; drafts marked for staff only.
  await expect(page.getByRole("heading", { name: "Hasta bilgileri" })).toBeVisible();
  const langs = page.getByRole("radiogroup", { name: "Hastanın dili" });
  await expect(langs.getByRole("radio")).toHaveCount(4);
  await expect(langs.getByRole("radio", { checked: true })).toHaveText("Türkçe");
  await expect(langs.getByText("taslak çeviri")).toHaveCount(3);
  expect(await htmlLangDir(page)).toEqual(["tr", "ltr"]);
  await page.getByLabel("Ad", { exact: true }).fill("Deniz");
  await page.getByLabel("Soyad").fill("Kaya");
  await page.getByLabel("Protokol numarası").fill("20261210");
  await langs.getByRole("radio", { name: /العربية/ }).click();
  await expect(langs.getByRole("radio", { checked: true })).toContainText("العربية");
  await expectNoAxeViolations(page, "P2 Kimlik (dil seçimi)");
  await designShot(page, "i18n-identity");
  await page.getByRole("button", { name: "Oturumu başlat" }).click();
  await expect.poll(() => api.calls.find((c) => c.path === "/api/v1/booth/sessions")?.body).toEqual({
    first_name: "Deniz",
    last_name: "Kaya",
    protocol_no: "20261210",
    language: "ar",
  });

  // Consent (patient): Arabic, RTL, language shown but fixed, no draft marker.
  await expect(page.getByRole("heading", { level: 1, name: ar.consent.title })).toBeVisible();
  await expect.poll(() => htmlLangDir(page)).toEqual(["ar", "rtl"]);
  await expect(page.locator(".pw-lang--single")).toContainText("العربية");
  await expect(page.getByText("taslak çeviri")).toHaveCount(0);
  await expect(page.getByText("Hastanın dili")).toHaveCount(0);
  // Right-to-left for real: the title's text starts at the right edge of its box.
  expect(await page.getByRole("heading", { level: 1 }).evaluate((el) => getComputedStyle(el).direction)).toBe("rtl");
  await expectNoAxeViolations(page, "P2 Onay (ar)");
  await page.getByRole("checkbox").first().check();
  await page.getByRole("button", { name: ar.consent.accept }).click();
  await expect.poll(() => (api.posts("/consent")[0] as { terms_version?: string } | undefined)?.terms_version).toBe("kvkk-aydinlatma-v1:ar");

  // Department: the api's Arabic name.
  await expect(page.getByRole("heading", { level: 1, name: ar.department.title })).toBeVisible();
  await expect(page.getByText("أمراض القلب")).toBeVisible();
  await expectNoAxeViolations(page, "P3 Bölüm (ar)");
  await page.getByRole("button", { name: ar.department.confirm }).click();

  // Narrative (typed).
  await page.getByLabel(ar.narrative.textLabel).fill(narrativeText);
  await page.getByRole("button", { name: ar.narrative.submit }).click();
  await expect(page.getByRole("heading", { level: 1, name: ar.confirm.title })).toBeVisible();
  await page.getByRole("button", { name: ar.confirm.allCorrect }).click();

  // Question: Arabic text from the server, Arabic answers, RTL call layout, Western digits.
  await expect(page.getByRole("heading", { level: 1, name: "هل ينتشر الألم إلى ذراعك أو فكك أو ظهرك؟" })).toBeVisible();
  await expect(page.getByRole("button", { name: ar.question.yes, exact: true })).toBeVisible();
  await expect(page.getByText(ar.question.timeLeft(6))).toBeVisible();
  await expect(page.locator(".pw-callbar__count")).toHaveText(/^\d+ \/ حوالي \d+/);
  await expect(page.locator(".pw-milestone")).toHaveCount(0, { timeout: 6000 });
  await expectNoAxeViolations(page, "P5 Soru (ar)");
  await designShot(page, "i18n-ar-question");
  await page.getByRole("button", { name: ar.question.no, exact: true }).click();
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no" });

  // Number question: "37.5"-style input works outside Turkish.
  await expect(page.getByRole("heading", { level: 1, name: /الأسبرين/ })).toBeVisible();
  await page.getByLabel(ar.question.numberLabel).fill("100");
  await page.getByRole("button", { name: ar.common.continue }).click();
  await expect(page.getByText("100 مليغرام")).toBeVisible();
  await expectNoAxeViolations(page, "P5 Soru sayı onayı (ar)");
  await page.getByRole("button", { name: ar.question.confirmYes }).click();
  await expect.poll(() => api.posts("/answers")[1]).toMatchObject({ item_id: "med_aspirin_dose", value: 100 });
});

test("Arabic RED: the patient's script in Arabic, the Turkish copy and acknowledgement for staff", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", redOnFirstYes: true, language: "ar" });
  await api.install(page);
  await page.goto("/");
  await page.getByRole("button", { name: ar.question.yes, exact: true }).click();
  const alarm = page.getByRole("alertdialog");
  await expect(alarm.getByRole("heading", { name: ar.red.title })).toBeVisible();
  await expect(alarm.getByText(/^قد تكون حالتك/)).toBeVisible();
  const staff = alarm.locator(".pw-red__staff");
  await expect(staff).toHaveAttribute("lang", "tr");
  await expect(staff).toContainText("Görevli için (Türkçe)");
  await expect(staff).toContainText("Lütfen yerinizden kalkmayın.");
  await expect(page.getByRole("link", { name: "Görevli onayı" })).toHaveAttribute("lang", "tr");
  expect(await htmlLangDir(page)).toEqual(["ar", "rtl"]);
  await expectNoAxeViolations(page, "P7 Acil (ar)");
});

test("English session: started from P2, English patient screens left-to-right", async ({ page }) => {
  const api = new FixtureApi();
  await api.install(page);
  await signInAndStart(page, api, "English");
  await expect(page.getByRole("heading", { level: 1, name: en.consent.title })).toBeVisible();
  await expect.poll(() => htmlLangDir(page)).toEqual(["en", "ltr"]);
  await page.getByRole("button", { name: en.consent.readFull }).click();
  await expect(page.getByText(en.consent.text[2]!)).toBeVisible();
  await expectNoAxeViolations(page, "P2 Onay (en)");
  await page.getByRole("checkbox").first().check();
  await page.getByRole("button", { name: en.consent.accept }).click();
  await expect(page.getByText("Cardiology")).toBeVisible();
  await expectNoAxeViolations(page, "P3 Bölüm (en)");
  await page.getByRole("button", { name: en.department.confirm }).click();
  await page.getByLabel(en.narrative.textLabel).fill("My chest has hurt for two days.");
  await page.getByRole("button", { name: en.narrative.submit }).click();
  await page.getByRole("button", { name: en.confirm.allCorrect }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Does the pain spread to your arm, jaw or back?" })).toBeVisible();
  await expectNoAxeViolations(page, "P5 Soru (en)");
  await page.getByRole("button", { name: en.question.unknown }).click();
  await expect(page.getByRole("heading", { level: 1, name: /aspirin/ })).toBeVisible();
  // English decimals: "37.5" is a number here (a Turkish booth would ask).
  await page.getByLabel(en.question.numberLabel).fill("37.5");
  await page.getByRole("button", { name: en.common.continue }).click();
  await expect(page.getByText("37.5 milligrams")).toBeVisible();
  await page.getByRole("button", { name: en.question.confirmYes }).click();
  await expect.poll(() => api.posts("/answers")[1]).toMatchObject({ item_id: "med_aspirin_dose", value: 37.5 });
  await expect(page.getByRole("heading", { level: 1, name: "Which of these happen with the pain?" })).toBeVisible();
  await page.getByRole("button", { name: "Sweating" }).click();
  await expectNoAxeViolations(page, "P5 Soru çoklu (en)");
});

for (const [lang, dict, heading] of [
  ["ru", ru, "Отдаёт ли боль в руку, челюсть или спину?"],
  ["en", en, "Does the pain spread to your arm, jaw or back?"],
  ["ar", ar, "هل ينتشر الألم إلى ذراعك أو فكك أو ظهرك؟"],
] as const) {
  test(`${lang}: question screen is axe clean${lang === "ru" ? " (design shot)" : ""}`, async ({ page }) => {
    const api = new FixtureApi({ resumeAt: "question_1", language: lang as Lang });
    await api.install(page);
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await expect(page.getByRole("button", { name: dict.common.tired })).toBeVisible();
    expect(await htmlLangDir(page)).toEqual([lang, lang === "ar" ? "rtl" : "ltr"]);
    await expectNoAxeViolations(page, `P5 Soru (${lang})`);
    if (lang === "ru") await designShot(page, "i18n-ru-question");
  });
}
