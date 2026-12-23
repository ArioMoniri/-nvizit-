import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * RB-57: the booth's "Sorun bildir". A labelled entry in the stage's control row opens a real modal sheet that
 * quotes the line being reported (or the one before), lists the reasons as one column of radio cards, takes an
 * optional short note, and says thank you in place before it closes and gives focus back to the question.
 * The interview is never answered from it. Keyboard only, the focus trap, 360×640 with A+, and axe on each state.
 *
 * REPORT_SHOTS_DIR: also writes review screenshots (deviceScaleFactor 2) there.
 */
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const SHOTS = process.env.REPORT_SHOTS_DIR;
const line = (page: Page) => page.locator(".sg-line");
const sheet = (page: Page) => page.locator("dialog.rp-sheet[open]");
const entry = (page: Page) => page.locator(".rp-entry");

async function install(page: Page, api: FixtureApi, large = false): Promise<void> {
  await api.install(page);
  await page.addInitScript(
    ([c, big]) => {
      window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c));
      if (big) window.sessionStorage.setItem("onvizit.text_size", "large");
    },
    [CONSENTS, large] as const,
  );
  await page.goto("/");
  await expect(line(page)).toBeVisible({ timeout: 30_000 });
}

async function shot(page: Page, name: string): Promise<void> {
  if (!SHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(350);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

async function context(browser: Browser, size: { width: number; height: number }) {
  return browser.newContext({ viewport: size, deviceScaleFactor: 2, hasTouch: true, locale: "tr-TR", timezoneId: "Europe/Istanbul", serviceWorkers: "block" });
}

/** Keyboard focus reaches the entry: Tab until it holds focus (the stage's own order decides how far). */
async function tabTo(page: Page, selector: string): Promise<void> {
  for (let i = 0; i < 30; i += 1) {
    if (await page.evaluate((s) => document.activeElement?.matches(s) ?? false, selector)) return;
    await page.keyboard.press("Tab");
  }
  throw new Error(`Tab never reached ${selector}`);
}

const insideSheet = (page: Page) => page.evaluate(() => !!document.activeElement?.closest("dialog.rp-sheet[open]"));

test("Sorun bildir: hidden when reports are switched off in the admin panel", async ({ page }) => {
  await install(page, new FixtureApi({ resumeAt: "question_1", presentation: { reports: { enabled: false } } }));
  await expect(entry(page)).toHaveCount(0);
});

for (const lang of ["tr", "ar"] as const) {
  test(`Sorun bildir by keyboard only: the line, a reason, a note, sent, focus back to the question (${lang})`, async ({ page }) => {
    test.setTimeout(180_000);
    // No introduction: the question is the line on screen and stays there.
    const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, language: lang });
    await install(page, api);
    // The question has come (its answer buttons are there): it is the line on screen.
    await expect(page.locator(".sg-dock .sg-yes")).toBeVisible({ timeout: 30_000 });
    const said = lang === "tr" ? "Ağrı kolunuza, çenenize" : "ينتشر الألم إلى ذراعك";
    await expect(line(page).last()).toContainText(said);
    const answers = api.posts("/answers").length;
    // The entry: a labelled button, at least 48 px, in the control row.
    await expect(entry(page)).toBeVisible();
    const box = (await entry(page).boundingBox())!;
    expect(box.height).toBeGreaterThanOrEqual(48);
    expect(box.width).toBeGreaterThanOrEqual(48);
    expect((await entry(page).innerText()).trim().length).toBeGreaterThan(3);
    await expect(entry(page)).toHaveAttribute("aria-haspopup", "dialog");

    await page.locator("body").click({ position: { x: 5, y: 5 } }).catch(() => undefined);
    await tabTo(page, ".rp-entry");
    await page.keyboard.press("Enter");
    const d = sheet(page);
    await expect(d).toBeVisible();
    await expect(d).toHaveAttribute("role", "dialog");
    await expect(d).toHaveAttribute("aria-modal", "true");
    await expect(d.locator(".rp-title")).toBeVisible();
    // The line being reported (the one on screen when the sheet opened), quoted whole.
    await expect(d.locator(".rp-quote__text")).toContainText(said);
    // Focus starts on the first reason; the reasons are a radio group of seven, none chosen.
    await expect.poll(() => page.evaluate(() => document.activeElement?.getAttribute("data-reason"))).toBe("no_sound");
    const radios = d.locator("[role='radiogroup'] [role='radio']");
    await expect(radios).toHaveCount(7);
    await expect(d.locator("[role='radio'][aria-checked='true']")).toHaveCount(0);
    // "Gönder" waits for a reason: it says so and sends nothing.
    const send = d.locator(".rp-btn--primary");
    await expect(send).toHaveAttribute("aria-disabled", "true");
    await expectNoAxeViolations(page, `report sheet ${lang}`);

    // Arrow keys choose (radio group); Space keeps the choice.
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("ArrowDown");
    await expect(d.locator("[role='radio'][aria-checked='true']")).toHaveAttribute("data-reason", "not_understood");
    await page.keyboard.press("ArrowUp");
    await expect(d.locator("[role='radio'][aria-checked='true']")).toHaveAttribute("data-reason", "pronunciation");
    await expect(send).toHaveAttribute("aria-disabled", "false");

    // The focus trap: Tab and Shift+Tab never leave the sheet.
    for (let i = 0; i < 12; i += 1) {
      await page.keyboard.press("Tab");
      expect(await insideSheet(page), `Tab ${i}`).toBe(true);
    }
    for (let i = 0; i < 12; i += 1) {
      await page.keyboard.press("Shift+Tab");
      expect(await insideSheet(page), `Shift+Tab ${i}`).toBe(true);
    }

    // The note: at most 200 characters, with its counter.
    await tabTo(page, ".rp-note");
    await page.keyboard.type("ses biraz bozuk");
    await expect(d.locator(".rp-note__count")).toContainText("15");
    await tabTo(page, ".rp-btn--primary");
    await page.keyboard.press("Enter");

    // In place: the thank-you, then the sheet closes and focus is on the question's answer controls.
    await expect(d.locator(".rp-done[role='status']")).toBeVisible();
    await expectNoAxeViolations(page, `report sent ${lang}`);
    await expect(sheet(page)).toHaveCount(0, { timeout: 5000 });
    await expect.poll(() => page.evaluate(() => !!document.activeElement?.closest(".sg-dock"))).toBe(true);

    expect(api.posts("/line-reports")).toHaveLength(1);
    const sent = api.posts("/line-reports")[0] as Record<string, unknown>;
    expect(sent).toMatchObject({ category: "pronunciation", note: "ses biraz bozuk", screen: "question" });
    expect(typeof sent.live).toBe("boolean");
    expect(sent.app_version).toMatch(/^\d+\.\d+\.\d+/);
    expect(sent.item_id).toBeTruthy();
    expect(Object.keys(sent).sort()).toEqual(["app_version", "category", "clip_id", "item_id", "live", "note", "screen", "speaker", "wording_id"]);
    expect(JSON.stringify(sent)).not.toContain(said);
    // Nothing was answered from the sheet, and the question is still on screen.
    expect(api.posts("/answers").length).toBe(answers);
    await expect(line(page)).toBeVisible();
    if (lang === "ar") expect(await page.evaluate(() => document.documentElement.dir)).toBe("rtl");
  });
}

test("Sorun bildir: Escape closes it, sends nothing and gives focus back to the entry; the line before can be chosen", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", presentation: {} });
  await install(page, api);
  await entry(page).click();
  const d = sheet(page);
  await expect(d).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(sheet(page)).toHaveCount(0);
  await expect.poll(() => page.evaluate(() => document.activeElement?.classList.contains("rp-entry"))).toBe(true);
  expect(api.posts("/line-reports")).toHaveLength(0);

  // Vazgeç does the same.
  await entry(page).click();
  await sheet(page).locator(".rp-btn--secondary").click();
  await expect(sheet(page)).toHaveCount(0);
  expect(api.posts("/line-reports")).toHaveLength(0);

  // "Önceki cümle": the line before is quoted and reported instead. The switch is there only once a second
  // line has been on screen, so wait until her first introduction line has given way to the next (a fast machine
  // opens the sheet while the first one is still the only line said).
  await expect(line(page)).not.toContainText("Merhaba, hoş geldiniz! Ben Viva.", { timeout: 30_000 });
  await entry(page).click();
  const sw = sheet(page).getByRole("switch");
  await expect(sw).toHaveAttribute("aria-checked", "false");
  const last = await sheet(page).locator(".rp-quote__text").innerText();
  await sw.click();
  await expect(sw).toHaveAttribute("aria-checked", "true");
  await expect(sheet(page).locator(".rp-quote__text")).not.toHaveText(last);
  await sheet(page).locator("[data-reason='no_sound']").click();
  // A click on the disabled-looking state is gone: the reason is chosen and the check shows.
  await expect(sheet(page).locator("[data-reason='no_sound']")).toHaveAttribute("aria-checked", "true");
  await sheet(page).locator(".rp-btn--primary").click();
  await expect.poll(() => api.posts("/line-reports").length).toBe(1);
  const sent = api.posts("/line-reports")[0] as Record<string, unknown>;
  expect(sent.category).toBe("no_sound");
  expect(sent.note ?? null).toBeNull();
});

test("Sorun bildir: Gönder waits for a reason, readable; a failed send says so in the sheet and can be sent again", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", presentation: {} });
  await install(page, api);
  let fail = true;
  await page.route("**/line-reports", async (route) => {
    if (!fail) return route.fallback();
    fail = false;
    await route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ error: { code: "unavailable", message: "x" } }) });
  });
  await entry(page).click();
  const d = sheet(page);
  const send = d.locator(".rp-btn--primary");
  // aria-disabled (it stays focusable and says why): a press does nothing.
  await send.click({ force: true });
  await expect(d).toBeVisible();
  expect(api.posts("/line-reports")).toHaveLength(0);
  // Contrast of the waiting "Gönder": its text and its edge are readable against the sheet (never white on white).
  const ratio = await send.evaluate((el) => {
    const rgb = (c: string) => (c.match(/\d+(\.\d+)?/g) ?? []).slice(0, 3).map(Number);
    const lum = ([r, g, b]: number[]) => {
      const f = (v: number) => {
        const s = v / 255;
        return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
      };
      return 0.2126 * f(r!) + 0.7152 * f(g!) + 0.0722 * f(b!);
    };
    const contrast = (a: string, b: string) => {
      const [x, y] = [lum(rgb(a)), lum(rgb(b))].sort((p, q) => q - p);
      return (x! + 0.05) / (y! + 0.05);
    };
    const cs = getComputedStyle(el);
    const sheetBg = getComputedStyle(el.closest("dialog")!).backgroundColor;
    const edge = cs.boxShadow.match(/rgba?\([^)]*\)/)?.[0] ?? cs.borderColor;
    return { text: contrast(cs.color, cs.backgroundColor), edge: contrast(edge, sheetBg) };
  });
  expect(ratio.text).toBeGreaterThanOrEqual(4.5);
  expect(ratio.edge).toBeGreaterThanOrEqual(3);

  await d.locator("[data-reason='slow']").click();
  await send.click();
  await expect(d.locator(".rp-failed[role='alert']")).toBeVisible();
  await expect(d).toBeVisible();
  await send.click();
  await expect(d.locator(".rp-done")).toBeVisible();
  await expect.poll(() => api.posts("/line-reports").length).toBe(1);
});

for (const [size, large] of [
  [{ width: 360, height: 640 }, false],
  [{ width: 360, height: 640 }, true],
  [{ width: 768, height: 1024 }, true],
] as const) {
  const name = `${size.width}×${size.height}${large ? " with A+" : ""}`;
  test(`Sorun bildir at ${name}: only the body scrolls, the buttons stay on screen, nothing cut short, axe clean`, async ({ browser }) => {
    test.setTimeout(120_000);
    const ctx = await context(browser, size);
    const page = await ctx.newPage();
    const api = new FixtureApi({ resumeAt: "question_1", presentation: {} });
    await install(page, api, large);
    const tag = `report-${size.width}${large ? "-aplus" : ""}`;
    if (size.width === 360) await shot(page, `${tag}-entry`);
    await expect(entry(page)).toBeVisible();
    const e = (await entry(page).boundingBox())!;
    expect(e.x + e.width).toBeLessThanOrEqual(size.width);
    await entry(page).click();
    const d = sheet(page);
    if (large) await expect(d).toHaveAttribute("data-text", "large");
    // Measure the sheet where it rests: its 220 ms slide-in (translateY) must have finished first.
    await d.evaluate((el) => Promise.all(el.getAnimations({ subtree: true }).map((a) => a.finished)));
    await shot(page, `${tag}-sheet`);
    // The sheet fits the screen: its title at the top, its two buttons in view, equal in width.
    const box = (await d.boundingBox())!;
    expect(box.width).toBeLessThanOrEqual(size.width);
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.y + box.height).toBeLessThanOrEqual(size.height + 0.5);
    const [cancel, send] = [(await d.locator(".rp-btn--secondary").boundingBox())!, (await d.locator(".rp-btn--primary").boundingBox())!];
    expect(Math.abs(cancel.width - send.width)).toBeLessThanOrEqual(1);
    expect(send.y + send.height).toBeLessThanOrEqual(size.height);
    expect(send.height).toBeGreaterThanOrEqual(48);
    expect((await d.locator(".rp-title").boundingBox())!.y).toBeGreaterThanOrEqual(0);
    // Only the body scrolls: the sheet itself never does, and the last reason can be scrolled to while the
    // buttons stay where they are.
    expect(await d.evaluate((el) => el.scrollTop)).toBe(0);
    await d.locator(".rp-reason").last().scrollIntoViewIfNeeded();
    expect(await d.evaluate((el) => el.scrollTop)).toBe(0);
    const last = (await d.locator(".rp-reason").last().boundingBox())!;
    expect(last.y + last.height).toBeLessThanOrEqual((await d.locator(".rp-foot").boundingBox())!.y + 1);
    expect((await d.locator(".rp-btn--primary").boundingBox())!.y).toBeCloseTo(send.y, 0);
    // No reason is cut short or overflows.
    const cut = await d.locator(".rp-reason").evaluateAll((els) =>
      els.filter((el) => el.scrollWidth > el.clientWidth + 1 || [...el.querySelectorAll<HTMLElement>(".rp-reason__text")].some((t) => t.scrollWidth > t.clientWidth + 1)).map((el) => el.textContent),
    );
    expect(cut).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(size.width);
    await expectNoAxeViolations(page, `report sheet ${name}`);
    await d.locator("[data-reason='misheard']").click();
    await d.locator(".rp-note").fill("Yanıtım hayırdı, evet yazıldı.");
    // Typing in the note keeps the buttons on screen too.
    const after = (await d.locator(".rp-btn--primary").boundingBox())!;
    expect(after.y + after.height).toBeLessThanOrEqual(size.height);
    await shot(page, `${tag}-chosen`);
    await d.locator(".rp-btn--primary").click();
    await expect(d.locator(".rp-done")).toBeVisible();
    await shot(page, `${tag}-sent`);
    await ctx.close();
  });
}

test("Sorun bildir review shots: the kiosk and the portrait screen, tr / ar / ru", async ({ browser }) => {
  test.skip(!SHOTS, "review screenshots only with REPORT_SHOTS_DIR");
  test.setTimeout(400_000);
  for (const [size, name] of [
    [{ width: 1280, height: 900 }, "1280"],
    [{ width: 800, height: 1280 }, "800"],
  ] as const) {
    for (const lang of ["tr", "ar", "ru"] as const) {
      const ctx = await context(browser, size);
      const page = await ctx.newPage();
      await install(page, new FixtureApi({ resumeAt: "question_1", presentation: {}, language: lang }));
      await page.waitForTimeout(1500);
      if (lang === "tr") await shot(page, `report-${name}-entry`);
      await entry(page).click();
      await sheet(page).locator("[data-reason='no_sound']").click();
      await shot(page, `report-${name}-${lang}-sheet`);
      if (lang === "tr") {
        await sheet(page).locator(".rp-btn--primary").click();
        await expect(sheet(page).locator(".rp-done")).toBeVisible();
        await shot(page, `report-${name}-sent`);
      }
      await ctx.close();
    }
  }
});
