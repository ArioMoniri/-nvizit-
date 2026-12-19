import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * RB-47 (owner decision 75): who answers in a paediatric visit. The choice screen comes first; a child is
 * asked in the child's words with the decorations the server sends (playful up to 12, restrained from 13);
 * a parent sees the ordinary conversation. The booth invents nothing: every emoji and reward is in the state.
 */

const MIN_TARGET = 44;

async function open(page: Page, scenario: Scenario): Promise<FixtureApi> {
  const api = new FixtureApi(scenario);
  await api.install(page);
  await page.goto("/");
  return api;
}

/** A line of the conversation as it is on screen (the same text is also announced in a live region). */
function said(page: Page, text: string | RegExp) {
  return page.locator(".pw-bubble__text").filter({ hasText: text }).last();
}

/** Every enabled button of the answer tray is at least 44 by 44 CSS pixels. */
async function expectTargets(page: Page, scope: string): Promise<void> {
  const boxes = await page.locator(`${scope} button:not([disabled])`).evaluateAll((els) => els.map((e) => e.getBoundingClientRect()).map((r) => [r.width, r.height]));
  expect(boxes.length).toBeGreaterThan(0);
  for (const [w, h] of boxes) {
    expect(w).toBeGreaterThanOrEqual(MIN_TARGET);
    expect(h).toBeGreaterThanOrEqual(MIN_TARGET);
  }
}

test("the first step of a paediatric visit is who answers, and the choice is recorded", async ({ page }) => {
  const api = await open(page, { resumeAt: "narrative", child: { age: 8 } });
  await expect(page.getByRole("heading", { name: "Soruları kim yanıtlayacak?" })).toBeVisible();
  const parent = page.getByRole("button", { name: /Ebeveyn/ });
  const child = page.getByRole("button", { name: /Çocuk/ });
  await expect(parent).toBeVisible();
  await expect(child).toBeVisible();
  // Nothing of the conversation is on screen yet.
  await expect(page.getByRole("textbox", { name: "Mesajınız" })).toHaveCount(0);
  await expectTargets(page, ".kid-choice");
  for (const tile of [parent, child]) expect((await tile.boundingBox())!.height).toBeGreaterThanOrEqual(200);
  await expectNoAxeViolations(page, "answerer choice");
  await child.click();
  await expect.poll(() => api.posts("/answerer")).toEqual([{ answerer: "child", reason: "start" }]);
  // The opening question in the child's words (the server's text), then the conversation as usual.
  await expect(said(page, "Bugün seni buraya ne getirdi? Kendi sözlerinle anlatabilirsin.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Soruları kim yanıtlayacak?" })).toHaveCount(0);
});

test("below the minimum age there is no choice: the parent answers", async ({ page }) => {
  await open(page, { resumeAt: "narrative", child: { age: 4 } });
  await expect(page.getByRole("textbox", { name: "Mesajınız" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Soruları kim yanıtlayacak?" })).toHaveCount(0);
});

test("age 8, the child answers: child wording, the server's emoji, larger tiles, the star path", async ({ page }) => {
  const api = await open(page, { resumeAt: "question_1", child: { age: 8, answerer: "child" } });
  await expect(said(page, "Hangi kulağın ağrıyor?")).toBeVisible();
  const chat = page.locator(".pw-chat");
  await expect(chat).toHaveAttribute("data-child-mode", "playful");
  await expect(page.locator(".kid-emoji")).toHaveText("👂");
  await expect(page.locator(".kid-emoji")).toHaveAttribute("aria-hidden", "true");
  const path = page.getByRole("img", { name: /İlerleme: 5 yıldızdan \d tanesi tamam/ });
  await expect(path).toHaveAttribute("data-mode", "playful");
  const option = page.getByRole("button", { name: "Sağ kulağım" });
  expect((await option.boundingBox())!.height).toBeGreaterThanOrEqual(72);
  await expectTargets(page, ".chatx-answers");
  await expectNoAxeViolations(page, "child question, playful");
  await option.click();
  // The option's value is the pack's code, whatever the label says.
  await expect.poll(() => api.posts("/answers").at(-1)).toMatchObject({ item_id: "ear_side", value: "sag" });
  // A red-flag question: no emoji, nothing playful on it.
  await expect(said(page, /Nefes almakta zorlanıyor musun/)).toBeVisible();
  await expect(page.locator(".kid-emoji")).toHaveCount(0);
  await page.getByRole("button", { name: "Evet" }).click();
  await expect(said(page, "Her gün ya da düzenli kullandığın bir ilaç var mı?")).toBeVisible();
  // A red-flag fact was told: the next question may carry its emoji, but no reward star shows.
  await expect(page.locator(".kid-reward")).toHaveCount(0);
});

test("a reward star shows after a non-red answer, decorative only", async ({ page }) => {
  await open(page, { resumeAt: "question_1", child: { age: 8, answerer: "child" } });
  await page.getByRole("button", { name: "Sol kulağım" }).click();
  const star = page.locator(".kid-reward");
  await expect(star).toHaveCount(1);
  await expect(star).toHaveAttribute("aria-hidden", "true");
  await expect(star).toHaveCount(0, { timeout: 3000 }); // it goes away on its own
});

test("age 15: the same child wording, no emoji and no reward, only the progress cue", async ({ page }) => {
  await open(page, { resumeAt: "question_1", child: { age: 15, answerer: "child" } });
  await expect(said(page, "Hangi kulağın ağrıyor?")).toBeVisible();
  await expect(page.locator(".pw-chat")).toHaveAttribute("data-child-mode", "teen");
  await expect(page.locator(".kid-emoji")).toHaveCount(0);
  await expect(page.getByRole("img", { name: /İlerleme/ })).toHaveAttribute("data-mode", "teen");
  await expect(page.locator(".kid-path svg")).toHaveCount(0); // plain steps, no stars
  await expectTargets(page, ".chatx-answers");
  await expectNoAxeViolations(page, "child question, teen");
  await page.getByRole("button", { name: "Sağ kulağım" }).click();
  await expect(said(page, /Nefes almakta zorlanıyor musun/)).toBeVisible();
  await expect(page.locator(".kid-reward")).toHaveCount(0);
});

test("the parent answers: the parent wording and the ordinary conversation", async ({ page }) => {
  await open(page, { resumeAt: "question_1", child: { age: 8, answerer: "parent" } });
  await expect(said(page, "Çocuğunuzun hangi kulağı ağrıyor?")).toBeVisible();
  await expect(page.getByRole("button", { name: "Sağ kulağı", exact: true })).toBeVisible();
  await expect(page.locator(".pw-chat")).not.toHaveAttribute("data-child-mode", /.+/);
  await expect(page.locator(".kid-emoji, .kid-path")).toHaveCount(0);
  await expect(page.getByRole("list", { name: "İlerleme" })).toBeVisible();
  await expectNoAxeViolations(page, "parent question");
});

test("the answerer is switched from the menu and the question is asked again in the new words", async ({ page }) => {
  const api = await open(page, { resumeAt: "question_1", child: { age: 8, answerer: "child" } });
  await expect(said(page, "Hangi kulağın ağrıyor?")).toBeVisible();
  await page.getByRole("button", { name: "Diğer seçenekler" }).first().click();
  await page.getByRole("button", { name: "Ebeveyn devam etsin" }).click();
  await expect.poll(() => api.posts("/answerer")).toEqual([{ answerer: "parent", reason: "menu" }]);
  await expect(said(page, "Tamam, bundan sonra ebeveyn yanıtlıyor.")).toBeVisible();
  await expect(said(page, "Çocuğunuzun hangi kulağı ağrıyor?")).toBeVisible();
  await expect(page.locator(".pw-chat")).not.toHaveAttribute("data-child-mode", /.+/);
  await expect(page.getByRole("button", { name: "Sağ kulağı", exact: true })).toBeVisible();
});

test("reduced motion and a low-power kiosk: child mode holds still", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open(page, { resumeAt: "question_1", child: { age: 8, answerer: "child" } });
  const emoji = page.locator(".kid-emoji");
  await expect(emoji).toBeVisible();
  expect(await emoji.evaluate((el) => getComputedStyle(el).animationName)).toBe("none");
  // The same with motion allowed but the kiosk marked low power.
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.evaluate(() => window.localStorage.setItem("onvizit.low_power", "1"));
  await page.reload();
  await expect(page.locator(".pw-chat")).toHaveAttribute("data-low-power", "");
  expect(await page.locator(".kid-emoji").evaluate((el) => getComputedStyle(el).animationName)).toBe("none");
});

test("no child-mode animation repeats or flashes", async ({ page }) => {
  await open(page, { resumeAt: "question_1", child: { age: 8, answerer: "child" } });
  await expect(page.locator(".kid-emoji")).toBeVisible();
  const runs = await page.evaluate(() =>
    document
      .getAnimations()
      .filter((a) => (a as CSSAnimation).animationName?.startsWith("kid-"))
      .map((a) => a.effect?.getComputedTiming())
      .map((t) => ({ iterations: t?.iterations, duration: Number(t?.duration) })),
  );
  for (const r of runs) {
    expect(r.iterations).toBe(1);
    expect(r.duration).toBeGreaterThanOrEqual(400); // slower than three flashes a second by a wide margin
  }
});

test("playful, the questions done: she claps once in a small circle, muted, and never under reduced motion", async ({ page }) => {
  await open(page, { resumeAt: "question_3", child: { age: 8, answerer: "child", confirmWithParent: false } });
  await page.getByRole("button", { name: "Hayır" }).click();
  const moment = page.locator(".kid-celebrate");
  await expect(moment).toBeVisible();
  const clip = moment.locator(".kid-cheer video");
  await expect(clip).toHaveAttribute("src", "/child/clap.mp4");
  expect(await clip.evaluate((v) => (v as HTMLVideoElement).muted)).toBe(true);
  await expect(moment.locator(".kid-cheer")).toHaveAttribute("aria-hidden", "true");
  expect(await clip.evaluate((v) => getComputedStyle(v).mixBlendMode)).toBe("multiply");
  await expect(moment).toHaveCount(0, { timeout: 6000 }); // it goes away on its own
  // Reduced motion: the line stays, the clapping figure does not.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open(page, { resumeAt: "question_3", child: { age: 8, answerer: "child", confirmWithParent: false } });
  await page.getByRole("button", { name: "Hayır" }).click();
  await expect(page.locator(".kid-celebrate")).toBeVisible();
  await expect(page.locator(".kid-cheer")).toBeHidden();
});

test("a teenager's questions done: no clap", async ({ page }) => {
  await open(page, { resumeAt: "question_3", child: { age: 15, answerer: "child", confirmWithParent: false } });
  await page.getByRole("button", { name: "Hayır" }).click();
  await expect(page.getByRole("region", { name: /Özet/ }).or(page.locator("[data-screen=summary]")).first()).toBeVisible();
  await expect(page.locator(".kid-cheer")).toHaveCount(0);
});

test("at the end a parent checks the child's answers before the summary can be approved", async ({ page }) => {
  const api = await open(page, { resumeAt: "summary", child: { age: 8, answerer: "child" } });
  const check = page.getByRole("region", { name: "Ebeveyn kontrolü" });
  await expect(check).toBeVisible();
  await expect(check.getByRole("listitem")).toHaveCount(2);
  const approve = page.getByRole("button", { name: "Hepsi doğru, onaylıyorum" });
  await expect(approve).toBeDisabled();
  await expectNoAxeViolations(page, "parent check");
  await check.getByRole("button", { name: "Kontrol ettim, doğru" }).click();
  await expect.poll(() => api.posts("/parent-check")).toHaveLength(1);
  await expect(check).toHaveCount(0);
  await expect(approve).toBeEnabled();
});

// --- review screenshots (deviceScaleFactor 2), only when RB47_SHOTS names a folder ----------------------

const SHOTS = process.env.RB47_SHOTS;

async function capture(browser: Browser, name: string, scenario: Scenario, ready: (page: Page) => Promise<void>): Promise<void> {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2, locale: "tr-TR", timezoneId: "Europe/Istanbul", hasTouch: true, serviceWorkers: "block" });
  const page = await context.newPage();
  await open(page, scenario);
  await ready(page);
  await page.waitForTimeout(900);
  mkdirSync(SHOTS!, { recursive: true });
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
  await context.close();
}

test("review screenshots", async ({ browser }) => {
  test.skip(!SHOTS, "set RB47_SHOTS to a folder to write the review screenshots");
  await capture(browser, "01-choice", { resumeAt: "narrative", child: { age: 8 } }, (p) => expect(p.getByRole("heading", { name: "Soruları kim yanıtlayacak?" })).toBeVisible({ timeout: 15_000 }));
  await capture(browser, "02-child-age8", { resumeAt: "question_1", child: { age: 8, answerer: "child" } }, (p) => expect(p.locator(".kid-emoji")).toBeVisible({ timeout: 15_000 }));
  await capture(browser, "03-child-age15", { resumeAt: "question_1", child: { age: 15, answerer: "child" } }, (p) => expect(p.getByRole("button", { name: "Sağ kulağım" })).toBeVisible({ timeout: 15_000 }));
  await capture(browser, "04-parent", { resumeAt: "question_1", child: { age: 8, answerer: "parent" } }, (p) => expect(p.getByRole("button", { name: "Sağ kulağı", exact: true })).toBeVisible({ timeout: 15_000 }));
  await capture(browser, "05-child-age8-redflag", { resumeAt: "question_2", child: { age: 8, answerer: "child" } }, (p) => expect(p.getByRole("button", { name: "Evet" })).toBeVisible({ timeout: 15_000 }));
  await capture(browser, "07-cheer-clap", { resumeAt: "question_3", child: { age: 8, answerer: "child", confirmWithParent: false } }, async (p) => {
    await p.getByRole("button", { name: "Hayır" }).click();
    await expect(p.locator(".kid-cheer video")).toBeVisible({ timeout: 15_000 });
    await p.waitForTimeout(1200); // her hands come together about a second in
  });
  await capture(browser, "06-parent-check", { resumeAt: "summary", child: { age: 8, answerer: "child" } }, (p) => expect(p.getByRole("region", { name: "Ebeveyn kontrolü" })).toBeVisible({ timeout: 15_000 }));
});
