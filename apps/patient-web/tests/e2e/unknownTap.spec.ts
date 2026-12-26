import { expect, test, type Browser, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * PROOF ONLY (C-UI, never merged): why did the «Bilmiyorum» tap on pain_location and abd_location post nothing in
 * proof 51959468551 (the H2 grid, the test then tapped about 1.1 s after the first card showed)?
 * Each case replays that timing and records, at the finger's press, how long the tile had been on screen, how long
 * since its box last changed, the motions running on it or its ancestors, and whether the click got past the tap
 * guard (the guard stops it at the document, so a listener on window never sees it). Then, as a patient would, it
 * taps again once the tiles stand still: that tap must post "unknown". A first tap that got past the guard and
 * still posted nothing would be an app bug: the test fails on it.
 */
type Item = { item_id: string; kind: string; label_tr: string; options: { code: string; text_tr: string }[] };
const ITEMS: Item[] = JSON.parse(readFileSync(new URL("./fixtures/choiceQuestions.json", import.meta.url), "utf8")).items;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const SIZES = [
  { name: "landscape kiosk 1280x800", width: 1280, height: 800 },
  { name: "landscape kiosk 1280x900", width: 1280, height: 900 },
  { name: "portrait kiosk 1080x1920", width: 1080, height: 1920 },
];
const UNKNOWN = "Bilmiyorum";
const question = (it: Item) => ({ item_id: it.item_id, kind: it.kind, label_tr: it.label_tr, tier: "T1", red_flag: false, allow_unknown: true, options: it.options });
const posts = (api: FixtureApi, from = 0) => api.calls.filter((c) => c.method === "POST" && /answers$/.test(c.path)).map((c) => c.body as { item_id: string; value: unknown }).slice(from);

/** Installed before the page's own code: per-tile first-seen and last box change (sampled every frame), and the finger's events. */
function recorder() {
  type K = { first: number; last: number; b: string };
  const w = window as unknown as { __rec: { firstOpt: number | null; ev: Record<string, unknown>[] } };
  w.__rec = { firstOpt: null, ev: [] };
  const seen = new WeakMap<Element, K>();
  const box = (el: Element) => {
    const h = el as HTMLElement;
    const op = h.offsetParent;
    const r = op ? op.getBoundingClientRect() : el.getBoundingClientRect();
    return op ? [r.left + h.offsetLeft, r.top + h.offsetTop, h.offsetWidth, h.offsetHeight].map(Math.round).join(",") : [r.left, r.top, r.width, r.height].map(Math.round).join(",");
  };
  const frame = () => {
    const t = performance.now();
    document.querySelectorAll(".sg-dock .sg-opt, .sg-dock .sg-yes, .sg-dock .sg-no").forEach((el) => {
      const b = box(el);
      const k = seen.get(el);
      if (!k) {
        seen.set(el, { first: t, last: t, b });
        if (w.__rec.firstOpt === null) w.__rec.firstOpt = t;
      } else if (k.b !== b) {
        k.b = b;
        k.last = t;
      }
    });
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
  const label = (t: EventTarget | null) => ((t as Element | null)?.closest?.("button")?.textContent ?? (t as Element | null)?.className ?? "?").toString().trim().slice(0, 30);
  const motions = (tile: Element) => {
    const out: string[] = [];
    for (let n: Element | null = tile; n; n = n.parentElement) {
      for (const a of n.getAnimations ? n.getAnimations() : []) {
        if (a.playState !== "running") continue;
        const tm = a.effect?.getComputedTiming();
        const ta = a as Animation & { transitionProperty?: string };
        const props = typeof ta.transitionProperty === "string" ? [ta.transitionProperty] : ((a.effect as KeyframeEffect | null)?.getKeyframes?.() ?? []).flatMap((k) => Object.keys(k)).filter((p) => !["offset", "computedOffset", "easing", "composite"].includes(p));
        const who = n === tile ? "tile" : `${n.tagName.toLowerCase()}.${(n.className || "").toString().split(" ")[0]}`;
        out.push(`${who}:${[...new Set(props)].join("+")}@${Math.round(Number(tm?.localTime ?? 0))}/${Number.isFinite(Number(tm?.endTime)) ? Math.round(Number(tm?.endTime)) : "inf"}`);
      }
    }
    return out;
  };
  document.addEventListener(
    "pointerdown",
    (e) => {
      const t = performance.now();
      const tile = (e.target as Element | null)?.closest?.(".sg-opt, .sg-yes, .sg-no") ?? null;
      const k = tile ? seen.get(tile) : undefined;
      w.__rec.ev.push({ type: "press", on: label(e.target), msSinceFirstCard: w.__rec.firstOpt === null ? null : Math.round(t - w.__rec.firstOpt), msTileOnScreen: k ? Math.round(t - k.first) : null, msSinceTileBoxChanged: k ? Math.round(t - k.last) : null, motions: tile ? motions(tile) : [] });
    },
    { capture: true },
  );
  document.addEventListener("click", (e) => w.__rec.ev.push({ type: "click-at-document", on: label(e.target) }), { capture: true });
  window.addEventListener("click", (e) => w.__rec.ev.push({ type: "click-reached-app", on: label(e.target), defaultPrevented: e.defaultPrevented }));
}

async function open(browser: Browser, size: { width: number; height: number }, it: Item): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: question(it), presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.addInitScript(recorder);
  await page.goto("/");
  return { page, api };
}

const cardBox = async (page: Page, word: string) =>
  page.locator(".sg-dock .sg-grid > .sg-opt").filter({ has: page.locator(".sg-lb", { hasText: new RegExp(`^${word}$`) }) }).boundingBox();
const rec = (page: Page) => page.evaluate(() => (window as unknown as { __rec: { ev: Record<string, unknown>[] } }).__rec.ev.splice(0));
const tapAt = async (page: Page, b: { x: number; y: number; width: number; height: number }) => page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2);

for (const size of SIZES) {
  for (const item of ["pain_location", "abd_location", "pain_sites"]) {
    test(`(H2 proof) ${item}: «Bilmiyorum» at the old test's timing, then settled: ${size.name}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const it = ITEMS.find((x) => x.item_id === item)!;
      const { page, api } = await open(browser, size, it);
      // the old test's wait: the first card visible, two looks 400 ms apart agree, then 700 ms
      await expect(page.locator(".sg-dock .sg-opt").first()).toBeVisible({ timeout: 60_000 });
      const look = () => page.evaluate(() => Array.from(document.querySelectorAll<HTMLElement>(".sg-dock .sg-grid > .sg-opt")).map((e) => Math.round(e.getBoundingClientRect().top)).join(","));
      await expect(async () => {
        const a = await look();
        await page.waitForTimeout(400);
        expect(await look()).toBe(a);
      }).toPass({ timeout: 20_000 });
      await page.waitForTimeout(700);
      const b1 = await cardBox(page, UNKNOWN);
      expect(b1, "«Bilmiyorum» card on the grid").not.toBeNull();
      await tapAt(page, b1!);
      await page.waitForTimeout(3000);
      const first = await rec(page);
      const firstPosted = posts(api).length;
      const reached = first.some((e) => e.type === "click-reached-app");
      const verdict = firstPosted > 0 ? "posted" : reached ? "REACHED THE APP AND POSTED NOTHING" : "stopped by the tap guard (the click never reached the app)";
      test.info().annotations.push({ type: `first tap ${item} ${size.name}`, description: `${verdict}; ${JSON.stringify(first)}` });
      console.log(`FIRST ${item} ${size.name}: ${verdict} ${JSON.stringify(first)}`);
      expect(firstPosted > 0 || !reached, "a tap that got past the guard must post (else an app bug)").toBe(true);

      // the patient taps again: the tiles have stood still for seconds now
      if (firstPosted === 0) {
        const b2 = await cardBox(page, UNKNOWN);
        await tapAt(page, b2!);
        await expect.poll(() => posts(api).length, { timeout: 8_000, message: "the settled «Bilmiyorum» tap posted" }).toBeGreaterThanOrEqual(1);
        const second = await rec(page);
        console.log(`SECOND ${item} ${size.name}: posted ${JSON.stringify(posts(api)[0])} ${JSON.stringify(second)}`);
      }
      const p = posts(api)[0]!;
      expect(p.item_id).toBe(item);
      if (it.kind === "multi_choice") expect(Array.isArray(p.value) ? (p.value as unknown[]).includes("unknown") : p.value === "unknown").toBe(true);
      else expect(p.value).toBe("unknown");
      await page.context().close();
    });
  }
}
