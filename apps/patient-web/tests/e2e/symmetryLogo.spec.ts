import { expect, test, type Browser, type Page } from "@playwright/test";
import { appendFileSync, mkdirSync } from "node:fs";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Owner standing rule (v1.0.1): "page design should always be justified and symmetric … and the Vivax name and
 * logo on the page always"; owner decision 2026-12-26: at the upper-right corner of the whole page, only there,
 * the same spot on every screen and size. On every booth screen, at kiosk, laptop and phone sizes: exactly one
 * Vivax mark is shown, in that corner, with no control or text under it, and each block of the main column stands
 * centred (its left and right margins within a few px). A screenshot per screen for the proof.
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
/** The stage view (the booth's own presentation settings; without them the booth falls back to its page view). */
const STAGE = { host: { intro_lines: [] } };
/** The end sheet's dock, once its scene has settled. */
const sheetReady = async (p: Page) => {
  await expect(p.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 30_000 });
  await expect(p.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
};
const SCREENS: Screen[] = [
  {
    name: "tc",
    scenario: { presentation: {} },
    consents: null,
    ready: async (p) => {
      await expect(p.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
      await expect(p.getByTestId("orb-intro")).toHaveCount(0, { timeout: 30_000 }); // the welcome orb has gone
    },
  },
  { name: "consent", scenario: { resumeAt: "consent", presentation: {} }, consents: null, ready: (p) => expect(p.locator(".pw-main").first()).toBeVisible({ timeout: 60_000 }) },
  { name: "narrative", scenario: { resumeAt: "narrative", presentation: STAGE }, ready: stageReady },
  { name: "question-tray", scenario: { resumeAt: "question_1", presentation: STAGE }, ready: (p) => expect(p.locator(".sg-dock:not(.is-gone) > .sg-in button").first()).toBeVisible({ timeout: 60_000 }) },
  { name: "question-place", scenario: { resumeAt: "question_1", localise: "body", presentation: STAGE }, ready: (p) => expect(p.locator("button.sg-opt, .sg-dock .bm-map").first()).toBeVisible({ timeout: 60_000 }) },
  { name: "question-site", scenario: { resumeAt: "question_1", firstQuestion: SITE, presentation: STAGE }, ready: (p) => expect(p.locator("button.sg-opt").first()).toBeVisible({ timeout: 60_000 }) },
  { name: "summary", scenario: { resumeAt: "summary" }, ready: (p) => expect(p.locator("main, .stg").first()).toBeVisible({ timeout: 60_000 }) },
  {
    name: "story",
    scenario: { resumeAt: "story", language: "tr", research: false, presentation: { research: { enabled: false } } },
    ready: sheetReady,
  },
  {
    name: "reading",
    scenario: { resumeAt: "story", language: "tr", research: true, presentation: { research: { enabled: true } } },
    consents: [...BASE, "research"],
    ready: async (p) => {
      await sheetReady(p);
      await p.locator(".sg-dock .sg-key--pri").click();
      await expect(p.locator(".stg")).toHaveAttribute("data-table", "", { timeout: 15_000 });
      await expect(p.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
    },
  },
  { name: "research", scenario: { resumeAt: "research", research: true, presentation: { research: { enabled: true } } }, consents: [...BASE, "research"], ready: sheetReady },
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
    // The marks are pointer-events:none (never a target), so a hit test passes through them to what lies under
    // them. While measured they take pointer events through their own inline style (CSSOM, which the booth's CSP
    // allows; an injected <style> is refused), and anything painted over one is what the hit test finds. What lies
    // under a mark (its own ancestors) never covers it.
    const marks = [...document.querySelectorAll<HTMLElement>('[data-testid="vivax-mark"]')].filter(shown).map((el) => {
      const own = [el, ...el.querySelectorAll<HTMLElement>("*")];
      const was = own.map((n) => [n.style.getPropertyValue("pointer-events"), n.style.getPropertyPriority("pointer-events")] as const);
      for (const n of own) n.style.setProperty("pointer-events", "auto", "important");
      const r = el.getBoundingClientRect();
      const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      own.forEach((n, i) => (was[i]![0] ? n.style.setProperty("pointer-events", was[i]![0], was[i]![1]) : n.style.removeProperty("pointer-events")));
      const over = !!top && !el.contains(top) && !top.contains(el);
      // anything shown that meets the mark's box (a control, a word): the corner is its own
      const meets = [...document.querySelectorAll<HTMLElement>("button, a, input, textarea, select, [role=button], p, h1, h2, h3, li, label")]
        .filter((n) => !el.contains(n) && shown(n))
        .filter((n) => {
          const b = n.getBoundingClientRect();
          return b.left < r.right && b.right > r.left && b.top < r.bottom && b.bottom > r.top;
        })
        .map((n) => n.className?.toString().slice(0, 40) || n.tagName);
      return {
        rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
        corner: r.right >= vw - 40 && r.right <= vw + 1 && r.top <= 28,
        meets,
        onScreen: r.left >= 0 && r.right <= vw + 1 && r.top >= 0 && r.bottom <= window.innerHeight + 1,
        covered: over ? (top as HTMLElement).className?.toString().slice(0, 60) || top!.tagName : null,
      };
    });
    // In a landscape stage Viva stands beside the words (stage/place.ts): there the words' blocks are measured as
    // one justified column (shared start and end edges), and the pair, Viva and the column, for the record.
    const actorEl = document.querySelector(".sg-actor.sg-rest") ?? document.querySelector(".sg-viva:not(.sg-rest)");
    const ar = actorEl?.getBoundingClientRect();
    const actor = ar && ar.width > 2 && vw > window.innerHeight ? { left: Math.round(ar.left), right: Math.round(ar.right), cx: ar.left + ar.width / 2 } : null;
    const cols = blocks.flatMap((sel) =>
      [...document.querySelectorAll(sel)].filter(shown).slice(0, 2).map((el) => {
        const r = el.getBoundingClientRect();
        const beside = !!actor && sel.startsWith(".sg-") && (actor.cx < r.left || actor.cx > r.right);
        const pair = beside && actor ? { left: Math.round(Math.min(actor.left, r.left)), right: Math.round(vw - Math.max(actor.right, r.right)) } : null;
        return { sel, left: Math.round(r.left), right: Math.round(vw - r.right), w: Math.round(r.width), delta: Math.round(Math.abs(r.left - (vw - r.right))), beside, pair };
      }),
    );
    return { vw, marks, actor, cols };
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
        if (m.marks.length !== 1) fails.push(`${s.name}: ${m.marks.length} Vivax marks (the corner only) ${JSON.stringify(m.marks)}`);
        else if (!m.marks[0]!.corner) fails.push(`${s.name}: the Vivax mark is not at the upper-right corner ${JSON.stringify(m.marks[0])}`);
        else if (m.marks[0]!.meets.length) fails.push(`${s.name}: under the Vivax corner: ${m.marks[0]!.meets.join(", ")}`);
        const column = m.cols.filter((c) => c.beside);
        for (const c of m.cols.filter((x) => !x.beside)) if (c.w < m.vw - 2 && c.delta > TOL) fails.push(`${s.name}: ${c.sel} off-centre by ${c.delta}px (left ${c.left}, right ${c.right})`);
        // beside Viva: the column's wide blocks stand on one centre line within one column's edges (justified)
        const wide = column.filter((c) => c.w > 200);
        const a = wide[0];
        if (a) for (const c of wide) {
          // one column: the same centre line, and no block standing more than a glass inset (2 rem) in from its edges
          const off = Math.abs((c.left - c.right) / 2 - (a.left - a.right) / 2); // (left and right are margins)
          if (off > TOL || Math.abs(c.left - a.left) > 32 || Math.abs(c.right - a.right) > 32) fails.push(`${s.name}: ${c.sel} not justified with ${a.sel} beside Viva (${c.left}/${c.right} vs ${a.left}/${a.right})`);
        }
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
