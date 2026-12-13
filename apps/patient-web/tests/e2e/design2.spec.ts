import { expect, test, type Page } from "@playwright/test";
import { ar } from "../../src/i18n/ar";
import { FixtureApi } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * Designer 2 / motion 2 items in the real browser: structure, RTL order and an axe scan for each.
 * Screenshots for review are taken by booth.spec / i18n.spec; this file checks behaviour only.
 */

const said = (page: Page, text: string | RegExp) => page.locator(".pw-bubble__text").filter({ hasText: text }).last();
const composer = (page: Page) => page.getByRole("textbox", { name: "Mesajınız" });

test("P1/P3/P4: the answer tray sits in the question card; muted lead, dark question; answer taken without a check card", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2" });
  await api.install(page);
  await page.goto("/");
  await expect(said(page, "Bugün kaç miligram aspirin aldınız?")).toBeVisible();
  const card = page.locator(".pw-bubble--answers");
  await expect(card).toHaveCount(1);
  await expect(card.getByRole("button", { name: "Bilmiyorum" })).toBeVisible();
  await expect(page.locator(".pw-chat__item--chips")).toHaveCount(0);
  // Escape answers on their own row, under the options.
  const escape = card.locator(".chatx-answers__escape");
  await expect(escape.getByRole("button", { name: "Başka bir şey" })).toBeVisible();
  await expectNoAxeViolations(page, "Tepsi (soru kartı)");

  // P4's pair now lives on the facts card and the staff sheet: no per-answer check card.
  await composer(page).fill("100 tane değil, 100 miligram");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "med_aspirin_dose", value: 100 });
  await expect(page.getByRole("group", { name: "Doğru anladım mı?" })).toHaveCount(0);
});

test("P3: lead-in muted at text-2, the question at text; more contrast makes both full text colour", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "department" });
  await api.install(page);
  await page.goto("/");
  const ask = page.locator("strong.chatx-ask").filter({ hasText: "Bugün buraya mı geldiniz?" });
  await expect(ask).toBeVisible();
  const colours = () => ask.evaluate((el) => [getComputedStyle(el.parentElement!).color, getComputedStyle(el).color, getComputedStyle(el).fontWeight]);
  expect(await colours()).toEqual(["rgb(72, 72, 74)", "rgb(28, 28, 30)", "700"]);
  await page.emulateMedia({ contrast: "more" });
  expect((await colours()).slice(0, 2)).toEqual(["rgb(28, 28, 30)", "rgb(28, 28, 30)"]);
});

test("P1/P4 in Arabic: the tray and no check card, axe clean", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2", language: "ar" });
  await api.install(page);
  await page.goto("/");
  const card = page.locator(".pw-bubble--answers");
  await expect(card.getByRole("button", { name: ar.chat.unknown })).toBeVisible();
  await expectNoAxeViolations(page, "Tepsi (ar)");
  await page.getByRole("textbox", { name: ar.chat.composer.label }).fill("ربما 100 تقريبا أو أكثر قليلا");
  await page.getByRole("textbox", { name: ar.chat.composer.label }).press("Enter");
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "med_aspirin_dose", value: 100 });
  await expect(page.getByText("هل فهمت بشكل صحيح؟")).toHaveCount(0);
  await expect(said(page, "أيٌّ من هذه يحدث مع الألم؟")).toBeVisible();
  await expectNoAxeViolations(page, "Not aldım (ar)");
});

test("P4: staff call sheet — quiet 'Vazgeç' + primary, then a green status tray and one primary", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2" });
  await api.install(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Görevli çağır" }).click();
  const sheet = page.getByRole("dialog", { name: "Bir görevli çağrılsın mı?" });
  await expect(sheet.locator(".ov-btnpair .ov-btn--quiet")).toHaveText("Vazgeç");
  await sheet.getByRole("button", { name: "Evet, çağır" }).click();
  const dialog = page.getByRole("dialog", { name: "Bir görevliye haber verin" });
  await expect(dialog.locator('.pw-staffcall__sign[data-tone="ok"]')).toBeVisible();
  await expect(dialog.locator(".ov-btn--primary")).toHaveCount(1);
  await expectNoAxeViolations(page, "Görevli çağır (durum)");
});

test("P5: the summary is one checklist card with 'Sırada ne olacak?', one column, axe clean (tr and ar)", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "summary" });
  await api.install(page);
  await page.goto("/");
  const card = page.locator(".fin-sumcard");
  await expect(card).toBeVisible();
  const rows = card.locator(".fin-sumrow");
  await expect(rows).toHaveCount(7);
  // One column: every row starts at the same x.
  const xs = await rows.evaluateAll((els) => [...new Set(els.map((e) => Math.round(e.getBoundingClientRect().x)))]);
  expect(xs).toHaveLength(1);
  const next = page.getByRole("region", { name: "Sırada ne olacak?" });
  await expect(next.locator("strong").first()).toBeVisible();
  expect(await next.innerText()).not.toMatch(/doktor|iletil/i);
  await expectNoAxeViolations(page, "Özet kartı");
  // Editing still works from the row.
  await page.getByRole("button", { name: /^Diğer düzenli ilaçlar/ }).click();
  await expect(page.getByLabel("Diğer düzenli ilaçlar için yeni bilgi")).toBeVisible();
});

test("P5 in Arabic: the mark sits at the inline start (right), 'Düzelt' at the inline end", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "summary", language: "ar" });
  await api.install(page);
  await page.goto("/");
  const row = page.locator(".fin-sumrow").first();
  await expect(row).toBeVisible();
  const [mark, edit] = [await row.locator(".fin-checklist__mark").boundingBox(), await row.locator(".fin-checklist__edit").boundingBox()];
  expect(mark && edit && mark.x > edit.x).toBe(true);
  await expectNoAxeViolations(page, "Özet kartı (ar)");
});

test("P6: consent notice as checklist rows; 'Devam et' turns into '✓ Hazırız' in place, same width", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "consent" });
  await api.install(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Hemen başla" }).click();
  await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible();
  await expect(page.locator(".pw-terms .fin-checklist__row")).toHaveCount(2);
  await expectNoAxeViolations(page, "Onay (kontrol listesi)");
  await page.getByRole("checkbox", { name: /Sağlık bilgilerimin/ }).check();
  const btn = page.locator(".pw-statebtn");
  const before = await btn.boundingBox();
  await btn.click();
  await expect(btn).toHaveAttribute("data-phase", "done");
  await expect(page.locator(".pw-statebtn__status")).toHaveText("Hazırız");
  const after = await btn.boundingBox();
  expect(Math.abs((after?.width ?? 0) - (before?.width ?? 0))).toBeLessThan(1);
  await expect(page.getByRole("region", { name: "Görüşmemiz" })).toBeVisible();
});

test("P9: yes/no as two big cells in the tray (icon + word), 'Bilmiyorum' on the escape row; axe clean", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1" });
  await api.install(page);
  await page.goto("/");
  const yes = page.locator(".chatx-yn__cell").filter({ hasText: "Evet" });
  await expect(yes).toBeVisible();
  await page.waitForTimeout(600);
  const no = page.getByRole("button", { name: "Hayır", exact: true });
  const [y, n] = [await yes.boundingBox(), await no.boundingBox()];
  expect(y!.height).toBeGreaterThanOrEqual(80);
  expect(y!.x < n!.x && Math.abs(y!.y - n!.y) < 2).toBe(true);
  await expect(page.locator(".chatx-answers__escape").getByRole("button", { name: "Bilmiyorum" })).toBeVisible();
  await expectNoAxeViolations(page, "Evet/Hayır hücreleri");
});

test("P2: onset strip (pack codes only), arrow keys move, tap answers; no preselection; axe clean", async ({ page }) => {
  const options = [
    { code: "today", text_tr: "Bugün" },
    { code: "few_days", text_tr: "Birkaç gün önce" },
    { code: "weeks", text_tr: "Birkaç hafta önce" },
    { code: "months", text_tr: "Aylar önce" },
  ];
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: { kind: "single_choice", text_tr: "Bu şikâyet ne zaman başladı?", options } });
  await api.install(page);
  await page.goto("/");
  const strip = page.getByRole("radiogroup", { name: "Bu şikâyet ne zaman başladı?" });
  await expect(strip).toBeVisible();
  const cells = strip.getByRole("radio");
  await expect(cells).toHaveCount(4);
  for (let i = 0; i < 4; i++) await expect(cells.nth(i)).toHaveAttribute("aria-checked", "false");
  await page.waitForTimeout(600);
  expect((await cells.nth(0).boundingBox())!.height).toBeGreaterThanOrEqual(72);
  await expectNoAxeViolations(page, "Başlangıç şeridi");
  await cells.nth(0).focus();
  await page.keyboard.press("ArrowRight");
  await expect(cells.nth(1)).toBeFocused();
  await expect(cells.nth(1)).toHaveAttribute("aria-checked", "true");
  expect(api.posts("/answers")).toHaveLength(0);
});

test("P9: severity 0–10 in the tray with anchor words of 18 px or more; axe clean", async ({ page }) => {
  // Geometry is read box by box: with motion on, the tray is still scaling in between reads (CI caught it mid-way).
  await page.emulateMedia({ reducedMotion: "reduce" });
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: { kind: "scale", text_tr: "Ağrınız şu anda ne kadar şiddetli?", min: 0, max: 10, options: [] } });
  await api.install(page);
  await page.goto("/");
  const key = page.locator(".chatx-answers .pw-scale__key").nth(7);
  await expect(key).toBeVisible();
  const word = page.locator(".chatx-answers .pw-scale__word").first();
  expect(await word.evaluate((el) => parseFloat(getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(18);
  // The end words are one line each and stay inside the scale's keys ("Dayanılmaz" ran past the card's edge).
  const keys = page.locator(".chatx-answers .pw-scale__key");
  const first = (await keys.first().boundingBox())!;
  const last = (await keys.last().boundingBox())!;
  const scale = { x: first.x, width: last.x + last.width - first.x };
  const words = page.locator(".chatx-answers .pw-scale__word");
  for (const i of [0, 2]) {
    const box = (await words.nth(i).boundingBox())!;
    const lh = await words.nth(i).evaluate((el) => parseFloat(getComputedStyle(el).lineHeight));
    expect(box.height).toBeLessThanOrEqual(lh + 1);
    expect(box.x).toBeGreaterThanOrEqual(scale.x - 2);
    expect(box.x + box.width).toBeLessThanOrEqual(scale.x + scale.width + 2);
  }
  await expectNoAxeViolations(page, "Şiddet ölçeği");
});
