import { expect, test, type Page } from "@playwright/test";
import { ar } from "../../src/i18n/ar";
import { tr } from "../../src/i18n/tr";
import { FixtureApi } from "./fixtureApi";
import { designShot, expectNoAxeViolations } from "./helpers";

/**
 * The department picker: one calm, searchable list of large options, the same on the staff screen
 * (booked_department) and in the patient's chat. Search folds Turkish letters; arrows move, Enter picks.
 */

const DEPARTMENTS = [
  { code: "kardiyoloji", name_tr: "Kardiyoloji", names: { en: "Cardiology", ar: "أمراض القلب", ru: "Кардиология" } },
  { code: "dahiliye", name_tr: "Dahiliye (İç Hastalıkları)", names: { en: "Internal Medicine", ar: "الأمراض الباطنية", ru: "Терапия" } },
  { code: "noroloji", name_tr: "Nöroloji", names: { en: "Neurology", ar: "طب الأعصاب", ru: "Неврология" } },
  { code: "cocuk", name_tr: "Çocuk Sağlığı ve Hastalıkları", names: { en: "Paediatrics", ar: "طب الأطفال", ru: "Педиатрия" } },
  { code: "goz", name_tr: "Göz Hastalıkları", names: { en: "Ophthalmology", ar: "طب العيون", ru: "Офтальмология" } },
  { code: "kbb", name_tr: "Kulak Burun Boğaz", names: { en: "Ear, Nose and Throat", ar: "الأنف والأذن والحنجرة", ru: "Оториноларингология" } },
  { code: "uroloji", name_tr: "Üroloji", names: { en: "Urology", ar: "المسالك البولية", ru: "Урология" } },
  { code: "genel_cerrahi", name_tr: "Genel Cerrahi", names: { en: "General Surgery", ar: "الجراحة العامة", ru: "Общая хирургия" } },
  { code: "ortopedi", name_tr: "Ortopedi ve Travmatoloji", names: { en: "Orthopaedics", ar: "جراحة العظام", ru: "Ортопедия" } },
  { code: "gogus", name_tr: "Göğüs Hastalıkları", names: { en: "Chest Diseases", ar: "الأمراض الصدرية", ru: "Пульмонология" } },
];

const said = (page: Page, text: string | RegExp) => page.locator(".pw-bubble__text").filter({ hasText: text }).last();

test("staff: booked department from the searchable picker (folded search, keyboard), sent with the session", async ({ page }) => {
  const api = new FixtureApi({ departments: DEPARTMENTS });
  await api.install(page);
  await page.goto("/");
  await page.getByRole("link", { name: "Görevli girişi" }).click();
  await expect(page.getByRole("heading", { name: "Hasta bilgileri" })).toBeVisible();
  const list = page.getByRole("listbox", { name: tr.identity.department });
  await expect(list.getByRole("option")).toHaveCount(DEPARTMENTS.length);
  // Large touch targets.
  for (const box of await list.getByRole("option").evaluateAll((els) => els.map((e) => e.getBoundingClientRect().height))) expect(box).toBeGreaterThanOrEqual(64);
  await expectNoAxeViolations(page, "P2 Kimlik: bölüm seçici");
  await page.getByRole("heading", { name: tr.identity.department }).evaluate((el) => el.scrollIntoView({ block: "start" }));
  await designShot(page, "picker-staff");

  const search = page.getByRole("searchbox", { name: tr.identity.departmentSearch });
  await search.fill("cocuk");
  await expect(list.getByRole("option")).toHaveCount(1);
  await search.press("ArrowDown");
  await expect(list.getByRole("option", { name: /Çocuk Sağlığı/ })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(list.getByRole("option", { selected: true })).toContainText("Çocuk Sağlığı");
  await expectNoAxeViolations(page, "P2 Kimlik: bölüm seçildi");
  await page.getByRole("heading", { name: tr.identity.department }).evaluate((el) => el.scrollIntoView({ block: "start" }));
  await designShot(page, "picker-staff-selected");

  await page.getByLabel("Ad", { exact: true }).fill("Deniz");
  await page.getByLabel("Soyad").fill("Kaya");
  await page.getByLabel("Protokol numarası").fill("20261210");
  await page.getByRole("button", { name: "Oturumu başlat" }).click();
  await expect.poll(() => api.posts("/booth/sessions")[0]).toMatchObject({ booked_department: "cocuk" });
});

test("patient: 'Başka bir bölüme geldim' opens the picker; axe clean; a folded search and a tap choose", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "department", departments: DEPARTMENTS });
  await api.install(page);
  await page.goto("/");
  await expect(said(page, /Randevunuz Kardiyoloji/)).toBeVisible();
  await page.getByRole("button", { name: tr.chat.deptOther }).click();
  const list = page.getByRole("listbox", { name: tr.chat.deptList });
  await expect(list.getByRole("option")).toHaveCount(DEPARTMENTS.length);
  await expect(list.getByRole("option", { name: /Kardiyoloji/ })).toContainText(tr.chat.deptBookedTag);
  await expectNoAxeViolations(page, "Sohbet: bölüm seçici");
  await designShot(page, "picker-chat");

  await page.getByRole("searchbox", { name: tr.chat.deptSearch }).fill("goz");
  await expect(list.getByRole("option")).toHaveCount(1);
  await expectNoAxeViolations(page, "Sohbet: bölüm arama");
  await designShot(page, "picker-chat-search");
  await list.getByRole("option", { name: /Göz Hastalıkları/ }).click();
  await expect.poll(() => api.posts("/department")[0]).toEqual({ code: "goz" });
});

test("patient, Arabic: right-to-left picker with Arabic names, arrows follow the visual order, axe clean", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "department", departments: DEPARTMENTS, language: "ar", unbooked: true });
  await api.install(page);
  await page.goto("/");
  const list = page.getByRole("listbox", { name: ar.chat.deptList });
  await expect(list.getByRole("option")).toHaveCount(DEPARTMENTS.length);
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(list.getByRole("option", { name: /أمراض القلب/ })).toBeVisible();
  // The first option sits on the right edge in RTL.
  const [first, second] = await list.getByRole("option").evaluateAll((els) => els.slice(0, 2).map((e) => e.getBoundingClientRect().x));
  expect(first!).toBeGreaterThan(second!);
  await list.getByRole("option").first().focus();
  await page.keyboard.press("ArrowLeft");
  await expect(list.getByRole("option").nth(1)).toBeFocused();
  await expectNoAxeViolations(page, "Sohbet (ar): bölüm seçici");
  await designShot(page, "picker-ar");
  await page.keyboard.press("Enter");
  await expect.poll(() => api.posts("/department").length).toBe(1);
});

test("reduced motion: options appear without movement", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const api = new FixtureApi({ resumeAt: "department", departments: DEPARTMENTS, unbooked: true });
  await api.install(page);
  await page.goto("/");
  const opt = page.getByRole("listbox", { name: tr.chat.deptList }).getByRole("option").first();
  await expect(opt).toBeVisible();
  const transform = await opt.evaluate((el) => getComputedStyle(el).transform);
  expect(transform === "none" || transform === "matrix(1, 0, 0, 1, 0, 0)").toBe(true);
});
