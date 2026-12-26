import { expect, test, type Browser, type Page, type WebSocketRoute } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Patient safety (C-MED, owner decision 2026-12-26, v1.0.0): a tap at an answer tile's place while the tiles
 * shift under the finger must post nothing, or the tile drawn under the finger; never a neighbour that moved
 * there. Two sources: (1) after the colleague's hand-over the tiles slide from his layout into the question's
 * grid; (2) after the grid settled, the microphone's card appears above the tiles and reflows them (the relay
 * fault here: the same card, in the same slot, as «Sesinizi duyamıyorum»). Checked on an option grid and on a
 * red-flag yes/no question. Once the tiles stand still, a tap posts the tile tapped.
 */
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const TILES = ".sg-dock .sg-opt, .sg-dock .sg-yes, .sg-dock .sg-no";
const COLLEAGUE = { mode: "video", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." };
/** The fixture's answer codes and the words on their tiles (question_1, ear_side); yes/no keys carry data-answer. */
const WORDS: Record<string, string> = { sag: "Sağ kulağı", sol: "Sol kulağı", iki: "İki kulağı da", yes: "yes", no: "no" };

type Centres = Record<string, { x: number; y: number }>;
type Down = { moving: boolean; tile: string | null };
type W = { __slide: { old: Centres } | null; __now: Centres; __downs: Down[] };

async function open(browser: Browser, size: { width: number; height: number }, scenario: Scenario, voice?: (ws: WebSocketRoute) => void): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", permissions: voice ? ["microphone"] : [] });
  const page = await ctx.newPage();
  const api = new FixtureApi(scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), voice ? [...CONSENTS, "voice_recording"] : CONSENTS);
  if (voice) {
    await page.addInitScript(() => {
      navigator.mediaDevices.getUserMedia = async () => new AudioContext().createMediaStreamDestination().stream;
    });
    await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, voice);
  }
  // The probe, measured independently of the app's guard: every frame, the tiles' centres (`__now`); when the
  // stage leaves the hand-over layout, their centres in it (`__slide`). `moving` is true while any centre
  // changed in the last 80 ms. A pointerdown records what is drawn under the finger and whether tiles moved.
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
        w.__downs.push({ moving: performance.now() - movedAt < 80, tile: hit ? key(hit) : null });
      },
      true,
    );
  }, TILES);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 60_000 });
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

/** Taps at `at`, then checks that nothing was posted, or only the tile drawn under the finger: never a neighbour. */
async function tapAndCheck(page: Page, api: FixtureApi, before: number, aimed: string, at: { x: number; y: number }, label: string): Promise<{ down: Down; posted: number }> {
  await page.mouse.click(at.x, at.y);
  await page.waitForTimeout(600);
  const downs = await page.evaluate(() => (window as unknown as W).__downs);
  const down = downs[downs.length - 1] ?? { moving: false, tile: null };
  const posted = answers(api).slice(before);
  test.info().annotations.push({ type: label, description: JSON.stringify({ aimed, down, posted }) });
  for (const p of posted) {
    const words = WORDS[String(p.value)] ?? String(p.value);
    expect(down.tile !== null && down.tile.includes(words), `posted ${JSON.stringify(p)} but under the finger was ${down.tile}`).toBe(true);
  }
  // While the tiles were moving under the finger, the tap is ignored (and not kept for later).
  if (down.moving) expect(posted, "a tap while the tiles move posts nothing").toEqual([]);
  return { down, posted: posted.length };
}

async function thenTapWorks(page: Page, api: FixtureApi, before: number, item: string) {
  await settled(page);
  const tile = page.locator(TILES).first();
  await expect(tile).toBeEnabled();
  await tile.click();
  await expect.poll(() => answers(api).slice(before).length, { timeout: 15_000 }).toBe(1);
  expect(answers(api).slice(before)[0]?.item_id).toBe(item);
}

// Set explicitly (with the answer list collected, the fixture's own question_1 is another yes/no).
const QUESTIONS = [
  {
    name: "an option grid",
    item: "ear_side",
    first: { item_id: "ear_side", kind: "single_choice", label_tr: "Hangi kulak", tier: "T2", red_flag: false, options: [{ code: "sag", text_tr: "Sağ kulağı" }, { code: "sol", text_tr: "Sol kulağı" }, { code: "iki", text_tr: "İki kulağı da" }] },
  },
  {
    name: "a red-flag yes/no question",
    item: "child_breathing_difficulty",
    first: { item_id: "child_breathing_difficulty", kind: "yes_no", label_tr: "Nefes almada zorluk", tier: "T0", red_flag: true, options: [] },
  },
];

for (const q of QUESTIONS) {
  test(`(1) a tap at a tile's old place while the tiles slide in after the hand-over posts no neighbour: ${q.name}`, async ({ browser }) => {
    test.setTimeout(150_000);
    const { page, api } = await open(browser, { width: 1280, height: 900 }, { resumeAt: "question_1", followupAt: "question_1", firstQuestion: q.first, presentation: { host: { intro_lines: [] }, colleague: COLLEAGUE }, collected: true } as Scenario);
    await expect(page.locator('.stg[data-stage="hv"]')).toBeVisible({ timeout: 60_000 });
    await expect(page.locator(TILES).first()).toBeVisible({ timeout: 60_000 });
    const before = answers(api).length;
    // The stage leaves the hand-over layout: tap at the first tile's centre there, at once, mid-slide.
    const slide = await page.waitForFunction(() => (window as unknown as W).__slide, null, { timeout: 60_000, polling: "raf" });
    const [aimed, at] = Object.entries(((await slide.jsonValue()) as { old: Centres }).old)[0] ?? ["", { x: 0, y: 0 }];
    expect(aimed, "tiles in the hand-over layout").not.toBe("");
    const { down } = await tapAndCheck(page, api, before, aimed, at, "mid-slide tap");
    expect(down.moving, "the tap landed while the tiles were sliding").toBe(true);
    await thenTapWorks(page, api, before, q.item);
    await page.context().close();
  });

  for (const size of [
    { name: "landscape kiosk", width: 1280, height: 900 },
    { name: "portrait kiosk", width: 1080, height: 1920 },
    { name: "tablet", width: 768, height: 1024 },
    { name: "phone", width: 390, height: 844 },
  ]) {
    test(`(2) a tap at a tile's old place just after the microphone card appears above settled tiles posts no neighbour: ${q.name}, ${size.name}`, async ({ browser }) => {
      test.setTimeout(150_000);
      let stt: WebSocketRoute | null = null;
      const { page, api } = await open(browser, { width: size.width, height: size.height }, { resumeAt: "question_1", firstQuestion: q.first, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario, (ws) => {
        stt = ws;
      });
      await expect(page.locator(TILES).first()).toBeVisible({ timeout: 60_000 });
      await settled(page);
      await expect.poll(() => stt !== null, { timeout: 30_000 }).toBe(true);
      const before = answers(api).length;
      const old = await page.evaluate(() => (window as unknown as W).__now);
      const [aimed, at] = Object.entries(old)[0] ?? ["", { x: 0, y: 0 }];
      expect(aimed).not.toBe("");
      (stt as WebSocketRoute | null)?.send(JSON.stringify({ type: "error", code: "stt_unavailable", stt_run_id: null }));
      await expect(page.locator(".sg-micerr")).toBeVisible({ timeout: 15_000 });
      const pushed = await page.evaluate((k) => (window as unknown as W).__now[k], aimed);
      test.info().annotations.push({ type: "tile moved by the card", description: JSON.stringify({ aimed, before: at, after: pushed }) });
      const { posted } = await tapAndCheck(page, api, before, aimed, at, "tap at the old place after the card");
      if (posted === 0) await thenTapWorks(page, api, before, q.item);
      await page.context().close();
    });
  }
}
