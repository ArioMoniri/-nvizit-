import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Kit 3f.2 (owner finding 10): no snap between the last frame of the notepad turn and the summary page, on the way
 * in or out. The clip's last presented frame and the first frame of the page are compared pixel by pixel (frame
 * captures, the clip's box on the screen): the clip stays, held on its last frame, under the page, at the same
 * place and scale (nothing is swapped in its place, so no browser's own colours for video can show). The written page then lies exactly on that frame's paper, measured from the frame itself (the
 * manifest's `last_page`). On the way out the camera moves back to the same frame before the notepad fades.
 * WebKit as well (E2E_WEBKIT=1).
 */
const SIZES = [
  { name: "phone", width: 390, height: 844 },
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "kiosk-landscape", width: 1920, height: 1080 },
] as const;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const visit: Scenario = { resumeAt: "question_2", language: "tr", presentation: { host: { intro_lines: [] } }, collected: true, collectedSkipped: ["pain_score"] };
/** The paper on the clip's last frame (public/stage/clips/manifest.json `last_page`, measured on the frame). */
const LAST_PAGE = { portrait: [0.1306, 0.2219, 0.7537, 0.6099], landscape: [0.3005, 0.1231, 0.4089, 0.8769] } as const;
/** Mean and 99th-percentile channel difference (0..255) allowed between the two frames. The clip stays held on
 * its last frame (a still of it in its place measured 1.2 to 1.9 in Chromium and Linux WebKit, but about 6 in
 * Safari 26, which shows a video's colours apart from an image's). */
const MEAN = 3;
const P99 = 16;

async function open(browser: Browser, size: { width: number; height: number }): Promise<Page> {
  const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await new FixtureApi(visit).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-dock .sg-field, .sg-dock .sg-key").first()).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(800);
  return page;
}

/** Rules of this test's own (the page's CSP allows no inline style: inserted into the page's own sheet), by id. */
const rule = (page: Page, id: string, css: string) =>
  page.evaluate(
    ({ id, css }) => {
      const w = window as unknown as { __holds?: Record<string, CSSRule[]> };
      const holds = (w.__holds ??= {});
      const sheet = [...document.styleSheets].find((s) => {
        try {
          return !!s.cssRules;
        } catch {
          return false;
        }
      })!;
      for (const r of holds[id] ?? []) {
        const k = [...sheet.cssRules].indexOf(r);
        if (k >= 0) sheet.deleteRule(k);
      }
      holds[id] = [];
      for (const one of css.split("}").map((x) => x.trim()).filter(Boolean)) {
        const k = sheet.insertRule(`${one} }`, sheet.cssRules.length);
        holds[id].push(sheet.cssRules[k]!);
      }
    },
    { id, css },
  );
const two = async () => new Promise((r) => setTimeout(r, 120));

/** The difference of two screenshots inside `box` (mean and 99th percentile of the channel steps). */
async function diff(page: Page, a: Buffer, b: Buffer, box: { x: number; y: number; width: number; height: number }) {
  const blank = await page.context().newPage();
  const out = await blank.evaluate(
    async ({ a, b, box }) => {
      const load = async (s: string) => {
        const img = new Image();
        img.src = `data:image/png;base64,${s}`;
        await img.decode();
        const c = document.createElement("canvas");
        c.width = img.width;
        c.height = img.height;
        const g = c.getContext("2d")!;
        g.drawImage(img, 0, 0);
        const x = Math.max(0, Math.floor(box.x));
        const y = Math.max(0, Math.floor(box.y));
        const w = Math.min(img.width, Math.ceil(box.x + box.width)) - x;
        const h = Math.min(img.height, Math.ceil(box.y + box.height)) - y;
        return g.getImageData(x, y, w, h).data;
      };
      const [p, q] = [await load(a), await load(b)];
      const hist = new Array<number>(256).fill(0);
      let sum = 0;
      let n = 0;
      for (let i = 0; i < p.length; i += 4) {
        for (let k = 0; k < 3; k += 1) {
          const d = Math.abs(p[i + k]! - q[i + k]!);
          hist[d] = (hist[d] ?? 0) + 1;
          sum += d;
          n += 1;
        }
      }
      let acc = 0;
      let p99 = 0;
      for (let d = 0; d < 256; d += 1) {
        acc += hist[d]!;
        if (acc >= n * 0.99) {
          p99 = d;
          break;
        }
      }
      return { mean: sum / n, p99 };
    },
    { a: a.toString("base64"), b: b.toString("base64"), box },
  );
  await blank.close();
  return out;
}

for (const size of SIZES) {
  test(`the turn's last frame is the page's first frame, in and out (${size.name})`, async ({ browser }) => {
    test.setTimeout(90_000);
    const page = await open(browser, size);
    const pad = page.locator(".sg-turnpad");
    const cam = pad.locator(".sg-turnpad__cam");
    const video = cam.locator("video.sg-turnpad__clip");
    const still = cam.locator("img.sg-turnpad__still[data-matched]");
    await page.locator(".sg-bar button").click();
    await expect(video).toBeAttached();
    // The camera held where the clip plays and the writing out of the way; nothing else touched: what the booth
    // itself presents at the clip's end and then on the page.
    const HOLD = ".sg-turnpad__cam { transform: none !important; transition: none !important; } .sg-turnpad .sg-note, .sg-note-x { visibility: hidden !important; }";
    await rule(page, "hold", HOLD);
    await expect(pad).toHaveAttribute("data-phase", /zoom|page/, { timeout: 15_000 });
    const played = await video.evaluate((v: HTMLVideoElement) => ({ ended: v.ended, error: v.error?.code ?? null, t: v.currentTime, d: v.duration }));
    test.skip(played.error !== null, `this browser build cannot play the clip (media error ${played.error})`);
    expect(played.ended, JSON.stringify(played)).toBe(true);
    await still.evaluate((img: HTMLImageElement) => img.decode());
    const box = (await cam.boundingBox())!;
    await two();
    const lastFrame = await page.screenshot();
    // The page: its backdrop is that same frame (the clip held on it, nothing swapped in its place).
    await expect(pad).toHaveAttribute("data-phase", "page", { timeout: 3000 });
    await page.waitForTimeout(400);
    await expect(still).not.toHaveAttribute("data-on", /.*/);
    await expect(video).toBeVisible();
    const firstPage = await page.screenshot();
    const din = await diff(page, lastFrame, firstPage, box);
    test.info().annotations.push({ type: "in", description: `mean ${din.mean.toFixed(2)}, p99 ${din.p99}` });
    expect(din.mean, `in: mean ${din.mean.toFixed(2)}`).toBeLessThanOrEqual(MEAN);
    expect(din.p99, `in: p99 ${din.p99}`).toBeLessThanOrEqual(P99);

    // The camera moves on, and the writing lies on the frame's own paper.
    await rule(page, "hold", "");
    await expect(pad.locator(".sg-note")).toHaveAttribute("data-arrived", "", { timeout: 3000 });
    await page.waitForTimeout(700);
    const shown = (await still.boundingBox())!;
    const lp = size.width > size.height ? LAST_PAGE.landscape : LAST_PAGE.portrait;
    const want = { x: shown.x + lp[0] * shown.width, y: shown.y + lp[1] * shown.height, w: lp[2] * shown.width, h: lp[3] * shown.height };
    const got = (await pad.locator(".sg-note").boundingBox())!;
    for (const [k, a, b] of [["x", got.x, want.x], ["y", got.y, want.y], ["w", got.width, want.w], ["h", got.height, want.h]] as const) {
      expect(Math.abs(a - b), `page ${k}: ${a.toFixed(1)} vs the frame's paper ${b.toFixed(1)}`).toBeLessThanOrEqual(1.5);
    }

    // Out: the writing goes, the camera moves back to the same last frame, and only then the notepad fades.
    await rule(page, "hold", ".sg-turnpad { opacity: 1 !important; transition: none !important; } .sg-turnpad .sg-note, .sg-note-x { visibility: hidden !important; }");
    // (the camera's move is 520 ms; the notepad goes 800 ms after the key: captured as the move ends)
    const moved = cam.evaluate((el) => new Promise<void>((done) => {
      el.addEventListener("transitionend", () => done(), { once: true });
      window.setTimeout(done, 700);
    }));
    await page.keyboard.press("Escape");
    await moved;
    expect(await pad.getAttribute("data-back")).toBe("");
    const back = await cam.evaluate((el) => {
      const m = new DOMMatrix(getComputedStyle(el).transform);
      return { s: m.a, x: m.e, y: m.f };
    });
    const out = await page.screenshot();
    // back where the clip ended (the ease's last fraction of a pixel aside)
    expect(Math.abs(back.s - 1), JSON.stringify(back)).toBeLessThan(0.002);
    expect(Math.abs(back.x) + Math.abs(back.y), JSON.stringify(back)).toBeLessThan(1);
    const dout = await diff(page, lastFrame, out, box);
    test.info().annotations.push({ type: "out", description: `mean ${dout.mean.toFixed(2)}, p99 ${dout.p99}` });
    expect(dout.mean, `out: mean ${dout.mean.toFixed(2)}`).toBeLessThanOrEqual(MEAN);
    expect(dout.p99, `out: p99 ${dout.p99}`).toBeLessThanOrEqual(P99);
    await page.context().close();
  });
}
