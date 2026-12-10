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

test("P1/P3/P4: the answer tray sits in the question card; muted lead, dark question; quiet + primary pair", async ({ page }) => {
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

  await composer(page).fill("100 miligram");
  await composer(page).press("Enter");
  const pair = page.getByRole("group", { name: "Evet, doğru" }).locator(".ov-btnpair");
  await expect(pair).toBeVisible();
  await page.waitForTimeout(600); // entrance settled
  const fix = pair.getByRole("button", { name: "Düzelt" });
  const yes = pair.getByRole("button", { name: "Evet, doğru" });
  const [f, y] = [await fix.boundingBox(), await yes.boundingBox()];
  // LTR: quiet at the inline start (left), primary at the inline end, side by side.
  expect(f && y && f.x < y.x && Math.abs(f.y - y.y) < 2).toBe(true);
  expect(y!.height).toBeGreaterThanOrEqual(64);
  // The primary is ink (near-black), not the old blue fill.
  expect(await yes.evaluate((el) => getComputedStyle(el).backgroundColor)).toBe("rgb(28, 28, 30)");
  await expectNoAxeViolations(page, "Okuma kartı (çift düğme)");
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

test("P1/P4 in Arabic: the tray and the pair mirror (quiet on the right), axe clean", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2", language: "ar" });
  await api.install(page);
  await page.goto("/");
  const card = page.locator(".pw-bubble--answers");
  await expect(card.getByRole("button", { name: ar.chat.unknown })).toBeVisible();
  await expectNoAxeViolations(page, "Tepsi (ar)");
  await page.getByRole("textbox", { name: ar.chat.composer.label }).fill("100");
  await page.getByRole("textbox", { name: ar.chat.composer.label }).press("Enter");
  const group = page.getByRole("group", { name: ar.chat.confirmYes });
  const fix = group.getByRole("button", { name: ar.chat.fix });
  const yes = group.getByRole("button", { name: ar.chat.confirmYes });
  const [f, y] = [await fix.boundingBox(), await yes.boundingBox()];
  expect(f && y && f.x > y.x).toBe(true);
  await expectNoAxeViolations(page, "Okuma kartı (ar)");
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
