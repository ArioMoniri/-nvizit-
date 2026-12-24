import { expect, test, type Page } from "@playwright/test";
import { AUTONYMS, DICTS } from "../../src/i18n";
import { FixtureApi } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * The pod's T.C. page in the patient's language: the patient picks it first (the languages the api offers),
 * then the line, the keypad, the errors and the appointment read in it (Arabic right to left), and the session
 * starts in it.
 */
const ONE = {
  lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
  appointments: [{ choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30", existing: null }],
};

async function htmlLangDir(page: Page) {
  return page.evaluate(() => [document.documentElement.lang, document.documentElement.dir]);
}

for (const lang of ["en", "ru", "ar"] as const) {
  test(`${lang}: the T.C. page in the patient's language, then the session starts in it`, async ({ page }) => {
    test.setTimeout(300_000);
    const o = DICTS[lang].stage.onboarding;
    const api = new FixtureApi({ presentation: {} });
    await api.install(page);
    let found = false;
    await page.route("**/api/v1/booth/lookup", (route) =>
      found
        ? route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(ONE) })
        : route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } }) }),
    );
    await page.goto("/");
    const keypad = page.locator('.sg-dock[data-d="keypad"]');
    await expect(keypad).toBeVisible({ timeout: 60_000 });
    // Turkish first; the patient picks their language.
    const langs = page.getByRole("radiogroup", { name: DICTS.tr.language.label });
    await expect(langs.getByRole("radio", { checked: true })).toHaveText(AUTONYMS.tr);
    await langs.getByRole("radio", { name: AUTONYMS[lang] }).click();
    await expect(page.locator(".sg-line")).toHaveText(o.ask);
    await expect.poll(() => htmlLangDir(page)).toEqual([lang, lang === "ar" ? "rtl" : "ltr"]);
    await expect(keypad.getByRole("button", { name: o.erase })).toBeVisible();
    await expect(page.getByRole("radiogroup", { name: DICTS[lang].language.label })).toBeVisible();
    await expectNoAxeViolations(page, `T.C. (${lang})`);
    // A number with no appointment: said in the language.
    for (const d of "10000000146") await keypad.getByRole("button", { name: d, exact: true }).click();
    await keypad.getByRole("button", { name: o.go }).click();
    // The signed T.C. notice (owner decision 162, tcErrors.ts) in the language; it keeps the number.
    const notice = page.locator(".sg-tcerr");
    await expect(notice.locator(".gl-notice__title")).toHaveText(DICTS[lang].boothErrors.tc.notFound.title, { timeout: 30_000 });
    // Found: the appointment in the language; the session starts in it.
    found = true;
    await notice.locator('[data-action="retry"]').click();
    await expect(page.locator(".sg-line")).toHaveText(o.found, { timeout: 30_000 });
    await expect(page.locator(".sg-alt")).toHaveText(o.notMine);
    await page.locator(".sg-dock .sg-key--pri").click();
    await expect.poll(() => (api.posts("/booth/sessions")[0] as { language?: string } | undefined)?.language).toBe(lang);
  });
}
