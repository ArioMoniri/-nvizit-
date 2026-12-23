import { expect, test, type Page } from "@playwright/test";
import { ar } from "../../src/i18n/ar";
import { en } from "../../src/i18n/en";
import { ru } from "../../src/i18n/ru";
import { FixtureApi, narrativeText, type Lang } from "./fixtureApi";
import { designShot, expectNoAxeViolations } from "./helpers";

/** An assistant bubble with this text (the sr-only live region repeats it). */
const said = (page: Page, text: string | RegExp) => page.locator(".pw-bubble__text").filter({ hasText: text }).last();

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
  await page.getByRole("listbox", { name: "Randevu bölümü" }).getByRole("option", { name: "Kardiyoloji" }).click();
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
  await page.getByRole("listbox", { name: "Randevu bölümü" }).getByRole("option", { name: "Kardiyoloji" }).click();
  await expectNoAxeViolations(page, "P2 Kimlik (dil seçimi)");
  await designShot(page, "i18n-identity");
  await page.getByRole("button", { name: "Oturumu başlat" }).click();
  await expect.poll(() => api.calls.find((c) => c.path === "/api/v1/booth/sessions")?.body).toEqual({
    first_name: "Deniz",
    last_name: "Kaya",
    protocol_no: "20261210",
    language: "ar",
    booked_department: "kardiyoloji",
  });

  // Intro (patient): Arabic, mirrored. The big next button sits at the inline end (left in RTL).
  await expect(page.getByText(ar.intro.step(1, 3))).toBeVisible();
  await expect.poll(() => htmlLangDir(page)).toEqual(["ar", "rtl"]);
  const skip = await page.getByRole("button", { name: ar.intro.skip }).boundingBox();
  const onward = await page.getByRole("button", { name: ar.intro.next }).boundingBox();
  expect(skip && onward && onward.x + onward.width <= skip.x).toBe(true);
  await expectNoAxeViolations(page, "Tanışma (ar)");
  await designShot(page, "intro-ar");
  await page.getByRole("button", { name: ar.intro.skip }).click();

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
  await expect.poll(() => (api.posts("/consent")[0] as { terms_version?: string } | undefined)?.terms_version).toBe("kvkk-aydinlatma-v2:ar");

  // The conversation, in Arabic: the booked department with the api's Arabic name.
  await expect(said(page, ar.chat.phrases.greeting)).toBeVisible();
  await expect(said(page, ar.chat.deptBooked("أمراض القلب"))).toBeVisible();
  await expectNoAxeViolations(page, "Sohbet: karşılama (ar)");
  await page.getByRole("button", { name: ar.chat.deptYes }).click();

  // Narrative (typed).
  await expect(said(page, ar.chat.phrases.narrative_prompt)).toBeVisible();
  await page.getByRole("textbox", { name: ar.chat.composer.label }).fill(narrativeText);
  await page.getByRole("button", { name: ar.chat.composer.send }).click();
  // One batched check card, one primary.
  await expect(page.getByRole("group", { name: ar.booth2.factsList })).toBeVisible();
  await expectNoAxeViolations(page, "Sohbet: bulgular kartı (ar)");
  await page.getByRole("button", { name: ar.booth2.factsAllYes }).click();
  await expect.poll(() => api.posts("/confirmations").length).toBe(1);

  // Question: Arabic text from the server, Arabic chips, mirrored bubbles, Western digits.
  const question = said(page, "هل ينتشر الألم إلى ذراعك أو فكك أو ظهرك؟");
  await expect(question).toBeVisible();
  // Sim review r14 m14: the stage legend shows no question total ("n/N") to patients.
  const progress = page.getByRole("list", { name: ar.chat.progress });
  await expect(progress).toBeVisible();
  await expect(progress).not.toContainText(/\d+\/\d+/);
  const log = await page.locator(".pw-chat__msgs").boundingBox();
  const asked = await question.locator("xpath=ancestor::*[contains(@class,'ov-bubble')][1]").boundingBox();
  const reply = await page.locator(".ov-bubble--patient").last().boundingBox();
  // Right-to-left: the assistant speaks from the right (start), the patient answers on the left (end).
  expect(log && asked && Math.abs(log.x + log.width - (asked.x + asked.width))).toBeLessThan(48);
  expect(log && reply && Math.abs(reply.x - log.x)).toBeLessThan(48);
  await expect(page.locator(".pw-milestone")).toHaveCount(0, { timeout: 6000 });
  await expectNoAxeViolations(page, "Sohbet: soru (ar)");
  await designShot(page, "chat-ar");
  // A tap is the patient's own choice: sent at once.
  await page.getByRole("button", { name: ar.chat.no, exact: true }).click();
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no" });

  // A plain number is a direct answer: taken at once with a receipt (no "Yani … doğru mu?").
  await expect(said(page, /الأسبرين/)).toBeVisible();
  await page.getByRole("textbox", { name: ar.chat.composer.label }).fill("100");
  await page.getByRole("textbox", { name: ar.chat.composer.label }).press("Enter");
  await expect.poll(() => api.posts("/answers")[1]).toMatchObject({ item_id: "med_aspirin_dose", value: 100 });
  await expect(page.locator(".pw-receipt").last()).toContainText("100");
  // Scan once the next question (and its tray) has arrived, not while it enters.
  await expect(said(page, "أيٌّ من هذه يحدث مع الألم؟")).toBeVisible();
  await expectNoAxeViolations(page, "Sohbet: not aldım (ar)");
});

test("Arabic RED: the patient's script in Arabic, the Turkish copy and acknowledgement for staff", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", redOnFirstYes: true, language: "ar" });
  await api.install(page);
  await page.goto("/");
  await page.getByRole("button", { name: ar.chat.yes, exact: true }).click();
  // The RED core banner in Arabic (staff already alerted); the patient stops the questions to wait.
  await expect(page.getByTestId("red-core-banner").getByText(ar.redCore.banner)).toBeVisible();
  await page.getByRole("button", { name: ar.redCore.stop }).click();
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
  await expect(page.getByText(en.intro.step(1, 3))).toBeVisible();
  await page.getByRole("button", { name: en.intro.skip }).click();
  await expect(page.getByRole("heading", { level: 1, name: en.consent.title })).toBeVisible();
  await expect.poll(() => htmlLangDir(page)).toEqual(["en", "ltr"]);
  await page.getByRole("button", { name: en.consent.readFull }).click();
  await expect(page.getByText(en.legal.cloud.consent.text[2]!)).toBeVisible();
  await expectNoAxeViolations(page, "P2 Onay (en)");
  await page.getByRole("checkbox").first().check();
  await page.getByRole("button", { name: en.consent.accept }).click();
  await expect(said(page, en.chat.deptBooked("Cardiology"))).toBeVisible();
  await expectNoAxeViolations(page, "Sohbet: karşılama (en)");
  await page.getByRole("button", { name: en.chat.deptYes }).click();
  await page.getByRole("textbox", { name: en.chat.composer.label }).fill("My chest has hurt for two days.");
  await page.getByRole("button", { name: en.chat.composer.send }).click();
  await page.getByRole("button", { name: en.booth2.factsAllYes }).click();
  await expect(said(page, "Does the pain spread to your arm, jaw or back?")).toBeVisible();
  await expectNoAxeViolations(page, "Sohbet: soru (en)");
  // "I don't know" is a tap: accepted at once.
  await page.getByRole("button", { name: en.chat.unknown }).click();
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "unknown" });
  await expect(said(page, /aspirin/)).toBeVisible();
  // English decimals: "37.5" is a number here (a Turkish booth would ask).
  await page.getByRole("textbox", { name: en.chat.composer.label }).fill("37.5");
  await page.getByRole("textbox", { name: en.chat.composer.label }).press("Enter");
  await expect.poll(() => api.posts("/answers")[1]).toMatchObject({ item_id: "med_aspirin_dose", value: 37.5 });
  await expect(said(page, "Which of these happen with the pain?")).toBeVisible();
  await page.getByRole("button", { name: "Sweating" }).click();
  await expectNoAxeViolations(page, "Sohbet: çoklu seçim (en)");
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
    await expect(said(page, heading)).toBeVisible();
    await expect(page.getByRole("button", { name: dict.common.tired })).toBeVisible();
    expect(await htmlLangDir(page)).toEqual([lang, lang === "ar" ? "rtl" : "ltr"]);
    await expectNoAxeViolations(page, `P5 Soru (${lang})`);
    if (lang === "ru") await designShot(page, "i18n-ru-question");
  });
}

test("Russian session: started from P2, Russian patient screens left-to-right, Russian decimals", async ({ page }) => {
  const api = new FixtureApi();
  await api.install(page);
  await signInAndStart(page, api, "Русский");
  expect((api.calls.find((c) => c.path === "/api/v1/booth/sessions")?.body as { language?: string }).language).toBe("ru");
  await expect(page.getByText(ru.intro.step(1, 3))).toBeVisible();
  await page.getByRole("button", { name: ru.intro.skip }).click();
  await expect(page.getByRole("heading", { level: 1, name: ru.consent.title })).toBeVisible();
  await expect.poll(() => htmlLangDir(page)).toEqual(["ru", "ltr"]);
  await expectNoAxeViolations(page, "P2 Onay (ru)");
  await page.getByRole("checkbox").first().check();
  await page.getByRole("button", { name: ru.consent.accept }).click();
  await expect.poll(() => (api.posts("/consent")[0] as { terms_version?: string } | undefined)?.terms_version).toBe("kvkk-aydinlatma-v2:ru"); // owner decision 149: the signed consent texts are v2
  await expect(said(page, ru.chat.deptBooked("Кардиология"))).toBeVisible();
  await page.getByRole("button", { name: ru.chat.deptYes }).click();
  await page.getByRole("textbox", { name: ru.chat.composer.label }).fill("Два дня болит в груди.");
  await page.getByRole("button", { name: ru.chat.composer.send }).click();
  await page.getByRole("button", { name: ru.booth2.factsAllYes }).click();
  await expect(said(page, "Отдаёт ли боль в руку, челюсть или спину?")).toBeVisible();
  // No Turkish reaches a Russian patient's screen (the staff-only parts are not on it).
  await expect(page.getByText(/[ğşıİĞŞ]/)).toHaveCount(0);
  await expectNoAxeViolations(page, "Sohbet: soru (ru)");
  await page.getByRole("button", { name: ru.chat.no, exact: true }).click();
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no" });
  await expect(said(page, /аспирина/)).toBeVisible();
  // Russian writes a decimal comma: "37,5" is the number 37.5.
  await page.getByRole("textbox", { name: ru.chat.composer.label }).fill("37,5");
  await page.getByRole("textbox", { name: ru.chat.composer.label }).press("Enter");
  await expect.poll(() => api.posts("/answers")[1]).toMatchObject({ item_id: "med_aspirin_dose", value: 37.5 });
  await expect(said(page, "Что из этого бывает вместе с болью?")).toBeVisible();
  await page.getByRole("button", { name: "Потливость" }).click();
});
