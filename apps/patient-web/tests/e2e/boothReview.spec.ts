import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Owner review 2026-12-23 (#440, #442, #446, #447): the error banner's retry and the presence prompt are
 * real booth buttons (≥ 48 px, centred icon and text), one entry point lists the answers, the summary page
 * has a close button in every state and no question-page tools. With REVIEW_SHOTS set, frames are saved
 * there at the portrait kiosk, the landscape kiosk and the phone (device scale 2). No patient data: the
 * fixture's test answers only.
 */
const SHOTS = process.env.REVIEW_SHOTS;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const SIZES = [
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "kiosk-landscape", width: 1920, height: 1080 },
  { name: "phone", width: 390, height: 844 },
] as const;
type Size = (typeof SIZES)[number];
const visit: Scenario = { resumeAt: "question_2", language: "tr", presentation: { host: { intro_lines: [] } }, collected: true, collectedSkipped: ["pain_score"] };

async function open(browser: Browser, size: Size, opts: { clock?: boolean } = {}): Promise<Page> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: SHOTS ? 2 : 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  if (opts.clock) await page.clock.install();
  await new FixtureApi(visit).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  if (opts.clock) await page.clock.runFor(2000);
  await expect(page.locator(".sg-dock .sg-field, .sg-dock .sg-key").first()).toBeVisible({ timeout: 30_000 });
  if (!opts.clock) await page.waitForTimeout(800);
  return page;
}

async function shot(page: Page, size: Size, name: string) {
  if (!SHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: `${SHOTS}/${size.name}-${name}.png` });
}

/** A button's box and whether its label and icon sit centred in it. */
async function buttonBox(page: Page, selector: string) {
  return page.locator(selector).first().evaluate((el) => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    const kids = [...el.querySelectorAll("svg, span")].map((k) => k.getBoundingClientRect()).filter((k) => k.width > 0);
    const top = Math.min(...kids.map((k) => k.top));
    const bottom = Math.max(...kids.map((k) => k.bottom));
    return { h: r.height, w: r.width, bg: cs.backgroundColor, border: cs.borderTopWidth, offset: Math.abs((top + bottom) / 2 - (r.top + r.height / 2)) };
  });
}

for (const size of SIZES) {
  test(`review ${size.name}: the error banner's retry is a real booth button`, async ({ browser }) => {
    const page = await open(browser, size);
    await shot(page, size, "question");
    // An answer the api refuses with a retryable error: the banner and its retry.
    await page.route("**/api/v1/sessions/*/answers", (route) => route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ error: { code: "upstream_unavailable", message: "Şu an yanıt alınamıyor.", retryable: true } }) }));
    await page.locator(".sg-dock .sg-key").first().click();
    // The stage shows it in her words' lane (.sg-notice, owner bug bundle 4); the booth pages as the toast.
    const retry = page.locator(":is(.pw-toast, .sg-notice) button");
    await expect(retry).toBeVisible({ timeout: 10_000 });
    await page.waitForTimeout(300);
    await shot(page, size, "error-banner");
    const box = await buttonBox(page, ":is(.pw-toast, .sg-notice) button");
    expect(box.h).toBeGreaterThanOrEqual(48);
    expect(box.offset).toBeLessThanOrEqual(2);
    expect(box.bg).not.toBe("rgba(0, 0, 0, 0)");
    await page.context().close();
  });

  test(`review ${size.name}: the presence prompt's buttons are real booth buttons`, async ({ browser }) => {
    const page = await open(browser, size, { clock: true });
    await page.clock.runFor(95_000);
    const dialog = page.getByRole("alertdialog");
    await expect(dialog).toBeVisible();
    await shot(page, size, "presence");
    for (const b of await dialog.locator("button").all()) {
      const r = await b.evaluate((el) => {
        const r = el.getBoundingClientRect();
        return { h: r.height, bg: getComputedStyle(el).backgroundColor, bw: getComputedStyle(el).borderTopWidth };
      });
      expect(r.h).toBeGreaterThanOrEqual(48);
      expect(r.bg !== "rgba(0, 0, 0, 0)" || r.bw !== "0px").toBe(true);
    }
    await page.context().close();
  });

  test(`review ${size.name}: one entry point to the answers; the summary page has a close button and no question tools`, async ({ browser }) => {
    const page = await open(browser, size);
    await shot(page, size, "top");
    // #442: one way to the answers (the journey bar); no history button beside it.
    await expect(page.getByRole("button", { name: "Görüşme geçmişini aç" })).toHaveCount(0);
    // The question page's own tools, in their own sheet.
    await page.locator(".sg-pace button").click();
    await expect(page.getByRole("button", { name: "Daha yavaş konuş" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Yoruldum, burada bitirelim" })).toBeVisible();
    await page.waitForTimeout(500);
    await shot(page, size, "tools");
    await page.locator(".sg-sheet .sg-x").click();
    await page.waitForTimeout(500);
    await page.locator(".sg-bar button").click();
    // A close button from the first frame of the notepad, before the page has arrived.
    await page.waitForTimeout(150);
    await shot(page, size, "notepad-early");
    await expect(page.locator(".sg-note-x")).toBeVisible();
    await expect(page.locator(".sg-note")).toHaveAttribute("data-arrived", "", { timeout: 12_000 });
    await page.waitForTimeout(400);
    await page.waitForTimeout(700);
    await shot(page, size, "notepad");
    await expect(page.locator(".sg-note-x")).toBeVisible();
    // #440 (decision 210): the notes are the sharp notepad filling the screen (on the page colour), the
    // summary written on its page; the question-page tools are not on it.
    await expect(page.locator(".sg-turnpad")).toBeVisible();
    const r = (await page.locator(".sg-note").boundingBox())!;
    if (size.width > size.height) expect(r.height).toBeGreaterThan(size.height * 0.75);
    else expect(r.width).toBeGreaterThan(size.width * 0.6);
    expect(r.x).toBeGreaterThanOrEqual(0);
    expect(r.x + r.width).toBeLessThanOrEqual(size.width);
    expect(r.y + r.height).toBeLessThanOrEqual(size.height);
    await expect(page.getByText("Yoruldum, burada bitirelim")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Daha yavaş konuş" })).toHaveCount(0);
    await page.locator(".sg-note-x").click();
    await expect(page.locator(".sg-note")).toHaveCount(0, { timeout: 8000 });
    await page.context().close();
  });
}

for (const size of SIZES) {
  test(`review ${size.name}: the facts check keeps "Evet, hepsi doğru" in view; the caption is read once`, async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: SHOTS ? 2 : 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    await new FixtureApi({ resumeAt: "confirm", presentation: { host: { intro_lines: [] } }, collected: true }).install(page);
    await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
    await page.goto("/");
    const yes = page.locator(".sg-card .chatx-facts .ov-btn--primary");
    await expect(yes).toBeVisible({ timeout: 30_000 });
    await page.waitForTimeout(800);
    await expect(yes).toBeInViewport({ ratio: 1 });
    // Outside what scrolls: the list scrolls, the button stays under it.
    const inScroll = await yes.evaluate((el) => !!el.closest(".chatx-facts__list"));
    expect(inScroll).toBe(false);
    const card = (await page.locator(".sg-card").boundingBox())!;
    const b = (await yes.boundingBox())!;
    expect(b.y + b.height).toBeLessThanOrEqual(card.y + card.height + 1);
    await shot(page, size, "facts");
    // The caption: one copy of the sentence in the DOM (no hidden duplicate), read whole once.
    const line = page.locator(".sg-say .sg-line").first();
    await expect(line).toBeVisible();
    await expect(line.locator(".sg-sr, [aria-hidden='true']")).toHaveCount(0);
    const text = (await line.textContent())!.trim();
    expect(text.length).toBeGreaterThan(0);
    const half = text.slice(0, Math.max(8, Math.floor(text.length / 2)));
    expect(text.split(half).length - 1).toBe(1);
    await ctx.close();
  });
}
