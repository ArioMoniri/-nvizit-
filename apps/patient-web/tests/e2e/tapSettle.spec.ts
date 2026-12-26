import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Patient safety (C-MED, owner decision 2026-12-26, v1.0.0): after the colleague's hand-over the answer tiles
 * slide from his layout into the question's grid. A tap at a tile's old centre while they slide must post
 * nothing, or the tile drawn under the finger; never a neighbour that slid there. Once the tiles stand still,
 * a tap posts the tile tapped. Checked on an option grid and on a red-flag yes/no question, at the landscape
 * kiosk size where the move was seen (1280x900).
 */
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const TILES = ".sg-dock .sg-opt, .sg-dock .sg-yes, .sg-dock .sg-no";
const COLLEAGUE = { mode: "video", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." };

type Probe = { old: Record<string, { x: number; y: number }> } | null;
type Down = { moving: boolean; tile: string | null; t: number };

async function open(browser: Browser, scenario: Scenario): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi(scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  // The probe, measured independently of the app's guard: every frame, the tiles' centres. When the stage
  // leaves the hand-over layout, their centres in it are kept; `moving` is true while any centre changed in
  // the last 80 ms. A pointerdown records what is drawn under the finger and whether the tiles were moving.
  await page.addInitScript((sel) => {
    const w = window as unknown as { __slide: Probe; __downs: Down[] };
    w.__slide = null;
    w.__downs = [];
    const key = (el: Element) => el.getAttribute("data-answer") ?? (el.textContent ?? "").trim();
    let prev: Record<string, { x: number; y: number }> = {};
    let wasHv = false;
    let movedAt = -1e9;
    const frame = () => {
      const now: Record<string, { x: number; y: number }> = {};
      for (const el of Array.from(document.querySelectorAll(sel))) {
        const r = el.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) now[key(el)] = { x: r.left + r.width / 2, y: r.top + r.height / 2 };
      }
      for (const [k, a] of Object.entries(now)) {
        const b = prev[k];
        if (b && Math.hypot(a.x - b.x, a.y - b.y) > 1) movedAt = performance.now();
      }
      const stage = document.querySelector<HTMLElement>(".stg")?.dataset.stage;
      if (stage === "hv" && Object.keys(now).length > 0) wasHv = true;
      if (wasHv && stage !== "hv" && !w.__slide && Object.keys(prev).length > 0) w.__slide = { old: prev };
      prev = now;
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
    window.addEventListener(
      "pointerdown",
      (e) => {
        const hit = document.elementFromPoint(e.clientX, e.clientY)?.closest(sel.replace(/\.sg-dock /g, "")) ?? null;
        w.__downs.push({ moving: performance.now() - movedAt < 80, tile: hit ? key(hit) : null, t: performance.now() });
      },
      true,
    );
  }, TILES);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible();
  return { page, api };
}

const answers = (api: FixtureApi) => api.calls.filter((c) => c.method === "POST" && /answers$/.test(c.path)).map((c) => c.body as { item_id: string; value: unknown });

async function settled(page: Page) {
  // Two reads of every tile's box, 400 ms apart, the same.
  const boxes = () => page.locator(TILES).evaluateAll((els) => els.map((e) => e.getBoundingClientRect()).map((r) => `${Math.round(r.left)},${Math.round(r.top)},${Math.round(r.width)}`).join("|"));
  await expect(async () => {
    const a = await boxes();
    await page.waitForTimeout(400);
    expect(await boxes()).toBe(a);
  }).toPass({ timeout: 15_000 });
}

for (const c of [
  { name: "an option grid", scenario: { resumeAt: "question_1", followupAt: "question_1" } as Scenario, item: "ear_side" },
  { name: "a red-flag yes/no question", scenario: { resumeAt: "question_2", followupAt: "question_2" } as Scenario, item: "child_breathing_difficulty" },
]) {
  test(`a tap at a tile's old place while the tiles slide in after the hand-over posts no neighbour: ${c.name}`, async ({ browser }) => {
    test.setTimeout(150_000);
    const { page, api } = await open(browser, { ...c.scenario, presentation: { host: { intro_lines: [] }, colleague: COLLEAGUE }, collected: true });
    await expect(page.locator('.stg[data-stage="hv"]')).toBeVisible({ timeout: 60_000 });
    await expect(page.locator(TILES).first()).toBeVisible({ timeout: 60_000 });
    const before = answers(api).length;

    // The stage leaves the hand-over layout: tap at the first tile's centre there, at once, mid-slide.
    const slide = await page.waitForFunction(() => (window as unknown as { __slide: Probe }).__slide, null, { timeout: 60_000, polling: "raf" });
    const old = ((await slide.jsonValue()) as NonNullable<Probe>).old;
    const [aimed, at] = Object.entries(old)[0] ?? ["", { x: 0, y: 0 }];
    expect(aimed, "tiles in the hand-over layout").not.toBe("");
    await page.mouse.click(at.x, at.y);
    await page.waitForTimeout(600);
    const downs = await page.evaluate(() => (window as unknown as { __downs: Down[] }).__downs);
    const down = downs[downs.length - 1] ?? { moving: false, tile: null, t: 0 };
    const posted = answers(api).slice(before);
    test.info().annotations.push({ type: "mid-slide tap", description: JSON.stringify({ aimed, down, posted }) });

    // Never a neighbour: with the guard, nothing at all (the strictest form of "nothing, or the tile drawn there").
    // The tap landed while the tiles were still moving, and was ignored (not kept for later).
    expect(down.moving, "the tap landed while the tiles were moving").toBe(true);
    expect(posted, "a tap while the tiles move posts nothing").toEqual([]);

    // Once they stand still, the tiles look and work as always: a tap posts the tile tapped.
    await settled(page);
    const tile = page.locator(TILES).first();
    await expect(tile).toBeEnabled();
    await tile.click();
    await expect.poll(() => answers(api).slice(before).length, { timeout: 15_000 }).toBe(1);
    expect(answers(api).slice(before)[0]?.item_id).toBe(c.item);
    await page.context().close();
  });
}
