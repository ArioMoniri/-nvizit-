import { expect, test, type Browser, type Page } from "@playwright/test";
import { appendFileSync, mkdirSync } from "node:fs";
import { FixtureApi } from "./fixtureApi";

/**
 * v1.0.1 (owner pick b): a soft warm colour behind the answer cards (Vela's warm light carried under the tray), so
 * the cards' frost and lit rim read. Proof screenshots at laptop and kiosk sizes, and the numbers: the wash is
 * there, the tray never bends, every card's name keeps 7:1 or more, and so does the bare wash itself.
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
  appendFileSync(`${OUT}/glow.jsonl`, JSON.stringify(row) + "\n");
  console.log("GLOW " + JSON.stringify(row));
};

async function open(browser: Browser, viewport: { width: number; height: number }) {
  const ctx = await browser.newContext({ viewport, hasTouch: viewport.width < 1200, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await new FixtureApi({ resumeAt: "question_1", firstQuestion: SMOKING, presentation: { host: { intro_lines: [] } } }).install(page);
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"]));
  });
  await page.goto("/");
  await expect(page.locator("button.sg-opt").first()).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(1500); // the cards' entrance
  return { ctx, page };
}

/** WCAG contrast between the lightest and darkest pixel of a screenshot clip (with `ink`, against that colour). */
async function ratioOf(page: Page, clip: { x: number; y: number; width: number; height: number }, ink?: [number, number, number]) {
  const shot = await page.screenshot({ clip });
  return page.evaluate(
    async ({ b64, ink }) => {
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
      let darkest: number[] = [255, 255, 255];
      for (let p = 0; p < d.length; p += 4) {
        const l = lum(d[p]!, d[p + 1]!, d[p + 2]!);
        hi = Math.max(hi, l);
        if (l < lo) {
          lo = l;
          darkest = [d[p]!, d[p + 1]!, d[p + 2]!];
        }
      }
      const fg = ink ? lum(...ink) : lo;
      const bg = ink ? lo : hi; // against the ink, the wash's darkest pixel is the worst case
      return { ratio: Math.round(((Math.max(bg, fg) + 0.05) / (Math.min(bg, fg) + 0.05)) * 100) / 100, darkest };
    },
    { b64: shot.toString("base64"), ink },
  );
}

for (const [size, viewport] of Object.entries(SIZES)) {
  test(`a soft warm colour behind the answer cards (${size})`, async ({ browser, browserName }) => {
    test.setTimeout(120_000);
    const tag = `${browserName}-${size}`;
    const { ctx, page } = await open(browser, viewport);
    await page.screenshot({ path: `${OUT}/${tag}-glow-1-cards.png` });

    const tray = await page.evaluate(() => {
      const dock = document.querySelector<HTMLElement>('.sg-dock[data-d="opts"]')!;
      const cs = getComputedStyle(dock);
      const r = dock.getBoundingClientRect();
      const cards = [...document.querySelectorAll<HTMLElement>("button.sg-opt")].map((b) => b.getBoundingClientRect());
      const foot = dock.querySelector<HTMLElement>(".sg-optfoot")?.getBoundingClientRect() ?? null;
      const ink = getComputedStyle(document.querySelector(".sg-opt .sg-lb")!).color;
      return {
        wash: cs.backgroundImage,
        bends: dock.querySelector("[data-glisse-refraction]")?.getAttribute("data-glisse-refraction") ?? document.documentElement.getAttribute("data-glisse-refraction"),
        box: { x: r.x, y: r.y, w: r.width, h: r.height },
        cardsBottom: Math.max(...cards.map((c) => c.bottom)),
        footTop: foot ? foot.top : r.bottom,
        ink,
      };
    });
    expect(tray.wash, "the warm wash is behind the cards").toContain("radial-gradient");
    expect(tray.bends, "the tray never bends").not.toBe("on");

    // every card's name on its card, over the wash
    const names: { name: string; ratio: number }[] = [];
    const labels = page.locator("button.sg-opt .sg-lb");
    for (let i = 0; i < (await labels.count()); i++) {
      const b = await labels.nth(i).boundingBox();
      if (!b) continue;
      const { ratio } = await ratioOf(page, { x: b.x, y: b.y, width: Math.max(2, b.width), height: Math.max(2, b.height) });
      names.push({ name: ((await labels.nth(i).textContent()) ?? "").trim(), ratio });
    }
    // the bare wash, in the tray between the cards and the keys under them, against the cards' ink
    const ink = (tray.ink.match(/\d+/g) ?? ["29", "29", "31"]).slice(0, 3).map(Number) as [number, number, number];
    // (clear of the cards' soft shadow, and inside the window)
    const top = tray.cardsBottom + 28;
    const bottom = Math.min(tray.footTop - 12, viewport.height - 2, top + 80);
    const bare =
      bottom - top >= 12
        ? await ratioOf(page, { x: tray.box.x + tray.box.w * 0.25, y: top, width: tray.box.w * 0.5, height: bottom - top }, ink)
        : null;
    log({ browser: browserName, size, wash: tray.wash.slice(0, 160), bends: tray.bends, names, bare });

    expect(names.length).toBe(4);
    for (const n of names) expect(n.ratio, `${n.name}: 7:1 or more on its card`).toBeGreaterThanOrEqual(7);
    if (bare) expect(bare.ratio, "the cards' ink on the bare wash: 7:1 or more").toBeGreaterThanOrEqual(7);
    await ctx.close();
  });
}
