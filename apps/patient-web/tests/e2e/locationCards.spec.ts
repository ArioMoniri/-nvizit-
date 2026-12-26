import { expect, test, type Browser } from "@playwright/test";
import { appendFileSync, mkdirSync } from "node:fs";
import { FixtureApi } from "./fixtureApi";

/**
 * v1.0.1 owner feedback on the demos:
 * 1. "Ağrınız nerede?" (pain_sites, shown as cards when the body map is not on) drew LETTERS as icons (B for Baş,
 *    Bel, Boyun…). An answer with no real icon is now a plain button, its name only; real icons stay.
 * 2. The tap movements did not play: proof that on this build the gate is open (the grid says why it would keep
 *    still: data-still) and a tapped picture's clip really runs (the video plays and advances), with frames and a
 *    recorded video of the tap.
 */
const SIZES = { laptop: { width: 1440, height: 900 }, "kiosk-portrait": { width: 1080, height: 1920 } } as const;
const OUT = "test-results/proof";
const SITES: [string, string][] = [
  ["bas", "Baş"],
  ["boyun", "Boyun"],
  ["bogaz", "Boğaz"],
  ["sirt", "Sırt"],
  ["gogus", "Göğüs"],
  ["bel", "Bel"],
  ["karin", "Karın"],
  ["sag_omuz", "Sağ omuz"],
  ["sol_omuz", "Sol omuz"],
  ["sag_diz", "Sağ diz"],
  ["sol_diz", "Sol diz"],
  ["diger", "Diğer"],
];
const PAIN_SITES = { item_id: "pain_sites", kind: "multi_choice", label_tr: "Ağrınız nerede? Birden fazlasını seçebilirsiniz.", allow_unknown: false, options: SITES.map(([code, text_tr]) => ({ code, text_tr })) };
const SMOKING = { item_id: "smoking", kind: "multi_choice", label_tr: "Sigara içiyor musunuz?", allow_unknown: false, options: [{ code: "current", text_tr: "Evet, içiyorum" }, { code: "former", text_tr: "Eskiden içerdim" }, { code: "never", text_tr: "Hiç içmedim" }] };
const log = (row: object) => {
  mkdirSync(OUT, { recursive: true });
  appendFileSync(`${OUT}/location.jsonl`, JSON.stringify(row) + "\n");
  console.log("LOCATION " + JSON.stringify(row));
};

async function open(browser: Browser, viewport: { width: number; height: number }, question: typeof PAIN_SITES | typeof SMOKING, video?: string) {
  const ctx = await browser.newContext({ viewport, hasTouch: viewport.width < 1200, locale: "tr-TR", serviceWorkers: "block", reducedMotion: "no-preference", ...(video ? { recordVideo: { dir: video, size: viewport } } : {}) });
  const page = await ctx.newPage();
  await new FixtureApi({ resumeAt: "question_1", firstQuestion: question, presentation: { host: { intro_lines: [] }, stage: { icon_animations: true } } }).install(page); // the registry default (the fixture keeps the old false)
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  await expect(page.locator("button.sg-opt").first()).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(1500); // the cards' entrance
  return { ctx, page };
}

for (const [size, viewport] of Object.entries(SIZES)) {
  test(`the pain-place cards: names only, never letters (${size})`, async ({ browser, browserName }) => {
    test.setTimeout(120_000);
    const tag = `${browserName}-${size}`;
    const { ctx, page } = await open(browser, viewport, PAIN_SITES);
    await page.getByRole("button", { name: "Bel", exact: true }).click();
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${OUT}/${tag}-location-1-cards.png` });
    const r = await page.evaluate(() => {
      const grid = document.querySelector<HTMLElement>(".sg-grid")!;
      return {
        plain: grid.hasAttribute("data-plain"),
        letters: document.querySelectorAll('[data-glyph="letter"], [data-glyph="dot"]').length,
        cards: [...grid.querySelectorAll<HTMLButtonElement>("button.sg-opt")].map((b) => {
          const box = b.getBoundingClientRect();
          return {
            text: b.textContent?.trim(),
            name: b.querySelector(".sg-lb")?.textContent?.trim(),
            plainCard: b.classList.contains("sg-opt--plain"),
            mark: b.querySelector(".sg-well, .sg-tok, img, video") ? (b.querySelector("[data-glyph]")?.getAttribute("data-glyph") ?? "picture") : null,
            w: Math.round(box.width),
            h: Math.round(box.height),
            pressed: b.getAttribute("aria-pressed"),
          };
        }),
      };
    });
    log({ shot: "location", browser: browserName, size, ...r });
    expect(r.letters).toBe(0);
    for (const c of r.cards) {
      // a card's text is its name: no letter, no placeholder
      expect(c.text, `${c.name}`).toBe(c.name);
      expect(Math.min(c.w, c.h), `${c.name} is a 64 px+ target`).toBeGreaterThanOrEqual(64);
      // "Diğer" keeps its real neutral mark; every body place is its name only
      if (c.name === "Diğer") expect(c.mark).toBe("other");
      else expect(c.plainCard && c.mark === null, `${c.name} is a plain button`).toBe(true);
    }
    expect(r.cards.find((c) => c.name === "Bel")!.pressed).toBe("true");
    await ctx.close();
  });

  test(`a tapped picture's movement plays (${size})`, async ({ browser, browserName }) => {
    test.setTimeout(120_000);
    const tag = `${browserName}-${size}`;
    const dir = `${OUT}/video-${tag}`;
    const { ctx, page } = await open(browser, viewport, SMOKING, dir);
    const gate = await page.evaluate(() => {
      const g = document.querySelector<HTMLElement>(".sg-grid")!;
      return { motion: g.hasAttribute("data-motion"), still: g.getAttribute("data-still"), reduced: matchMedia("(prefers-reduced-motion: reduce)").matches, htmlMotion: document.documentElement.dataset.motion ?? null };
    });
    const card = page.getByRole("button", { name: "Evet, içiyorum", exact: true });
    await card.click();
    const frames: { t: number; anim: string | null; paused: boolean | null; time: number | null; ready: number | null }[] = [];
    for (const t of [80, 400, 800, 1200]) {
      await page.waitForTimeout(t - (frames.at(-1)?.t ?? 0));
      frames.push({
        t,
        ...(await card.evaluate((b) => {
          const pic = b.querySelector<HTMLElement>(".sg-gl--obj");
          const v = b.querySelector("video");
          return { anim: pic?.dataset.anim ?? null, paused: v ? v.paused : null, time: v ? Math.round(v.currentTime * 1000) : null, ready: v ? v.readyState : null };
        })),
      });
      await page.screenshot({ path: `${OUT}/${tag}-motion-${t}ms.png`, clip: (await card.boundingBox())! });
    }
    log({ shot: "motion", browser: browserName, size, gate, frames });
    expect(gate).toMatchObject({ motion: true, still: null, reduced: false, htmlMotion: null });
    // the clip started and advanced on its own (not a still), whatever the frame timing of the runner
    expect(frames.some((f) => f.anim === "clip")).toBe(true);
    expect(Math.max(...frames.map((f) => f.time ?? 0))).toBeGreaterThan(100);
    await ctx.close(); // writes the recorded video
  });
}
