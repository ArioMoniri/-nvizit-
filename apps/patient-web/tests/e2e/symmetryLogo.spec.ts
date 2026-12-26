import { expect, test, type Browser, type Page } from "@playwright/test";
import { appendFileSync, mkdirSync } from "node:fs";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Owner standing rule (v1.0.1): "page design should always be justified and symmetric … and the Vivax name and
 * logo on the page always." On every booth screen, at kiosk, laptop and phone sizes: the Vivax mark is shown
 * (visible, on screen, unobscured at its centre), and each block of the main column stands centred (its left
 * and right margins within a few px). A screenshot per screen for the proof.
 */
const OUT = "test-results/proof";
const TOL = 4;
const SIZES = { "kiosk-portrait": { width: 1080, height: 1920 }, laptop: { width: 1440, height: 900 }, phone: { width: 390, height: 844 } } as const;
const BASE = ["health_data_processing", "ai_processing_cross_border"];
const SITE = {
  item_id: "site_where",
  kind: "multi_choice",
  label_tr: "Bu şikâyetiniz vücudunuzun neresinde? Birden fazlasını seçebilirsiniz.",
  allow_unknown: false,
  options: ["Baş ya da yüz", "Boyun", "Göğüs", "Karın", "Sırt ya da bel", "Kol, omuz ya da el", "Bacak, diz ya da ayak"].map((t, i) => ({ code: `s${i}`, text_tr: t })),
};
/** The main column's blocks, wherever a screen has them. */
const BLOCKS = [".pw-head", ".pw-panel", ".pw-main > section", ".sg-say", ".sg-dock", ".sg-grid", ".sg-paper", ".sg-fin", ".sg-tc"];

type Screen = { name: string; scenario: Scenario; consents?: string[] | null; ready: (p: Page) => Promise<unknown>; then?: (p: Page) => Promise<unknown> };
const stageReady = (p: Page) => expect(p.locator(".sg-dock").first()).toBeVisible({ timeout: 60_000 });
const SCREENS: Screen[] = [
  { name: "tc", scenario: { presentation: {} }, consents: null, ready: (p) => expect(p.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 }) },
  { name: "consent", scenario: { resumeAt: "consent", presentation: {} }, consents: null, ready: (p) => expect(p.locator(".pw-main").first()).toBeVisible({ timeout: 60_000 }) },
  { name: "narrative", scenario: { resumeAt: "narrative" }, ready: stageReady },
  { name: "question-tray", scenario: { resumeAt: "question_1" }, ready: (p) => expect(p.locator("button.sg-opt").first()).toBeVisible({ timeout: 60_000 }) },
  { name: "question-place", scenario: { resumeAt: "question_1", localise: "body", presentation: { host: { intro_lines: [] } } }, ready: (p) => expect(p.locator("button.sg-opt, .sg-bodymap").first()).toBeVisible({ timeout: 60_000 }) },
  { name: "question-site", scenario: { resumeAt: "question_1", firstQuestion: SITE }, ready: (p) => expect(p.locator("button.sg-opt").first()).toBeVisible({ timeout: 60_000 }) },
  { name: "summary", scenario: { resumeAt: "summary" }, ready: (p) => expect(p.locator("main, .stg").first()).toBeVisible({ timeout: 60_000 }) },
  {
    name: "story",
    scenario: { resumeAt: "story", language: "tr", research: false, presentation: { research: { enabled: false } } },
    ready: async (p) => {
      await expect(p.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 30_000 });
      await expect(p.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
    },
  },
  {
    name: "reading",
    scenario: { resumeAt: "story", language: "tr", research: true, presentation: { research: { enabled: true } } },
    consents: [...BASE, "research"],
    ready: async (p) => {
      await expect(p.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 30_000 });
      await expect(p.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
      await p.locator(".sg-dock .sg-key--pri").click();
      await expect(p.locator(".stg")).toHaveAttribute("data-table", "", { timeout: 15_000 });
      await expect(p.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
    },
  },
  { name: "research", scenario: { resumeAt: "research", research: true, presentation: { research: { enabled: true } } }, consents: [...BASE, "research"], ready: (p) => expect(p.getByRole("checkbox").first()).toBeVisible({ timeout: 60_000 }) },
  { name: "done", scenario: { resumeAt: "done" }, ready: (p) => expect(p.locator("main, .stg").first()).toBeVisible({ timeout: 60_000 }) },
];

async function open(browser: Browser, viewport: { width: number; height: number }, s: Screen) {
  const ctx = await browser.newContext({ viewport, hasTouch: viewport.width < 1200, locale: "tr-TR", serviceWorkers: "block", reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await new FixtureApi(s.scenario).install(page);
  const consents = s.consents === undefined ? BASE : s.consents;
  if (consents) await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), consents);
  await page.goto("/");
  return { ctx, page };
}

const measure = (page: Page, blocks: string[]) =>
  page.evaluate((blocks) => {
    const vw = document.documentElement.clientWidth;
    const shown = (el: Element) => {
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) return false;
      for (let e: Element | null = el; e; e = e.parentElement) {
        const cs = getComputedStyle(e);
        if (cs.display === "none" || cs.visibility === "hidden" || parseFloat(cs.opacity) < 0.05) return false;
      }
      return true;
    };
    const marks = [...document.querySelectorAll('[data-testid="vivax-mark"]')].filter(shown).map((el) => {
      const r = el.getBoundingClientRect();
      const cx = r.left + r.width / 2;
      const cy = r.top + r.height / 2;
      const top = document.elementFromPoint(cx, cy);
      return {
        rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
        onScreen: r.left >= 0 && r.right <= vw + 1 && r.top >= 0 && r.bottom <= window.innerHeight + 1,
        covered: !!top && !el.contains(top) && !(top as HTMLElement).closest?.('[data-testid="vivax-mark"]') && getComputedStyle(top).pointerEvents !== "none" ? (top as HTMLElement).className?.toString().slice(0, 60) || top.tagName : null,
      };
    });
    const cols = blocks.flatMap((sel) =>
      [...document.querySelectorAll(sel)].filter(shown).slice(0, 2).map((el) => {
        const r = el.getBoundingClientRect();
        return { sel, left: Math.round(r.left), right: Math.round(vw - r.right), w: Math.round(r.width), delta: Math.round(Math.abs(r.left - (vw - r.right))) };
      }),
    );
    return { vw, marks, cols };
  }, blocks);

for (const [size, viewport] of Object.entries(SIZES)) {
  test(`symmetric and the Vivax mark on every screen (${size})`, async ({ browser, browserName }) => {
    test.setTimeout(420_000);
    mkdirSync(OUT, { recursive: true });
    const fails: string[] = [];
    for (const s of SCREENS) {
      const { ctx, page } = await open(browser, viewport, s);
      try {
        await s.ready(page);
        await page.waitForTimeout(900);
        const m = await measure(page, BLOCKS);
        await page.screenshot({ path: `${OUT}/${browserName}-${size}-sym-${s.name}.png` });
        const row = { browser: browserName, size, screen: s.name, ...m };
        appendFileSync(`${OUT}/symmetry.jsonl`, JSON.stringify(row) + "\n");
        console.log("SYM " + JSON.stringify(row));
        const mark = m.marks.find((k) => k.onScreen && !k.covered);
        if (!mark) fails.push(`${s.name}: no Vivax mark in view ${JSON.stringify(m.marks)}`);
        for (const c of m.cols) if (c.w < m.vw - 2 && c.delta > TOL) fails.push(`${s.name}: ${c.sel} off-centre by ${c.delta}px (left ${c.left}, right ${c.right})`);
      } catch (e) {
        fails.push(`${s.name}: did not open (${(e as Error).message.split("\n")[0]})`);
        await page.screenshot({ path: `${OUT}/${browserName}-${size}-sym-${s.name}-FAILED.png` }).catch(() => undefined);
      }
      await ctx.close();
    }
    console.log("SYMFAILS " + JSON.stringify({ size, fails }));
    expect(fails, fails.join("\n")).toEqual([]);
  });
}
