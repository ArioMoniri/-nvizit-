import { expect, test, type Browser, type Page, type WebSocketRoute } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Patient safety (C-MED, owner decision 2026-12-26, v1.0.0): the tap guard (src/stage/settleGuard.ts).
 * (A) A tap on a settled tile always posts, exactly once: option cards, the «Bilmiyorum» card in the grid,
 *     «Evet» and «Hayır», by touch as on the kiosk, at both kiosk sizes; and a quick second tap during the
 *     first press's scale-back never posts a second, different answer.
 * (B) After the colleague's hand-over the tiles slide into the question's grid (asserted): a tap at a tile's
 *     place in the hand-over layout, mid-slide, posts nothing; once they settle a tap posts the tile tapped.
 *     With reduced motion the slide is short and taps work at once afterwards (never dead).
 * (C) The microphone's card (the relay fault: the same card, in the same slot, as «Sesinizi duyamıyorum")
 *     appearing above settled tiles: whether it moved the tiles is measured and recorded per size; where it
 *     did, a tap at the old place just after posts nothing; never a neighbour anywhere.
 * The tiles are measured by an independent probe (page init script), not by the guard.
 */
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const TILES = ".sg-dock .sg-opt, .sg-dock .sg-yes, .sg-dock .sg-no";
const COLLEAGUE = { mode: "video", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." };

const GRID_OPTIONS = [
  { code: "pressing", text_tr: "Baskı" },
  { code: "burning", text_tr: "Yanma" },
  { code: "throbbing", text_tr: "Zonklama" },
  { code: "stabbing", text_tr: "Batma" },
  { code: "squeezing", text_tr: "Sıkışma" },
];
const GRID = { item_id: "pain_kind", kind: "single_choice", label_tr: "Ağrı nasıl bir ağrı", tier: "T2", red_flag: false, allow_unknown: true, options: GRID_OPTIONS };
const YESNO = { item_id: "child_breathing_difficulty", kind: "yes_no", label_tr: "Nefes almada zorluk", tier: "T0", red_flag: true, allow_unknown: true, options: [] };
/** The words on a tile, by the value its tap posts. */
const WORDS: Record<string, string> = { ...Object.fromEntries(GRID_OPTIONS.map((o) => [o.code, o.text_tr])), yes: "yes", no: "no" };
const KIOSKS = [
  { name: "landscape kiosk", width: 1280, height: 900 },
  { name: "portrait kiosk", width: 1080, height: 1920 },
];

type Centres = Record<string, { x: number; y: number }>;
type Down = { moving: boolean; tile: string | null; type: string };
type W = { __slide: { old: Centres } | null; __now: Centres; __downs: Down[] };
type Post = { item_id: string; value: unknown };

async function open(browser: Browser, size: { width: number; height: number }, scenario: Scenario, o: { voice?: (ws: WebSocketRoute) => void; reduced?: boolean } = {}): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, isMobile: false, locale: "tr-TR", serviceWorkers: "block", reducedMotion: o.reduced ? "reduce" : "no-preference", permissions: o.voice ? ["microphone"] : [] });
  const page = await ctx.newPage();
  const api = new FixtureApi(scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), o.voice ? [...CONSENTS, "voice_recording"] : CONSENTS);
  if (o.voice) {
    await page.addInitScript(() => {
      navigator.mediaDevices.getUserMedia = async () => new AudioContext().createMediaStreamDestination().stream;
    });
    await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, o.voice);
  }
  await page.addInitScript((sel) => {
    const w = window as unknown as W;
    w.__slide = null;
    w.__now = {};
    w.__downs = [];
    const key = (el: Element) => el.getAttribute("data-answer") ?? (el.textContent ?? "").trim();
    let prev: Centres = {};
    let wasHv = false;
    let movedAt = -1e9;
    const frame = () => {
      const now: Centres = {};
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
      w.__now = now;
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
    window.addEventListener(
      "pointerdown",
      (e) => {
        const hit = document.elementFromPoint(e.clientX, e.clientY)?.closest(sel.replace(/\.sg-dock /g, "")) ?? null;
        w.__downs.push({ moving: performance.now() - movedAt < 80, tile: hit ? key(hit) : null, type: e.pointerType });
      },
      true,
    );
  }, TILES);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 60_000 });
  return { page, api };
}

const posts = (api: FixtureApi, from = 0): Post[] => api.calls.filter((c) => c.method === "POST" && /answers$/.test(c.path)).map((c) => c.body as Post).slice(from);

async function settled(page: Page) {
  const boxes = () => page.locator(TILES).evaluateAll((els) => els.map((e) => e.getBoundingClientRect()).map((r) => `${Math.round(r.left)},${Math.round(r.top)},${Math.round(r.width)}`).join("|"));
  await expect(page.locator(TILES).first()).toBeVisible({ timeout: 60_000 });
  await expect(async () => {
    const a = await boxes();
    await page.waitForTimeout(600);
    expect(await boxes()).toBe(a);
  }).toPass({ timeout: 20_000 });
}

async function centreOf(page: Page, selector: string) {
  const b = await page.locator(selector).first().boundingBox();
  expect(b, `${selector} on screen`).not.toBeNull();
  return { x: b!.x + b!.width / 2, y: b!.y + b!.height / 2 };
}

const lastDown = async (page: Page): Promise<Down> => (await page.evaluate(() => (window as unknown as W).__downs)).at(-1) ?? { moving: false, tile: null, type: "" };

/** Never a neighbour: every answer posted is the tile that was drawn under the finger. */
function noNeighbour(posted: Post[], down: Down) {
  for (const p of posted) {
    const words = WORDS[String(p.value)];
    if (words === undefined) continue; // «Bilmiyorum»: its own card (checked by its own case)
    expect(down.tile !== null && down.tile.includes(words), `posted ${JSON.stringify(p)} but under the finger was ${down.tile}`).toBe(true);
  }
}

/** A touch tap on a settled tile posts exactly one answer, for this question, with the tile's value. */
async function settledTapPosts(page: Page, api: FixtureApi, selector: string, item: string, value?: string) {
  await settled(page);
  // A tile below the fold (the last card of a long grid on the landscape kiosk) is first scrolled into view, as a
  // patient would; the page scroll moves it, so it is let settle again before the tap.
  await page.locator(selector).first().scrollIntoViewIfNeeded();
  await settled(page);
  await page.waitForTimeout(600);
  const from = posts(api).length;
  const at = await centreOf(page, selector);
  const vp = page.viewportSize();
  expect(vp && at.y > 0 && at.y < vp.height && at.x > 0 && at.x < vp.width, `${selector} is on screen`).toBe(true);
  await page.touchscreen.tap(at.x, at.y);
  await expect.poll(() => posts(api, from).length, { timeout: 15_000, message: `a settled tap on ${selector} posts` }).toBe(1);
  await page.waitForTimeout(500);
  const p = posts(api, from);
  expect(p, "exactly once").toHaveLength(1);
  expect(p[0]?.item_id).toBe(item);
  if (value !== undefined) expect(p[0]?.value).toBe(value);
  expect((await lastDown(page)).type, "a touch, as on the kiosk").toBe("touch");
}

// (A) settled taps always post
for (const size of KIOSKS) {
  for (const c of [
    { name: "an option card", q: GRID, sel: ".sg-dock .sg-opt:not(.sg-opt--quiet) >> nth=0", value: "pressing" },
    { name: "the «Bilmiyorum» card in the grid", q: GRID, sel: ".sg-dock .sg-opt--quiet", value: undefined },
    { name: "«Evet» on a red-flag question", q: YESNO, sel: ".sg-dock .sg-yes", value: "yes" },
    { name: "«Hayır» on a red-flag question", q: YESNO, sel: ".sg-dock .sg-no", value: "no" },
  ]) {
    test(`(A) a touch tap on a settled tile posts exactly once: ${c.name}, ${size.name}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const { page, api } = await open(browser, size, { resumeAt: "question_1", firstQuestion: c.q, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
      await settledTapPosts(page, api, c.sel, c.q.item_id, c.value);
      await page.context().close();
    });
  }
}

test("(A) two quick taps: the second press during the first press's scale-back posts no second, different answer", async ({ browser }) => {
  test.setTimeout(120_000);
  const { page, api } = await open(browser, KIOSKS[0]!, { resumeAt: "question_1", firstQuestion: YESNO, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
  await settled(page);
  const from = posts(api).length;
  const at = await centreOf(page, ".sg-dock .sg-yes");
  await page.touchscreen.tap(at.x, at.y);
  await page.waitForTimeout(60); // the press transition is 90 ms
  await page.touchscreen.tap(at.x, at.y);
  await expect.poll(() => posts(api, from).length, { timeout: 15_000 }).toBeGreaterThanOrEqual(1);
  await page.waitForTimeout(800);
  const p = posts(api, from);
  test.info().annotations.push({ type: "two quick taps", description: JSON.stringify(p) });
  expect(p[0]).toMatchObject({ item_id: YESNO.item_id, value: "yes" });
  expect(p.filter((x) => x.item_id === YESNO.item_id), "the question answered once").toHaveLength(1);
  await page.context().close();
});

test.describe("(A) the new-tile block ends", () => {
  // C-MED (H1 tag): the block on tiles that have just appeared is bounded: taps from 700 ms on, repeated, post
  // exactly once by 2.2 s after the tiles appear (past the 2 s cap); the moment the first tap goes through is
  // recorded (shortening it to 700 ms is H1.1, under C-MED's gate).
  const SIZES3 = [{ name: "1280x800", width: 1280, height: 800 }, { name: "1280x900", width: 1280, height: 900 }, { name: "1080x1920", width: 1080, height: 1920 }];
  for (const c of [
    { name: "an option grid", q: GRID, sel: ".sg-dock .sg-opt:not(.sg-opt--quiet) >> nth=0", value: "pressing" },
    { name: "a red-flag yes/no question", q: YESNO, sel: ".sg-dock .sg-yes", value: "yes" },
  ]) {
    for (const size of SIZES3) {
      test(`(A) taps from 700 ms after a question's tiles appear: one posts by 2.2 s, exactly once: ${c.name}, ${size.name}`, async ({ browser }) => {
        test.setTimeout(120_000);
        const { page, api } = await open(browser, size, { resumeAt: "question_1", firstQuestion: c.q, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
        await expect(page.locator(c.sel).first()).toBeVisible({ timeout: 60_000 });
        const t0 = Date.now();
        await page.waitForTimeout(700);
        const from = posts(api).length;
        const tries: string[] = [];
        while (posts(api, from).length === 0 && Date.now() - t0 < 2200) {
          const at = await centreOf(page, c.sel);
          const t = Date.now() - t0;
          await page.touchscreen.tap(at.x, at.y);
          await page.waitForTimeout(150);
          tries.push(`${t}ms:${posts(api, from).length ? "posted" : "held"}`);
        }
        await page.waitForTimeout(600);
        const down = await lastDown(page);
        test.info().annotations.push({ type: "block length", description: JSON.stringify({ size: size.name, tries, down, posted: posts(api, from) }) });
        expect(posts(api, from).length, "one tap went through by 2.2 s after the tiles appeared, and only one posted").toBe(1);
        expect(down.type).toBe("touch");
        expect(posts(api, from)[0]).toMatchObject({ item_id: c.q.item_id, value: c.value });
        await page.context().close();
      });
    }
  }
});

// (B) the hand-over slide
for (const q of [
  { name: "an option grid", first: GRID },
  { name: "a red-flag yes/no question", first: YESNO },
]) {
  test(`(B) a tap at a tile's old place while the tiles slide in after the hand-over posts nothing; then a tap posts: ${q.name}`, async ({ browser }) => {
    test.setTimeout(150_000);
    const { page, api } = await open(browser, KIOSKS[0]!, { resumeAt: "question_1", followupAt: "question_1", firstQuestion: q.first, presentation: { host: { intro_lines: [] }, colleague: COLLEAGUE }, collected: true } as Scenario);
    await expect(page.locator('.stg[data-stage="hv"]')).toBeVisible({ timeout: 60_000 });
    await expect(page.locator(TILES).first()).toBeVisible({ timeout: 60_000 });
    const from = posts(api).length;
    const slide = await page.waitForFunction(() => (window as unknown as W).__slide, null, { timeout: 60_000, polling: "raf" });
    const old = ((await slide.jsonValue()) as { old: Centres }).old;
    const [aimed, at] = Object.entries(old)[0] ?? ["", { x: 0, y: 0 }];
    expect(aimed, "tiles in the hand-over layout").not.toBe("");
    await page.touchscreen.tap(at.x, at.y);
    await page.waitForTimeout(600);
    const down = await lastDown(page);
    const posted = posts(api, from);
    await settled(page);
    const rest = (await page.evaluate(() => (window as unknown as W).__now))[aimed];
    test.info().annotations.push({ type: "mid-slide tap", description: JSON.stringify({ aimed, from: at, to: rest, down, posted }) });
    expect(rest && Math.hypot(rest.x - at.x, rest.y - at.y), "the tiles slid (centre moved more than 20 px)").toBeGreaterThan(20);
    expect(down.moving, "the tap landed while the tiles were sliding").toBe(true);
    noNeighbour(posted, down);
    expect(posted, "a tap while the tiles move posts nothing").toEqual([]);
    const sel = q.first === GRID ? ".sg-dock .sg-opt:not(.sg-opt--quiet) >> nth=0" : ".sg-dock .sg-yes";
    await settledTapPosts(page, api, sel, q.first.item_id, q.first === GRID ? "pressing" : "yes");
    await page.context().close();
  });
}

test("(B) with reduced motion the hand-over move is short and a tap right after it posts (never dead)", async ({ browser }) => {
  test.setTimeout(150_000);
  const { page, api } = await open(browser, KIOSKS[0]!, { resumeAt: "question_1", followupAt: "question_1", firstQuestion: YESNO, presentation: { host: { intro_lines: [] }, colleague: COLLEAGUE }, collected: true } as Scenario, { reduced: true });
  await expect(page.locator('.stg[data-stage="hv"]')).toBeVisible({ timeout: 60_000 });
  await page.waitForFunction(() => (window as unknown as W).__slide, null, { timeout: 60_000, polling: "raf" });
  await page.waitForTimeout(1000); // the reduced move is 160 ms; the shift window 500 ms after the last move or appearance
  const from = posts(api).length;
  const at = await centreOf(page, ".sg-dock .sg-yes");
  await page.touchscreen.tap(at.x, at.y);
  await expect.poll(() => posts(api, from).length, { timeout: 15_000 }).toBe(1);
  expect(posts(api, from)[0]).toMatchObject({ item_id: YESNO.item_id, value: "yes" });
  await page.context().close();
});

// (C) the microphone's card arriving above settled tiles
for (const q of [
  { name: "an option grid", first: GRID },
  { name: "a red-flag yes/no question", first: YESNO },
]) {
  for (const size of [...KIOSKS, { name: "tablet", width: 768, height: 1024 }, { name: "phone", width: 390, height: 844 }]) {
    test(`(C) a tap at a tile's old place just after the microphone card appears posts no neighbour: ${q.name}, ${size.name}`, async ({ browser }) => {
      test.setTimeout(150_000);
      let stt: WebSocketRoute | null = null;
      const { page, api } = await open(browser, size, { resumeAt: "question_1", firstQuestion: q.first, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario, {
        voice: (ws) => {
          stt = ws;
        },
      });
      await settled(page);
      await expect.poll(() => stt !== null, { timeout: 30_000 }).toBe(true);
      const from = posts(api).length;
      const old = await page.evaluate(() => (window as unknown as W).__now);
      // Aim at the tile a neighbour would cover first if the tiles were pushed down: the top one.
      const [aimed, at] = Object.entries(old).sort((a, b) => a[1].y - b[1].y)[0] ?? ["", { x: 0, y: 0 }];
      expect(aimed).not.toBe("");
      (stt as WebSocketRoute | null)?.send(JSON.stringify({ type: "error", code: "stt_unavailable", stt_run_id: null }));
      await expect(page.locator(".sg-micerr")).toBeVisible({ timeout: 15_000 });
      await page.waitForTimeout(50);
      const after = (await page.evaluate(() => (window as unknown as W).__now))[aimed];
      const moved = !!after && Math.hypot(after.x - at.x, after.y - at.y) > 2;
      await page.touchscreen.tap(at.x, at.y);
      await page.waitForTimeout(600);
      const down = await lastDown(page);
      const posted = posts(api, from);
      test.info().annotations.push({ type: moved ? "MIC SHIFT: the card moved the tiles" : "MIC NO-SHIFT: the card did not move the tiles", description: JSON.stringify({ size: size.name, aimed, before: at, after, down, posted }) });
      noNeighbour(posted, down);
      if (moved) expect(posted, "the tiles had just moved under the finger: nothing posted").toEqual([]);
      else if (posted.length === 0) {
        // The card's arrival can still move the tiles after the 50 ms look (the finger then lands on no tile, or
        // the probe saw them move): nothing posts, which is safe. Never dead: a tap on the aimed tile's centre
        // now posts it, within 2.2 s of the card.
        expect(down.moving || down.tile !== aimed, `nothing posted, though the tile «${aimed}» sat still under the finger`).toBe(true);
      }
      const vp0 = page.viewportSize()!;
      const anyTile = Object.values(await page.evaluate(() => (window as unknown as W).__now)).some((c) => c.x > 0 && c.y > 0 && c.x < vp0.width && c.y < vp0.height);
      if (posted.length === 0 && !anyTile) {
        // On the phone the card can leave no tile on screen at all: there is nothing to tap, and nothing posted (safe).
        test.info().annotations.push({ type: "no tile on screen after the card", description: size.name });
        expect(size.name, "only the phone may lose every tile to the card").toBe("phone");
      } else if (posted.length === 0) {
        const t0 = Date.now();
        let last = down;
        while (posts(api, from).length === 0 && Date.now() - t0 < 1600) {
          // the aimed tile's centre now, or (if the card pushed it off a small screen) any tile still on screen
          const map = await page.evaluate(() => (window as unknown as W).__now);
          const vp = page.viewportSize()!;
          const seen = (c?: { x: number; y: number }) => !!c && c.x > 0 && c.y > 0 && c.x < vp.width && c.y < vp.height;
          const now = seen(map[aimed]) ? map[aimed] : Object.values(map).find(seen);
          expect(now, `a tile on screen (tiles: ${JSON.stringify(map)})`).toBeDefined();
          await page.touchscreen.tap(now!.x, now!.y);
          await page.waitForTimeout(150);
          last = await lastDown(page);
        }
        const later = posts(api, from);
        test.info().annotations.push({ type: "then a tap on the tile's centre", description: JSON.stringify({ after_ms: 650 + Date.now() - t0, down: last, posted: later }) });
        expect(later.length, "a tap on the tile's centre posts within 2.2 s of the card, exactly once").toBe(1);
        noNeighbour(later, last);
      } else expect(posted.length).toBe(1);
      await page.context().close();
    });
  }
}
