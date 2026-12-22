import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Lang, type Scenario } from "./fixtureApi";

/**
 * RB-62: during the visit Viva shows her notepad. She lifts it with both hands and turns it to the screen
 * (her own clip), the summary is written on its page as it faces the screen, and the camera moves in until
 * the page can be read: what the patient told in each section, what is asked now, what was skipped, what
 * is still to come. Closing, the camera moves out and she lowers it. A tap skips the motion; reduced motion
 * shows the close-up at once. With NOTEPAD_SHOTS set, frames are saved there: the lift as a sequence (her
 * clip held at fixed times), the page at rest, and the way down, at the phone, the tablet and the portrait
 * kiosk, in Turkish and Arabic (device scale 1).
 */
const SHOTS = process.env.NOTEPAD_SHOTS;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const CLIP = "/stage/clips/notepad-show.mp4";
const SIZES = [
  { name: "phone", width: 390, height: 844 },
  { name: "tablet", width: 820, height: 1180 },
  { name: "kiosk-portrait", width: 1080, height: 1920 },
] as const;

const visit = (language: Lang = "tr"): Scenario => ({ resumeAt: "question_2", language, presentation: { host: { intro_lines: [] } }, collected: true, collectedSkipped: ["pain_score"] });

async function open(browser: Browser, scenario: Scenario, opts: { size?: { width: number; height: number }; reduced?: boolean } = {}): Promise<Page> {
  const ctx = await browser.newContext({ viewport: opts.size ?? { width: 1920, height: 1080 }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", reducedMotion: opts.reduced ? "reduce" : "no-preference" });
  const page = await ctx.newPage();
  await new FixtureApi(scenario).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-dock .sg-field, .sg-dock .sg-key").first()).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(800);
  return page;
}

const root = (page: Page) => page.locator(".stg");
const note = (page: Page) => page.locator(".sg-note");

/** Her clip held at clip time `t` (seconds), then two frames painted, so the camera and the page follow it. */
async function holdAt(page: Page, t: number) {
  await page.evaluate(
    async ({ src, t }) => {
      const v = document.querySelector<HTMLVideoElement>(`.sg-viva video[data-src="${src}"]`);
      if (!v) throw new Error("no notepad clip");
      v.pause();
      await new Promise<void>((done) => {
        v.addEventListener("seeked", () => done(), { once: true });
        v.currentTime = t;
      });
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    },
    { src: CLIP, t },
  );
}

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

test("notepad: she lifts it, the summary is written on its page, the camera moves in; closing, she lowers it", async ({ browser }) => {
  const page = await open(browser, visit());
  await page.locator(".sg-bar button").click();
  await expect(root(page)).toHaveAttribute("data-notepad", "show");
  // Her own clip plays in her figure, from the moment she stops writing.
  await expect(page.locator(`.sg-viva video[data-src="${CLIP}"].is-on`)).toBeAttached({ timeout: 5000 });
  await expect(note(page)).toHaveAttribute("data-arrived", "", { timeout: 6000 });
  await expect(note(page).getByRole("heading", { name: "Görüşme özeti" })).toBeVisible();
  // The page is as large as the reading area, and the rest of the stage has stepped back.
  const box = (await note(page).boundingBox())!;
  expect(box.width).toBeGreaterThanOrEqual(560);
  expect(box.height).toBeGreaterThan(800);
  await expect(page.locator(".sg-dock")).toBeHidden();
  await expect(page.locator(".sg-top")).toBeHidden();
  // Every section at once, one compact row each; only the section of the question on screen is asked now
  // (round 2: a skip moved the visit on to the aspirin question, so "Ağrınız" has gaps, it is not asked now).
  const rows = note(page).locator(".sg-index > li");
  await expect(rows).toHaveCount(4);
  for (const n of [0, 1, 2, 3]) await expect(rows.nth(n)).toBeInViewport();
  expect(await rows.evaluateAll((els) => els.map((el) => el.getAttribute("data-state")))).toEqual(["done", "open", "cur", "next"]);
  await expect(note(page).getByText("Şimdi soruluyor")).toHaveCount(2);
  await expect(rows.nth(2)).toContainText("Şimdi soruluyor");
  await expect(note(page).locator('[data-detail="medications"] [data-row="asking"]')).toContainText("Aspirin dozu");
  await expect(note(page).locator(".sg-prog__bar i.is-cur")).toHaveCount(1);
  // What was told (in the patient's words); what he told in the story waits to be checked, never "Sırada".
  await expect(note(page).getByText("Göğsümde baskı var, merdiven çıkınca artıyor")).toBeVisible();
  await expect(note(page).locator('[data-detail="pain"] [data-row="check"]')).toHaveCount(2);
  await expect(note(page).locator('[data-detail="pain"]')).not.toContainText("Sırada");
  await expect(note(page).locator('[data-row="skipped"]')).toContainText("Ağrı şiddeti");
  await expect(note(page).locator('[data-row="skipped"]')).toContainText("Atlandı");
  await expect(note(page).getByText(/^Sırada: /).first()).toBeAttached();
  await expect(note(page).getByText(/tamamlandı$/)).toBeVisible();
  // The close button is whole, and the tools are in reach without scrolling, below what scrolls.
  const x = (await note(page).locator(".sg-x").boundingBox())!;
  const pageTop = (await note(page).locator(".sg-note__page").boundingBox())!.y;
  expect(x.y).toBeGreaterThanOrEqual(pageTop);
  await expect(note(page).locator(".sg-tools")).toBeInViewport();
  // More below: the cue shows while there is more, and a tap on it moves on.
  await expect(note(page).locator(".sg-more")).toHaveAttribute("data-on", "");
  // The unsigned RB-62 words stay off (the setting defaults off).
  await expect(note(page).locator(".sg-gaps, .sg-tocome, .sg-then, .sg-proxy")).toHaveCount(0);
  // Her figure carries the sharper picture of the held pose while she holds it still.
  await expect(root(page)).toHaveAttribute("data-pad-hold", "");
  await note(page).locator(".sg-x").click();
  await expect(root(page)).toHaveAttribute("data-notepad", "hide");
  await expect(root(page)).not.toHaveAttribute("data-pad-hold", "");
  await expect(note(page)).toHaveCount(0, { timeout: 4000 });
  await expect(root(page)).not.toHaveAttribute("data-notepad", /.*/);
  // Her figure is hers again, and the answer tray is back.
  expect(await page.locator(".sg-viva:not(.sg-rest)").evaluate((el) => (el as HTMLElement).style.transform)).toBe("");
  await expect(page.locator(".sg-dock")).toBeVisible();
  await page.context().close();
});

test("notepad: a tap skips the lift; a tap beside the page closes it", async ({ browser }) => {
  const page = await open(browser, visit());
  await page.locator(".sg-bar button").click();
  await expect(root(page)).toHaveAttribute("data-notepad", "show");
  const at = Date.now();
  await page.getByTestId("notepad-skip").dispatchEvent("pointerdown");
  await expect(note(page)).toHaveAttribute("data-arrived", "", { timeout: 2000 });
  expect(Date.now() - at).toBeLessThan(1500);
  await page.getByTestId("notepad-skip").dispatchEvent("pointerdown");
  await expect(root(page)).toHaveAttribute("data-notepad", "hide");
  await page.getByTestId("notepad-skip").dispatchEvent("pointerdown");
  await expect(note(page)).toHaveCount(0, { timeout: 2000 });
  await page.context().close();
});

test("notepad: reduced motion shows the close-up at once, on her still, and Escape closes it", async ({ browser }) => {
  const page = await open(browser, visit(), { reduced: true });
  await page.locator(".sg-bar button").click();
  await expect(root(page)).toHaveAttribute("data-notepad", "still");
  await expect(note(page)).toHaveAttribute("data-arrived", "");
  await expect(page.locator(".sg-viva img.is-on")).toHaveAttribute("src", "/stage/viva-notepad.jpg");
  await expect(page.locator(`.sg-viva video.is-on`)).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(note(page)).toHaveCount(0);
  await expect(page.locator(".sg-dock")).toBeVisible();
  await page.context().close();
});

if (SHOTS) {
  for (const size of SIZES) {
    for (const lang of ["tr", "ar"] as const) {
      test(`notepad frames: ${size.name}, ${lang}`, async ({ browser }) => {
        test.setTimeout(120_000);
        const page = await open(browser, visit(lang), { size });
        const k = (n: string) => `${size.name}-${lang}-${n}`;
        await shot(page, k("0-before"));
        await page.locator(".sg-bar button").click();
        await expect(page.locator(`.sg-viva video[data-src="${CLIP}"].is-on`)).toBeAttached({ timeout: 5000 });
        // The lift, frame by frame (her clip's own time).
        for (const t of [2.2, 2.45, 2.7, 2.95, 3.2, 3.45, 3.7, 3.95]) {
          await holdAt(page, t);
          await shot(page, k(`1-lift-${t.toFixed(2)}`));
        }
        await expect(note(page)).toHaveAttribute("data-arrived", "");
        await page.waitForTimeout(300);
        await shot(page, k("2-open"));
        // Further down the page.
        await note(page).locator(".sg-scroll").evaluate((el) => el.scrollTo({ top: el.scrollHeight }));
        await page.waitForTimeout(250);
        await shot(page, k("3-open-end"));
        await note(page).locator(".sg-scroll").evaluate((el) => el.scrollTo({ top: 0 }));
        await note(page).locator(".sg-x").click();
        await expect(root(page)).toHaveAttribute("data-notepad", "hide");
        for (const t of [6.75, 7.05, 7.4, 7.8]) {
          await holdAt(page, t);
          await shot(page, k(`4-down-${t.toFixed(2)}`));
        }
        await page.evaluate((src) => void document.querySelector<HTMLVideoElement>(`.sg-viva video[data-src="${src}"]`)?.play(), CLIP);
        await expect(note(page)).toHaveCount(0, { timeout: 5000 });
        await page.waitForTimeout(700);
        await shot(page, k("5-after"));
        await page.context().close();
      });
    }
  }
  // The unsigned RB-62 words on (for the owner to see them in place before signing): a parent answering
  // for a child, in Turkish and Arabic, on the phone and the portrait kiosk.
  for (const size of [SIZES[0], SIZES[2]]) {
    for (const lang of ["tr", "ar"] as const) {
      test(`notepad frames: the unsigned words, a parent for a child, ${size.name}, ${lang}`, async ({ browser }) => {
        const scenario: Scenario = { ...visit(lang), presentation: { host: { intro_lines: [] }, notepad: { new_words: true } }, child: { age: 7, answerer: "parent" } };
        const page = await open(browser, scenario, { size });
        await page.locator(".sg-bar button").click();
        await page.getByTestId("notepad-skip").dispatchEvent("pointerdown");
        await expect(note(page)).toHaveAttribute("data-arrived", "", { timeout: 3000 });
        await page.waitForTimeout(400);
        await shot(page, `${size.name}-${lang}-6-words`);
        await page.context().close();
      });
    }
  }
  test("notepad frames: reduced motion, phone, tr", async ({ browser }) => {
    const page = await open(browser, visit(), { size: SIZES[0], reduced: true });
    await page.locator(".sg-bar button").click();
    await expect(note(page)).toHaveAttribute("data-arrived", "");
    await page.waitForTimeout(400);
    await shot(page, "phone-tr-reduced");
    await page.context().close();
  });
}
