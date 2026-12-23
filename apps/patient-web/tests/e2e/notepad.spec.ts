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
 * kiosk, in Turkish and Arabic (device scale NOTEPAD_SCALE, 1 by default; NOTEPAD_SIZES picks sizes by
 * name, NOTEPAD_VIDEO also records a few seconds of the lift as WebM there).
 */
const SHOTS = process.env.NOTEPAD_SHOTS;
const SCALE = Number(process.env.NOTEPAD_SCALE ?? 1);
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const CLIP = "/stage/clips/notepad-show.mp4";
const SIZES = [
  { name: "phone", width: 390, height: 844 },
  { name: "tablet", width: 820, height: 1180 },
  { name: "kiosk-portrait", width: 1080, height: 1920 },
] as const;

const visit = (language: Lang = "tr"): Scenario => ({ resumeAt: "question_2", language, presentation: { host: { intro_lines: [] } }, collected: true, collectedSkipped: ["pain_score"] });

async function open(browser: Browser, scenario: Scenario, opts: { size?: { width: number; height: number }; reduced?: boolean; scale?: number; video?: string } = {}): Promise<Page> {
  const viewport = opts.size ? { width: opts.size.width, height: opts.size.height } : { width: 1920, height: 1080 };
  const ctx = await browser.newContext({ viewport, deviceScaleFactor: opts.scale ?? 1, ...(opts.video ? { recordVideo: { dir: opts.video, size: viewport } } : {}), hasTouch: true, locale: "tr-TR", serviceWorkers: "block", reducedMotion: opts.reduced ? "reduce" : "no-preference" });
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
  // Round 3: her face stays in the picture over the notepad, and the clip is never enlarged past its cap
  // (1.35 times its own resolution, 2.4 on a large screen where the sharper held pose lies over her); the
  // rest of the stage has stepped back.
  const fig = (await page.locator(".sg-viva:not(.sg-rest)").evaluate((el) => {
    const r = el.getBoundingClientRect();
    return { y: r.y, s: r.width };
  }))!;
  expect(fig.s).toBeLessThanOrEqual(2.4 * 1440 + 1);
  expect(fig.y + 0.3 * fig.s).toBeGreaterThan(0);
  // #440: arrived, her notes are the whole page (inside its margin), over the stage's page colour.
  await expect(note(page)).toHaveAttribute("data-full", "");
  await expect(root(page)).toHaveAttribute("data-pad-full", "");
  await expect.poll(async () => (await note(page).boundingBox())!.height).toBeGreaterThan(1080 * 0.9);
  await expect(page.locator(".sg-dock")).toBeHidden();
  await expect(page.locator(".sg-top")).toBeHidden();
  // Round 5, the earlier sheet's design: the journey, a line per section with its mark; only the section of
  // the question on screen is asked now (round 2: a skip moved the visit on to the aspirin question, so
  // "Ağrınız" has gaps, it is not asked now); a section still to come is a grey line with no notes.
  const rows = note(page).locator(".sg-path > li");
  await expect(rows).toHaveCount(4);
  expect(await rows.evaluateAll((els) => els.map((el) => el.getAttribute("data-state")))).toEqual(["done", "open", "cur", "next"]);
  await expect(rows.nth(0).locator(".sg-st")).toBeInViewport();
  await expect(note(page).getByText("Şimdi soruluyor")).toHaveCount(1);
  await expect(note(page).locator('[data-detail="medications"] [data-row="asking"]')).toContainText("Aspirin dozu");
  await expect(note(page).locator('[data-detail="medications"] [data-row="asking"]')).toContainText("Şimdi soruluyor");
  await expect(rows.nth(3).locator(".sg-st")).toBeDisabled();
  // Under the first section still to come, what it will ask.
  await expect(rows.nth(3).locator(".sg-items li")).toHaveCount(0);
  // The notes she took: the label small, the patient's own words large; what he told in the story waits to
  // be checked, and what was skipped is named, in the signed status words, under its own section.
  await expect(note(page).getByText("Göğsümde baskı var, merdiven çıkınca artıyor")).toBeVisible();
  await expect(note(page).locator('[data-detail="pain"] [data-row="check"]')).toHaveCount(2);
  await expect(note(page).locator('[data-detail="pain"] [data-row="check"]').first()).toContainText("Kontrol edilecek");
  await expect(note(page).locator('[data-detail="pain"]')).not.toContainText("Sırada");
  await expect(note(page).locator('[data-detail="pain"] [data-row="skipped"]')).toContainText("Ağrı şiddeti");
  await expect(note(page).locator('[data-detail="pain"] [data-row="skipped"]')).toContainText("Atlandı");
  // What comes next in a section reached ("Sırada: …", small and grey).
  await expect(note(page).locator(".sg-items .sg-miss", { hasText: /^Sırada: / }).first()).toBeAttached();
  // Nothing of the round-3 layout is left (no bar, no index, no box, no count).
  await expect(note(page).locator(".sg-prog, .sg-index, .sg-gaps, .sg-gapchip, .sg-answers, .sg-part")).toHaveCount(0);
  // Readable at arm's length: never under 16px for the patient's words, 14px for the small type.
  const sizes = await note(page).evaluate((el) => ({
    v: parseFloat(getComputedStyle(el.querySelector(".sg-it .v")!).fontSize),
    small: parseFloat(getComputedStyle(el.querySelector(".sg-it small")!).fontSize),
  }));
  expect(sizes.v).toBeGreaterThanOrEqual(16);
  expect(sizes.small).toBeGreaterThanOrEqual(14);
  // #440: the close button stands outside the page, whole and in view; the question-page tools are not here.
  await expect(page.locator(".sg-note-x")).toBeInViewport();
  await expect(page.locator(".sg-note-tools")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Yoruldum, burada bitirelim" })).toHaveCount(0);
  // The way on is a round button in a row of its own under what scrolls; it moves on a line at a time.
  const more = note(page).locator(".sg-more");
  await expect(more).toHaveAttribute("data-on", "");
  await expect(more).toHaveAccessibleName("Devam");
  const scrollBox = (await note(page).locator(".sg-scroll").boundingBox())!;
  expect((await more.boundingBox())!.y).toBeGreaterThanOrEqual(scrollBox.y + scrollBox.height - 1);
  const top0 = await note(page).locator(".sg-scroll").evaluate((el) => el.scrollTop);
  await more.click();
  await expect.poll(() => note(page).locator(".sg-scroll").evaluate((el) => el.scrollTop)).toBeGreaterThan(top0);
  // Where the scroll comes to rest, no line is cut at the top edge (the scroller moves a straddling line
  // down whole with a smooth scroll of its own: wait for it to come to rest, however long a busy machine takes).
  await note(page).locator(".sg-scroll").evaluate((el) => el.scrollTo({ top: Math.round(el.scrollHeight / 3) }));
  const cut = () =>
    note(page)
      .locator(".sg-scroll")
      .evaluate(async (el) => {
        // At rest: the same scroll position over two frames.
        for (let y = -1; y !== el.scrollTop; ) {
          y = el.scrollTop;
          await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
        }
        const top = el.getBoundingClientRect().top;
        if (el.scrollHeight - el.scrollTop - el.clientHeight <= 2) return [];
        return [...el.querySelectorAll<HTMLElement>(".sg-path > li > .sg-st, .sg-items li, .sg-items .sg-miss")]
          .filter((li) => {
            const r = li.getBoundingClientRect();
            return r.top < top - 1 && r.bottom > top + 1;
          })
          .map((li) => `${li.textContent} at ${(li.getBoundingClientRect().top - top).toFixed(1)} (scroll ${el.scrollTop} of ${el.scrollHeight - el.clientHeight})`);
      });
  await expect.poll(cut, { timeout: 5000, intervals: [400, 400, 800] }).toEqual([]);
  // A tap on a section's name folds its notes away and back.
  await note(page).locator(".sg-scroll").evaluate((el) => el.scrollTo({ top: 0 }));
  await page.waitForTimeout(500);
  await rows.nth(0).locator(".sg-st").click();
  await expect(rows.nth(0).locator(".sg-items")).toHaveCount(0);
  await rows.nth(0).locator(".sg-st").click();
  await expect(rows.nth(0).locator(".sg-items")).toHaveCount(1);
  // The unsigned RB-62 words stay off (the setting defaults off).
  await expect(note(page).locator(".sg-then, .sg-proxy")).toHaveCount(0);
  // Her figure carries the sharper picture of the held pose while she holds it still.
  await expect(root(page)).toHaveAttribute("data-pad-hold", "");
  await page.locator(".sg-note-x").click();
  await expect(root(page)).toHaveAttribute("data-notepad", "hide");
  await expect(root(page)).not.toHaveAttribute("data-pad-hold", "");
  await expect(note(page)).toHaveCount(0, { timeout: 4000 });
  await expect(root(page)).not.toHaveAttribute("data-notepad", /.*/);
  // Her figure is hers again, and the answer tray is back.
  expect(await page.locator(".sg-viva:not(.sg-rest)").evaluate((el) => (el as HTMLElement).style.transform)).toBe("");
  await expect(page.locator(".sg-dock")).toBeVisible();
  // The capsule names the section asked now, as the notepad did (round 3: it said "Ağrınız" over the aspirin question).
  await expect(page.locator(".sg-bar [data-station='current'] .nm")).toHaveText("İlaçlarınız ve alerjileriniz");
  await page.context().close();
});

test("notepad: nothing is written on her while her notepad clip is not the picture; a clip that never comes gives her still", async ({ browser }) => {
  // A slow clip: the sheet waits (never over the writing pose), then comes on the raised notepad, or on her
  // still once the clip is too late.
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const slow = await ctx.newPage();
  await slow.route(`**${CLIP}`, async (route) => {
    await new Promise((r) => setTimeout(r, 2500));
    await route.continue().catch(() => undefined);
  });
  await new FixtureApi(visit()).install(slow);
  await slow.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await slow.goto("/");
  await expect(slow.locator(".sg-dock .sg-field, .sg-dock .sg-key").first()).toBeVisible({ timeout: 30_000 });
  await slow.locator(".sg-bar button").click();
  await slow.getByTestId("notepad-skip").dispatchEvent("pointerdown");
  for (let i = 0; i < 16; i += 1) {
    const s = await slow.evaluate((src) => {
      const v = document.querySelector<HTMLVideoElement>(`.sg-viva:not(.sg-rest) video[data-src="${src}"]`);
      const img = document.querySelector<HTMLImageElement>(".sg-viva:not(.sg-rest) img.is-on");
      const on = (!!v && v.classList.contains("is-on") && !v.classList.contains("is-under")) || img?.getAttribute("src") === "/stage/viva-notepad.jpg";
      const el = document.querySelector(".sg-note");
      return { on, ink: el ? Number(getComputedStyle(el).opacity) : 0, dbg: `${document.querySelector(".stg")?.getAttribute("data-notepad")} v=${v?.className}/${v?.readyState} img=${img?.getAttribute("src")} vids=${[...document.querySelectorAll(".sg-viva video")].map((x) => (x as HTMLVideoElement).dataset.src + ":" + x.className).join(",")}` };
    }, CLIP);
    if (!s.on) expect(s.ink, s.dbg).toBe(0);
    await slow.waitForTimeout(200);
  }
  await expect(note(slow)).toHaveAttribute("data-arrived", "", { timeout: 8000 });
  await ctx.close();
  // A clip that cannot load: her still of the held pose, and the page on it.
  const broken = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await broken.newPage();
  await page.route(`**${CLIP}`, (route) => route.abort());
  await new FixtureApi(visit()).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-dock .sg-field, .sg-dock .sg-key").first()).toBeVisible({ timeout: 30_000 });
  await page.locator(".sg-bar button").click();
  await expect(root(page)).toHaveAttribute("data-notepad", "still", { timeout: 6000 });
  await expect(note(page)).toHaveAttribute("data-arrived", "", { timeout: 4000 });
  await expect(page.locator(".sg-viva img.is-on")).toHaveAttribute("src", "/stage/viva-notepad.jpg");
  await broken.close();
});

test("notepad: in Arabic the patient's own words read back in Arabic, right to left", async ({ browser }) => {
  const page = await open(browser, visit("ar"));
  await page.locator(".sg-bar button").click();
  await page.getByTestId("notepad-skip").dispatchEvent("pointerdown");
  await expect(note(page)).toHaveAttribute("data-arrived", "", { timeout: 5000 });
  const words = note(page).getByText("أشعر بضغط في صدري، ويزداد عندما أصعد الدرج");
  await expect(words).toBeAttached();
  expect(await words.evaluate((el) => getComputedStyle(el).direction)).toBe("rtl");
  expect(await note(page).evaluate((el) => getComputedStyle(el.querySelector(".sg-st")!).direction)).toBe("rtl");
  await expect(note(page).locator('[data-detail="pain"] [data-row="skipped"]')).toContainText("تم تخطيه");
  await page.context().close();
});

test("notepad: a tap skips the lift; a tap beside the page closes it", async ({ browser }) => {
  const page = await open(browser, visit());
  await page.locator(".sg-bar button").click();
  await expect(root(page)).toHaveAttribute("data-notepad", "show");
  // The tap and the arrival timed in the page (its own clock, not the test runner's round trips).
  const ms = await page.evaluate(
    () =>
      new Promise<number>((done, fail) => {
        const pad = document.querySelector(".sg-note");
        if (!pad) return fail(new Error("no notepad"));
        const t0 = performance.now();
        const mo = new MutationObserver(() => {
          if (!pad.hasAttribute("data-arrived")) return;
          mo.disconnect();
          done(performance.now() - t0);
        });
        mo.observe(pad, { attributes: true, attributeFilter: ["data-arrived"] });
        document.querySelector('[data-testid="notepad-skip"]')!.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
        window.setTimeout(() => fail(new Error("not arrived")), 4000);
      }),
  );
  expect(ms).toBeLessThan(1500);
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
  const picked = (process.env.NOTEPAD_SIZES ?? "").split(",").filter(Boolean);
  const runs = (process.env.NOTEPAD_RUNS ?? "phone:tr,phone:ar,tablet:tr,tablet:ar,kiosk-portrait:tr,kiosk-portrait:ar").split(",").map((r) => r.split(":") as [string, Lang]);
  for (const [name, lang] of runs) {
    const size = SIZES.find((z) => z.name === name);
    if (!size || (picked.length && !picked.includes(name))) continue;
    test(`notepad frames: ${size.name}, ${lang}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const page = await open(browser, visit(lang), { size, scale: SCALE });
      const k = (n: string) => `${size.name}-${lang}-${n}`;
      await shot(page, k("0-before"));
      await page.locator(".sg-bar button").click();
      await expect(page.locator(`.sg-viva video[data-src="${CLIP}"].is-on`)).toBeAttached({ timeout: 5000 });
      // The lift, frame by frame (her clip's own time).
      for (const t of [2.2, 2.7, 3.2, 3.45, 3.7, 3.95]) {
        await holdAt(page, t);
        await shot(page, k(`1-lift-${t.toFixed(2)}`));
      }
      await expect(note(page)).toHaveAttribute("data-arrived", "");
      await page.waitForTimeout(300);
      await shot(page, k("2-open"));
      // On (the round button under what scrolls), twice, then to the end.
      await note(page).locator(".sg-more").click();
      await page.waitForTimeout(700);
      await shot(page, k("3-open-on"));
      await note(page).locator(".sg-more").click();
      await page.waitForTimeout(700);
      await shot(page, k("3-open-on2"));
      await note(page).locator(".sg-scroll").evaluate((el) => el.scrollTo({ top: el.scrollHeight }));
      await page.waitForTimeout(500);
      await shot(page, k("3-open-end"));
      await note(page).locator(".sg-scroll").evaluate((el) => el.scrollTo({ top: 0 }));
      await page.locator(".sg-note-x").click();
      await expect(root(page)).toHaveAttribute("data-notepad", "hide");
      for (const t of [6.75, 7.4]) {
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
  if (process.env.NOTEPAD_VIDEO) {
    test("notepad video: phone, tr, the lift and the notes in real time", async ({ browser }) => {
      test.setTimeout(60_000);
      const page = await open(browser, visit("tr"), { size: SIZES[0], video: SHOTS });
      await page.waitForTimeout(600);
      await page.locator(".sg-bar button").click();
      await expect(note(page)).toHaveAttribute("data-arrived", "", { timeout: 8000 });
      await page.waitForTimeout(1200);
      await note(page).locator(".sg-more").click();
      await page.waitForTimeout(1300);
      await page.context().close();
    });
  }
  // The unsigned RB-62 words on (for the owner to see them in place before signing): a parent answering
  // for a child, in Turkish and Arabic, on the phone and the portrait kiosk.
  for (const size of [SIZES[0], SIZES[2]]) {
    if (picked.length && !picked.includes("words")) continue;
    for (const lang of ["tr", "ar"] as const) {
      test(`notepad frames: the unsigned words, a parent for a child, ${size.name}, ${lang}`, async ({ browser }) => {
        const scenario: Scenario = { ...visit(lang), presentation: { host: { intro_lines: [] }, notepad: { new_words: true } }, child: { age: 7, answerer: "parent" } };
        const page = await open(browser, scenario, { size, scale: SCALE });
        await page.locator(".sg-bar button").click();
        // A tap at once: the page is written only once her notepad clip is the picture (round 3: the sheet
        // showed over her writing pose).
        await page.getByTestId("notepad-skip").dispatchEvent("pointerdown");
        await expect(note(page)).toHaveAttribute("data-arrived", "", { timeout: 5000 });
        await expect(page.locator(`.sg-viva video[data-src="${CLIP}"].is-on`)).toBeAttached();
        await page.waitForTimeout(400);
        await shot(page, `${size.name}-${lang}-6-words`);
        // The way on keeps its own row: it never covers the last line.
        const more = (await note(page).locator(".sg-more").boundingBox())!;
        const scroll = (await note(page).locator(".sg-scroll").boundingBox())!;
        expect(more.y).toBeGreaterThanOrEqual(scroll.y + scroll.height - 1);
        await note(page).locator(".sg-more").click();
        await page.waitForTimeout(700);
        await shot(page, `${size.name}-${lang}-6-words-on`);
        await page.context().close();
      });
    }
  }
  test("notepad frames: reduced motion, phone, tr", async ({ browser }) => {
    test.skip(picked.length > 0 && !picked.includes("reduced"));
    const page = await open(browser, visit(), { size: SIZES[0], reduced: true, scale: SCALE });
    await page.locator(".sg-bar button").click();
    await expect(note(page)).toHaveAttribute("data-arrived", "");
    await page.waitForTimeout(400);
    await shot(page, "phone-tr-reduced");
    await page.context().close();
  });
}
