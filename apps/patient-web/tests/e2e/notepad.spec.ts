import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Lang, type Scenario } from "./fixtureApi";

/**
 * #440 (decision 210): during the visit Viva shows her notes. She turns her notepad to the patient (her
 * `notepad_turn` clip, one continuous camera move-in), the sharp still of the notepad (`notepad_full`) lies
 * over the clip's last frame, and the summary is written on its page: what was told in each section, what is
 * asked now, what was skipped, what is still to come. The notes fill the screen on the page colour, with no
 * video edge; the close button is there from the first frame; closing fades. A tap skips the turn; reduced
 * motion shows the page at once. (The earlier lift in her figure, `notepad_show`, stays as the fallback for a
 * manifest without the sharp clips; with them it no longer runs.) With NOTEPAD_SHOTS set, frames are saved
 * there (device scale NOTEPAD_SCALE, 1 by default).
 */
const SHOTS = process.env.NOTEPAD_SHOTS;
const SCALE = Number(process.env.NOTEPAD_SCALE ?? 1);
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const SIZES = [
  { name: "phone", width: 390, height: 844 },
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "kiosk-landscape", width: 1920, height: 1080 },
] as const;

const visit = (language: Lang = "tr"): Scenario => ({ resumeAt: "question_2", language, presentation: { host: { intro_lines: [] } }, collected: true, collectedSkipped: ["pain_score"] });

async function open(browser: Browser, scenario: Scenario, opts: { size?: { width: number; height: number }; reduced?: boolean; scale?: number } = {}): Promise<Page> {
  // (B12_FILM / B12_SIZE: the demo bundle 12 proof films the notepad at another size; unset, nothing changes)
  const film = process.env.B12_FILM;
  const forced = process.env.B12_SIZE?.split("x").map(Number);
  const viewport = forced?.length === 2 ? { width: forced[0]!, height: forced[1]! } : opts.size ? { width: opts.size.width, height: opts.size.height } : { width: 1920, height: 1080 };
  const ctx = await browser.newContext({ viewport, ...(film ? { recordVideo: { dir: film, size: viewport } } : {}), deviceScaleFactor: opts.scale ?? 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", reducedMotion: opts.reduced ? "reduce" : "no-preference" });
  const page = await ctx.newPage();
  await new FixtureApi(scenario).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-dock .sg-field, .sg-dock .sg-key").first()).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(800);
  return page;
}

const root = (page: Page) => page.locator(".stg");
const pad = (page: Page) => page.locator(".sg-turnpad");
const note = (page: Page) => page.locator(".sg-turnpad .sg-note");
/** A tap on the notepad (a press and a release in place; a drag scrolls the notes instead). */
const tap = async (page: Page) => {
  await pad(page).dispatchEvent("pointerdown");
  await pad(page).dispatchEvent("pointerup");
};

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

test("notepad: she turns it to the patient, the sharp page fills the screen with the summary on it; closing fades it", async ({ browser }) => {
  const page = await open(browser, visit());
  await page.locator(".sg-bar button").click();
  await expect(root(page)).toHaveAttribute("data-notepad", "turn");
  await expect(root(page)).toHaveAttribute("data-pad-full", "");
  // Her turn clip (the landscape one on a landscape screen), and the close button from the first frame.
  const vp = page.viewportSize()!;
  const shape = vp.width > vp.height ? "landscape" : "portrait";
  await expect(pad(page).locator("video.sg-turnpad__clip")).toHaveAttribute("src", new RegExp(`notepad-turn-${shape}\\.mp4$`));
  await expect(page.locator(".sg-note-x")).toBeVisible();
  // The clip ends (5.2 s): kit 3f.1, the camera moves on from its last frame (a zoom, never a cut) until her
  // pad fills the screen; kit 3f.2, the clip and its own last frame move as one camera, and the summary is
  // written on that frame (tests/e2e/notepadMatch.spec.ts compares the pixels).
  await expect(pad(page)).toHaveAttribute("data-phase", "zoom", { timeout: 10_000 });
  const cam = pad(page).locator(".sg-turnpad__cam");
  await expect(cam).toHaveAttribute("data-zoom", "");
  expect(await cam.evaluate((el) => getComputedStyle(el).transitionDuration)).not.toBe("0s");
  await expect(note(page)).toHaveAttribute("data-arrived", "", { timeout: 3000 });
  const z = await cam.evaluate((el) => new DOMMatrix(getComputedStyle(el).transform).a);
  expect(z).not.toBeCloseTo(1, 2);
  const still = cam.locator("img.sg-turnpad__still");
  await expect(still).toHaveAttribute("src", new RegExp(`notepad-turn-${shape}-last\\.webp$`));
  await expect(still).toHaveAttribute("data-on", "");
  // The frame as it was drawn: never stretched.
  const sb = (await still.boundingBox())!;
  expect(sb.width / sb.height).toBeCloseTo(1920 / 1080, 2);
  await expect(note(page).getByRole("heading", { name: "Görüşme özeti" })).toBeVisible();
  // The page is whole on the screen, and the rest of the screen is the page colour (no edge of a video).
  const box = (await note(page).boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.y).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(1920);
  expect(box.y + box.height).toBeLessThanOrEqual(1080);
  expect(await pad(page).evaluate((el) => getComputedStyle(el).backgroundColor)).toBe("rgb(245, 245, 243)");
  await expect(page.locator(".sg-dock")).toBeHidden();
  await expect(page.locator(".sg-top")).toBeHidden();
  // The notes (round 5's design): a line per section with its mark; what is asked now; what was skipped.
  const rows = note(page).locator(".sg-path > li");
  await expect(rows).toHaveCount(4);
  expect(await rows.evaluateAll((els) => els.map((el) => el.getAttribute("data-state")))).toEqual(["done", "open", "cur", "next"]);
  await expect(note(page).getByText("Şimdi soruluyor")).toHaveCount(1);
  await expect(note(page).locator('[data-detail="medications"] [data-row="asking"]')).toContainText("Aspirin dozu");
  await expect(note(page).getByText("Göğsümde baskı var, merdiven çıkınca artıyor")).toBeVisible();
  await expect(note(page).locator('[data-detail="pain"] [data-row="check"]').first()).toContainText("Kontrol edilecek");
  await expect(note(page).locator('[data-detail="pain"] [data-row="skipped"]')).toContainText("Atlandı");
  // Readable at arm's length: never under 16px for the patient's words, 14px for the small type.
  const sizes = await note(page).evaluate((el) => ({
    v: parseFloat(getComputedStyle(el.querySelector(".sg-it .v")!).fontSize),
    small: parseFloat(getComputedStyle(el.querySelector(".sg-it small")!).fontSize),
  }));
  expect(sizes.v).toBeGreaterThanOrEqual(16);
  expect(sizes.small).toBeGreaterThanOrEqual(14);
  // The question-page tools are not on the summary.
  await expect(page.getByRole("button", { name: "Yoruldum, burada bitirelim" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Daha yavaş konuş" })).toHaveCount(0);
  // A fix from the notes reopens its question (the way to correct stays on the notes).
  await expect(note(page).locator(".sg-it:not([disabled])").first()).toBeVisible();
  // Closing: the camera moves back out, then a short fade, and the stage is back.
  await page.locator(".sg-note-x").click();
  await expect(pad(page)).toHaveAttribute("data-phase", "closing");
  await expect(pad(page)).toHaveCount(0, { timeout: 2000 });
  await expect(root(page)).not.toHaveAttribute("data-notepad", /.*/);
  await expect(root(page)).not.toHaveAttribute("data-pad-full", /.*/);
  await expect(page.locator(".sg-dock")).toBeVisible();
  await page.context().close();
});

test("notepad: a clip that cannot load gives the page on its last frame", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await page.route("**/stage/clips/notepad-turn-*.mp4", (route) => route.abort());
  await new FixtureApi(visit()).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-dock .sg-field, .sg-dock .sg-key").first()).toBeVisible({ timeout: 30_000 });
  await page.locator(".sg-bar button").click();
  await expect(note(page)).toHaveAttribute("data-arrived", "", { timeout: 4000 });
  await expect(pad(page).locator("img.sg-turnpad__still")).toHaveAttribute("src", /notepad-turn-portrait-last\.webp$/);
  await ctx.close();
});

test("notepad: in Arabic the patient's own words read back in Arabic, right to left", async ({ browser }) => {
  const page = await open(browser, visit("ar"));
  await page.locator(".sg-bar button").click();
  await tap(page);
  await expect(note(page)).toHaveAttribute("data-arrived", "", { timeout: 5000 });
  const words = note(page).getByText("أشعر بضغط في صدري، ويزداد عندما أصعد الدرج");
  await expect(words).toBeAttached();
  expect(await words.evaluate((el) => getComputedStyle(el).direction)).toBe("rtl");
  expect(await note(page).evaluate((el) => getComputedStyle(el.querySelector(".sg-st")!).direction)).toBe("rtl");
  await expect(note(page).locator('[data-detail="pain"] [data-row="skipped"]')).toContainText("تم تخطيه");
  await page.context().close();
});

test("notepad: a tap skips the turn; a tap beside the page closes it", async ({ browser }) => {
  const page = await open(browser, visit());
  await page.locator(".sg-bar button").click();
  await expect(pad(page)).toHaveAttribute("data-phase", "turn");
  const t0 = Date.now();
  await tap(page);
  // Through the same camera move (a tap freezes her clip where it was), never a cut.
  await expect(pad(page)).toHaveAttribute("data-phase", "zoom");
  await expect(note(page)).toHaveAttribute("data-arrived", "", { timeout: 2000 });
  expect(Date.now() - t0).toBeLessThan(2000);
  // Beside the page (the top left corner of the screen): it closes.
  await page.mouse.click(4, 4);
  await expect(pad(page)).toHaveCount(0, { timeout: 2000 });
  await page.context().close();
});

test("notepad: reduced motion shows the page at once, without the clip, and Escape closes it", async ({ browser }) => {
  const page = await open(browser, visit(), { reduced: true });
  await page.locator(".sg-bar button").click();
  await expect(note(page)).toHaveAttribute("data-arrived", "");
  await expect(pad(page).locator("video")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(pad(page)).toHaveCount(0, { timeout: 2000 });
  await expect(page.locator(".sg-dock")).toBeVisible();
  await page.context().close();
});

if (SHOTS) {
  for (const size of SIZES) {
    for (const lang of ["tr", "ar"] as const) {
      test(`notepad frames: ${size.name}, ${lang}`, async ({ browser }) => {
        test.setTimeout(120_000);
        const page = await open(browser, visit(lang), { size, scale: SCALE });
        const k = (n: string) => `${size.name}-${lang}-${n}`;
        await page.locator(".sg-bar button").click();
        for (const t of [0.8, 2.6]) {
          await page.waitForTimeout(t === 0.8 ? 800 : 1800);
          await shot(page, k(`1-turn-${t.toFixed(1)}`));
        }
        // The camera move lasts about half a second: caught on the frame it starts, then midway.
        await page.waitForFunction(() => document.querySelector(".sg-turnpad")?.getAttribute("data-phase") === "zoom", undefined, { polling: "raf", timeout: 10_000 });
        await page.waitForTimeout(200);
        await shot(page, k("2-zoom-mid"));
        await expect(note(page)).toHaveAttribute("data-arrived", "", { timeout: 10_000 });
        await page.waitForTimeout(500);
        await shot(page, k("3-page"));
        await page.locator(".sg-note-x").click();
        await page.waitForTimeout(120);
        await shot(page, k("4-closing"));
        await page.context().close();
      });
    }
  }
}
