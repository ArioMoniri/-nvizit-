import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * The colourful Ö of the T.C. screen (owner request after decision 156): the Önvizit logo in the header
 * corner, whose Ö fills with colour on arrival and now and then. At every size of the fluid layout the
 * animated element never lies over the keypad, the number, the error line or Viva's face; it is absent on
 * the appointment pages and in the pre-visit; its frames are on time (no layout per frame); reduced motion
 * gives the still logo.
 *
 * With ORB_FILL_SHOTS_DIR set, frame strips (deviceScaleFactor 2) are saved there at 1280×800 and 1080×1920.
 */
const DIR = process.env.ORB_FILL_SHOTS_DIR;
const SIZES = [
  { name: "360x640", width: 360, height: 640 },
  { name: "768x1024", width: 768, height: 1024 },
  { name: "960x960", width: 960, height: 960 },
  { name: "1280x800", width: 1280, height: 800 },
  { name: "1920x1080", width: 1920, height: 1080 },
  { name: "1080x1920", width: 1080, height: 1920 },
] as const;
type Size = { name: string; width: number; height: number };
const manifest = JSON.parse(readFileSync(fileURLToPath(new URL("../../public/stage/clips/manifest.json", import.meta.url)), "utf8")) as {
  characters: Record<"host", { head: number; chin: number; half: number }>;
};
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const FILL = "[data-testid='orb-tc-fill']";

test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

async function open(browser: Browser, size: Size, o: { dsf?: number; reduced?: boolean; scenario?: Scenario; lookup?: "fail"; freeze?: boolean } = {}): Promise<Page> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: o.dsf ?? 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", reducedMotion: o.reduced ? "reduce" : "no-preference" });
  const page = await ctx.newPage();
  await new FixtureApi(o.scenario ?? { presentation: {} }).install(page);
  if (o.lookup === "fail")
    await page.route("**/api/v1/booth/lookup", (route) => route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ error: { code: "lookup_no_result", message_tr: "x", retryable: false } }) }));
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  // This container draws without a GPU, so the page's frame guard would always choose still: force full
  // motion (the guard itself is tested in orb.spec.ts and in the unit tests).
  await page.addInitScript(() => (window.__ONVIZIT_ORB__ = "full"));
  // For frames taken at set times: the fill is held at its start the moment it begins (a loaded machine
  // could otherwise play it out between two looks), and the test seeks through it.
  if (o.freeze)
    await page.addInitScript(() => {
      new MutationObserver(() => {
        if (!document.querySelector("[data-testid='orb-tc-fill'][data-fill='playing']")) return;
        for (const a of document.getAnimations()) if (((a.effect as KeyframeEffect | null)?.target as Element | null)?.closest(".ob-tcbrand") && a.playState === "running") a.pause();
      }).observe(document, { subtree: true, attributes: true, attributeFilter: ["data-fill"] });
    });
  return page;
}

/** The welcome orb has gone and the arrival fill is playing. */
async function arrival(page: Page): Promise<void> {
  await page.goto("/");
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("orb-intro")).toHaveCount(0, { timeout: 30_000 });
  // The arrival fill, or (where a loaded machine played it out before this looked) the next one, 25–40 s on.
  await expect(page.locator(FILL)).toHaveAttribute("data-fill", "playing", { timeout: 60_000 });
}

/** Holds every animation of the fill at `t` ms. */
async function seek(page: Page, t: number): Promise<void> {
  await page.evaluate((t) => {
    for (const a of document.getAnimations()) {
      const el = (a.effect as KeyframeEffect | null)?.target as Element | null;
      if (!el?.closest(".ob-tcbrand")) continue;
      a.pause();
      a.currentTime = t;
    }
  }, t);
  await page.waitForTimeout(50);
}

type Box = { l: number; t: number; r: number; b: number };

/** The painted extent of the fill (every layer, its glow and ring included) and of what it must never cover. */
async function boxes(page: Page, head: { head: number; chin: number; half: number }) {
  return page.evaluate((head) => {
    const rect = (el: Element): Box => {
      const r = el.getBoundingClientRect();
      return { l: r.left, t: r.top, r: r.right, b: r.bottom };
    };
    const union = (els: Element[]): Box | null =>
      els.map(rect).filter((b) => b.r - b.l > 0.5 && b.b - b.t > 0.5).reduce<Box | null>((u, b) => (u ? { l: Math.min(u.l, b.l), t: Math.min(u.t, b.t), r: Math.max(u.r, b.r), b: Math.max(u.b, b.b) } : b), null);
    const fill = document.querySelector(".ob-fill");
    // What it paints: every layer, the liquid's wide layers cut by the round glass that clips them.
    const painted = (el: Element): Box => {
      const b = rect(el);
      const clip = el.parentElement?.closest(".ob-fill__clip");
      if (!clip) return b;
      const c = rect(clip);
      return { l: Math.max(b.l, c.l), t: Math.max(b.t, c.t), r: Math.min(b.r, c.r), b: Math.min(b.b, c.b) };
    };
    const anim = fill
      ? [fill, ...fill.querySelectorAll("span")]
          .map(painted)
          .filter((b) => b.r - b.l > 0.5 && b.b - b.t > 0.5)
          .reduce<Box | null>((u, b) => (u ? { l: Math.min(u.l, b.l), t: Math.min(u.t, b.t), r: Math.max(u.r, b.r), b: Math.max(u.b, b.b) } : b), null)
      : null;
    const brand = union([...document.querySelectorAll("[data-testid='orb-tc-fill'], [data-testid='orb-tc-fill'] *")]);
    const one = (s: string) => {
      const el = document.querySelector(s);
      return el ? rect(el) : null;
    };
    const viva = document.querySelector(".sg-viva:not(.sg-rest)");
    let face: Box | null = null;
    if (viva) {
      const r = rect(viva);
      const s = r.r - r.l;
      const cx = (r.l + r.r) / 2;
      face = { l: cx - head.half * s, r: cx + head.half * s, t: r.t + head.head * s, b: r.t + head.chin * s };
    }
    return { anim, brand, keypad: one(".sg-dock"), number: one(".sg-tc"), say: one(".sg-say"), face, W: window.innerWidth, H: window.innerHeight };
  }, head);
}

const hit = (a: Box, b: Box) => a.l < b.r && a.r > b.l && a.t < b.b && a.b > b.t;
const fmt = (b: Box) => [b.l, b.t, b.r, b.b].map(Math.round).join(",");

for (const size of SIZES) {
  test(`${size.name}: the fill never lies over the keypad, the number, the error line or Viva's face`, async ({ browser }) => {
    test.setTimeout(120_000);
    const page = await open(browser, size, { lookup: "fail", freeze: true });
    await arrival(page);
    const found: string[] = [];
    let seen = 0;
    for (const t of [0, 150, 400, 700, 1000, 1300, 1600, 1900]) {
      await seek(page, t);
      const b = await boxes(page, manifest.characters.host);
      if (!b.anim) continue;
      seen += 1;
      for (const [name, other] of [["keypad", b.keypad], ["number", b.number], ["the words and the notice under them", b.say], ["Viva's face", b.face]] as const) if (other && hit(b.anim, other)) found.push(`${t} ms: the fill [${fmt(b.anim)}] over ${name} [${fmt(other)}]`);
      // On the screen, whole.
      if (b.anim.l < 0 || b.anim.t < 0 || b.anim.r > b.W || b.anim.b > b.H) found.push(`${t} ms: the fill [${fmt(b.anim)}] is off the screen`);
    }
    expect(seen).toBeGreaterThan(4);
    // The error line: shown after a failed lookup (no fill plays while it stands; its place is clear anyway).
    await page.evaluate(() => document.getAnimations().forEach((a) => ((a.effect as KeyframeEffect | null)?.target as Element | null)?.closest(".ob-tcbrand") && a.finish()));
    const keypad = page.locator('.sg-dock[data-d="keypad"]');
    for (const d of "10000000146") await keypad.getByRole("button", { name: d, exact: true }).click();
    await keypad.locator(".sg-key--pri").click();
    // The line stands under the number in the words (.sg-note) or, with kit hotfix 3b, in the tray above
    // the keys (.sg-tcnote): the whole brand spot is clear of both places and of the line itself.
    const line = page.locator(".sg-tcnote, .sg-note[role='alert']");
    await expect(line).toBeAttached({ timeout: 15_000 });
    const after = await boxes(page, manifest.characters.host);
    const spot = after.brand!;
    const note = await line.evaluate((el) => {
      const r = el.getBoundingClientRect();
      return { l: r.left, t: r.top, r: r.right, b: r.bottom };
    });
    for (const [name, other] of [["the error line", note], ["the words", after.say], ["the tray", after.keypad]] as const) if (other && other.r - other.l > 0.5 && hit(spot, other)) found.push(`the brand spot [${fmt(spot)}] over ${name} [${fmt(other)}]`);
    // And no fill while the notice stands.
    await page.waitForTimeout(3_000);
    await expect(page.locator(FILL)).toHaveAttribute("data-fill", "idle");
    expect(found, size.name).toEqual([]);
    await page.context().close();
  });
}

test("absent on the appointment pages and during the pre-visit", async ({ browser }) => {
  test.setTimeout(120_000);
  const size = SIZES[3];
  const page = await open(browser, size);
  await page.route("**/api/v1/booth/lookup", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c", appointments: [{ choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30", existing: null }] }),
    }),
  );
  await arrival(page);
  const keypad = page.locator('.sg-dock[data-d="keypad"]');
  for (const d of "10000000146") await keypad.getByRole("button", { name: d, exact: true }).click();
  // Typing stopped the fill at once.
  await expect(page.locator(FILL)).toHaveAttribute("data-fill", "idle");
  await keypad.locator(".sg-key--pri").click();
  await expect(page.locator(".sg-alt")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(FILL)).toHaveCount(0);
  await expect(page.locator(".ob-fill")).toHaveCount(0);
  await page.context().close();

  // The pre-visit: no logo fill, and nothing of it animates there.
  const pv = await open(browser, size, { scenario: { resumeAt: "department", presentation: { host: { intro_lines: [] } } } });
  await pv.goto("/");
  await expect(pv.locator(".sg-dock .sg-key").first()).toBeVisible({ timeout: 60_000 });
  await pv.waitForTimeout(3_000);
  await expect(pv.locator(FILL)).toHaveCount(0);
  await expect(pv.locator(".ob-fill")).toHaveCount(0);
  await pv.context().close();
});

test("frame timing: the fill's frames come as fast as the page's own, within the 20 ms budget, with no layout per frame", async ({ browser }) => {
  test.setTimeout(120_000);
  const page = await open(browser, SIZES[3]);
  // Every rAF timestamp from the page's start, each marked with whether the fill was playing in it.
  await page.addInitScript(() => {
    const w = window as unknown as { __frames: [number, boolean][] };
    w.__frames = [];
    const tick = (t: number) => {
      w.__frames.push([t, !!document.querySelector("[data-testid='orb-tc-fill'][data-fill='playing']")]);
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Performance.enable");
  const metric = async (name: string) => (await cdp.send("Performance.getMetrics")).metrics.find((m) => m.name === name)!.value;
  await arrival(page);
  const layoutsBefore = await metric("LayoutCount");
  // Only transform and opacity move.
  const props = await page.evaluate(() =>
    document
      .getAnimations()
      .filter((a) => ((a.effect as KeyframeEffect | null)?.target as Element | null)?.closest(".ob-tcbrand"))
      .flatMap((a) => (a.effect as KeyframeEffect).getKeyframes().flatMap((k) => Object.keys(k).filter((p) => !["offset", "easing", "composite", "computedOffset"].includes(p)))),
  );
  expect([...new Set(props)].sort()).toEqual(["opacity", "transform"]);
  const t0 = Date.now();
  await expect(page.locator(FILL)).toHaveAttribute("data-fill", "idle", { timeout: 15_000 });
  const layouts = (await metric("LayoutCount")) - layoutsBefore;
  const span = Date.now() - t0;
  // The page idle after it for as long, for the same machine's own frame rate and its own layouts (her
  // clip, the halo's living edge).
  const idleBefore = await metric("LayoutCount");
  await page.waitForTimeout(span);
  const idleLayouts = (await metric("LayoutCount")) - idleBefore;
  const frames = await page.evaluate(() => (window as unknown as { __frames: [number, boolean][] }).__frames);
  const deltas = (playing: boolean) => frames.slice(1).flatMap(([t, p], i) => (p === playing && frames[i]![1] === playing ? [t - frames[i]![0]] : []));
  const p95 = (d: number[]) => [...d].sort((a, b) => a - b)[Math.max(0, Math.ceil(0.95 * d.length) - 1)] ?? 0;
  const during = frames.filter(([, p]) => p).map(([t]) => t);
  const fill = deltas(true);
  const idle = deltas(false).slice(-120);
  const note = `fill: ${fill.length + 1} frames over ${Math.round(during.at(-1)! - during[0]!)} ms, p95 ${p95(fill).toFixed(1)} ms; idle p95 ${p95(idle).toFixed(1)} ms; layouts ${layouts} while it filled, ${idleLayouts} idle`;
  test.info().annotations.push({ type: "fill frames", description: note });
  console.log(note);
  expect(during.at(-1)! - during[0]!).toBeGreaterThan(1500);
  // The frame guard's budget (20 ms p95) on a screen that can draw; where the machine itself cannot keep
  // up (a loaded CI runner, no GPU), the fill must not make its frames slower than the page's own.
  const budget = Math.max(20, p95(idle) * 1.25 + 4);
  expect(p95(fill), note).toBeLessThanOrEqual(budget);
  // Its start and its end change styles; nothing lays the page out frame by frame.
  expect(layouts - idleLayouts, note).toBeLessThanOrEqual(4);
  await page.context().close();
});

test("reduced motion: the still logo, no fill ever", async ({ browser }) => {
  test.setTimeout(120_000);
  const page = await open(browser, SIZES[3], { reduced: true });
  await page.goto("/");
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("orb-intro")).toHaveCount(0, { timeout: 30_000 });
  await expect(page.locator(`${FILL} .ob-glyph`)).toBeVisible();
  await expect(page.locator(FILL)).toHaveAttribute("data-motion", "still");
  await page.waitForTimeout(4_000);
  await expect(page.locator(FILL)).toHaveAttribute("data-fill", "idle");
  const anims = await page.evaluate(() => document.getAnimations().filter((a) => ((a.effect as KeyframeEffect | null)?.target as Element | null)?.closest(".ob-tcbrand")).length);
  expect(anims).toBe(0);
  await expect(page.locator(".ob-fill")).toBeHidden();
  await page.context().close();
});

test("reduced transparency: no translucent glow while it fills", async ({ browser }) => {
  test.setTimeout(120_000);
  const page = await open(browser, SIZES[3], { freeze: true });
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-transparency", value: "reduce" }] });
  await arrival(page);
  await seek(page, 900);
  await expect(page.locator(".ob-fill__glow")).toBeHidden();
  await expect(page.locator(".ob-fill__liquid")).toBeVisible();
  await page.context().close();
});

/* ---- For the owner: frame strips at deviceScaleFactor 2 (only with ORB_FILL_SHOTS_DIR) ---- */
test.describe("shots", () => {
  test.skip(!DIR, "set ORB_FILL_SHOTS_DIR to save the frame strips");
  for (const size of [SIZES[3], SIZES[5], SIZES[0]]) {
    test(`shots: the fill at ${size.name}`, async ({ browser }) => {
      test.setTimeout(480_000);
      const page = await open(browser, size, { dsf: 2, freeze: true });
      await arrival(page);
      mkdirSync(DIR!, { recursive: true });
      const spot = (await page.locator(FILL).boundingBox())!;
      const pad = 18;
      const clip = { x: Math.max(0, spot.x - pad), y: Math.max(0, spot.y - pad), width: spot.width + 2 * pad, height: spot.height + 2 * pad };
      for (let t = 0; t <= 2500; t += 50) {
        await seek(page, t);
        const n = String(t).padStart(4, "0");
        await page.screenshot({ path: `${DIR}/${size.name}-close-${n}.png`, clip });
        if (t === 0 || t === 900 || t === 1500) await page.screenshot({ path: `${DIR}/${size.name}-full-${n}.png` });
      }
      await page.context().close();
    });
  }
});
