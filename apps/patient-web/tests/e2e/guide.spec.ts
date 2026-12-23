import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { designShot, expectNoAxeViolations } from "./helpers";

/**
 * Owner feedback round in the real browser: the guide ("ne demek"), receipts, the thinking orb and the
 * "A− | A+" text-size pair. Each checks structure and an axe scan.
 */

const said = (page: Page, text: string | RegExp) => page.locator(".pw-bubble__text").filter({ hasText: text }).last();
const composer = (page: Page) => page.getByRole("textbox", { name: "Mesajınız" });

const ONSET_UNIT = {
  item_id: "onset_unit",
  kind: "single_choice",
  text_tr: "Peki, bunu gün, hafta, ay ya da yıl olarak düşünürsek hangisi?",
  label_tr: "Şikayetiniz ne kadar süredir var",
  help_tr: "Gün, hafta, ay ya da yıl olarak seçebilirsiniz.",
  options: [
    { code: "gun", text_tr: "Gün" },
    { code: "hafta", text_tr: "Hafta" },
    { code: "ay", text_tr: "Ay" },
    { code: "yil", text_tr: "Yıl" },
  ],
};

test("guide: 'ne demek' on onset_unit names the subject with its help, then the chips again; no 'Biraz daha anlatır…'", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: ONSET_UNIT });
  await api.install(page);
  await page.goto("/");
  await expect(said(page, /gün, hafta, ay ya da yıl olarak düşünürsek/)).toBeVisible();
  await composer(page).fill("ne demek");
  await composer(page).press("Enter");
  await expect(said(page, "Şunu soruyorum: şikayetiniz ne kadar süredir var. Gün, hafta, ay ya da yıl olarak seçebilirsiniz.")).toBeVisible();
  await expect(page.locator(".pw-bubble--answers").getByRole("button", { name: "Hafta" })).toBeVisible();
  await expect(page.getByText(/Biraz daha anlatır mısınız/)).toHaveCount(0);
  expect(api.posts("/answers")).toHaveLength(0);
  await expectNoAxeViolations(page, "Rehber: ne demek");
  await designShot(page, "chat-guide");
  // "Neden soruyorsunuz?" gets the warm reason, then the question again; still no answer sent.
  await composer(page).fill("ne alakası var");
  await composer(page).press("Enter");
  await expect(said(page, /ilgisiz görünebilir/)).toBeVisible();
  expect(api.posts("/answers")).toHaveLength(0);
  // An exact option word is a direct answer: taken at once, with a receipt.
  await composer(page).fill("hafta");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "onset_unit", value: "hafta" });
});

test("receipt: '✓ Not aldım' under the patient's bubble with a quiet 'Düzelt'; one assistant card per turn", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1" });
  await api.install(page);
  await page.goto("/");
  await expect(said(page, /kolunuza/)).toBeVisible();
  // The resume line and the question are one card.
  await expect(page.locator(".pw-chat__item--assistant .ov-bubble")).toHaveCount(1);
  await composer(page).fill("yok");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/answers").length).toBe(1);
  const receipt = page.locator(".pw-receipt").first();
  await expect(receipt).toContainText("Not aldım: Hayır");
  const fix = receipt.getByRole("button", { name: /düzelt$/ });
  await expect(fix).toBeVisible();
  expect((await fix.boundingBox())!.height).toBeGreaterThanOrEqual(48);
  await expect(page.getByText(/doğru mu\?/)).toHaveCount(0);
  await expectNoAxeViolations(page, "Sohbet: not aldım");
  await designShot(page, "chat-receipt");
});

test("thinking: an AI orb in a bubble slot, the words only for screen readers; axe clean", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "narrative" });
  await api.install(page);
  // Hold the narrative answer so the assistant keeps "thinking".
  await page.route("**/narrative", async (route) => {
    await new Promise((r) => setTimeout(r, 4000));
    await route.fallback();
  });
  await page.goto("/");
  await expect(said(page, "Bugün sizi buraya ne getirdi?")).toBeVisible();
  // The opening invites a long answer.
  await expect(page.getByText("Dilediğiniz kadar anlatabilirsiniz.")).toBeVisible();
  await composer(page).fill("İki gündür başım ağrıyor.");
  await composer(page).press("Enter");
  const status = page.getByRole("status", { name: "Önvizit yazıyor" });
  await expect(status).toBeVisible();
  await expect(status.locator(".ov-orb--mini")).toHaveAttribute("aria-hidden", "true");
  // Layout size (the breathing scale changes only the painted box).
  expect(await status.locator(".ov-orb__stage").evaluate((el) => (el as HTMLElement).offsetWidth)).toBe(40);
  // No visible words: the label is visually hidden.
  expect(await status.locator(".pw-sr-only").evaluate((el) => getComputedStyle(el).position)).toBe("absolute");
  await designShot(page, "chat-thinking-orb");
  await expectNoAxeViolations(page, "Sohbet: düşünüyor (küre)");
});

test("'A− | A+': küçült is disabled at the default, büyüt at the maximum; targets at least 48 px; axe clean", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2" });
  await api.install(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Diğer seçenekler" }).click();
  const group = page.getByRole("group", { name: "Yazı boyutu" });
  const less = group.getByRole("button", { name: "Yazıyı küçült" });
  const more = group.getByRole("button", { name: "Yazıyı büyüt" });
  await expect(less).toHaveAttribute("aria-disabled", "true");
  for (const b of [less, more]) {
    const r = (await b.boundingBox())!;
    expect(r.height).toBeGreaterThanOrEqual(48);
    expect(r.width).toBeGreaterThanOrEqual(48);
  }
  await more.click();
  await expect(more).toHaveAttribute("aria-disabled", "true");
  await expect(less).toHaveAttribute("aria-disabled", "false");
  await expectNoAxeViolations(page, "Yazı boyutu (büyük)");
  await less.click();
  await expect(less).toHaveAttribute("aria-disabled", "true");
  await expect(page.locator(".pw-shell")).not.toHaveAttribute("data-text", "large");
});

test("P7 composer: [+] [field] [mic]; '+' holds text size, read aloud and skip; no staff-call button in the header; RTL mirrors", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2" });
  await api.install(page);
  // Read aloud is offered only with the AI / abroad consent (owner decision, G14).
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"]));
  });
  await page.goto("/");
  await expect(said(page, "Bugün kaç miligram aspirin aldınız?")).toBeVisible();
  const header = page.locator("header");
  await expect(header.getByRole("button", { name: /görevli/i })).toHaveCount(0);
  await expect(header.getByRole("button", { name: "Yazıyı büyüt" })).toHaveCount(0);
  const plus = page.getByRole("button", { name: "Diğer seçenekler" });
  const field = composer(page);
  const [p, f] = [(await plus.boundingBox())!, (await field.boundingBox())!];
  expect(p.x).toBeLessThan(f.x);
  expect(p.width).toBeGreaterThanOrEqual(48);
  await plus.click();
  const helpers = page.getByRole("group", { name: "Diğer seçenekler" });
  await expect(helpers.getByRole("button", { name: "Sesli okuma" })).toBeVisible();
  await expect(helpers.getByRole("button", { name: "Bu soruyu geçeyim" })).toBeVisible();
  for (const b of await helpers.getByRole("button").all()) expect((await b.boundingBox())!.height).toBeGreaterThanOrEqual(48);
  // The placeholder is text-2, never the faint text-3.
  expect(await field.evaluate((el) => getComputedStyle(el, "::placeholder").color)).toBe("rgb(72, 72, 74)");
  await expectNoAxeViolations(page, "Besteci: + yardımcılar");
  await designShot(page, "chat-composer-helpers");
  await helpers.getByRole("button", { name: "Bu soruyu geçeyim" }).click();
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "med_aspirin_dose", skipped: true });
  await expect(helpers).toHaveCount(0);
});

test("P7 in Arabic: '+' at the inline start (right), the send/mic at the inline end (left)", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2", language: "ar" });
  await api.install(page);
  await page.goto("/");
  const plus = page.getByRole("button", { name: "خيارات أخرى" });
  await expect(plus).toBeVisible();
  const field = page.getByRole("textbox", { name: "رسالتك" });
  const [p, f] = [(await plus.boundingBox())!, (await field.boundingBox())!];
  expect(p.x).toBeGreaterThan(f.x + f.width - 1);
  await plus.click();
  await expectNoAxeViolations(page, "Besteci (ar)");
});

test("#32 narrative-first: the composer stays open, covered labels as '✓' chips, 'Bu kadar, başka yok' ends it; axe clean", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "narrative", narrativeTurns: 4 });
  await api.install(page);
  await page.goto("/");
  await expect(said(page, "Bugün sizi buraya ne getirdi?")).toBeVisible();
  await composer(page).fill("İki gündür göğsüm ağrıyor.");
  await composer(page).press("Enter");
  await expect(said(page, "Başka eklemek istediğiniz bir şey var mı?")).toBeVisible();
  const covered = page.getByRole("list", { name: "Not aldıklarım" });
  await expect(covered.getByRole("listitem")).toHaveText(["Göğüs ağrısı", "Ne zamandır"]);
  // Still the roomy narrative composer: another turn is welcome.
  await expect(composer(page)).toHaveAttribute("rows", "3");
  await expectNoAxeViolations(page, "Anlatım: devam");
  await designShot(page, "chat-narrative-more");
  await composer(page).fill("Bir de nefesim daralıyor.");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/narrative").length).toBe(2);
  await page.getByRole("button", { name: "Bu kadar, başka yok" }).click();
  await expect.poll(() => api.posts("/narrative").at(-1)).toMatchObject({ done: true });
  await expect(page.getByRole("group", { name: "Not aldıklarım" })).toBeVisible();
});
