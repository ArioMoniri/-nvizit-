import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * On-site walkthrough (booth kit gf29989b003), items 6, 7, 9, 10 and 11: real consent checkboxes, no
 * staff-call button, a keypad that takes a physical keyboard, the patient's own answer echoed on screen and
 * every question read once by a screen reader.
 */
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const QUESTION = "Ağrı kolunuza, çenenize ya da sırtınıza yayılıyor mu?";
const LOOKUP = {
  lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
  appointments: [{ choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30", existing: null }],
};

async function stage(page: Page, scenario: ConstructorParameters<typeof FixtureApi>[0]): Promise<FixtureApi> {
  const api = new FixtureApi(scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  return api;
}

const count = (haystack: string, needle: string) => haystack.split(needle).length - 1;

test("item 9: the T.C. keypad takes a physical keyboard (digits, Backspace, Enter)", async ({ page }) => {
  const api = new FixtureApi({ presentation: {} });
  await api.install(page);
  const lookups: unknown[] = [];
  await page.route("**/api/v1/booth/lookup", async (route) => {
    lookups.push(route.request().postDataJSON());
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(LOOKUP) });
  });
  await page.goto("/");
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
  const filled = page.locator(".sg-tc i.is-f");
  await page.keyboard.type("1000000014");
  await expect(filled).toHaveCount(10);
  await page.keyboard.press("Backspace");
  await expect(filled).toHaveCount(9);
  // Enter before the number is whole sends nothing: the tray says the number is short (#363), and
  // "Numarayı düzelt" keeps the digits for the keyboard to finish.
  await page.keyboard.press("Enter");
  await expect(page.locator('.sg-tcerr[data-outcome="short"]')).toBeVisible();
  expect(lookups).toHaveLength(0);
  await page.getByRole("button", { name: "Numarayı düzelt" }).click();
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible();
  await expect(filled).toHaveCount(9);
  await page.keyboard.type("46");
  await expect(page.locator(".sg-tcerr")).toHaveCount(0);
  await expect(filled).toHaveCount(11);
  await expect(page.getByRole("img", { name: /11\/11 hane/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect.poll(() => lookups.length).toBe(1);
  expect(lookups[0]).toMatchObject({ tc: "10000000146" });
  await expect(page.locator(".sg-appt")).toBeVisible({ timeout: 30_000 });
});

test("item 10: what the patient typed stays on screen after sending, quietly, and is not announced", async ({ page }) => {
  await stage(page, { resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true });
  await expect(page.locator(".sg-dock .sg-yes")).toBeVisible({ timeout: 60_000 });
  await expect(page.locator(".sg-echo")).toHaveCount(0);
  await page.locator(".sg-dock").getByRole("button", { name: "Yazarak yanıtla" }).click();
  await page.locator(".sg-field").fill("hayır, yayılmıyor");
  await page.locator(".sg-field").press("Enter");
  const echo = page.locator(".sg-echo");
  await expect(echo).toBeVisible({ timeout: 30_000 });
  await expect(echo).toContainText("hayır, yayılmıyor");
  await expect(echo).toContainText("Yanıtınız");
  // Shown, not read back to the patient: outside the live region of her words.
  expect(await echo.evaluate((el) => !!el.closest("[aria-live]"))).toBe(false);
  // It stays with the next question until the next answer.
  await expect(page.locator(".sg-field")).toBeVisible({ timeout: 30_000 });
  await expect(echo).toContainText("hayır, yayılmıyor");
  await page.locator(".sg-field").fill("100");
  await page.locator(".sg-field").press("Enter");
  await expect(echo).toContainText("100", { timeout: 30_000 });
});

test("item 11: on the stage the question is once in the page text and once in the accessibility tree", async ({ page }) => {
  await stage(page, { resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true });
  await expect(page.locator(".sg-line")).toHaveText(QUESTION, { timeout: 60_000 });
  await expect(page.locator(".sg-dock .sg-yes")).toBeVisible({ timeout: 60_000 });
  expect(count(await page.evaluate(() => document.body.innerText), QUESTION)).toBe(1);
  const tree = await page.locator("body").ariaSnapshot();
  expect(count(tree, QUESTION)).toBe(1);
  // The heading is the question, whole, and it sits in the one live region of her words.
  await expect(page.getByRole("heading", { level: 1, name: QUESTION })).toBeVisible();
  expect(await page.locator(".sg-line").evaluate((el) => el.closest("[aria-live]")?.getAttribute("aria-live"))).toBe("polite");
  expect(await page.locator(".sg-line [aria-hidden='true']").count()).toBe(0);
  await expectNoAxeViolations(page, "stage question (item 11)");
});

test("item 11: in the chat view the newest line is announced, then read once in the page", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1" });
  await api.install(page);
  await page.goto("/");
  const bubble = page.locator(".pw-bubble__text").filter({ hasText: QUESTION });
  await expect(bubble).toBeVisible();
  // The live region speaks it once …
  const live = page.locator(".pw-chat + .pw-sr-only[aria-live], .pw-sr-only[aria-live='polite']").filter({ hasText: QUESTION });
  await expect(live).toHaveCount(1);
  // … then empties, so the page (and a screen reader reading it) holds the question once, in its bubble.
  await expect(live).toHaveCount(0, { timeout: 8000 });
  expect(count(await page.evaluate(() => document.body.innerText), QUESTION)).toBe(1);
  expect(count(await page.locator("body").ariaSnapshot(), QUESTION)).toBe(1);
  await expectNoAxeViolations(page, "chat question (item 11)");
});

test("items 6 and 7: the consent boxes are real checkboxes, Space ticks them, a focus ring shows; no staff call", async ({ page }) => {
  await new FixtureApi({ resumeAt: "consent", presentation: {} }).install(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible({ timeout: 60_000 });
  // Item 7: the hospital has no staff-call feature.
  await expect(page.getByRole("button", { name: /görevli/i })).toHaveCount(0);
  const boxes = page.getByRole("checkbox");
  await expect(boxes).toHaveCount(3);
  for (const b of await boxes.all()) {
    await expect(b).not.toBeChecked();
    // Drawn: the box the patient sees is the input itself (never opacity 0).
    expect(await b.evaluate((el) => getComputedStyle(el).opacity)).toBe("1");
  }
  // Keyboard: Tab reaches the first box, Space ticks it, and the ring is visible.
  const first = boxes.first();
  for (let i = 0; i < 20 && !(await first.evaluate((el) => el === document.activeElement)); i += 1) await page.keyboard.press("Tab");
  await expect(first).toBeFocused();
  const ring = await first.evaluate((el) => {
    const cs = getComputedStyle(el);
    return { style: cs.outlineStyle, width: parseFloat(cs.outlineWidth) };
  });
  expect(ring.style).not.toBe("none");
  expect(ring.width).toBeGreaterThanOrEqual(2);
  await page.keyboard.press("Space");
  await expect(first).toBeChecked();
  await page.keyboard.press("Space");
  await expect(first).not.toBeChecked();
  await page.keyboard.press("Space");
  await expect(page.getByRole("button", { name: "Devam et" })).toBeEnabled();
  await expectNoAxeViolations(page, "consent checkboxes (item 6)");
});

for (const size of [
  { width: 360, height: 640 },
  { width: 768, height: 1024 },
]) {
  test(`item 6: the sticky "Devam et" bar never covers the last consent card, ${size.width}x${size.height}`, async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: size, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    await new FixtureApi({ resumeAt: "consent", presentation: {} }).install(page);
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible({ timeout: 60_000 });
    const bar = page.locator(".pw-actionbar");
    const last = page.locator(".pw-choice").last();
    // Reached by the keyboard: the focused box's card is scrolled clear of the bar.
    const box = page.getByRole("checkbox").last();
    for (let i = 0; i < 30 && !(await box.evaluate((el) => el === document.activeElement)); i += 1) await page.keyboard.press("Tab");
    await expect(box).toBeFocused();
    await page.waitForTimeout(300);
    let [c, b] = [(await last.boundingBox())!, (await bar.boundingBox())!];
    expect(c.y + c.height).toBeLessThanOrEqual(b.y + 0.5);
    // Scrolled to the end: the same.
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await page.waitForTimeout(300);
    [c, b] = [(await last.boundingBox())!, (await bar.boundingBox())!];
    expect(c.y + c.height).toBeLessThanOrEqual(b.y + 0.5);
    await ctx.close();
  });
}

test("owner screenshot (d): the 'anything else?' answers have equal weight and share a row with the keyboard key", async ({ page }) => {
  await stage(page, { resumeAt: "narrative", presentation: { host: { intro_lines: [] } }, narrativeTurns: 2 });
  await expect(page.locator(".sg-field")).toBeVisible({ timeout: 60_000 });
  await page.locator(".sg-field").fill("İki gündür göğsümde baskı var");
  await page.locator(".sg-field").press("Enter");
  const yes = page.locator(".sg-dock").getByRole("button", { name: "Evet, anlatayım" });
  const no = page.locator(".sg-dock").getByRole("button", { name: "Bu kadar, başka yok" });
  await expect(yes).toBeVisible({ timeout: 60_000 });
  // Neither is the accent key; both are the same size.
  await expect(page.locator(".sg-dock .sg-key--pri")).toHaveCount(0);
  // Measured once the tray has taken its new form (its morph and the keys' entrance have ended): on a busy
  // runner the keys were read mid-entrance, 6-51 px apart.
  await page.locator(".sg-dock").evaluate((el) =>
    Promise.all(
      el
        .getAnimations({ subtree: true })
        .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity)
        .map((a) => a.finished.catch(() => undefined)),
    ),
  );
  const [y, n, k] = [(await yes.boundingBox())!, (await no.boundingBox())!, (await page.locator(".sg-dock").getByRole("button", { name: "Yazarak yanıtla" }).boundingBox())!];
  expect(Math.abs(y.y - n.y)).toBeLessThan(2);
  expect(Math.abs(y.width - n.width)).toBeLessThan(1);
  expect(Math.abs(y.height - n.height)).toBeLessThan(1);
  // The keyboard key is on the answers' row, not alone on a row of its own.
  expect(Math.abs(k.y - n.y)).toBeLessThan(2);
});
