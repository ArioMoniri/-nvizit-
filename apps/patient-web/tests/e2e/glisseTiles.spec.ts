import { expect, test, type Browser } from "@playwright/test";
import { appendFileSync, mkdirSync } from "node:fs";
import { FixtureApi } from "./fixtureApi";

/**
 * v1.0.1 Glisse phase 1 (owner): the answer cards (smoking, with their designed objects and movements) on the flat
 * Glisse material: frost, tint and the lit rim, never a bend. Proof screenshots at laptop and kiosk sizes (the
 * cards, one chosen mid-movement) plus the plain card under reduced motion, and the numbers: each card's hit size
 * (≥ 64 px), its layer never bending, the name's contrast on the card (AA ≥ 4.5) and the icon still there.
 */
const SIZES = { laptop: { width: 1440, height: 900 }, "kiosk-portrait": { width: 1080, height: 1920 } } as const;
const OUT = "test-results/proof";
const SMOKING = {
  item_id: "smoking",
  kind: "single_choice",
  label_tr: "Sigara içiyor musunuz?",
  allow_unknown: true,
  options: [
    { code: "current", text_tr: "Evet, içiyorum" },
    { code: "former", text_tr: "Eskiden içerdim" },
    { code: "never", text_tr: "Hiç içmedim" },
  ],
};
const log = (row: object) => {
  mkdirSync(OUT, { recursive: true });
  appendFileSync(`${OUT}/tiles.jsonl`, JSON.stringify(row) + "\n");
  console.log("TILES " + JSON.stringify(row));
};

async function open(browser: Browser, viewport: { width: number; height: number }, reducedMotion: "reduce" | "no-preference", kind = "single_choice") {
  const ctx = await browser.newContext({ viewport, hasTouch: viewport.width < 1200, locale: "tr-TR", serviceWorkers: "block", reducedMotion });
  const page = await ctx.newPage();
  await new FixtureApi({ resumeAt: "question_1", firstQuestion: { ...SMOKING, kind }, presentation: { host: { intro_lines: [] } } }).install(page);
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"]));
    (window as unknown as { __ONVIZIT_BEND__?: string }).__ONVIZIT_BEND__ = "on"; // even where the Island may bend, the cards never do
  });
  await page.goto("/");
  await expect(page.locator("button.sg-opt").first()).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(1500); // the cards' entrance
  // A slow runner can still be fading a name in after the fixed wait: the contrast read then sees the ink half drawn
  // (one CI run measured 1.79 on a card that measures AA when settled). Wait until every finite animation on the cards
  // has ended. A loop (iterations Infinity) never ends and is left out. This can only stop a false fail; a name that
  // is truly low on contrast still fails, as the read is of the settled pixels.
  await page.evaluate(async () => {
    const finite = document
      .getAnimations()
      .filter((a) => (a.effect?.getComputedTiming().iterations ?? 1) !== Infinity && a.playState !== "finished");
    await Promise.race([Promise.allSettled(finite.map((a) => a.finished)), new Promise((r) => setTimeout(r, 8000))]);
  });
  await page.waitForTimeout(100);
  return { ctx, page };
}

/** WCAG relative-luminance contrast of the name's ink on the card, sampled from the rendered pixels around it. */
async function measure(page: import("@playwright/test").Page) {
  return page.evaluate(() =>
    [...document.querySelectorAll<HTMLButtonElement>("button.sg-opt")].map((b) => {
      const r = b.getBoundingClientRect();
      const layer = b.querySelector<HTMLElement>(":scope > .mt-layer");
      const glass = layer?.querySelector<HTMLElement>("*");
      const cs = glass ? getComputedStyle(glass) : null;
      return {
        name: b.querySelector(".sg-lb")?.textContent?.trim(),
        w: Math.round(r.width),
        h: Math.round(r.height),
        pressed: b.getAttribute("aria-pressed"),
        layer: !!layer,
        layerShown: layer ? getComputedStyle(layer).display !== "none" : false,
        refraction: layer?.closest("[data-glisse-refraction]")?.getAttribute("data-glisse-refraction") ?? null,
        frost: (() => {
          const t = getComputedStyle(b);
          return t.backdropFilter || (t as unknown as { webkitBackdropFilter?: string }).webkitBackdropFilter || "none";
        })(),
        fill: getComputedStyle(b).backgroundColor,
        rim: cs ? cs.getPropertyValue("--lg-glass").trim() : null,
        icon: b.querySelector("[data-icon]")?.getAttribute("data-icon") ?? null,
        ink: getComputedStyle(b.querySelector(".sg-lb")!).color,
      };
    }),
  );
}

/** The card's own colour behind the name, from a screenshot clip of the label's padding (no text pixels). */
async function contrast(page: import("@playwright/test").Page) {
  const out: { name: string; ratio: number }[] = [];
  const cards = page.locator("button.sg-opt");
  for (let i = 0; i < (await cards.count()); i++) {
    const lb = cards.nth(i).locator(".sg-lb");
    const box = await lb.boundingBox();
    if (!box) continue;
    const shot = await page.screenshot({ clip: { x: box.x, y: box.y, width: Math.max(2, box.width), height: Math.max(2, box.height) } });
    const ratio = await page.evaluate(async (b64) => {
      const img = new Image();
      img.src = `data:image/png;base64,${b64}`;
      await img.decode();
      const c = document.createElement("canvas");
      c.width = img.width;
      c.height = img.height;
      const g = c.getContext("2d")!;
      g.drawImage(img, 0, 0);
      const d = g.getImageData(0, 0, c.width, c.height).data;
      const lum = (r: number, gg: number, bb: number) => {
        const f = (v: number) => ((v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
        return 0.2126 * f(r) + 0.7152 * f(gg) + 0.0722 * f(bb);
      };
      let hi = 0;
      let lo = 1;
      for (let p = 0; p < d.length; p += 4) {
        const l = lum(d[p]!, d[p + 1]!, d[p + 2]!);
        hi = Math.max(hi, l);
        lo = Math.min(lo, l);
      }
      return (hi + 0.05) / (lo + 0.05); // the lightest pixel is the card, the darkest the ink
    }, shot.toString("base64"));
    out.push({ name: ((await lb.textContent()) ?? "").trim(), ratio: Math.round(ratio * 100) / 100 });
  }
  return out;
}

for (const [size, viewport] of Object.entries(SIZES)) {
  test(`the answer cards on the flat material (${size})`, async ({ browser, browserName }) => {
    test.setTimeout(150_000);
    const tag = `${browserName}-${size}`;
    {
      const { ctx, page } = await open(browser, viewport, "no-preference");
      await page.screenshot({ path: `${OUT}/${tag}-tiles-1-cards.png` });
      const cards = await measure(page);
      const ratios = await contrast(page);
      log({ shot: "cards", browser: browserName, size, cards, contrast: ratios, html: await page.evaluate(() => document.documentElement.getAttribute("data-glisse-refraction")) });
      // the three smoking answers with their objects, and "Bilmiyorum" (allow_unknown) with its quiet mark
      expect(cards.length).toBe(4);
      expect(cards.slice(0, 3).map((c) => c.icon)).toEqual(["cig-lit", "cig-snapped", "no-smoking"]);
      for (const c of cards) {
        expect(c.layer && c.layerShown, `${c.name} has its glass`).toBe(true);
        expect(c.refraction, `${c.name} never bends`).toBe("off");
        expect(c.frost, `${c.name} keeps its own frost`).toContain("blur");
        expect(Math.min(c.w, c.h), `${c.name} is a 64 px+ target`).toBeGreaterThanOrEqual(64);
      }
      for (const r of ratios) expect(r.ratio, `${r.name} AA on the card`).toBeGreaterThanOrEqual(4.5);
      await ctx.close();
    }
    {
      // Chosen: the tint, the ring and the check over the glass. A many-choice question keeps the choice on screen
      // (a single choice answers as soon as its movement ends).
      const { ctx, page } = await open(browser, viewport, "no-preference", "multi_choice");
      await page.locator("button.sg-opt").nth(2).click();
      await page.waitForTimeout(1800); // the movement plays out; the card stays chosen
      await page.screenshot({ path: `${OUT}/${tag}-tiles-2-chosen.png` });
      const cards = await measure(page);
      log({ shot: "chosen", browser: browserName, size, cards });
      expect(cards[2]!.pressed).toBe("true");
      expect(cards[2]!.layerShown).toBe(true);
      await ctx.close();
    }
    {
      const { ctx, page } = await open(browser, viewport, "reduce");
      await page.screenshot({ path: `${OUT}/${tag}-tiles-3-reduced-motion.png` });
      const cards = await measure(page);
      log({ shot: "reduced-motion", browser: browserName, size, cards });
      for (const c of cards) expect(c.layerShown, `${c.name}: the plain card under reduced motion`).toBe(false);
      await ctx.close();
    }
  });
}
