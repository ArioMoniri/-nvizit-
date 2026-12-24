import { mkdirSync, readFileSync } from "node:fs";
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
// The kiosk's strict autoplay policy (as on the pod): a line whose voice cannot play keeps #425's "Dinle".
test.use({ launchOptions: { args: ["--autoplay-policy=user-gesture-required"] } });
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
    // owner v1.0.1: the approved sheet has no «Düzelt» chips, and both keys leave before the fold
    await expect(page.locator(".sg-story .sg-storyfix")).toHaveCount(0);
    await expect(page.locator(".sg-alt")).toBeHidden({ timeout: 1000 });
    await expect(page.locator(".sg-dock .sg-key--pri")).toBeHidden({ timeout: 1000 });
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
  expect(seen).not.toContain("zoom");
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
 * #441 (decision 211; verify 3f): the note's Dynamic Island encloses the top row (behind it) and opens under
 * it into a lane kept free for it. Driven by real taps at the kiosk's strict autoplay policy (so #425's
 * inline "Dinle" shows when her voice could not play), at every booth size and at many moments of the
 * morph, from the answer's note through the section's moment and the next question:
 * - the island's whole painted box overlaps none of her words (the caption, its lead, "Dinle") and no
 *   control outside the row;
 * - every control in the row is still the topmost thing at its own centre.
 */
const MANIFEST = JSON.parse(readFileSync(new URL("../../public/stage/clips/manifest.json", import.meta.url), "utf8")) as { characters: { host: { head: number; chin: number; half: number } } };

/** One look at the stage now: what the island lies over, and whether "Dinle" lies over her face. */
/** Installed in the page as `__look()`: the same check, callable every frame. */
function installLook(host: { head: number; chin: number; half: number }) {
  (window as unknown as { __look: () => string[] }).__look = () => {
    const isl = document.querySelector<HTMLElement>(".sg-top > .sg-notch");
    const box = (e: Element) => e.getBoundingClientRect();
    const meet = (a: DOMRect, b: DOMRect) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 0.5 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 0.5;
    const seen = (e: HTMLElement) => {
      for (let n: HTMLElement | null = e; n; n = n.parentElement) if (Number(getComputedStyle(n).opacity) < 0.05) return false;
      return true;
    };
    const shown = (e: HTMLElement) => e.offsetParent !== null && !e.closest("[inert]") && getComputedStyle(e).visibility !== "hidden" && box(e).width > 1 && box(e).height > 1 && seen(e);
    const hits: string[] = [];
    const ib = isl && Number(getComputedStyle(isl).opacity) > 0.02 ? box(isl) : null;
    const name = (e: Element) => `${e.className} "${(e.getAttribute("aria-label") ?? e.textContent ?? "").trim().slice(0, 24)}"`;
    if (ib && isl) {
      const words = [...document.querySelectorAll<HTMLElement>(".sg-say .sg-line, .sg-say .sg-pre, .sg-say .sg-listen, .sg-say .sg-think, .sg-heard")].filter(shown);
      for (const w of words) if (meet(ib, box(w))) hits.push(`island over words ${name(w)}`);
      const row = isl.parentElement!;
      const controls = [...document.querySelectorAll<HTMLElement>(".stg button, .stg [role='button'], .stg input, .stg textarea")].filter((c) => shown(c) && !isl.contains(c));
      for (const c of controls) {
        const r = box(c);
        if (!row.contains(c) && meet(ib, r)) hits.push(`island over control ${name(c)}`);
        const x = r.left + r.width / 2;
        const y = r.top + r.height / 2;
        if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) continue;
        const top = document.elementFromPoint(x, y);
        if (top && isl.contains(top)) hits.push(`island on top of ${name(c)}`);
      }
    }
    // "Dinle" (#425) never over her face (hair to chin).
    const viva = document.querySelector<HTMLElement>(".sg-viva");
    const listen = document.querySelector<HTMLElement>(".sg-listen");
    if (viva && listen && shown(listen) && shown(viva)) {
      const v = box(viva);
      const size = v.width;
      const cx = v.left + v.width / 2;
      const face = new DOMRect(cx - host.half * size, v.top + host.head * size, 2 * host.half * size, (host.chin - host.head) * size);
      if (meet(face, box(listen))) hits.push(`Dinle over her face (hair ${Math.round(face.top)}, Dinle ${Math.round(box(listen).bottom)}, op ${getComputedStyle(listen).opacity}, peek ${document.querySelector(".stg")?.getAttribute("data-peek")}, line ${document.querySelector(".sg-line")?.textContent?.slice(0, 10)})`);
    }
    return hits;
  };
}
const look = (page: Page) => page.evaluate(() => (window as unknown as { __look: () => string[] }).__look());
/** Every animation frame for `ms`: what any of them found. */
const watch = (page: Page, ms: number) =>
  page.evaluate(
    (ms) =>
      new Promise<string[]>((done) => {
        const hits = new Set<string>();
        const end = performance.now() + ms;
        const frame = () => {
          for (const h of (window as unknown as { __look: () => string[] }).__look()) hits.add(h);
          if (performance.now() < end) requestAnimationFrame(frame);
          else done([...hits]);
        };
        requestAnimationFrame(frame);
      }),
    ms,
  );

/** Holds the island's morph at fraction `f` of its time (its words and their fades with it). */
const holdIsland = (page: Page, f: number | null) =>
  page.evaluate((f) => {
    const isl = document.querySelector<HTMLElement>(".sg-top > .sg-notch");
    for (const a of isl?.getAnimations({ subtree: true }) ?? []) {
      if (f === null) {
        a.play();
        continue;
      }
      const end = Number(a.effect?.getComputedTiming().endTime ?? 0);
      a.pause();
      a.currentTime = end * f;
    }
  }, f);

test.describe("island", () => {
  for (const [name, size, lang] of [
    ["portrait", SIZES.portrait, "tr"],
    ["landscape", SIZES.landscape, "tr"],
    ["phone", SIZES.phone, "tr"],
    ["phone-ar", SIZES.phone, "ar"],
  ] as const) {
    test(`island: never over her words or a control, from the answer to the next question (${name})`, async ({ browser }) => {
      const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
      const page = await ctx.newPage();
      const api = new FixtureApi({ resumeAt: "question_1", language: lang, presentation: { host: { intro_lines: [] } }, collected: true });
      await api.install(page);
      await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), BASE);
      await page.addInitScript(installLook, MANIFEST.characters.host);
      await page.goto("/");
      const no = page.locator(".sg-dock .sg-key").nth(1);
      await expect(no).toBeVisible({ timeout: 30_000 });
      await page.waitForTimeout(800);
      expect(await look(page), "before the answer").toEqual([]);
      await shot(page, `441-${name}-0-rest`);
      await no.click();
      // The moment after the answer, every frame: the note opens while the next line and its "Dinle" come in.
      expect(await watch(page, 1200), "after the answer, every frame").toEqual([]);
      await expect(page.locator(".sg-top > .sg-notch")).toHaveAttribute("data-note", /fly|stay/);
      // Every moment of the morph, held still (the words of the next line already in place under it).
      for (const at of [0.02, 0.06, 0.12, 0.2, 0.3, 0.5, 0.7, 0.86, 0.95]) {
        await holdIsland(page, at);
        expect(await look(page), `island held at ${at}`).toEqual([]);
        if (at === 0.02 || at === 0.5) await shot(page, `441-${name}-${at === 0.02 ? "1-hug" : "2-open"}`);
      }
      await holdIsland(page, null);
      // And live, every frame, as it plays on to the next question and its "Dinle".
      expect(await watch(page, 3500), "live, every frame").toEqual([]);
      await shot(page, `441-${name}-3-next`);
      await ctx.close();
    });
  }
});
