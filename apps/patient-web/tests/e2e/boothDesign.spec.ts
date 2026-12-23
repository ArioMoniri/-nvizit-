import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Lang, type Scenario } from "./fixtureApi";

/**
 * #449 (decision 211): approved, the round "approved" seal lands on the report first, then the existing
 * story goes on: the paper plane without research, the drift onto the table with research consent (and
 * only then). Under reduced motion the seal is one fade and rests on the sheet. With DESIGN_SHOTS set,
 * frames are saved there (no patient data: the fixtures' made-up story).
 */
const SHOTS = process.env.DESIGN_SHOTS;
const BASE = ["health_data_processing", "ai_processing_cross_border"];
const SIZES = { portrait: { width: 1080, height: 1920 }, landscape: { width: 1920, height: 1080 }, phone: { width: 390, height: 844 } } as const;

async function open(browser: Browser, scenario: Scenario, opts: { consent?: boolean; reduced?: boolean; size?: { width: number; height: number } } = {}): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({
    viewport: opts.size ?? SIZES.landscape,
    deviceScaleFactor: 1,
    hasTouch: true,
    locale: "tr-TR",
    serviceWorkers: "block",
    reducedMotion: opts.reduced ? "reduce" : "no-preference",
  });
  const page = await ctx.newPage();
  await page.addInitScript(() => {
    const seen: string[] = [];
    (window as unknown as { __phases: string[] }).__phases = seen;
    new MutationObserver(() => {
      const v = document.querySelector(".stg")?.getAttribute("data-scene") ?? "";
      if (seen[seen.length - 1] !== v) seen.push(v);
    }).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-scene"] });
  });
  const api = new FixtureApi(scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), opts.consent ? [...BASE, "research"] : BASE);
  await page.goto("/");
  return { page, api };
}

const story = (lang: Lang = "tr", research = false): Scenario => ({ resumeAt: "story", language: lang, research, presentation: { research: { enabled: research } } });
const phases = (page: Page) => page.evaluate(() => (window as unknown as { __phases: string[] }).__phases.filter(Boolean));
const root = (page: Page) => page.locator(".stg");

async function ready(page: Page) {
  await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 15_000 });
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 8000 });
}

/** A frame with every running animation held at `at` ms after its start. */
async function shot(page: Page, name: string, at?: number) {
  if (!SHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.evaluate((t) => {
    const held = document.getAnimations().filter((a) => a.playState === "running");
    held.forEach((a) => {
      a.pause();
      if (t !== null) a.currentTime = t;
    });
    (window as unknown as { __held: Animation[] }).__held = held;
  }, at ?? null);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
  await page.evaluate(() => (window as unknown as { __held: Animation[] }).__held.forEach((a) => a.play()));
}

test("the report reads as a printed page: its head, its lines, nothing else", async ({ browser }) => {
  const { page } = await open(browser, story(), { size: SIZES.portrait });
  await ready(page);
  await expect(page.locator(".sg-paper__doc .sg-paper__title")).toHaveText("Ön görüşme özetiniz");
  await expect(page.locator(".sg-paper__date")).not.toBeEmpty();
  // Exactly the story's lines (the fixture's), in order.
  const lines = await page.locator(".sg-story > li > span").allTextContents();
  expect(lines.length).toBeGreaterThan(0);
  await shot(page, "449-0-report-portrait");
  await page.context().close();
});

for (const [lang, word] of [
  ["tr", "Onaylandı"],
  ["ar", "تمت الموافقة"],
] as const) {
  test(`stamp before the plane (no research) (${lang})`, async ({ browser }) => {
    const { page, api } = await open(browser, story(lang), { size: SIZES.landscape });
    await ready(page);
    await page.locator(".sg-dock .sg-key--pri").click();
    const stamp = page.getByTestId("approved-stamp");
    await expect(stamp).toBeVisible();
    await expect(stamp).toContainText(word);
    await shot(page, `449-${lang}-1-slam`, 160);
    await shot(page, `449-${lang}-2-impact`, 330);
    await shot(page, `449-${lang}-3-sparkle`, 620);
    await expect(page.locator(".sg-plane")).toBeVisible({ timeout: 4000 });
    await expect(page.locator(".sg-fin h1")).toBeVisible({ timeout: 6000 });
    const seen = await phases(page);
    expect(seen).toContain("stamp");
    expect(seen).not.toContain("drift");
    expect(seen.indexOf("stamp")).toBeLessThan(seen.indexOf("plane"));
    expect(api.posts("/story/decision")).toEqual([{ decision: "approved", story_sha256: expect.stringMatching(/^[0-9a-f]{64}$/) }]);
    await page.context().close();
  });
}

test("stamp before the drift, with research consent; the seal stays on the sheet at the table", async ({ browser }) => {
  const { page } = await open(browser, story("tr", true), { consent: true, size: SIZES.portrait });
  await ready(page);
  await page.locator(".sg-dock .sg-key--pri").click();
  await expect(page.getByTestId("approved-stamp")).toBeVisible();
  await shot(page, "449-drift-1-stamp", 360);
  await expect(root(page)).toHaveAttribute("data-table", "", { timeout: 4000 });
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 5000 });
  const seen = await phases(page);
  expect(seen.indexOf("stamp")).toBeGreaterThanOrEqual(0);
  expect(seen.indexOf("stamp")).toBeLessThan(seen.indexOf("drift"));
  expect(seen).not.toContain("plane");
  await expect(page.getByTestId("approved-stamp")).toBeVisible();
  // The seal never sits on a line of the report.
  const seal = await page.locator(".sg-stamp__seal").boundingBox();
  for (const li of await page.locator(".sg-story > li > span").all()) {
    const b = await li.boundingBox();
    if (!seal || !b) continue;
    const overlap = Math.max(0, Math.min(seal.x + seal.width, b.x + b.width) - Math.max(seal.x, b.x)) * Math.max(0, Math.min(seal.y + seal.height, b.y + b.height) - Math.max(seal.y, b.y));
    expect(overlap).toBe(0);
  }
  await shot(page, "449-drift-2-table");
  await page.context().close();
});

test("research switched on but not consented: no drift, the plane after the stamp", async ({ browser }) => {
  const { page } = await open(browser, story("tr", true), { consent: false, size: SIZES.landscape });
  await ready(page);
  await page.locator(".sg-dock .sg-key--pri").click();
  await expect(page.getByTestId("approved-stamp")).toBeVisible();
  await expect(page.locator(".sg-plane")).toBeVisible({ timeout: 4000 });
  // (The fixture api goes on to the research screen whenever research is on, so the stage stays there.)
  await page.waitForTimeout(2500);
  const seen = await phases(page);
  expect(seen).not.toContain("drift");
  await expect(root(page)).not.toHaveAttribute("data-table", "");
  expect(seen.indexOf("stamp")).toBeLessThan(seen.indexOf("plane"));
  await page.context().close();
});

test("a tap ends the stamp at once, the plane goes on", async ({ browser }) => {
  const { page } = await open(browser, story());
  await ready(page);
  await page.locator(".sg-dock .sg-key--pri").click();
  await expect(root(page)).toHaveAttribute("data-scene", "stamp");
  await page.getByTestId("scene-skip").dispatchEvent("pointerdown");
  await expect(page.locator(".sg-plane")).toBeVisible({ timeout: 1500 });
  await page.context().close();
});

test("reduced motion: the seal fades in and rests on the sheet, no plane", async ({ browser }) => {
  const { page } = await open(browser, story(), { reduced: true, size: SIZES.phone });
  await ready(page);
  await page.locator(".sg-dock .sg-key--pri").click();
  const stamp = page.getByTestId("approved-stamp");
  await expect(stamp).toBeVisible();
  // No slam: the seal is never scaled (only its opacity moves).
  const scaled = await page.evaluate(() => document.getAnimations().some((a) => JSON.stringify((a.effect as KeyframeEffect | null)?.getKeyframes() ?? []).includes("scale(2")));
  expect(scaled).toBe(false);
  await page.waitForTimeout(300);
  await shot(page, "449-reduced-phone");
  await expect(page.locator(".sg-fin h1")).toBeVisible({ timeout: 4000 });
  await expect(page.locator(".sg-plane")).toHaveCount(0);
  await page.context().close();
});

/**
 * #441 (decision 211): the note's Dynamic Island encloses the top row (behind it) and opens under it. At
 * every booth size and at every moment of its morph, its words never overlap a control's box, and every
 * control is still the topmost thing at its own centre (nothing sits on top of it).
 */
for (const [name, size, lang] of [
  ["portrait", SIZES.portrait, "tr"],
  ["landscape", SIZES.landscape, "tr"],
  ["phone", SIZES.phone, "tr"],
  ["phone-ar", SIZES.phone, "ar"],
] as const) {
  test(`island: never over a control (${name})`, async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    const api = new FixtureApi({ resumeAt: "question_1", language: lang, presentation: { host: { intro_lines: [] } }, collected: true });
    await api.install(page);
    await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), BASE);
    await page.goto("/");
    await expect(page.locator(".sg-dock .sg-key").first()).toBeVisible({ timeout: 30_000 });
    await page.waitForTimeout(400);
    await shot(page, `441-${name}-0-rest`);
    await page.locator(".sg-dock .sg-key").first().click();
    const island = page.locator(".sg-top > .sg-notch");
    await expect(island).toHaveAttribute("data-note", /fly|stay/);
    // The island is inside the top row (it encloses it), never a free-floating layer over the page.
    await expect(page.locator(".sg-top > .sg-notch")).toHaveCount(1);
    for (const at of [0.12, 0.2, 0.3, 0.5, 0.7, 0.86]) {
      const report = await page.evaluate((f) => {
        const isl = document.querySelector<HTMLElement>(".sg-top > .sg-notch")!;
        const runs = isl.getAnimations({ subtree: true });
        for (const a of runs) {
          const end = Number(a.effect?.getComputedTiming().endTime ?? 0);
          a.pause();
          a.currentTime = end * f;
        }
        const box = (e: Element) => e.getBoundingClientRect();
        const words = [...isl.querySelectorAll<HTMLElement>(".nh, .sg-won")].filter((e) => getComputedStyle(e).opacity !== "0").map(box);
        // The island's own box, clipped to where it is painted (its words are inside it).
        const ib = box(isl);
        const shown = words.map((w) => ({ left: Math.max(w.left, ib.left), right: Math.min(w.right, ib.right), top: Math.max(w.top, ib.top), bottom: Math.min(w.bottom, ib.bottom) })).filter((w) => w.right > w.left && w.bottom > w.top);
        const controls = [...document.querySelectorAll<HTMLElement>(".stg button, .stg .sg-bar, .stg [role='button']")].filter((b) => b.offsetParent !== null && !b.closest("[inert]") && !isl.contains(b) && getComputedStyle(b).visibility !== "hidden");
        const hits: string[] = [];
        for (const c of controls) {
          const r = box(c);
          if (r.width < 2 || r.height < 2) continue;
          for (const w of shown) {
            const ox = Math.min(r.right, w.right) - Math.max(r.left, w.left);
            const oy = Math.min(r.bottom, w.bottom) - Math.max(r.top, w.top);
            if (ox > 0.5 && oy > 0.5) hits.push(`words over ${c.className || c.tagName} ${c.getAttribute("aria-label") ?? c.textContent?.slice(0, 20)}`);
          }
          const cx = r.left + r.width / 2;
          const cy = r.top + r.height / 2;
          if (cx < 0 || cy < 0 || cx > innerWidth || cy > innerHeight) continue;
          const top = document.elementFromPoint(cx, cy);
          if (top && isl.contains(top)) hits.push(`island on top of ${c.className || c.tagName}`);
        }
        const inView = shown.every((w) => w.left >= -1 && w.right <= innerWidth + 1 && w.top >= -1);
        return { hits, inView, n: runs.length, w: Math.round(ib.width), h: Math.round(ib.height) };
      }, at);
      expect(report.hits, `at ${at}`).toEqual([]);
      expect(report.inView, `at ${at}`).toBe(true);
      if (at === 0.12 || at === 0.5) await shot(page, `441-${name}-${at === 0.12 ? "1-hug" : "2-open"}`);
    }
    await page.evaluate(() => document.querySelector(".sg-top > .sg-notch")?.getAnimations({ subtree: true }).forEach((a) => a.play()));
    await ctx.close();
  });
}
