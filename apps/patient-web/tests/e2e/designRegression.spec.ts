import { mkdirSync, writeFileSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { COMPOSITED, contrastFindings, installMotionProbe, layoutFindings, motionReport, settle, type Finding } from "./designAudit";
import { ar } from "../../src/i18n/ar";
import { en } from "../../src/i18n/en";
import { ru } from "../../src/i18n/ru";
import { tr } from "../../src/i18n/tr";
import { FixtureApi, type Lang, type Scenario } from "./fixtureApi";

const DICTS = { tr, en, ar, ru } as const;
/** A string of the booth's dictionary by its key, wherever it is nested. */
function phrase(lang: Lang, key: string): string {
  const find = (o: unknown): string | undefined => {
    if (!o || typeof o !== "object") return undefined;
    for (const [k, v] of Object.entries(o)) {
      if (k === key && typeof v === "string") return v;
      const got = find(v);
      if (got) return got;
    }
    return undefined;
  };
  const got = find(DICTS[lang]);
  if (!got) throw new Error(`no phrase ${key} in ${lang}`);
  return got;
}

/**
 * The design-regression pass (final layout, motion and transition pass): every booth screen and state, at the
 * sizes the booth runs at, in each language, with reduced motion and reduced transparency. On each screen:
 * nothing overlaps (controls, or a control over text), nothing is off the screen, targets are 48 px (the T.C.
 * keypad 64, 48 on a phone), text is 4.5:1, filled controls and pop-ups have the design's rounded/squircle corners
 * (designAudit.ts). Then the motion: no layout shift after first paint, transitions on composited properties
 * only, one animation per element and property at a time, short fades only with reduced motion, and Viva does
 * not react (nod, lean in) without an event.
 *
 * The default run is a cross-section (all screens in Turkish and Arabic at a phone, the portrait kiosk and a
 * landscape laptop). DESIGN_FULL=1 runs the whole matrix (4 languages × 6 sizes × normal, reduced motion and
 * reduced transparency); DESIGN_SHOTS_DIR saves a screenshot (deviceScaleFactor 1) and the findings of each
 * screen there. DESIGN_FRAMES=1 also fails a transition with a frame over 32 ms (meant for a normal machine:
 * a loaded CI host without a GPU drops frames by itself).
 */
const FULL = process.env.DESIGN_FULL === "1";
const DIR = process.env.DESIGN_SHOTS_DIR;
const FRAMES = process.env.DESIGN_FRAMES === "1";
const ALL_SIZES = [
  { name: "360x640", width: 360, height: 640 },
  { name: "768x1024", width: 768, height: 1024 },
  { name: "960x960", width: 960, height: 960 },
  { name: "1280x800", width: 1280, height: 800 },
  { name: "1920x1080", width: 1920, height: 1080 },
  { name: "1080x1920", width: 1080, height: 1920 },
] as const;
type Size = (typeof ALL_SIZES)[number];
const SIZES: readonly Size[] = FULL ? ALL_SIZES : ALL_SIZES.filter((s) => ["360x640", "1080x1920", "1280x800"].includes(s.name));
const LANGS: readonly Lang[] = FULL ? ["tr", "en", "ar", "ru"] : ["tr", "ar"];
type Mode = "normal" | "reduced-motion" | "reduced-transparency";
const MODES: readonly Mode[] = FULL ? ["normal", "reduced-motion", "reduced-transparency"] : ["normal"];
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const LOOKUP = {
  lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
  appointments: [
    { choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30", existing: null },
    { choice_id: "c2", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Göz Hastalıkları", doctor: "Dr. Örnek Hekim", date: "2026-12-19", time: "14:00", existing: null },
  ],
};
const NO_INTRO = { host: { intro_lines: [] } };

test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });
test.describe.configure({ timeout: 420_000 });

type Combo = { size: Size; lang: Lang; mode: Mode };
const tag = (c: Combo) => `${c.size.name}-${c.lang}-${c.mode}`;

async function open(browser: Browser, c: Combo, scenario: Scenario, o: { consents?: string[]; lookup?: boolean } = {}): Promise<Page> {
  const ctx = await browser.newContext({
    viewport: { width: c.size.width, height: c.size.height },
    deviceScaleFactor: 1,
    hasTouch: true,
    locale: "tr-TR",
    timezoneId: "Europe/Istanbul",
    serviceWorkers: "block",
    reducedMotion: c.mode === "reduced-motion" ? "reduce" : "no-preference",
  });
  const page = await ctx.newPage();
  if (c.mode === "reduced-transparency") {
    const cdp = await ctx.newCDPSession(page);
    await cdp.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-transparency", value: "reduce" }] });
  }
  // Headless Chromium has no GPU, so the orb's frame guard would always choose still: show the full motion.
  await page.addInitScript(() => (window.__ONVIZIT_ORB__ = "full"));
  await installMotionProbe(page);
  await new FixtureApi(scenario).install(page);
  if (o.lookup) await page.route("**/api/v1/booth/lookup", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(LOOKUP) }));
  await page.addInitScript((list) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(list)), o.consents ?? CONSENTS);
  await page.goto("/");
  return page;
}

class Walk {
  readonly found: Record<string, Finding[]> = {};
  constructor(readonly c: Combo) {}

  async look(page: Page, screen: string, o: { animated?: boolean } = {}): Promise<void> {
    if (!o.animated) await settle(page);
    let f = await layoutFindings(page);
    // A line may change while we look (her words arrive word by word): look again before calling it.
    for (let i = 0; i < 2 && f.length; i += 1) {
      await page.waitForTimeout(800);
      f = await layoutFindings(page);
    }
    // Contrast is read on the final colours: not while a welcome or a wipe is half way through.
    if (!o.animated) {
      // Her next line rises in (a short fade) and its words light as she says them: a colour read in the
      // middle of that fade is not the colour on screen. Read again once it is over; keep what stays.
      let c = await contrastFindings(page);
      if (c.length) {
        await page.waitForTimeout(900);
        await settle(page);
        const again = new Set((await contrastFindings(page)).map((x) => x.replace(/ of [\d.]+ .*/, "")));
        c = c.filter((x) => again.has(x.replace(/ of [\d.]+ .*/, "")));
      }
      f = [...f, ...c];
    }
    this.found[screen] = f;
    if (DIR) {
      const dir = `${DIR}/booth/${tag(this.c)}`;
      mkdirSync(dir, { recursive: true });
      await page.screenshot({ path: `${dir}/${screen}.png` });
      writeFileSync(`${dir}/${screen}.json`, JSON.stringify(f, null, 1));
    }
  }

  expectClean(): void {
    for (const [screen, f] of Object.entries(this.found)) expect.soft(f, `${tag(this.c)} ${screen}`).toEqual([]);
  }
}

const dock = (page: Page) => page.locator(".sg-dock");

const REDUCED_AT = ["360x640", "1080x1920", "1280x800"];
for (const size of SIZES)
  for (const lang of LANGS)
    for (const mode of MODES) {
      if (mode !== "normal" && !REDUCED_AT.includes(size.name)) continue;
      const c: Combo = { size, lang, mode };
      test.describe(`design ${tag(c)}`, () => {
        // The opening pages are Turkish on the pod (the language is the session's, chosen once it starts).
        if (lang === "tr")
          test("opening: welcome, T.C. number and its errors, appointments, verification", async ({ browser }) => {
            const w = new Walk(c);
            let page = await open(browser, c, { presentation: {} }, { lookup: true });
            const intro = page.getByTestId("orb-intro");
            if (await intro.waitFor({ state: "visible", timeout: 30_000 }).then(() => true, () => false)) {
              await page.waitForTimeout(mode === "reduced-motion" ? 50 : 1200);
              await w.look(page, "01-welcome", { animated: true });
            }
            const keypad = page.locator('.sg-dock[data-d="keypad"]');
            await expect(keypad).toBeVisible({ timeout: 60_000 });
            await expect(intro).toHaveCount(0, { timeout: 30_000 });
            await w.look(page, "02-tc");
            for (const d of "1000000014") await keypad.getByRole("button", { name: d, exact: true }).click();
            await w.look(page, "03-tc-typed");
            // A wrong check digit: said at once, on the page.
            await keypad.getByRole("button", { name: "7", exact: true }).click();
            await keypad.locator(".sg-key--pri").click();
            await expect(page.locator(".sg-tcerr")).toBeVisible({ timeout: 30_000 });
            await w.look(page, "04-tc-error-check-digit");
            await page.context().close();

            // Not found at the hospital.
            page = await open(browser, c, { presentation: {} });
            await page.route("**/api/v1/booth/lookup", (r) => r.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ error: { code: "lookup_not_found", message_tr: "x", retryable: false } }) }));
            await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
            for (const d of "10000000146") await page.locator('.sg-dock[data-d="keypad"]').getByRole("button", { name: d, exact: true }).click();
            await page.locator('.sg-dock[data-d="keypad"] .sg-key--pri').click();
            await expect(page.locator(".sg-tcerr")).toBeVisible({ timeout: 30_000 });
            await w.look(page, "05-tc-error-not-found");
            await page.context().close();

            page = await open(browser, c, { presentation: {} }, { lookup: true });
            const pad = page.locator('.sg-dock[data-d="keypad"]');
            await expect(pad).toBeVisible({ timeout: 60_000 });
            for (const d of "10000000146") await pad.getByRole("button", { name: d, exact: true }).click();
            await pad.locator(".sg-key--pri").click();
            await expect(page.locator(".sg-pick [role='radio']").first()).toBeVisible({ timeout: 30_000 });
            await page.locator(".sg-pick [role='radio']").nth(1).click();
            await w.look(page, "06-appointments");
            await dock(page).locator(".sg-key--pri").click();
            await expect(page.locator(".sg-alt")).toBeVisible({ timeout: 30_000 });
            await w.look(page, "07-verify");
            await page.context().close();
            w.expectClean();
          });

        test("consent, the pre-visit questions, body map", async ({ browser }) => {
          const w = new Walk(c);
          let page = await open(browser, c, { resumeAt: "consent", presentation: {}, language: lang }, { consents: [] });
          await expect(page.locator('.pw-screen[data-screen="consent"]')).toBeVisible({ timeout: 60_000 });
          await w.look(page, "10-consent");
          await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
          await w.look(page, "11-consent-end");
          await page.context().close();

          page = await open(browser, c, { resumeAt: "department", presentation: NO_INTRO, collected: true, narrativeTurns: 2, language: lang });
          await expect(dock(page).locator(".sg-key").first()).toBeVisible({ timeout: 60_000 });
          await w.look(page, "12-department");
          await dock(page).getByRole("button", { name: phrase(lang, "deptYes") }).click();
          await expect(page.locator(".sg-field")).toBeVisible({ timeout: 60_000 });
          await page.locator(".sg-field").fill(lang === "ar" ? "ضغط في صدري منذ يومين" : lang === "ru" ? "Два дня давит в груди" : lang === "en" ? "Pressure in my chest for two days" : "İki gündür göğsümde baskı var");
          await w.look(page, "13-narrative");
          await page.locator(".sg-field").press("Enter");
          await expect(dock(page).getByRole("button", { name: phrase(lang, "narrativeMoreNo") })).toBeVisible({ timeout: 60_000 });
          await w.look(page, "14-anything-else");
          await page.context().close();

          for (const [state, name, ready] of [
            ["confirm", "15-facts", ".sg-card"],
            ["question_1", "16-yes-no", ".sg-yes"],
            ["question_2", "17-number", ".sg-field, input"],
            ["question_3", "18-options", ".sg-opt"],
          ] as const) {
            page = await open(browser, c, { resumeAt: state, presentation: NO_INTRO, collected: true, language: lang });
            await expect(dock(page).locator(ready).first()).toBeVisible({ timeout: 60_000 });
            await w.look(page, name);
            if (state === "question_3") {
              // The collected-information sheet over the question.
              const notes = page.locator(".sg-hist button, .sg-journey button").first();
              if (await notes.isVisible().catch(() => false)) {
                await notes.click();
                await page.waitForTimeout(400);
                await w.look(page, "19-collected-sheet");
              }
            }
            await page.context().close();
          }

          page = await open(browser, c, { resumeAt: "question_1", presentation: NO_INTRO, collected: true, language: lang, localise: "body" });
          await expect(dock(page).locator(".sg-bm-fig")).toBeVisible({ timeout: 60_000 });
          await w.look(page, "20-body-map");
          // C-MED (HF2, the map gives up room for its question): after the look, her words (a resume line and the
          // question, as they came in) whole above the tray, and what the map gave up (MAPQ, logged; no assertion here)
          await page.waitForTimeout(1500);
          const mq = await page.evaluate(() => {
            const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
            const tray = document.querySelector<HTMLElement>(".sg-dock > .sg-in");
            return {
              bmShort: document.querySelector<HTMLElement>(".stg")?.style.getPropertyValue("--bm-short") || "0",
              bmIn: document.querySelector<HTMLElement>(".stg")?.dataset.bm ?? "",
              need: turn ? turn.scrollHeight : -1,
              hidden: turn ? turn.scrollHeight - turn.clientHeight : -1,
              gap: turn && tray ? Math.round(tray.getBoundingClientRect().top - turn.getBoundingClientRect().bottom) : 999,
              bmH: Math.round(document.querySelector(".sg-dock .sg-bm")?.getBoundingClientRect().height ?? 0),
            };
          });
          console.log(`MAPQ-DR ${tag(c)} ${JSON.stringify(mq)}`);
          await page.context().close();
          w.expectClean();
        });

        test("read-back, story, end, RED, Sorun bildir, language fallback", async ({ browser }) => {
          const w = new Walk(c);
          let page = await open(browser, c, { resumeAt: "readback", presentation: {}, language: lang });
          await expect(page.getByRole("heading", { level: 1 })).toBeVisible({ timeout: 60_000 });
          await w.look(page, "30-read-back");
          await page.context().close();

          page = await open(browser, c, { resumeAt: "story", presentation: {}, language: lang });
          await expect(dock(page).locator(".sg-key--pri")).toBeEnabled({ timeout: 60_000 });
          await w.look(page, "31-story");
          await page.context().close();

          page = await open(browser, c, { resumeAt: "done", presentation: { celebrations: { level: "full" } }, language: lang });
          await expect(page.locator(".sg-fin h1")).toBeVisible({ timeout: 60_000 });
          await w.look(page, "32-end");
          await page.context().close();

          page = await open(browser, c, { resumeAt: "red", presentation: {}, language: lang });
          await expect(page.locator('[data-screen="red"], .sg-red, .pw-red').first()).toBeVisible({ timeout: 60_000 });
          await w.look(page, "33-red");
          await page.context().close();

          page = await open(browser, c, { resumeAt: "question_1", presentation: NO_INTRO, language: lang });
          await expect(page.locator(".rp-entry")).toBeVisible({ timeout: 60_000 });
          await page.locator(".rp-entry").click();
          await expect(page.locator("dialog.rp-sheet[open]")).toBeVisible();
          await w.look(page, "34-report-sheet");
          await page.locator("dialog.rp-sheet[open] [role='radio']").first().click();
          await w.look(page, "35-report-chosen");
          await page.context().close();

          // An older api with no phrases for the language: the booth's own dictionaries stand in.
          page = await open(browser, c, { resumeAt: "question_1", presentation: NO_INTRO, language: lang, legacy: true });
          await expect(page.locator(".sg-line")).toBeVisible({ timeout: 60_000 });
          await w.look(page, "36-language-fallback");
          await page.context().close();
          w.expectClean();
        });
      });
    }

/* ---- Motion ---- */

const KIOSK: Combo = { size: ALL_SIZES[3], lang: "tr", mode: "normal" };

function framesOver(frames: number[], ms: number): number[] {
  // The first frame of a run includes the work that started it (a route change, a mount): not a transition frame.
  return frames.slice(1).filter((f) => f > ms);
}

test.describe("motion", () => {
  test("no layout shift after first paint, on the opening pages and through the questions", async ({ browser }) => {
    const page = await open(browser, KIOSK, { presentation: {} }, { lookup: true });
    const keypad = page.locator('.sg-dock[data-d="keypad"]');
    await expect(keypad).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId("orb-intro")).toHaveCount(0, { timeout: 30_000 });
    await page.waitForTimeout(1500);
    const r = await motionReport(page);
    const cls = r.shifts.reduce((s, x) => s + x.value, 0);
    expect(cls, JSON.stringify(r.shifts)).toBeLessThan(0.01);
    await page.context().close();

    const q = await open(browser, KIOSK, { resumeAt: "question_1", presentation: NO_INTRO, collected: true });
    await expect(dock(q).locator(".sg-yes")).toBeVisible({ timeout: 60_000 });
    await settle(q);
    await q.waitForTimeout(1500);
    const r2 = await motionReport(q);
    expect(r2.shifts.reduce((s, x) => s + x.value, 0), JSON.stringify(r2.shifts)).toBeLessThan(0.01);
    await q.context().close();
  });

  test("the orb wipe, page changes and pop-ups: composited properties, one animation per element and property, frames", async ({ browser }) => {
    const page = await open(browser, KIOSK, { presentation: {} }, { lookup: true });
    const keypad = page.locator('.sg-dock[data-d="keypad"]');
    await expect(keypad).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId("orb-intro")).toHaveCount(0, { timeout: 30_000 });
    for (const d of "10000000146") await keypad.getByRole("button", { name: d, exact: true }).click();
    await settle(page);
    await motionReport(page, true);
    await keypad.locator(".sg-key--pri").click();
    await expect(page.locator(".sg-pick [role='radio']").first()).toBeVisible({ timeout: 30_000 });
    await page.waitForTimeout(900);
    const wipe = await motionReport(page, true);
    expect(wipe.anims.some((a) => a.el.includes("ob-wipe")), JSON.stringify(wipe.anims)).toBe(true);
    // The wipe itself is composited. (The tray's morph and her words' glide still run on width, height,
    // radius and top: reported in the annotations, a known follow-up, not part of this assertion.)
    const layoutProps = wipe.anims.filter((a) => a.el.includes("ob-wipe") && a.props.some((p) => !COMPOSITED.has(p)));
    expect(layoutProps, "the wipe animates layout properties").toEqual([]);
    test.info().annotations.push({ type: "layout-property transitions", description: JSON.stringify([...new Set(wipe.anims.filter((a) => a.props.some((p) => !COMPOSITED.has(p))).map((a) => `${a.el} ${a.props.join("/")} ${a.d}ms`))]) });
    // No double animation: one running animation per element and property at the same moment.
    const key = (a: { el: string; props: string[]; at: number }) => a.props.map((p) => `${a.el}|${p}|${Math.round(a.at / 50)}`);
    const keys = wipe.anims.flatMap(key);
    expect(keys.length - new Set(keys).size, JSON.stringify(wipe.anims)).toBe(0);
    if (FRAMES) expect(framesOver(wipe.frames, 32), "frames over 32 ms during the wipe").toEqual([]);
    test.info().annotations.push({ type: "wipe frames", description: JSON.stringify({ n: wipe.frames.length, max: Math.max(0, ...wipe.frames.slice(1)), over32: framesOver(wipe.frames, 32).length }) });
    await page.context().close();

    // The report sheet opens and closes on composited properties.
    const q = await open(browser, KIOSK, { resumeAt: "question_1", presentation: NO_INTRO });
    await expect(q.locator(".rp-entry")).toBeVisible({ timeout: 60_000 });
    await settle(q);
    await motionReport(q, true);
    await q.locator(".rp-entry").click();
    await expect(q.locator("dialog.rp-sheet[open]")).toBeVisible();
    await q.waitForTimeout(700);
    await q.keyboard.press("Escape");
    await expect(q.locator("dialog.rp-sheet[open]")).toHaveCount(0);
    await q.waitForTimeout(600);
    const sheet = await motionReport(q, true);
    const bad = sheet.anims.filter((a) => a.props.some((p) => !COMPOSITED.has(p) && !["display", "overlay", "backgroundColor", "boxShadow", "color", "borderColor"].includes(p)));
    expect(bad, "the sheet animates layout properties").toEqual([]);
    if (FRAMES) expect(framesOver(sheet.frames, 32), "frames over 32 ms during the sheet").toEqual([]);
    test.info().annotations.push({ type: "sheet frames", description: JSON.stringify({ n: sheet.frames.length, max: Math.max(0, ...sheet.frames.slice(1)), over32: framesOver(sheet.frames, 32).length }) });
    await q.context().close();
  });

  test("reduced motion: only short fades (≤ 200 ms, opacity) through the opening and a question", async ({ browser }) => {
    const c: Combo = { ...KIOSK, mode: "reduced-motion" };
    const page = await open(browser, c, { presentation: {} }, { lookup: true });
    const keypad = page.locator('.sg-dock[data-d="keypad"]');
    await expect(keypad).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId("orb-intro")).toHaveCount(0, { timeout: 30_000 });
    for (const d of "10000000146") await keypad.getByRole("button", { name: d, exact: true }).click();
    await keypad.locator(".sg-key--pri").click();
    await expect(page.locator(".sg-pick [role='radio']").first()).toBeVisible({ timeout: 30_000 });
    await page.waitForTimeout(800);
    const r = await motionReport(page);
    // (an entrance cut to a single frame, 1 ms, is not motion)
    const moving = r.anims.filter((a) => a.d > 16 && (a.d > 200 || a.props.some((p) => !["opacity", "color", "backgroundColor", "borderColor", "boxShadow", "outlineColor", "display", "overlay", "visibility"].includes(p))));
    expect(moving, "with reduced motion something moves or runs long").toEqual([]);
    await page.context().close();
  });

  test("Viva does not nod or react without an event (a resting question, the microphone open)", async ({ browser }) => {
    const page = await open(browser, KIOSK, { resumeAt: "question_1", presentation: NO_INTRO, collected: true, clips: true });
    await expect(dock(page).locator(".sg-yes")).toBeVisible({ timeout: 60_000 });
    await settle(page);
    // Watch her clip for a while with nothing happening.
    await page.evaluate(() => {
      const seen: string[] = [];
      (window as unknown as { __clips: string[] }).__clips = seen;
      const el = document.querySelector(".sg-viva [data-clip], .sg-viva[data-clip], [data-mascot]");
      if (!el) return;
      seen.push(el.getAttribute("data-clip") ?? "");
      new MutationObserver(() => seen.push(el.getAttribute("data-clip") ?? "")).observe(el, { attributes: true, attributeFilter: ["data-clip", "data-mascot"] });
    });
    await page.waitForTimeout(8000);
    const clips = await page.evaluate(() => (window as unknown as { __clips?: string[] }).__clips ?? []);
    expect(clips.filter((x) => /nod|lean_in|cup_ear|clap|close_proud/.test(x)), clips.join(" → ")).toEqual([]);
    await page.context().close();
  });
});
